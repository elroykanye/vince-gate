import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / 'scripts' / 'vince.py'
HEAD = 'a' * 40

def fixture():
    snapshot = {'schema_version': 1, 'source': 'caller_supplied', 'complete': True,
                'repository': {'id': 101, 'full_name': 'fictional/demo'},
                'pull': {'number': 7, 'base': {'repo': {'id': 101}}, 'head': {'sha': HEAD}, 'user': {'id': 11}},
                'reviews': [{'id': 71, 'user': {'id': 22}, 'state': 'APPROVED', 'commit_id': HEAD,
                             'submitted_at': '2026-12-25T10:00:00Z',
                             'pull_request_url': 'https://api.github.com/repos/fictional/demo/pulls/7',
                             'body': 'PRIVATE-FICTIONAL-REVIEW-TEXT'}]}
    context = {'repository_id': 101, 'repository': 'fictional/demo', 'pull_number': 7, 'candidate': HEAD,
               'author_id': 11, 'implementer_ids': [11], 'reviewer_id': 22, 'authorized_reviewer_ids': [22]}
    return snapshot, context

class GitHubReviewCLITests(unittest.TestCase):
    def invoke(self, snapshot, context):
        with tempfile.TemporaryDirectory() as td:
            s, c = Path(td)/'snapshot.json', Path(td)/'context.json'
            s.write_text(json.dumps(snapshot)); c.write_text(json.dumps(context))
            run = subprocess.run([sys.executable, str(CLI), 'github-review-inspect', '--snapshot', str(s), '--context', str(c)], capture_output=True, text=True)
            self.assertNotIn('PRIVATE-FICTIONAL-REVIEW-TEXT', run.stdout + run.stderr)
            return run.returncode, json.loads(run.stdout)

    def test_consistent_claims_are_deterministic_and_unverified(self):
        snapshot, context = fixture(); result = self.invoke(snapshot, context)
        self.assertEqual(result, self.invoke(snapshot, context))
        self.assertEqual(result, (0, {'status':'unverified_provenance', 'reason':'consistent_claims'}))
        for source in ('provider_authenticated', 'trusted', ''):
            self.assertEqual(self.invoke(snapshot | {'source': source}, context)[1]['status'], 'unverified')

    def test_scope_head_and_author_are_bound(self):
        snapshot, context = fixture()
        cases = []
        bad = copy.deepcopy(snapshot); bad['repository']['id'] = 102; cases.append((bad,context,'scope_mismatch'))
        bad = copy.deepcopy(snapshot); bad['pull']['number'] = 8; cases.append((bad,context,'scope_mismatch'))
        bad = copy.deepcopy(snapshot); bad['reviews'][0]['pull_request_url'] = 'https://api.github.com/repos/other/demo/pulls/7'; cases.append((bad,context,'scope_mismatch'))
        bad = copy.deepcopy(snapshot); bad['pull']['head']['sha'] = 'b'*40; cases.append((bad,context,'stale_candidate'))
        bad = copy.deepcopy(snapshot); bad['reviews'][0]['commit_id'] = 'b'*40; cases.append((bad,context,'stale_review'))
        bad = copy.deepcopy(snapshot); bad['pull']['user']['id'] = 12; cases.append((bad,context,'author_mismatch'))
        for value, expected, reason in cases:
            with self.subTest(reason=reason):
                code, result = self.invoke(value,expected); self.assertNotEqual(code,0); self.assertEqual(result['reason'],reason)

    def test_dismissed_unauthorized_self_missing_and_unavailable(self):
        snapshot, context = fixture()
        dismissed=copy.deepcopy(snapshot); dismissed['reviews'][0]['state']='DISMISSED'
        cases=[(dismissed,context,'dismissed'),(snapshot,context | {'authorized_reviewer_ids':[]},'unauthorized'),
               (snapshot,context | {'implementer_ids':[11,22]},'self_review'),
               (snapshot | {'reviews':[]},context,'missing_review'),
               (snapshot | {'complete':False},context,'unavailable')]
        for value, expected, reason in cases:
            with self.subTest(reason=reason):
                code, result=self.invoke(value,expected); self.assertNotEqual(code,0); self.assertEqual(result['reason'],reason)

    def test_newer_dismissal_and_ambiguous_snapshot_fail_closed(self):
        snapshot, context=fixture(); older=snapshot['reviews'][0]
        newer=copy.deepcopy(older); newer.update(id=72,state='DISMISSED',submitted_at='2026-12-25T10:01:00Z')
        self.assertEqual(self.invoke(snapshot | {'reviews':[older,newer]},context)[1]['reason'],'dismissed')
        newer['submitted_at']=older['submitted_at']
        self.assertEqual(self.invoke(snapshot | {'reviews':[older,newer]},context)[1]['reason'],'unavailable')
        self.assertEqual(self.invoke(snapshot | {'reviews':[older,older]},context)[1]['reason'],'unavailable')

    def test_boolean_provider_identifiers_are_not_numeric_ids(self):
        snapshot, context=fixture()
        context['repository_id']=1
        snapshot['repository']['id']=True
        snapshot['pull']['base']['repo']['id']=1
        code, result=self.invoke(snapshot,context)
        self.assertNotEqual(code,0)
        self.assertEqual(result['reason'],'unavailable')

    def test_documented_fixture_and_missing_snapshot(self):
        fixtures = CLI.parent.parent/'tests/fixtures/github-review-advisory'
        cmd = [sys.executable, str(CLI), 'github-review-inspect', '--snapshot', str(fixtures/'snapshot.json'), '--context', str(fixtures/'context.json')]
        run = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0)
        self.assertEqual(json.loads(run.stdout), {'status':'unverified_provenance', 'reason':'consistent_claims'})
        cmd[4] = str(fixtures/'absent.json')
        run = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertEqual(json.loads(run.stdout), {'status':'unverified', 'reason':'unavailable'})

if __name__ == '__main__': unittest.main()
