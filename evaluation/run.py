#!/usr/bin/env python3
"""Run identical synthetic routing cases against any OpenPoke worktree.

Invoke with the development venv even for baseline code. No real worker dispatch
or Gmail calls are performed. Real model requests require --live.
"""
from __future__ import annotations
import argparse
import asyncio
from contextlib import ExitStack
from dataclasses import asdict
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

HERE = Path(__file__).resolve().parent


def percentile(values, p):
    values = sorted(values)
    return values[min(len(values)-1, int((len(values)-1)*p))] if values else None


def token_proxy(text):
    # A reproducible tokenizer proxy, NOT the Claude billing tokenizer.
    return len(re.findall(r'\w+|[^\w\s]', text))


def names_in(text):
    return [unescape(x) for x in re.findall(r'<agent name="([^"]*)"', text)]


async def live_route(agent, tool_module, messages, registry, key, model, repetitions):
    import httpx
    schemas = tool_module.get_tool_schemas()
    selections = []
    usage = []
    searches = 0
    errors = []
    started = time.perf_counter()
    history = [{'role':'system','content':agent.build_system_prompt()}, *messages]
    # Side-effect-free routing probe: run tool protocol but never invoke live tools.
    async with httpx.AsyncClient(timeout=90) as client:
        for iteration in range(4):
            for attempt in range(4):
                response = await client.post('https://openrouter.ai/api/v1/chat/completions',
                    headers={'Authorization':'Bearer '+key},
                    json={'model':model,'messages':history,'tools':schemas,'temperature':0,'max_tokens':700})
                if response.status_code not in {429, 502, 503} or attempt == 3:
                    break
                await asyncio.sleep(5 * (attempt + 1))
            if response.status_code != 200:
                errors.append('HTTP '+str(response.status_code))
                break
            data = response.json()
            usage.append(data.get('usage',{}))
            message = data['choices'][0]['message']
            calls = message.get('tool_calls') or []
            history.append({k:v for k,v in message.items() if k in {'role','content','tool_calls'}})
            if not calls:
                break
            for call in calls:
                fn = call['function']
                try:
                    args=json.loads(fn.get('arguments') or '{}')
                except json.JSONDecodeError:
                    args={}
                if fn['name']=='send_message_to_agent':
                    name=args.get('agent_name','')
                    selections.append(name)
                    result={'status':'submitted','agent_name':name,'new_agent_created':name not in registry}
                elif fn['name']=='search_workers':
                    searches+=1
                    result=tool_module.handle_tool_call('search_workers',args).payload
                else:
                    result={'status':'recorded_by_evaluation_stub'}
                history.append({'role':'tool','tool_call_id':call['id'],'content':json.dumps(result)})
            if selections:
                break
        else:
            errors.append('routing_iteration_limit')
    costs=[u.get('cost') for u in usage]
    return {'selected':list(dict.fromkeys(selections)),'search_calls':searches,'requests':len(usage),
            'input_tokens':sum(u.get('prompt_tokens',0) for u in usage),
            'output_tokens':sum(u.get('completion_tokens',0) for u in usage),
            'provider_cost_usd':sum(costs) if costs and all(isinstance(c,(int,float)) for c in costs) else None,
            'latency_ms':(time.perf_counter()-started)*1000,'errors':errors}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--fixture',type=Path,default=HERE/'cases/routing.json')
    p.add_argument('--sizes',type=int,nargs='+',default=[50,200,1000])
    p.add_argument('--mode',choices=['hybrid','keyword','vector','recent'],default='hybrid')
    p.add_argument('--split',choices=['all','development','holdout'],default='all')
    p.add_argument('--live',action='store_true')
    p.add_argument('--repeats',type=int,default=1)
    p.add_argument('--max-cases',type=int,default=100)
    p.add_argument('--case-ids',nargs='+')
    args=p.parse_args()
    repo=args.repo.resolve()
    sys.path.insert(0,str(repo))
    from server.agents.interaction_agent import agent, tools
    from server.config import get_settings
    fixture_path=args.fixture
    fixture=json.loads(fixture_path.read_text())
    cases=[c for c in fixture['cases'] if args.split=='all' or c['split']==args.split][:args.max_cases]
    if args.case_ids:
        cases=[c for c in cases if c['id'] in args.case_ids]
    workers=fixture['workers']
    try:
        from server.services.execution.retrieval import WorkerRouter, LocalEmbedder
    except ImportError:
        WorkerRouter=None
    settings=get_settings()
    rows=[]
    setup=[]
    with tempfile.TemporaryDirectory(prefix='openpoke-routing-eval-') as temp:
        for size in args.sizes:
            if size<len(workers):
                raise ValueError('size must accommodate all fixture workers')
            noise=[{'name':f'{topic} {i:04d}', 'description':f'Handle {topic.casefold()} for project {i:04d}.'}
                   for i,topic in ((i,['Vendor Invoice','Team Meeting','Package Delivery','Newsletter Review','Expense Report','Hotel Receipt','Application Followup'][i%7]) for i in range(size-len(workers)))]
            records=workers+noise
            # Interleave targets/distractors reproducibly, with no expected-label input.
            records=sorted(records,key=lambda w:sha256(w['name'].encode()).hexdigest())
            registry={w['name']:w['description'] for w in records}
            class Roster:
                def load(self): pass
                def get_agents(self): return list(registry)
            class Logs:
                def iter_entries(self,name): return iter([('agent_request','',registry[name])])
            router=None
            setup_started=time.perf_counter()
            with ExitStack() as stack:
                stack.enter_context(patch.object(agent,'get_agent_roster',return_value=Roster()))
                stack.enter_context(patch.object(tools,'get_agent_roster',return_value=Roster()))
                if WorkerRouter:
                    router=WorkerRouter(Path(temp)/f'{size}.sqlite', embedder=LocalEmbedder(repo/'server/data/embedding_model'), mode=args.mode)
                    router.sync(list(registry),registry.get)
                    router.select('Prepare the local retrieval cache')
                    if args.mode not in {'keyword','recent'} and router.last_error:
                        raise RuntimeError('Real embedding evaluation unavailable: '+router.last_error)
                    stack.enter_context(patch.object(agent,'get_worker_router',return_value=router))
                    stack.enter_context(patch.object(tools,'get_worker_router',return_value=router))
                    stack.enter_context(patch('server.services.execution.log_store.get_execution_agent_logs',return_value=Logs()))
                setup.append({'size':size,'cold_setup_ms':(time.perf_counter()-setup_started)*1000})
                for case in cases:
                    if router:
                        with router._db() as db: db.execute('UPDATE workers SET last_used=0')
                        for name in reversed(case.get('recent',[])):
                            router.record_dispatch(name,registry[name])
                    start=time.perf_counter()
                    messages=agent.prepare_message_with_history(case['query'],case.get('transcript',''),case.get('message_type','user'))
                    first_ms=(time.perf_counter()-start)*1000
                    content=messages[0]['content']
                    section=content.split('<active_agents>\n',1)[1].split('\n</active_agents>',1)[0]
                    candidates=names_in(section)
                    target=set(case['expected'])
                    hits=target & set(candidates)
                    warm=[]
                    for _ in range(3):
                        start=time.perf_counter()
                        agent.prepare_message_with_history(case['query'],case.get('transcript',''),case.get('message_type','user'))
                        warm.append((time.perf_counter()-start)*1000)
                    row={'case':case['id'],'split':case['split'],'size':size,'expected':case['expected'],'new_task':bool(case.get('new_task')),
                         'candidate_names':candidates,'recall':len(hits)/len(target) if target else None,
                         'all_targets_present':target <= set(candidates) if target else None,
                         'candidate_precision':len(hits)/len(candidates) if target and candidates else None,
                         'candidate_count':len(candidates),'roster_characters':len(section),'roster_token_proxy':token_proxy(section),
                         'prompt_token_proxy':token_proxy(content),'first_query_preparation_ms':first_ms,
                         'warm_preparation_ms':warm,'semantic_available':router.last_error is None if router and args.mode not in {'keyword','recent'} else False}
                    if args.live:
                        row['live']=[]
                        for repeat in range(args.repeats):
                            result=asyncio.run(live_route(agent,tools,messages,registry,settings.openrouter_api_key,settings.interaction_agent_model,repeat))
                            chosen=set(result['selected'])
                            result['correct_route']=(bool(chosen) and not bool(chosen & set(registry))) if not target else chosen==target
                            result['unnecessary_creation']=bool(chosen-set(registry)) if target else None
                            result['target_recall']=len(chosen&target)/len(target) if target else None
                            row['live'].append(result)
                    rows.append(row)
    summaries=[]
    for size in args.sizes:
        group=[r for r in rows if r['size']==size]
        reuse=[r for r in group if r['recall'] is not None]
        lat=[x for r in group for x in r['warm_preparation_ms']]
        live=[l for r in group for l in r.get('live',[])]
        summaries.append({'size':size,'cases':len(group),'mean_target_recall':statistics.mean(r['recall'] for r in reuse),
          'all_target_coverage':statistics.mean(r['all_targets_present'] for r in reuse),
          'mean_candidate_precision':statistics.mean(r['candidate_precision'] for r in reuse),
          'mean_candidates':statistics.mean(r['candidate_count'] for r in group),
          'mean_roster_token_proxy':statistics.mean(r['roster_token_proxy'] for r in group),
          'mean_prompt_token_proxy':statistics.mean(r['prompt_token_proxy'] for r in group),
          'first_query_p50_ms':statistics.median(r['first_query_preparation_ms'] for r in group),
          'warm_p50_ms':statistics.median(lat),'warm_p95_ms':percentile(lat,.95),
          'live_route_accuracy':statistics.mean(l['correct_route'] for l in live) if live else None,
          'live_unnecessary_creation_rate':statistics.mean(l['unnecessary_creation'] for l in live if l['unnecessary_creation'] is not None) if live else None,
          'live_input_tokens':sum(l['input_tokens'] for l in live) if live else None,
          'live_provider_cost_usd':sum(l['provider_cost_usd'] for l in live) if live and all(l['provider_cost_usd'] is not None for l in live) else None,
          'live_errors':sum(bool(l['errors']) for l in live) if live else None})
    revision=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    dirty=subprocess.check_output(['git','-C',str(repo),'status','--porcelain'],text=True).strip()
    result={'schema_version':1,'application_commit':revision,'application_dirty':bool(dirty),'repo':str(repo),
            'evaluator_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'fixture_sha256':sha256(fixture_path.read_bytes()).hexdigest(),'python':platform.python_version(),
            'platform':platform.platform(),'model':settings.interaction_agent_model,'retrieval_mode':args.mode if WorkerRouter else 'full_roster',
            'token_measurement':'regex word/punctuation proxy; not provider billing tokens','live':args.live,
            'embedding_model': 'sentence-transformers/all-MiniLM-L6-v2' if WorkerRouter else None,
            'embedding_revision': 'c9745ed1d9f207416be6d2e6f8de32d1f16199bf' if WorkerRouter else None,
            'application_source_sha256':sha256(b''.join(p.read_bytes() for p in sorted((repo/'server').rglob('*.py')))).hexdigest(),
            'setup':setup,'summary':summaries,'cases':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(summaries,indent=2))


if __name__=='__main__': main()
