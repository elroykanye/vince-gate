"""Synthetic boundaries for the optional legacy review-manifest validator."""
import copy
import unittest

from scripts import review_manifest
from tests import test_token_efficient_skills


class ManifestBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.manifest = test_token_efficient_skills.TokenEfficientSkillTests().complete_manifest()
        self.assertEqual(review_manifest.validate(self.manifest), [])

    def seal(self):
        self.manifest['inventory'] = review_manifest.frozen_plan(self.manifest)

    def test_each_required_kind_is_checked_after_reseal(self):
        original = copy.deepcopy(self.manifest)
        for kind in ('acceptance', 'material-claim'):
            with self.subTest(kind=kind):
                self.manifest = copy.deepcopy(original)
                self.manifest['items'] = [row for row in self.manifest['items'] if row['kind'] != kind]
                self.seal()
                self.assertIn('inventory must include at least one ' + ('acceptance item' if kind == 'acceptance' else 'material-claim item'), review_manifest.validate(self.manifest))

    def test_finding_does_not_mask_nonterminal_item_or_missing_attack(self):
        finding, other = self.manifest['items']
        finding.update(status='FINDING', finding_origin='NEW', attacks=[])
        self.manifest['new_findings'] = 1
        other['status'] = 'IN_PROGRESS'
        errors = review_manifest.validate(self.manifest)
        self.assertIn('items[0].attacks must contain reproducible procedure/outcome/observation records', errors)
        self.assertIn('items[1].status must be terminal', errors)

    def test_unplanned_procedures_are_rejected(self):
        self.manifest['items'][0]['evidence'][0]['procedure'] = 'unplanned proof'
        self.manifest['items'][1]['attacks'][0]['procedure'] = 'unplanned attack'
        errors = review_manifest.validate(self.manifest)
        self.assertIn('items[0].evidence must contain reproducible procedure/outcome/observation records', errors)
        self.assertIn('items[1].attacks must contain reproducible procedure/outcome/observation records', errors)

    def test_findings_count_and_origin_are_checked(self):
        self.manifest['new_findings'] = 1
        self.assertIn('new_findings must equal the number of FINDING rows classified NEW', review_manifest.validate(self.manifest))
        self.manifest['items'][0]['status'] = 'FINDING'
        self.assertIn('items[0].finding_origin must be NEW or REPRODUCED', review_manifest.validate(self.manifest))

    def test_history_is_contiguous_and_pass_follows_it(self):
        self.manifest['review_history'] = [{'pass': 2, 'new_findings': 1}]
        self.manifest['pass_number'] = 2
        self.seal()
        self.assertIn('review_history passes must be contiguous with non-negative new_findings', review_manifest.validate(self.manifest))
        self.manifest['review_history'][0]['pass'] = 1
        self.manifest['pass_number'] = 3
        self.seal()
        self.assertIn('pass_number must immediately follow review_history', review_manifest.validate(self.manifest))

    def test_zero_findings_cannot_rebound_at_convergence_boundary(self):
        self.manifest['review_history'] = [{'pass': 1, 'new_findings': 4}, {'pass': 2, 'new_findings': 2}, {'pass': 3, 'new_findings': 0}]
        self.manifest['pass_number'] = 4
        self.manifest['new_findings'] = 1
        self.manifest['items'][0].update(status='FINDING', finding_origin='NEW')
        self.seal()
        self.assertIn('review process failed: pass 4+ lacks a continuous >=50% decline; stop and redesign or replace the reviewer', review_manifest.validate(self.manifest))

if __name__ == '__main__': unittest.main()
