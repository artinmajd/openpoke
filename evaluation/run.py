#!/usr/bin/env python3
"""Run identical synthetic routing cases against any OpenPoke worktree.

Invoke with the development venv even for baseline code. No real worker dispatch
or Gmail calls are performed. Real model requests require --live.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from unittest.mock import MagicMock
import asyncio
from contextlib import ExitStack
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
EVALUATOR_HASH = sha256(Path(__file__).read_bytes()).hexdigest()
LIVE_SPEND = {"cost": 0.0, "limit": 5.0}


def percentile(values, p):
    values = sorted(values)
    return values[min(len(values)-1, int((len(values)-1)*p))] if values else None


def token_proxy(text):
    # A reproducible tokenizer proxy, NOT the Claude billing tokenizer.
    return len(re.findall(r'\w+|[^\w\s]', text))


def names_in(text):
    return [unescape(x) for x in re.findall(r'<agent name="([^"]*)"', text)]


async def live_route(agent, tool_module, messages, registry, key, model, repetitions, message_type="user"):
    """Exercise the actual application loop; intercept every action tool."""
    import httpx
    from server.agents.interaction_agent import runtime as runtime_module
    selections, usage, errors, responses = [], [], [], []
    searches = 0
    attempts = 0
    started = time.perf_counter()
    original_post = httpx.AsyncClient.post

    async def measured_post(client, url, **kwargs):
        nonlocal attempts
        if str(url) != 'https://openrouter.ai/api/v1/chat/completions':
            raise AssertionError('Evaluation must never call another external endpoint')
        # A soft stop after observed spend; an in-flight request can overshoot it.
        if LIVE_SPEND['cost'] >= LIVE_SPEND['limit']:
            errors.append('evaluation_spending_limit')
            raise RuntimeError('Evaluation spending limit reached')
        kwargs['json'] = dict(kwargs['json'], temperature=0, max_tokens=700)
        for attempt in range(3):
            attempts += 1
            response = await original_post(client, url, **kwargs)
            if response.status_code == 200:
                u = response.json().get('usage', {})
                usage.append(u)
                if isinstance(u.get('cost'), (int, float)):
                    LIVE_SPEND['cost'] += u['cost']
                return response
            if response.status_code not in {429, 502, 503} or attempt == 2:
                errors.append('HTTP '+str(response.status_code))
                return response
            await asyncio.sleep(10 * (attempt + 1))
        return response

    runtime = runtime_module.InteractionAgentRuntime.__new__(runtime_module.InteractionAgentRuntime)
    runtime.api_key, runtime.model = key, model
    runtime.tool_schemas = tool_module.get_tool_schemas()
    runtime.conversation_log = MagicMock()
    runtime.conversation_log.record_reply.side_effect = responses.append
    runtime._load_conversation_transcript = lambda: ''
    original_execute = runtime._execute_tool

    def safe_tool(call):
        nonlocal searches
        if call.name == 'search_workers':
            searches += 1
            return original_execute(call)  # Local catalog only; cannot run a worker.
        if call.name == 'send_message_to_agent':
            name = call.arguments.get('agent_name', '')
            selections.append(name)
            return tool_module.ToolResult(True, {'status':'submitted','agent_name':name,'new_agent_created':name not in registry})
        if call.name == 'send_message_to_user':
            text = call.arguments.get('message', '')
            responses.append(text)
            return tool_module.ToolResult(True, {'status':'recorded_by_evaluation_stub'}, user_message=text)
        return tool_module.ToolResult(True, {'status':'recorded_by_evaluation_stub'})

    runtime._execute_tool = safe_tool
    with patch.object(runtime_module, 'prepare_message_with_history', return_value=deepcopy(messages)), patch.object(httpx.AsyncClient, 'post', new=measured_post):
        try:
            entry = runtime.handle_agent_message if message_type == 'agent' else runtime.execute
            result = await entry('Synthetic evaluation input; real context was prepared from the fixture.')
            if not result.success:
                errors.append(result.error or 'runtime_failed')
        except Exception as exc:
            errors.append(type(exc).__name__)
    costs = [u.get('cost') for u in usage]
    return {'selected':list(dict.fromkeys(selections)),'search_calls':searches,'requests':len(usage),
            'http_attempts':attempts, 'user_responses':responses,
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
    p.add_argument('--max-cost-usd',type=float,default=5.0)
    p.add_argument('--max-cases',type=int,default=100)
    p.add_argument('--case-ids',nargs='+')
    args=p.parse_args()
    if args.repeats < 1 or args.max_cases < 1 or args.max_cost_usd <= 0:
        p.error('repeats, max-cases and max-cost-usd must be positive')
    LIVE_SPEND['limit'] = args.max_cost_usd
    from score import judge
    repo=args.repo.resolve()
    sys.path.insert(0,str(repo))
    from server.agents.interaction_agent import agent, tools
    from server.config import get_settings
    fixture_path=args.fixture
    fixture_bytes=fixture_path.read_bytes()
    fixture_hash=sha256(fixture_bytes).hexdigest()
    fixture=json.loads(fixture_bytes)
    cases=[c for c in fixture['cases'] if args.split=='all' or c['split']==args.split][:args.max_cases]
    if args.case_ids:
        cases=[c for c in cases if c['id'] in args.case_ids]
    workers=fixture['workers']
    if (repo/'server/services/execution/retrieval.py').exists():
        from server.services.execution.retrieval import WorkerRouter, LocalEmbedder
    else:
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
                         'action':case.get('action',{}),'candidate_names':candidates,'recall':len(hits)/len(target) if target else None,
                         'all_targets_present':target <= set(candidates) if target else None,
                         'candidate_precision':len(hits)/len(candidates) if target and candidates else None,
                         'candidate_count':len(candidates),'roster_characters':len(section),'roster_token_proxy':token_proxy(section),
                         'prompt_token_proxy':token_proxy(content),'first_query_preparation_ms':first_ms,
                         'warm_preparation_ms':warm,'semantic_available':router.last_error is None if router and args.mode not in {'keyword','recent'} else False}
                    if args.live:
                        row['live']=[]
                        for repeat in range(args.repeats):
                            result=asyncio.run(live_route(agent,tools,messages,registry,settings.openrouter_api_key,settings.interaction_agent_model,repeat,case.get('message_type','user')))
                            chosen=set(result['selected'])
                            result['repeat']=repeat
                            result['correct_route']=judge({**row,'all_worker_names':list(registry)}, result, {case['id']:case.get('action',{})})
                            result['unnecessary_creation']=bool(chosen-set(registry)) if target else None
                            result['target_recall']=len(chosen&target)/len(target) if target else None
                            row['live'].append(result)
                    rows.append(row)
                    if args.live:
                        print(f"Completed {case['id']} ({args.repeats} repeats); observed spend ${LIVE_SPEND['cost']:.4f}", flush=True)
    summaries=[]
    for size in args.sizes:
        group=[r for r in rows if r['size']==size]
        reuse=[r for r in group if r['recall'] is not None]
        lat=[x for r in group for x in r['warm_preparation_ms']]
        live=[l for r in group for l in r.get('live',[])]
        summaries.append({'size':size,'cases':len(group),'mean_target_recall':statistics.mean(r['recall'] for r in reuse) if reuse else None,
          'all_target_coverage':statistics.mean(r['all_targets_present'] for r in reuse) if reuse else None,
          'mean_candidate_precision':statistics.mean(r['candidate_precision'] for r in reuse) if reuse else None,
          'mean_candidates':statistics.mean(r['candidate_count'] for r in group),
          'mean_roster_token_proxy':statistics.mean(r['roster_token_proxy'] for r in group),
          'mean_prompt_token_proxy':statistics.mean(r['prompt_token_proxy'] for r in group),
          'first_query_p50_ms':statistics.median(r['first_query_preparation_ms'] for r in group),
          'warm_p50_ms':statistics.median(lat),'warm_p95_ms':percentile(lat,.95),
          'live_route_accuracy':statistics.mean(l['correct_route'] for l in live) if live else None,
          'live_unnecessary_creation_rate':statistics.mean(l['unnecessary_creation'] for l in live if l['unnecessary_creation'] is not None) if any(l['unnecessary_creation'] is not None for l in live) else None,
          'live_input_tokens':sum(l['input_tokens'] for l in live) if live else None,
          'live_provider_cost_usd':sum(l['provider_cost_usd'] for l in live) if live and all(l['provider_cost_usd'] is not None for l in live) else None,
          'live_errors':sum(bool(l['errors']) for l in live) if live else None})
    revision=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip()
    dirty=subprocess.check_output(['git','-C',str(repo),'status','--porcelain'],text=True).strip()
    result={'schema_version':2,'application_commit':revision,'application_dirty':bool(dirty),'repo':str(repo),
            'evaluator_sha256':EVALUATOR_HASH,
            'fixture_sha256':fixture_hash,'python':platform.python_version(),
            'platform':platform.platform(),'model':settings.interaction_agent_model,'retrieval_mode':args.mode if WorkerRouter else 'full_roster',
            'token_measurement':'regex word/punctuation proxy; not provider billing tokens','live':args.live,
            'embedding_model': 'sentence-transformers/all-MiniLM-L6-v2' if WorkerRouter else None,
            'embedding_revision': 'c9745ed1d9f207416be6d2e6f8de32d1f16199bf' if WorkerRouter else None,
            'application_source_sha256':sha256(b''.join(p.read_bytes() for p in sorted((repo/'server').rglob('*.py')))).hexdigest(),
            'live_loop':'actual InteractionAgentRuntime; model output bounded; workers and writes stubbed',
            'observed_spend_usd':LIVE_SPEND['cost'],'spend_soft_limit_usd':args.max_cost_usd,
            'setup':setup,'summary':summaries,'cases':rows}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(summaries,indent=2))


if __name__=='__main__': main()
