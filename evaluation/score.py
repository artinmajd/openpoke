"""Score saved model decisions separately from retrieval relevance labels."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import statistics


def judge(case, result, rules):
    selected=set(result['selected'])
    registry=set(case['candidate_names'])  # overridden with full saved fixture registry below
    registry.update(case.get('all_worker_names',[]))
    rule=case.get('action') or rules.get(case['case'],{})
    if result['errors']:
        return False
    if case['new_task']:
        clarified = rule.get('allow_clarification',False) and ('user_responses' not in result or any(str(x).strip() for x in result['user_responses']))
        return not bool(selected & registry) and (bool(selected) or clarified)
    acceptable=rule.get('acceptable_existing_sets',[case['expected']])
    if not selected and 'user_responses' in result and not any(str(x).strip() for x in result['user_responses']):
        return False
    return any(selected==set(names) for names in acceptable)


def score(primary, retries, fixture, rubric):
    data=json.loads(Path(primary).read_text())
    rules=json.loads(Path(rubric).read_text())['overrides']
    fixtures=json.loads(Path(fixture).read_text())
    if data.get('fixture_sha256') and data['fixture_sha256'] != sha256(Path(fixture).read_bytes()).hexdigest():
        raise ValueError('Result and reference fixture hashes do not match')
    known={w['name'] for w in fixtures['workers']}
    # Saved baseline candidates include all generated workers, so they are used
    # as the full registry by the scorer caller for hybrid results as well.
    for c in data['cases']:
        known.update(c['candidate_names'])
    for size in {c['size'] for c in data['cases']}:
        topics=['Vendor Invoice','Team Meeting','Package Delivery','Newsletter Review','Expense Report','Hotel Receipt','Application Followup']
        known.update(f'{topics[i%7]} {i:04d}' for i in range(size-len(fixtures['workers'])))
    retry_rows={}
    for retry in retries:
        for c in json.loads(Path(retry).read_text())['cases']:
            retry_rows[(c['size'],c['case'])]=c
    decisions=[]
    for c in data['cases']:
        for repeat, initial in enumerate(c['live']):
            retry=retry_rows.get((c['size'],c['case']))
            final=retry['live'][repeat] if initial['errors'] and retry and repeat < len(retry['live']) else initial
            entry={**c,'all_worker_names':list(known)}
            decisions.append({'case':c['case'],'repeat':repeat,'correct':judge(entry,final,rules),'selected':final['selected'],
                'initial_errors':initial['errors'],'final_errors':final['errors'],
                'input_tokens':final['input_tokens'],'provider_cost_usd':final['provider_cost_usd'],
                'requests':final['requests'],'latency_ms':final['latency_ms'],
                'unnecessary_creation':final['unnecessary_creation']})
    successful=[d for d in decisions if not d['final_errors']]
    costs=[d['provider_cost_usd'] for d in successful]
    return {'scoring_version':2,'rubric_sha256':sha256(Path(rubric).read_bytes()).hexdigest(),
        'primary':str(primary),'retry_files':[str(x) for x in retries],
        'unique_cases':len(data['cases']),'cases':len(decisions),'correct':sum(d['correct'] for d in decisions),
        'route_accuracy':statistics.mean(d['correct'] for d in decisions),
        'initial_provider_errors':sum(bool(d['initial_errors']) for d in decisions),
        'final_provider_errors':sum(bool(d['final_errors']) for d in decisions),
        'input_tokens':sum(d['input_tokens'] for d in successful),
        'provider_cost_usd':sum(costs) if all(isinstance(x,(int,float)) for x in costs) else None,
        'median_model_routing_latency_ms':statistics.median(d['latency_ms'] for d in successful) if successful else None,
        'unnecessary_creation_rate':statistics.mean(d['unnecessary_creation'] for d in successful if d['unnecessary_creation'] is not None) if successful else None,
        'decisions':decisions}


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--input',required=True,type=Path)
    p.add_argument('--retries',nargs='*',type=Path,default=[])
    p.add_argument('--fixture',type=Path,default=Path(__file__).parent/'cases/routing.json')
    p.add_argument('--rubric',type=Path,default=Path(__file__).parent/'cases/routing-actions.json')
    p.add_argument('--output',required=True,type=Path)
    a=p.parse_args()
    result=score(a.input,a.retries,a.fixture,a.rubric)
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='decisions'},indent=2))
