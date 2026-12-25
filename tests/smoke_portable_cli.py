#!/usr/bin/env python3
"""Offline fictional, separate-process portable handoff; no identity authentication."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = '2c54a934a2b1ae827103b2c033bb7d78c9f63b2f'
BASE = '370a8a261485ceb8df34a4332ddd4ad36cd196c5'
POLICY = 'c' * 64

def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()

def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()

def exercise():
    with tempfile.TemporaryDirectory(prefix='vince-portable-roles-') as td:
        root = Path(td)
        implementer = root / 'implementer'; reviewer = root / 'reviewer'; consumer = root / 'consumer'
        for path in (implementer, reviewer, consumer): path.mkdir()
        (implementer/'verification-ledger.md').write_text('Repo(s): fictional/demo\nProfile: fixture\nReviewer verdict: PASS\nBaseline: passed\n| AC-1 | Fictional criterion | test | PROVEN |\n## Resume\nNext action: review\n')
        proc = subprocess.run([sys.executable, str(ROOT/'scripts/resume.py'), '--task', str(implementer), '--json'], capture_output=True, text=True, check=True)
        projection = json.loads(proc.stdout)
        # Reviewer is a distinct process producing a fictional claim, not an authenticated principal.
        reviewer_code = 'import json,sys; print(json.dumps({"candidate":sys.argv[1],"reviewer_id":"fictional:reviewer","verdict":"PASS"},sort_keys=True))'
        proc = subprocess.run([sys.executable, '-c', reviewer_code, CANDIDATE], cwd=reviewer, capture_output=True, text=True, check=True)
        review = json.loads(proc.stdout)
        metadata = {'reviewer_role': 'reviewer', 'evidence_references': [{'id': 'unit-tests', 'artifact_sha256': hashlib.sha256(b'fictional test result\n').hexdigest()}]}
        artifacts = {'resume-projection': digest(projection), 'review-claim': digest({'review':review,'review_source':'caller_supplied'}),
                     'handoff-metadata': digest(metadata), 'unit-tests':metadata['evidence_references'][0]['artifact_sha256']}
        envelope = {'schema_version':1,'repository':'fictional/demo','base':BASE,'candidate':CANDIDATE,'policy_digest':POLICY,
                    'checks':{k:{'artifact_sha256':v,'outcome':'PASS'} for k,v in artifacts.items()}}
        handoff = {'envelope':envelope,'projection':projection,'projection_source':'caller_supplied','review':review,'review_source':'caller_supplied'}
        bundle = {'schema_version':1,'handoff':handoff,'metadata':metadata}
        context = {'repository':'fictional/demo','base':BASE,'candidate':CANDIDATE,'policy_digest':POLICY,'required_artifacts':artifacts,
                   'implementer_id':'fictional:implementer','reviewer_id':'fictional:reviewer'}
        (consumer/'bundle.json').write_bytes(encoded(bundle))
        def invoke(values):
            (consumer/'context.json').write_bytes(encoded(values))
            result = subprocess.run([sys.executable,str(ROOT/'scripts/vince.py'),'handoff-inspect','--bundle',str(consumer/'bundle.json'),
                                     '--context',str(consumer/'context.json')],cwd=consumer,capture_output=True,text=True)
            return result.returncode, json.loads(result.stdout)
        accepted=invoke(context); assert accepted[0]==0 and accepted[1]['status']=='unverified_provenance',accepted
        assert invoke(context)==accepted
        missing=dict(context, required_artifacts={k:v for k,v in artifacts.items() if k!='unit-tests'})
        cases={'stale':(dict(context,candidate='d'*40),'candidate_mismatch'),
               'missing':(missing,'missing_evidence'),
               'self_review':(dict(context,implementer_id='fictional:reviewer'),'self_review')}
        result={}
        for name,(value,reason) in cases.items():
            code, output=invoke(value); assert code!=0 and output=={'status':'rejected','reason':reason},(code,output)
            result[name]=output['reason']
        return {'candidate':CANDIDATE,'bundle_sha256':hashlib.sha256(encoded(bundle)).hexdigest(),
                'matching':accepted[1]['status'],'rejections':result,'identity':'fictional and caller-supplied'}

if __name__=='__main__':
    first=exercise();second=exercise();assert first==second
    print(json.dumps(first,sort_keys=True,separators=(',',':')))
