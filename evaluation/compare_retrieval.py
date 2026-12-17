#!/usr/bin/env python3
"""Compare saved network-blocked retrieval runs, including all misses and categories."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import statistics


def summarize(rows):
    hits = [len(set(r['expected']) & set(r['candidate_names'])) for r in rows]
    targets = sum(len(set(r['expected'])) for r in rows)
    complete = sum(h == len(set(r['expected'])) for r, h in zip(rows, hits))
    return {'cases': len(rows), 'expected_worker_occurrences': targets,
            'retrieved_expected_worker_occurrences': sum(hits),
            'mean_case_target_recall': statistics.mean(h / len(set(r['expected'])) for r, h in zip(rows, hits)),
            'micro_target_recall': sum(hits) / targets,
            'cases_with_all_targets': complete, 'all_target_coverage': complete / len(rows),
            'mean_candidate_precision': statistics.mean(h / len(r['candidate_names']) if r['candidate_names'] else 0 for r,h in zip(rows,hits)),
            'mean_candidates': statistics.mean(len(r['candidate_names']) for r in rows),
            'max_candidates': max(len(r['candidate_names']) for r in rows),
            'mean_roster_token_proxy': statistics.mean(r['roster_token_proxy'] for r in rows),
            'max_roster_characters': max(r['roster_characters'] for r in rows)}


def compare(baseline_path, hybrid_path, fixture_path):
    fixture = json.loads(fixture_path.read_text())
    runs = {k: json.loads(p.read_text()) for k,p in [('baseline',baseline_path),('hybrid',hybrid_path)]}
    expected_ids = [c['id'] for c in fixture['cases']]
    for name,run in runs.items():
        assert run['fixture_sha256'] == sha256(fixture_path.read_bytes()).hexdigest(), 'Fixture mismatch'
        assert not run['live'] and run['observed_spend_usd'] == 0
        assert run['network_guard']['enabled'] and run['network_guard']['socket_connection_attempts'] == 0
        assert run['network_guard']['paid_model_calls'] == 0
        assert [c['case'] for c in run['cases']] == expected_ids, 'Case ordering/coverage mismatch'
        assert all(c['size'] == len(fixture['workers']) for c in run['cases'])
        for row,case in zip(run['cases'],fixture['cases']):
            assert row['expected'] == case['expected'] and row['category'] == case['category']
        if name == 'baseline':
            assert run['retrieval_mode'] == 'full_roster'
            assert all(len(c['candidate_names']) == len(fixture['workers']) for c in run['cases'])
        else:
            assert run['retrieval_mode'] == 'hybrid'
            assert all(c['semantic_available'] and len(c['candidate_names']) <= 8 and c['roster_characters'] <= 5000 for c in run['cases'])
    assert runs['baseline']['evaluator_sha256'] == runs['hybrid']['evaluator_sha256']
    assert runs['baseline']['offline_runner_sha256'] == runs['hybrid']['offline_runner_sha256']
    summaries = {k: {**summarize(run['cases']),
                     'first_query_p50_ms': run['summary'][0]['first_query_p50_ms'],
                     'warm_p50_ms': run['summary'][0]['warm_p50_ms'],
                     'warm_p95_ms': run['summary'][0]['warm_p95_ms'],
                     'cold_setup_ms': run['setup'][0]['cold_setup_ms']}
                 for k,run in runs.items()}
    categories = list(dict.fromkeys(c['category'] for c in fixture['cases']))
    breakdown = [{ 'category':cat, **{k:summarize([c for c in run['cases'] if c['category']==cat]) for k,run in runs.items()}}
                 for cat in categories]
    queries = {c['id']:c['query'] for c in fixture['cases']}
    misses = [{'case':c['case'],'category':c['category'],'query':queries[c['case']],
               'expected':c['expected'],'missing_expected':sorted(set(c['expected'])-set(c['candidate_names'])),
               'candidate_names':c['candidate_names'],'label_rationale':c['label_rationale']}
              for c in runs['hybrid']['cases'] if not set(c['expected']) <= set(c['candidate_names'])]
    return {'evaluation':'retrieval-100-v1','scope':'Initial shortlist retrieval only; no paid model routing, automatic fallback recovery, or downstream task execution',
            'fixture':'evaluation/cases/'+fixture_path.name,'fixture_sha256':runs['hybrid']['fixture_sha256'],
            'fixture_design':fixture['design'],'expected_definition':fixture['expected_definition'],
            'label_source':fixture['label_source'],
            'application_commits':{k:r['application_commit'] for k,r in runs.items()},
            'application_source_sha256':{k:r['application_source_sha256'] for k,r in runs.items()},
            'application_dirty':{k:r['application_dirty'] for k,r in runs.items()},
            'evaluator_sha256':runs['hybrid']['evaluator_sha256'],
            'offline_runner_sha256':runs['hybrid']['offline_runner_sha256'],
            'comparator_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),
            'roster_size':len(fixture['workers']),'cases':len(expected_ids),'categories':dict(Counter(c['category'] for c in fixture['cases'])),
            **summaries,
            'exposed_worker_reduction_fraction':1-summaries['hybrid']['mean_candidates']/summaries['baseline']['mean_candidates'],
            'roster_token_proxy_reduction_fraction':1-summaries['hybrid']['mean_roster_token_proxy']/summaries['baseline']['mean_roster_token_proxy'],
            'network_connection_attempts':0,'paid_model_calls':0,'paid_inference_cost_usd':0,
            'per_category':breakdown,'hybrid_misses':misses,
            'limitations':['Labels are assistant-authored and not independently expert-reviewed.',
                           '936 distractors are structured combinations of 26 task families and 36 entities, not independently authored real histories.',
                           'Exact-name and callback cases are easier by design; category results separate these mechanisms.',
                           'No empty-target/new-task cases; this measures positive-owner coverage, not whether the model would correctly create a new worker.',
                           'Baseline recall is perfect by construction because it exposes the whole roster.',
                           'Initial shortlist misses are not proof of final routing failure; automatic fallback recovery was not run.',
                           'Token proxies measure roster text, not full billed model input. No routing-accuracy, API-cost-saving, or production-accuracy claim comes from this offline run.']}


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline',type=Path,required=True)
    p.add_argument('--hybrid',type=Path,required=True)
    p.add_argument('--fixture',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    result=compare(a.baseline,a.hybrid,a.fixture)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['cases','roster_size','baseline','hybrid','network_connection_attempts','paid_model_calls']},indent=2))
