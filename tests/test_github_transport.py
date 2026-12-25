import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts import github_transport
from tests.test_github_review_cli import fixture


def bytes_for(value):
    return json.dumps(value).encode()


class SyntheticGh:
    def __init__(self):
        snapshot, self.context = fixture()
        self.outputs = [bytes_for({'id':99}), bytes_for(snapshot['repository']),
                        bytes_for(snapshot['pull']), bytes_for([snapshot['reviews']]),
                        bytes_for([snapshot['reviews']]), bytes_for(snapshot['pull'])]
        self.calls=[]
    def __call__(self, argv):
        self.calls.append(argv)
        value=self.outputs[len(self.calls)-1]
        if isinstance(value, Exception): raise value
        return value

class GitHubTransportTests(unittest.TestCase):
    def test_fixed_get_routes_paginate_and_never_authenticate_injected_input(self):
        fake=SyntheticGh(); result=github_transport.inspect_with_executor(fake.context, fake)
        self.assertEqual(result, {'status':'unverified_provenance','reason':'consistent_claims'})
        self.assertEqual(len(fake.calls), 6)
        for args in fake.calls:
            self.assertEqual(args[:5], ['gh','api','--hostname','github.com','--method'])
            self.assertEqual(args[5], 'GET')
            self.assertNotIn('--input', args)
            self.assertTrue(github_transport._read_only_command(args))
        for index in (3,4):
            self.assertIn('--paginate',fake.calls[index]);self.assertIn('--slurp',fake.calls[index])
            self.assertEqual(fake.calls[index][-1],'repos/fictional/demo/pulls/7/reviews?per_page=100')
        self.assertFalse(any('PRIVATE-FICTIONAL-REVIEW-TEXT' in str(x) for x in result.values()))

    def test_partial_invalid_and_unavailable_fail_closed(self):
        for index,value in ((0,bytes_for({})),(1,OSError('private detail')),(1,RuntimeError('private detail')),(3,bytes_for([])),
                            (3,bytes_for([[{}],{}])),(3,b'not-json'),(4,TimeoutError('ignored'))):
            with self.subTest(index=index,value=type(value).__name__):
                fake=SyntheticGh();fake.outputs[index]=value
                result=github_transport.inspect_with_executor(fake.context,fake)
                self.assertEqual(result,{'status':'unverified','reason':'unavailable'})
                self.assertNotIn('private detail',str(result))

    def test_partial_or_ambiguous_page_sequences_are_unavailable(self):
        snapshot, _ = fixture()
        saturated = [copy.deepcopy(snapshot['reviews'][0]) for _ in range(100)]
        for index, review in enumerate(saturated):
            review['id'] = 1000 + index
            if index: review['user']['id'] = 33
        for pages in ([snapshot['reviews'], []], [saturated]):
            with self.subTest(page_sizes=[len(page) for page in pages]):
                fake=SyntheticGh();fake.outputs[3]=bytes_for(pages);fake.outputs[4]=bytes_for(pages)
                self.assertEqual(github_transport.inspect_with_executor(fake.context,fake),
                                 {'status':'unverified','reason':'unavailable'})

    def test_changed_head_or_review_snapshot_is_unavailable(self):
        fake=SyntheticGh();pull=json.loads(fake.outputs[5]);pull['head']['sha']='b'*40;fake.outputs[5]=bytes_for(pull)
        self.assertEqual(github_transport.inspect_with_executor(fake.context,fake),{'status':'unverified','reason':'snapshot_changed'})
        fake=SyntheticGh();pages=json.loads(fake.outputs[4]);pages[0][0]['state']='DISMISSED';fake.outputs[4]=bytes_for(pages)
        self.assertEqual(github_transport.inspect_with_executor(fake.context,fake),{'status':'unverified','reason':'snapshot_changed'})

    def test_scope_identity_and_unauthorized_fail_closed(self):
        fake=SyntheticGh();repo=json.loads(fake.outputs[1]);repo['id']=102;fake.outputs[1]=bytes_for(repo)
        self.assertEqual(github_transport.inspect_with_executor(fake.context,fake)['reason'],'scope_mismatch')
        fake=SyntheticGh();context=fake.context | {'reviewer_id':33,'authorized_reviewer_ids':[33]}
        self.assertEqual(github_transport.inspect_with_executor(context,fake)['reason'],'missing_review')
        fake=SyntheticGh();context=fake.context | {'authorized_reviewer_ids':[]}
        self.assertEqual(github_transport.inspect_with_executor(context,fake)['reason'],'unauthorized')

    def test_invalid_scope_cannot_be_used_as_a_route(self):
        fake=SyntheticGh();context=fake.context | {'repository':'fictional/demo/../../user'}
        self.assertEqual(github_transport.inspect_with_executor(context,fake),{'status':'unverified','reason':'unavailable'})
        self.assertEqual(fake.calls,[])

    def test_real_subprocess_seam_is_read_only_bounded_and_discards_errors(self):
        with tempfile.TemporaryDirectory() as td:
            gh=Path(td)/'gh'
            gh.write_text('#!/usr/bin/python3\nimport os,sys,time,subprocess\nmode=os.environ.get("VINCE_FAKE_GH_MODE")\nif mode=="slow": time.sleep(3)\nif mode=="child": subprocess.Popen(["/usr/bin/python3","-c","import time; time.sleep(3)"])\nif mode=="large": sys.stdout.write("x"*(1024*1024+1))\nif mode=="failure": sys.stderr.write("PRIVATE-ERROR"); sys.exit(2)\nif mode=="ok": sys.stdout.write("{}")\n')
            gh.chmod(0o700)
            command=['gh','api','--hostname','github.com','--method','GET','user']
            with mock.patch.dict(os.environ, {'PATH':td, 'VINCE_FAKE_GH_MODE':'ok'}):
                self.assertEqual(github_transport.run_gh(command),b'{}')
                with self.assertRaises(ValueError): github_transport.run_gh(['gh','api','--method','POST','user'])
                with self.assertRaises(ValueError): github_transport.run_gh(command[:-1]+['repos/../other'])
                for mode in ('failure','large','slow','child'):
                    with self.subTest(mode=mode), mock.patch.dict(os.environ, {'VINCE_FAKE_GH_MODE':mode}), mock.patch.object(github_transport,'TIMEOUT_SECONDS',0.2):
                        with self.assertRaises(ValueError) as error: github_transport.run_gh(command)
                        self.assertNotIn('PRIVATE-ERROR', str(error.exception))

if __name__=='__main__':unittest.main()
