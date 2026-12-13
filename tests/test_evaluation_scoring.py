import unittest
from evaluation.score import judge


class ScoringTests(unittest.TestCase):
    def test_new_task_cannot_reuse_unrelated_existing_worker(self):
        case={'case':'new','candidate_names':['Alice'],'new_task':True,'expected':[]}
        self.assertFalse(judge(case,{'selected':['Alice'],'errors':[]},{}))
        self.assertTrue(judge(case,{'selected':['Cactus'],'errors':[]},{}))
        self.assertFalse(judge(case,{'selected':[],'errors':[]},{}))

    def test_notification_is_not_required_to_delegate(self):
        case={'case':'notice','candidate_names':['Alice'],'new_task':False,'expected':['Alice']}
        rules={'notice':{'acceptable_existing_sets':[[]]}}
        self.assertTrue(judge(case,{'selected':[],'errors':[]},rules))
        self.assertFalse(judge(case,{'selected':['Alice'],'errors':[]},rules))

    def test_provider_failure_never_counts_as_correct(self):
        case={'case':'x','candidate_names':['Alice'],'new_task':False,'expected':['Alice']}
        self.assertFalse(judge(case,{'selected':['Alice'],'errors':['HTTP 429']},{}))
