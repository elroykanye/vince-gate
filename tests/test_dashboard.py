import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import urllib.parse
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
            self.assertEqual(obj['tasks'][0]['criteria'], [])
            self.assertEqual(obj['tasks'][0]['state'], 'unavailable')

    def test_empty_legacy_and_unreadable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); self.assertEqual(dashboard.model(root, b'k' * 32)['state'], 'empty')
            active = root / '.vince/tasks/active'; (active / 'legacy').mkdir(parents=True)
            (active / 'legacy/verification-ledger.md').write_text('| AC-1 | missing | BLOCKED |\n')
            (active / 'bad/verification-ledger.md').mkdir(parents=True)
            tasks = dashboard.model(root, b'k' * 32)['tasks']
            self.assertEqual({t['state'] for t in tasks}, {'unavailable','error'})
            self.assertIsNone(next(t for t in tasks if t['state']=='unavailable')['recorded_review'])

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

    def test_bundled_ui_uses_local_assets_only(self):
        import re
        html = (dashboard.ASSET_ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('<script>', html)
        self.assertNotRegex(html, r"(?:src|href)=[\"']https?://")
        assets = re.findall(r"(?:src|href)=[\"']([^\"']+)", html)
        scripts_and_styles = [name for name in assets if name.endswith(('.js', '.css'))]
        self.assertTrue(any(name.endswith('.js') for name in scripts_and_styles))
        self.assertTrue(any(name.endswith('.css') for name in scripts_and_styles))
        for name in scripts_and_styles:
            self.assertRegex(name, r'^/?[A-Za-z0-9_.-]+$')
            self.assertTrue((dashboard.ASSET_ROOT / name.lstrip('/')).is_file())

    def test_package_includes_dashboard_without_node_modules(self):
        import package_plugin
        root = Path(__file__).resolve().parents[1]
        files = package_plugin.entries(root)
        self.assertIn('assets/dashboard/browser/index.html', files)
        self.assertTrue(any(name.startswith('assets/dashboard/browser/main-') and name.endswith('.js') for name in files))
        self.assertFalse(any('node_modules/' in name for name in files))

    def test_mixed_modes_report_readable_privacy_independent_of_order(self):
        fixture = (b'Repo(s): fictional/demo\nProfile: fictional\n'
                   b'| AC-1 | Confirm the example check | synthetic | PROVEN |\n'
                   b'| DOD-1 | Record the example outcome | synthetic | BLOCKED |\n'
                   b'## Resume\nExample only\nBaseline\n')
        for fixture_first in (True, False):
            with self.subTest(fixture_first=fixture_first), tempfile.TemporaryDirectory() as td:
                root=Path(td); active=root/'.vince/tasks/active'
                for name, content in (('a',fixture if fixture_first else b'Title: Resolve booking issue\n'),
                                      ('z',b'Title: Resolve booking issue\n' if fixture_first else fixture)):
                    task=active/name; task.mkdir(parents=True); (task/'verification-ledger.md').write_bytes(content)
                data=dashboard.model(root,b'k'*32,fixture_detail=True,readable=True)
                self.assertEqual(data['display_mode'],'readable')
                self.assertIn('readable',data['privacy'].lower())
                self.assertNotIn('only predefined fictional',data['privacy'].lower())
                self.assertIn('Resolve booking issue',json.dumps(data))

    def test_readable_text_uses_only_unambiguous_metadata_and_contract(self):
        self.assertEqual(dashboard.readable_title('## Resume\nTitle: Hidden in notes\n'), (None,'missing'))
        self.assertEqual(dashboard.readable_title('```\nTitle: Hidden in logs\n```\n'), (None,'missing'))
        text=('Title: Resolve booking workflow\n## Contract\n'
              '| AC-1 | Show saved state | test | PROVEN |\n'
              '```\n| AC-9 | Hidden log row | test | RED |\n```\n'
              '## Evidence log\n| AC-2 | Hidden evidence | test | PROVEN |\n')
        rows=dashboard.readable_contract_rows(text)
        self.assertEqual([(r['id'],r['requirement']) for r in rows],[('AC-1','Show saved state')])
        self.assertEqual(dashboard.readable_contract_rows(text+'## Contract\n| AC-3 | Ambiguous row | test | GREEN |\n'), [])
        self.assertIsNone(dashboard.safe_display_text('Release planning x7Q9m3L2k8P4'))
        self.assertEqual(dashboard.safe_display_text('Améliorer le parcours'), 'Améliorer le parcours')
        self.assertEqual(dashboard.safe_display_text('修复预订流程'), '修复预订流程')
        self.assertEqual(dashboard.safe_display_text('परीक्षण सुधार'), 'परीक्षण सुधार')
        self.assertEqual(dashboard.safe_display_text('إصلاح التَّسجيل'), 'إصلاح التَّسجيل')
        self.assertIsNone(dashboard.safe_display_text('\u0301Hidden'))
        self.assertIsNone(dashboard.safe_display_text('Review \u202e masked text'))

    def test_readable_parser_rejects_inline_comments_nested_fences_and_confusables(self):
        cases=('Intro <!--\nTitle: Hidden in comment\n-->\n',
               '- ```\n  Title: Hidden in log\n  ```\n')
        for text in cases:
            with self.subTest(text=text): self.assertNotEqual(dashboard.readable_title(text)[1],'available')
        for opener,closer in (('Intro <!--','-->'),('- ```','  ```')):
            text='## Contract\n'+opener+'\n  | AC-9 | Hidden in log | test | RED |\n'+closer+'\n| AC-1 | Show saved state | test | GREEN |\n'
            self.assertEqual(dashboard.readable_contract_rows(text),[])
        self.assertEqual(dashboard.readable_title('# Different title Verification Ledger\nTitle: Visible title\n'),(None,'hidden'))
        duplicate='## Contract\n| AC-1 | First label | test | RED |\n| AC-1 | Second label | test | GREEN |\n'
        self.assertEqual(dashboard.readable_contract_rows(duplicate),[])
        for value in ('gіt status','pуthon deploy','aрi key value'):
            with self.subTest(value=value): self.assertIsNone(dashboard.safe_display_text(value))

    def test_readable_parser_fails_closed_on_unsupported_markup_and_known_risks(self):
        for opener, closer in (('<![CDATA[',']]>'), ('<?processing','?>'), ('<!DOCTYPE x>',''), ('<svg:foo>','</svg:foo>')):
            text=opener+'\nTitle: Hidden in raw markup\n'+closer+'\n'
            self.assertNotEqual(dashboard.readable_title(text)[1],'available')
            text='## Contract\n'+opener+'\n| AC-1 | Hidden in raw markup | test | RED |\n'+closer+'\n'
            self.assertEqual(dashboard.readable_contract_rows(text),[])
        for value in ('mot de passe 1234','слово пароль','run terraform plan','ǵit status',
                      'python3 server','pip3 install','terraform apply','ruby script','touch file','mv file','scp source destination'):
            with self.subTest(value=value): self.assertIsNone(dashboard.safe_display_text(value))

    def test_readable_parser_stops_at_any_heading_or_nested_evidence(self):
        self.assertEqual(dashboard.readable_title('# Notes\nTitle: Hidden note\n'),(None,'missing'))
        self.assertEqual(dashboard.readable_title('Notes\n=====\nTitle: Hidden note\n'),(None,'missing'))
        self.assertEqual(dashboard.readable_title('Notes\n=\nTitle: Hidden note\n'),(None,'missing'))
        self.assertEqual(dashboard.readable_contract_rows('## Contract\nNotes\n-\n| AC-9 | Hidden note | test | RED |\n'),[])
        self.assertEqual(dashboard.readable_title('- Item\n  Title: Hidden note\n'),(None,'missing'))
        for heading in ('### Evidence log', '# Notes', '## Evidence log'):
            text='## Contract\n| AC-1 | Public criterion | test | GREEN |\n'+heading+'\n| AC-2 | Hidden note | test | GREEN |\n'
            self.assertEqual([r['id'] for r in dashboard.readable_contract_rows(text)],['AC-1'])
        nested='## Contract\n- Details\n  | AC-9 | Hidden nested note | test | RED |\n| AC-1 | Public criterion | test | GREEN |\n'
        self.assertEqual([r['id'] for r in dashboard.readable_contract_rows(nested)],['AC-1'])

    def test_readable_parser_rejects_ambiguous_containers_and_command_variants(self):
        for tag in ('div','details'):
            text=f'<{tag}>\nTitle: Hidden in html\n</{tag}>\n'
            self.assertNotEqual(dashboard.readable_title(text)[1],'available')
            text=f'## Contract\n<{tag}>\n| AC-1 | Hidden in html | test | RED |\n</{tag}>\n'
            self.assertEqual(dashboard.readable_contract_rows(text),[])
        for inner in ('> ```','- ```'):
            text='```log\n'+inner+'\nTitle: Hidden in log\n```\n'
            self.assertNotEqual(dashboard.readable_title(text)[1],'available')
        for value in ('ls -la','sed config','go test','java app','echo 1234','chmod 600 file','db.sql','settings.csv','g̸it status'):
            with self.subTest(value=value): self.assertIsNone(dashboard.safe_display_text(value))

    def test_readable_parser_does_not_surface_indented_or_html_blocks(self):
        for text in ('    Title: Hidden in indented code\n', '<pre>\nTitle: Hidden in html\n</pre>\n'):
            with self.subTest(text=text): self.assertNotEqual(dashboard.readable_title(text)[1], 'available')
        text='## Contract\n    | AC-9 | Hidden in code | test | RED |\n| AC-1 | Show saved state | test | GREEN |\n'
        self.assertEqual([r['id'] for r in dashboard.readable_contract_rows(text)], ['AC-1'])
        html='## Contract\n<pre>\n| AC-9 | Hidden in html | test | RED |\n</pre>\n'
        self.assertEqual(dashboard.readable_contract_rows(html), [])

    def test_readable_parser_respects_matching_markdown_fences(self):
        inputs=('```log\n~~~\nTitle: Hidden in log\n```\n',
                '````log\n```\nTitle: Hidden in log\n````\n')
        for text in inputs:
            with self.subTest(text=text): self.assertEqual(dashboard.readable_title(text),(None,'missing'))
        text=('## Contract\n```log\n~~~\n| AC-9 | Hidden in log | test | RED |\n```\n'
              '| AC-1 | Show saved state | test | GREEN |\n')
        self.assertEqual([r['id'] for r in dashboard.readable_contract_rows(text)],['AC-1'])
        text=('## Contract\n````log\n```\n| AC-9 | Hidden in log | test | RED |\n````\n'
              '| AC-1 | Show saved state | test | GREEN |\n')
        self.assertEqual([r['id'] for r in dashboard.readable_contract_rows(text)],['AC-1'])

    def test_readable_labels_reject_commands_credentials_and_ambiguous_titles(self):
        values=('git status','node server.js','pip install package','make test','config.env',
                'cat config.env','sh deploy','npx vitest','aws s3 ls','psql production',
                'ghp_abc12345','my pin 483902','Open Account 4242424242424242',
                'AKIAABCDEFGHIJKLMNOP','ｇｉｔ ｓｔａｔｕｓ','１２３４５６')
        for value in values:
            with self.subTest(value=value): self.assertIsNone(dashboard.safe_display_text(value))
        self.assertEqual(dashboard.readable_title('Title: First task\nTitle: Second task\n'), (None,'hidden'))
        self.assertEqual(dashboard.readable_title('# First task Verification Ledger\n# Second task Verification Ledger\n'), (None,'hidden'))

    def test_readable_summary_does_not_accept_unknown_proven_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); task=root/'.vince/tasks/active/task';task.mkdir(parents=True)
            (task/'verification-ledger.md').write_text('Title: Example task\nRepo(s): fixture\nProfile: fixture\n## Contract\n| AC-1 | Check result | test | PROVENANCE |\n## Resume\nNext action\nBaseline\n')
            record=dashboard.model(root,b'k'*32,readable=True)['tasks'][0]
            self.assertEqual(record['state'],'unavailable')
            self.assertIsNone(record['gap_count'])
            self.assertEqual(record['criteria'][0]['status'],'UNAVAILABLE')
            redacted=dashboard.model(root,b'k'*32)['tasks'][0]
            self.assertEqual(redacted['state'],'unavailable')
            self.assertIsNone(redacted['gap_count'])

    def test_readable_summary_is_unavailable_when_projection_scope_differs(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); task=root/'.vince/tasks/active/task';task.mkdir(parents=True)
            ledger=task/'verification-ledger.md'
            for text in ('Title: Example task\n## Contract\n| AC-1 | Supported item | test | PROVEN |\n## Evidence log\n| AC-9 | Note row | test | NOT-PROVEN |\n',
                         'Title: Example task\n## Evidence log\n| AC-9 | Note row | test | PROVEN |\n'):
                with self.subTest(text=text):
                    ledger.write_text(text); record=dashboard.model(root,b'k'*32,readable=True)['tasks'][0]
                    self.assertEqual(record['state'],'unavailable')
                    self.assertEqual(dashboard.model(root,b'k'*32)['tasks'][0]['state'],'unavailable')
                    self.assertIsNone(record['gap_count'])
                    self.assertNotIn('AC-9',[row['id'] for row in record['criteria']])

    def test_readable_titles_require_workspace_opt_in_and_reject_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); active = root/'.vince/tasks/active'
            cases = {
                'a': 'Title: Fix booking workflow\n## Contract\n| AC-1 | Show saved state | test | PROVEN |\n',
                'b': 'Title: Fix booking workflow\n## Contract\n| AC-1 | Show saved state | test | BLOCKED |\n',
                'c': '## Contract\n| DOD-1 | Verify completion | test | GREEN |\n',
                'd': 'Title: <img src=x onerror=alert(1)>\n## Contract\n| AC-1 | password hunter2 | test | PROVEN |\n',
                'e': '# Improve calendar flow Verification Ledger\n## Contract\n| AC-1 | Show calendar | test | GREEN |\n',
            }
            for name, text in cases.items():
                task=active/name; task.mkdir(parents=True); (task/'verification-ledger.md').write_text(text)
            redacted=dashboard.model(root,b'k'*32)
            self.assertNotIn('Fix booking workflow',json.dumps(redacted))
            records=dashboard.model(root,b'k'*32,readable=True)['tasks']
            by_id={record['id']:record for record in records}
            def get(name): return by_id[dashboard.task_id(b'k'*32,root,name)]
            self.assertEqual(get('a')['display_detail']['title'],'Fix booking workflow')
            self.assertEqual(get('b')['display_detail']['title'],'Fix booking workflow')
            self.assertNotEqual(get('a')['id'],get('b')['id'])
            self.assertEqual(get('c')['display_detail']['title_state'],'missing')
            self.assertEqual(get('d')['display_detail']['title_state'],'hidden')
            self.assertNotIn('hunter2',json.dumps(records)); self.assertNotIn('<img',json.dumps(records))
            self.assertEqual(get('e')['display_detail']['title'],'Improve calendar flow')
            self.assertEqual(get('a')['criteria'][0]['display_label'],'Show saved state')

    def test_readable_mode_is_allowlisted_and_not_url_activated(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); one=root/'one'; two=root/'two'; outside=root/'outside'
            for workspace in (one,two,outside):
                task=workspace/'.vince/tasks/active/task'; task.mkdir(parents=True)
                (task/'verification-ledger.md').write_text('Title: Fix booking workflow\n')
            env={**os.environ,'XDG_STATE_HOME':td}
            p=subprocess.Popen([sys.executable,str(SCRIPT),'dashboard','--workspace',str(one),
                '--workspace',str(two),'--readable-workspace',str(one),'--port','0'],stdout=subprocess.PIPE,text=True,env=env)
            try:
                url=p.stdout.readline().split()[2]
                with urllib.request.urlopen(url+'api/workspaces',timeout=3) as response: choices=json.load(response)['workspaces']
                data=[]
                for choice in choices:
                    with urllib.request.urlopen(url+'api/status?workspace='+choice['id'],timeout=3) as response: data.append(json.load(response))
                self.assertEqual(data[0]['tasks'][0]['display_detail']['title'],'Fix booking workflow')
                self.assertNotIn('Fix booking workflow',json.dumps(data[1]))
                with self.assertRaises(urllib.error.HTTPError): urllib.request.urlopen(url+'api/status?readable=1')
            finally:
                p.terminate();p.wait(timeout=3);p.stdout.close()
            invalid=subprocess.run([sys.executable,str(SCRIPT),'dashboard','--workspace',str(one),
                '--readable-workspace',str(outside),'--port','0'],capture_output=True,text=True,env=env,timeout=3)
            self.assertEqual(invalid.returncode,2)

    def test_fictional_detail_is_opt_in_and_only_for_exact_fixture(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); task = root / '.vince/tasks/active/demo'; task.mkdir(parents=True)
            ledger = task / 'verification-ledger.md'
            fixture = (b'Repo(s): fictional/demo\nProfile: fictional\n'
                       b'| AC-1 | Confirm the example check | synthetic | PROVEN |\n'
                       b'| DOD-1 | Record the example outcome | synthetic | BLOCKED |\n'
                       b'## Resume\nExample only\nBaseline\n')
            ledger.write_bytes(fixture)
            normal = dashboard.model(root, b'k'*32)['tasks'][0]
            self.assertNotIn('fixture_detail', normal)
            detail = dashboard.model(root, b'k'*32, fixture_detail=True)['tasks'][0]
            self.assertEqual(detail['fixture_detail']['title'], 'Example release checklist')
            self.assertEqual(detail['fixture_detail']['criteria']['AC-1'], 'Confirm the example check')
            ledger.write_bytes(fixture + b'PRIVATE SECRET /home/private token command\n')
            altered = dashboard.model(root, b'k'*32, fixture_detail=True)['tasks'][0]
            self.assertNotIn('fixture_detail', altered)
            for secret in ('PRIVATE SECRET', '/home/private', 'token command'):
                self.assertNotIn(secret, json.dumps(altered))

    def test_long_fictional_fixture_allows_only_predefined_long_text(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); task=root/'.vince/tasks/active/long'; task.mkdir(parents=True)
            token='X'*200
            text=('Title: Prepare the fictional release workbench for a detailed review of long content and supported verification states\n'
                  'Repo(s): fictional/demo\nProfile: fictional\nCandidate SHA: ' + 'a'*40 + '\n'
                  'Reviewer verdict: FAIL\nEvent timestamp: 2026-12-25T10:00:00Z\n## Contract\n'
                  '| AC-1 | A fictional failed check with a long safe marker ' + token + ' | synthetic | RED |\n'
                  '| DOD-1 | Review the fictional result before marking the task complete | synthetic | BLOCKED |\n'
                  '## Resume\nExample only\nBaseline\n')
            ledger=task/'verification-ledger.md';ledger.write_text(text)
            default=json.dumps(dashboard.model(root,b'k'*32));self.assertNotIn(token,default)
            opted=dashboard.model(root,b'k'*32,fixture_detail=True)['tasks'][0]
            self.assertIn(token,opted['fixture_detail']['criteria']['AC-1'])
            ledger.write_text(text.replace(token,'Y'*200))
            altered=json.dumps(dashboard.model(root,b'k'*32,fixture_detail=True))
            self.assertNotIn('Y'*200,altered)
            self.assertNotIn('fixture_detail',altered)

    def test_fixture_workspace_expands_quoted_home(self):
        class Server:
            server_port = 12345
            def serve_forever(self): raise KeyboardInterrupt
            def server_close(self): pass
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); workspace = root / 'fiction'; workspace.mkdir()
            with mock.patch.dict(os.environ, {'HOME': td}), mock.patch.object(dashboard, 'identity_key', return_value=b'k'*32), mock.patch.object(dashboard, 'ThreadingHTTPServer', return_value=Server()):
                self.assertEqual(dashboard.serve(workspace, 0, False, None, Path('~/fiction')), 0)

    def test_fixture_detail_is_scoped_to_explicit_workspace(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); one = root/'one'; two = root/'two'; outside = root/'outside'
            fixture = (b'Repo(s): fictional/demo\nProfile: fictional\n'
                       b'| AC-1 | Confirm the example check | synthetic | PROVEN |\n'
                       b'| DOD-1 | Record the example outcome | synthetic | BLOCKED |\n'
                       b'## Resume\nExample only\nBaseline\n')
            for workspace in (one, two, outside):
                task = workspace/'.vince/tasks/active/demo'; task.mkdir(parents=True)
                (task/'verification-ledger.md').write_bytes(fixture)
            env = {**os.environ, 'XDG_STATE_HOME': td}
            p = subprocess.Popen([sys.executable, str(SCRIPT), 'dashboard', '--workspace', str(one),
                '--workspace', str(two), '--fixture-detail-workspace', str(one), '--port', '0'],
                stdout=subprocess.PIPE, text=True, env=env)
            try:
                url=p.stdout.readline().split()[2]
                with urllib.request.urlopen(url+'api/workspaces', timeout=3) as response: choices=json.load(response)['workspaces']
                data=[]
                for choice in choices:
                    with urllib.request.urlopen(url+'api/status?workspace='+choice['id'], timeout=3) as response: data.append(json.load(response))
                self.assertIn('fixture_detail', data[0]['tasks'][0])
                self.assertNotIn('fixture_detail', data[1]['tasks'][0])
            finally:
                p.terminate(); p.wait(timeout=3); p.stdout.close()
            invalid = subprocess.run([sys.executable, str(SCRIPT), 'dashboard', '--workspace', str(one),
                '--fixture-detail-workspace', str(outside), '--port', '0'], capture_output=True, text=True, env=env, timeout=3)
            self.assertEqual(invalid.returncode, 2)

    def test_workspace_selector_only_exposes_explicit_allowlist(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); first = root / 'first'; second = root / 'second'; hidden = root / 'hidden'
            for workspace in (first, second, hidden):
                (workspace / '.vince/tasks/active/task').mkdir(parents=True)
            (second / '.vince/tasks/active/task/verification-ledger.md').write_text('Reviewer verdict: PASS\n')
            (hidden / '.vince/tasks/active/task/verification-ledger.md').write_text('Reviewer verdict: FAIL\n')
            p = subprocess.Popen([sys.executable, str(SCRIPT), 'dashboard', '--workspace', str(first),
                                  '--workspace', str(second), '--workspace-label', 'Studio', '--workspace-label', 'Archive', '--port', '0'], stdout=subprocess.PIPE, text=True,
                                 env={**os.environ, 'XDG_STATE_HOME': td})
            try:
                url = p.stdout.readline().split()[2]
                with urllib.request.urlopen(url+'api/workspaces', timeout=3) as response:
                    choices = json.load(response)['workspaces']
                self.assertEqual(len(choices), 2)
                self.assertEqual([c['label'] for c in choices], ['Studio', 'Archive'])
                self.assertNotIn(str(root), json.dumps(choices))
                with urllib.request.urlopen(url+'api/status?workspace='+choices[1]['id'], timeout=3) as response:
                    self.assertEqual(json.load(response)['tasks'][0]['recorded_review'], 'PASS')
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(url+'api/status?workspace='+str(hidden))
                self.assertEqual(ctx.exception.code, 404)
            finally:
                p.terminate(); p.wait(timeout=3); p.stdout.close()

    def test_workspace_labels_reject_paths_duplicates_and_wrong_count(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for labels in (['/private/path'], ['one', 'two'], ['<script>']):
                self.assertEqual(dashboard.serve(root, 0, False, labels), 2)

    def test_real_cli_http_and_stop(self):
        with tempfile.TemporaryDirectory() as td:
            p = subprocess.Popen([sys.executable, str(SCRIPT), 'dashboard', '--workspace', td, '--port', '0'], stdout=subprocess.PIPE, text=True, env={**os.environ, 'XDG_STATE_HOME': td})
            try:
                line = p.stdout.readline(); url = line.split()[2]
                with urllib.request.urlopen(url+'api/status', timeout=3) as response:
                    self.assertEqual(json.load(response)['state'], 'empty')
                with urllib.request.urlopen(url, timeout=3) as response:
                    page = response.read().decode('utf-8')
                    self.assertIn("script-src 'self'", response.headers['Content-Security-Policy'])
                import re
                for asset in re.findall(r'(?:src|href)="([^"]+\.(?:js|css))"', page):
                    with urllib.request.urlopen(urllib.parse.urljoin(url, asset), timeout=3) as response:
                        self.assertEqual(response.status, 200)
                req = urllib.request.Request(url, headers={'Host':'attacker.example'})
                with self.assertRaises(urllib.error.HTTPError) as ctx: urllib.request.urlopen(req)
                self.assertEqual(ctx.exception.code, 403)
                with self.assertRaises(urllib.error.HTTPError) as ctx: urllib.request.urlopen(url+'../../etc/passwd')
                self.assertEqual(ctx.exception.code, 404)
            finally:
                p.terminate(); p.wait(timeout=3); p.stdout.close()
            self.assertIsNotNone(p.returncode)

if __name__ == '__main__': unittest.main()
