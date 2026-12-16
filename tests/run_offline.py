"""Run the full regression suite with network disabled and save its evidence."""
import io
import os
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['OPENROUTER_API_KEY'] = 'test-only-not-a-real-key'
os.environ['COMPOSIO_API_KEY'] = 'test-only-not-a-real-key'


def main():
    stream = io.StringIO()
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('Network prohibited by offline test runner')) as connect, patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('Network prohibited by offline test runner')) as connect_ex:
        suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
        attempts = connect.call_count + connect_ex.call_count
    output = stream.getvalue() + f'\nNetwork connection attempts: {attempts}\nOpenRouter calls: 0 (fake responses/transport; real network prohibited).\n'
    destination = ROOT / 'evaluation/results/safeguards-offline.txt'
    destination.write_text(output)
    print(output)
    return 0 if result.wasSuccessful() and attempts == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
