import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import dashboard

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'vince.py'

class DashboardTests(unittest.TestCase):
    def test_redaction_projection_and_isolation(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as other:
            root, external = Path(td), Path(other)
            active = root / '.vince/tasks/active'; active.mkdir(parents=True)
            t = active / 'private-name'; t.mkdir()
            (t / 'verification-ledger.md').write_text('Repo(s): secret\nProfile: /secret\nReviewer verdict: PASS\nCandidate SHA: ' + 'a'*40 + '\n| AC-1 | <img src=x onerror=alert(1)> | touch /tmp/danger | PROVEN |\n## Resume\nsecret\nBaseline\n')
            (active / 'outside').symlink_to(external, target_is_directory=True)
            (external / 'verification-ledger.md').write_text('secret outside')
            obj = dashboard.model(root, b'k' * 32); encoded = json.dumps(obj)
            self.assertEqual(len(obj['tasks']), 1)
            self.assertEqual(obj['tasks'][0]['recorded_review'], 'PASS')
            self.assertEqual(obj['tasks'][0]['recorded_revision'], 'a'*40)
            for value in ('private-name', 'secret', '<img', 'touch /tmp', str(root), str(external)):
                self.assertNotIn(value, encoded)
            self.assertEqual(obj['tasks'][0]['criteria'], [{'id':'AC-1','status':'PROVEN'}])

    def test_empty_legacy_and_unreadable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); self.assertEqual(dashboard.model(root, b'k' * 32)['state'], 'empty')
            active = root / '.vince/tasks/active'; (active / 'legacy').mkdir(parents=True)
            (active / 'legacy/verification-ledger.md').write_text('| AC-1 | missing | BLOCKED |\n')
            (active / 'bad/verification-ledger.md').mkdir(parents=True)
            tasks = dashboard.model(root, b'k' * 32)['tasks']
            self.assertEqual({t['state'] for t in tasks}, {'incomplete','error'})
            self.assertIsNone(next(t for t in tasks if t['state']=='incomplete')['recorded_review'])

    def test_stable_workspace_scoped_identity(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as other:
            root = Path(td); active = root / '.vince/tasks/active'; (active / 'middle').mkdir(parents=True)
            (active / 'middle/verification-ledger.md').write_text('Baseline')
            before = dashboard.model(root, b'k' * 32)['tasks'][0]['id']
            (active / 'first').mkdir(); (active / 'first/verification-ledger.md').write_text('Baseline')
            ids = {t['id'] for t in dashboard.model(root, b'k' * 32)['tasks']}
            self.assertIn(before, ids)
            (active / 'first/verification-ledger.md').unlink(); (active / 'first').rmdir()
            self.assertEqual(before, dashboard.model(root, b'k' * 32)['tasks'][0]['id'])
            self.assertNotEqual(before, dashboard.task_id(b'k' * 32, Path(other), 'middle'))
            self.assertNotEqual(before, dashboard.task_id(b'x' * 32, root, 'middle'))

    def test_timestamp_provenance_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); active = root / '.vince/tasks/active'
            for name in ('event', 'fallback', 'large', 'badutf', 'pipe'):
                (active / name).mkdir(parents=True)
            (active / 'event/verification-ledger.md').write_text('Event timestamp: 2026-12-25T10:00:00Z\n')
            (active / 'fallback/verification-ledger.md').write_text('Event timestamp: yesterday\n')
            os.utime(active / 'fallback/verification-ledger.md', (0, 0))
            (active / 'large/verification-ledger.md').write_bytes(b'x' * (dashboard.MAX_LEDGER_BYTES + 1))
            (active / 'badutf/verification-ledger.md').write_bytes(b'\xff')
            os.mkfifo(active / 'pipe/verification-ledger.md')
            tasks = {t['id']: t for t in dashboard.model(root, b'k'*32)['tasks']}
            def get(name): return tasks[dashboard.task_id(b'k'*32, root, name)]
            self.assertEqual(get('event')['timestamp'], '2026-12-25T10:00:00+00:00')
            self.assertEqual(get('event')['timestamp_source'], 'Recorded event timestamp in ledger')
            self.assertEqual(get('fallback')['timestamp'], '1970-01-01T00:00:00+00:00')
            self.assertIn('fallback', get('fallback')['timestamp_source'])
            for name in ('large', 'badutf', 'pipe'):
                self.assertEqual(get(name)['state'], 'error')
                self.assertIsNone(get(name)['timestamp'])

    def test_crlf_headers_are_read_without_crossing_lines(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); task = root / '.vince/tasks/active/task'; task.mkdir(parents=True)
            (task / 'verification-ledger.md').write_bytes((
                'Reviewer verdict: PASS\r\nCandidate SHA: ' + 'b'*40 +
                '\r\nEvent timestamp: 2026-12-25T10:00:00Z\r\n').encode())
            record = dashboard.model(root, b'k'*32)['tasks'][0]
            self.assertEqual(record['recorded_review'], 'PASS')
            self.assertEqual(record['recorded_revision'], 'b'*40)
            self.assertEqual(record['timestamp_source'], 'Recorded event timestamp in ledger')
            (task / 'verification-ledger.md').write_bytes(b'Reviewer verdict:\r\nPASS\r\n')
            self.assertIsNone(dashboard.model(root, b'k'*32)['tasks'][0]['recorded_review'])

    def test_empty_headers_do_not_consume_next_line(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); task = root / '.vince/tasks/active/task'; task.mkdir(parents=True)
            (task / 'verification-ledger.md').write_text(
                'Reviewer verdict:\nPASS\nCandidate SHA:\n' + 'a'*40 +
                '\nEvent timestamp:\n2026-12-25T10:00:00Z\n')
            record = dashboard.model(root, b'k'*32)['tasks'][0]
            self.assertIsNone(record['recorded_review'])
            self.assertIsNone(record['recorded_revision'])
            self.assertIn('fallback', record['timestamp_source'])

    def test_linked_ledgers_and_workspace_paths_are_not_read(self):
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as other:
            root = Path(td); active = root / '.vince/tasks/active'; active.mkdir(parents=True)
            outside = Path(other) / 'outside'; outside.write_text('Reviewer verdict: PASS\n')
            (active / 'symbolic').mkdir(); (active / 'symbolic/verification-ledger.md').symlink_to(outside)
            (active / 'hard').mkdir(); os.link(outside, active / 'hard/verification-ledger.md')
            tasks = dashboard.model(root, b'k'*32)['tasks']
            self.assertEqual(len(tasks), 2)
            self.assertTrue(all(t['state'] == 'error' and t['recorded_review'] is None for t in tasks))
        with tempfile.TemporaryDirectory() as td, tempfile.TemporaryDirectory() as other:
            root = Path(td); (root / '.vince').symlink_to(other, target_is_directory=True)
            self.assertEqual(dashboard.model(root, b'k'*32)['state'], 'error')

    def test_identity_key_is_private_and_persistent(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {'XDG_STATE_HOME': td}):
            key = dashboard.identity_key()
            self.assertEqual(key, dashboard.identity_key())
            self.assertEqual((Path(td) / 'vince-dashboard/identity.key').stat().st_mode & 0o777, 0o600)

    def test_open_is_opt_in(self):
        class Server:
            server_port = 12345
            def serve_forever(self): raise KeyboardInterrupt
            def server_close(self): pass
        with tempfile.TemporaryDirectory() as td, mock.patch.object(dashboard, 'identity_key', return_value=b'k'*32), mock.patch.object(dashboard, 'ThreadingHTTPServer', return_value=Server()) as server, mock.patch.object(dashboard.webbrowser, 'open') as op:
            self.assertEqual(dashboard.serve(Path(td), 0), 0); op.assert_not_called()
            server.assert_called_with(('127.0.0.1', 0), mock.ANY)
            dashboard.serve(Path(td), 0, True); op.assert_called_once_with('http://127.0.0.1:12345/')

    def test_unsupported_platform_fails_cleanly(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(dashboard.os, 'supports_dir_fd', set()):
            self.assertEqual(dashboard.serve(Path(td), 0), 2)

    def test_real_cli_http_and_stop(self):
        with tempfile.TemporaryDirectory() as td:
            p = subprocess.Popen([sys.executable, str(SCRIPT), 'dashboard', '--workspace', td, '--port', '0'], stdout=subprocess.PIPE, text=True, env={**os.environ, 'XDG_STATE_HOME': td})
            try:
                line = p.stdout.readline(); url = line.split()[2]
                with urllib.request.urlopen(url+'api/status', timeout=3) as response:
                    self.assertEqual(json.load(response)['state'], 'empty')
                req = urllib.request.Request(url, headers={'Host':'attacker.example'})
                with self.assertRaises(urllib.error.HTTPError) as ctx: urllib.request.urlopen(req)
                self.assertEqual(ctx.exception.code, 403)
                with self.assertRaises(urllib.error.HTTPError) as ctx: urllib.request.urlopen(url+'../../etc/passwd')
                self.assertEqual(ctx.exception.code, 404)
            finally:
                p.terminate(); p.wait(timeout=3); p.stdout.close()
            self.assertIsNotNone(p.returncode)

if __name__ == '__main__': unittest.main()
