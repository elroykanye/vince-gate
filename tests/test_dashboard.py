import json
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
            obj = dashboard.model(root); encoded = json.dumps(obj)
            self.assertEqual(len(obj['tasks']), 1)
            self.assertEqual(obj['tasks'][0]['recorded_review'], 'PASS')
            self.assertEqual(obj['tasks'][0]['recorded_revision'], 'a'*40)
            for value in ('private-name', 'secret', '<img', 'touch /tmp', str(root), str(external)):
                self.assertNotIn(value, encoded)
            self.assertEqual(obj['tasks'][0]['criteria'], [{'id':'AC-1','status':'PROVEN'}])

    def test_empty_legacy_and_unreadable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); self.assertEqual(dashboard.model(root)['state'], 'empty')
            active = root / '.vince/tasks/active'; (active / 'legacy').mkdir(parents=True)
            (active / 'legacy/verification-ledger.md').write_text('| AC-1 | missing | BLOCKED |\n')
            (active / 'bad/verification-ledger.md').mkdir(parents=True)
            tasks = dashboard.model(root)['tasks']
            self.assertEqual({t['state'] for t in tasks}, {'incomplete','error'})
            self.assertIsNone(next(t for t in tasks if t['state']=='incomplete')['recorded_review'])

    def test_open_is_opt_in(self):
        class Server:
            server_port = 12345
            def serve_forever(self): raise KeyboardInterrupt
            def server_close(self): pass
        with tempfile.TemporaryDirectory() as td, mock.patch.object(dashboard, 'ThreadingHTTPServer', return_value=Server()) as server, mock.patch.object(dashboard.webbrowser, 'open') as op:
            self.assertEqual(dashboard.serve(Path(td), 0), 0); op.assert_not_called()
            server.assert_called_with(('127.0.0.1', 0), mock.ANY)
            dashboard.serve(Path(td), 0, True); op.assert_called_once_with('http://127.0.0.1:12345/')

    def test_real_cli_http_and_stop(self):
        with tempfile.TemporaryDirectory() as td:
            p = subprocess.Popen([sys.executable, str(SCRIPT), 'dashboard', '--workspace', td, '--port', '0'], stdout=subprocess.PIPE, text=True)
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
