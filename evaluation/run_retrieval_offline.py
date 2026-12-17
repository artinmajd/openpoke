#!/usr/bin/env python3
"""Run the existing prompt/retrieval evaluator with all network connections blocked.

No live/model option is exposed. Both application versions use the same evaluator,
fixture, and synthetic roster; real local embeddings are required for hybrid.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import socket
import sys
import tempfile
from unittest.mock import patch


def validate_fixture(path: Path, size: int):
    fixture = json.loads(path.read_text())
    workers, cases = fixture['workers'], fixture['cases']
    names = [worker['name'] for worker in workers]
    assert len(names) == size and len(set(names)) == size, 'Fixture must supply the exact, unique roster'
    assert cases and len({case['id'] for case in cases}) == len(cases), 'Unique case IDs required'
    known = set(names)
    for case in cases:
        assert case['expected'] and set(case['expected']) <= known, case['id']
        assert len(set(case['expected'])) == len(case['expected']), case['id']
        assert set(case.get('recent', [])) <= known, case['id']
        assert case.get('label_rationale'), case['id']
    return fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--fixture', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--size', type=int, default=1000)
    args = parser.parse_args()
    fixture = validate_fixture(args.fixture, args.size)
    assert not args.output.exists(), 'Use a new output path; preserve earlier evidence'
    fixture_hash = sha256(args.fixture.read_bytes()).hexdigest()
    # Configuration loading must never pick up real credentials from either checkout.
    os.environ.update(OPENROUTER_API_KEY='offline-evaluation-not-a-real-key',
                      COMPOSIO_API_KEY='offline-evaluation-not-a-real-key',
                      HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                      TRANSFORMERS_OFFLINE='1')
    attempts = []

    def blocked(*_args, **_kwargs):
        attempts.append('connection_attempt')
        raise AssertionError('Network prohibited: this evaluation is retrieval-only')

    evaluator = Path(__file__).with_name('run.py')
    sys.path.insert(0, str(evaluator.parent))
    with tempfile.TemporaryDirectory(prefix='openpoke-offline-output-') as temp:
        raw = Path(temp) / 'raw.json'
        sys.argv = [str(evaluator), '--repo', str(args.repo), '--fixture', str(args.fixture),
                    '--sizes', str(args.size), '--max-cases', str(len(fixture['cases'])),
                    '--output', str(raw)]
        # Installed before importing application code or the embedding runtime.
        with patch.object(socket.socket, 'connect', new=blocked), patch.object(socket.socket, 'connect_ex', new=blocked):
            runpy.run_path(str(evaluator), run_name='__main__')
        if attempts:
            raise RuntimeError(f'Offline guarantee violated: {len(attempts)} connection attempts')
        result = json.loads(raw.read_text())
    assert result['live'] is False and result['observed_spend_usd'] == 0
    assert result['fixture_sha256'] == fixture_hash == sha256(args.fixture.read_bytes()).hexdigest()
    assert len(result['cases']) == len(fixture['cases'])
    assert all(row['size'] == args.size and 'live' not in row for row in result['cases'])
    assert all(row['semantic_available'] for row in result['cases']) if result['retrieval_mode'] == 'hybrid' else True
    by_id = {case['id']: case for case in fixture['cases']}
    for row in result['cases']:
        case = by_id[row['case']]
        row['category'] = case['category']
        row['label_rationale'] = case['label_rationale']
        row['missing_expected'] = sorted(set(row['expected']) - set(row['candidate_names']))
    result.update(execution='Retrieval and prompt preparation only; no Interaction Agent model loop or action execution',
                  live_loop=None,
                  offline_runner_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  network_guard={'enabled': True, 'socket_connection_attempts': 0,
                                 'paid_model_calls': 0, 'credentials': 'dummy only',
                                 'huggingface_offline': True},
                  fixture_design=fixture.get('design'),
                  category_counts=dict(Counter(case['category'] for case in fixture['cases'])))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(f'Saved {len(result["cases"])} cases; network attempts: 0; paid model calls: 0.')


if __name__ == '__main__':
    main()
