#!/usr/bin/env python3
"""Compare 8 versus 20 slots with identical network-blocked retrieval inputs.

Only the isolated evaluator's WorkerRouter constructor is parameterized. Production
source/defaults, ranking logic, recent slots, and the rendering budget stay unchanged.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import socket
import sys
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--fixture', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--reference-eight', type=Path, required=True)
    args = parser.parse_args()
    assert not args.output_dir.exists(), 'Preserve earlier experiments; use a fresh directory'
    os.environ.update(OPENROUTER_API_KEY='offline-experiment-not-a-real-key',
                      COMPOSIO_API_KEY='offline-experiment-not-a-real-key',
                      HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1')
    fixture_hash = sha256(args.fixture.read_bytes()).hexdigest()
    evaluator_dir = Path(__file__).resolve().parent
    sys.path.insert(0, str(evaluator_dir))
    sys.path.insert(0, str(args.repo.resolve()))
    network_attempts = []
    def blocked(*_a, **_k):
        network_attempts.append('attempt')
        raise AssertionError('No network permitted in shortlist-size experiment')
    results = {}
    with patch.object(socket.socket, 'connect', new=blocked), patch.object(socket.socket, 'connect_ex', new=blocked):
        from server.services.execution import retrieval
        from compare_retrieval import summarize
        original_router = retrieval.WorkerRouter
        for size in (8, 20):
            def configured_router(*a, **kw):
                kw['top_k'] = size
                kw['recent_slots'] = 2
                return original_router(*a, **kw)
            output = args.output_dir / f'slots-{size}.json'
            sys.argv = [str(evaluator_dir/'run_retrieval_offline.py'), '--repo', str(args.repo),
                        '--fixture', str(args.fixture), '--size', '1000', '--output', str(output)]
            with patch.object(retrieval, 'WorkerRouter', new=configured_router):
                runpy.run_path(str(evaluator_dir/'run_retrieval_offline.py'), run_name='__main__')
            run = json.loads(output.read_text())
            assert run['fixture_sha256'] == fixture_hash and not run['live']
            assert all(c['semantic_available'] and len(c['candidate_names']) <= size and c['roster_characters'] <= 5000 for c in run['cases'])
            run['experiment_settings'] = {'top_k': size, 'recent_slots': 2, 'roster_character_budget': 5000}
            run['experiment_harness_sha256'] = sha256(Path(__file__).read_bytes()).hexdigest()
            output.write_text(json.dumps(run,ensure_ascii=False,indent=2)+'\n')
            results[size] = run
    assert not network_attempts
    assert fixture_hash == sha256(args.fixture.read_bytes()).hexdigest()
    old = json.loads(args.reference_eight.read_text())
    assert old['fixture_sha256'] == fixture_hash
    assert [(c['case'],c['candidate_names']) for c in old['cases']] == [(c['case'],c['candidate_names']) for c in results[8]['cases']], 'Eight-slot reference behavior changed'
    assert results[8]['application_source_sha256'] == results[20]['application_source_sha256']
    assert results[8]['evaluator_sha256'] == results[20]['evaluator_sha256']
    recoveries, remaining = [], []
    for a,b in zip(results[8]['cases'],results[20]['cases']):
        assert a['case'] == b['case'] and a['expected'] == b['expected']
        assert set(a['candidate_names']) <= set(b['candidate_names']), 'Eight-slot candidates must remain visible'
        if a['missing_expected'] and not b['missing_expected']: recoveries.append(a['case'])
        if b['missing_expected']: remaining.append({'case':b['case'],'category':b['category'],'missing_expected':b['missing_expected']})
    summaries={str(size):{**summarize(run['cases']), 'warm_p50_ms':run['summary'][0]['warm_p50_ms'],'warm_p95_ms':run['summary'][0]['warm_p95_ms']} for size,run in results.items()}
    fixture=json.loads(args.fixture.read_text())
    categories=list(dict.fromkeys(c['category'] for c in fixture['cases']))
    comparison={'experiment':'shortlist-size-8-vs-20','fixture_sha256':fixture_hash,'cases':len(fixture['cases']),
                'total_workers':1000,'fixed_settings':{'recent_slots':2,'roster_character_budget':5000},
                'results':summaries,'recovered_cases':recoveries,'remaining_misses':remaining,
                'per_category':[{ 'category':cat, **{str(size):summarize([c for c in run['cases'] if c['category']==cat]) for size,run in results.items()}} for cat in categories],
                'eight_slot_reference_reproduced':True,'network_connection_attempts':0,'paid_model_calls':0,
                'roster_token_proxy_multiplier':summaries['20']['mean_roster_token_proxy']/summaries['8']['mean_roster_token_proxy'],
                'experiment_harness_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
                'limitations':['Parameter exploration on an already examined synthetic fixture, not new held-out evidence.',
                               'Measures initial candidate coverage and roster text only; no model-routing accuracy or actual API cost was measured.',
                               'Application defaults are unchanged; increasing shortlist size trades more prompt text for candidate coverage.']}
    (args.output_dir/'comparison.json').write_text(json.dumps(comparison,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(comparison,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
