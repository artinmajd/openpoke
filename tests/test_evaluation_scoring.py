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

class SubmissionScoringTests(unittest.TestCase):
    def test_empty_response_is_not_clarification(self):
        case={'case':'new','candidate_names':['Alice'],'new_task':True,'expected':[], 'action':{'allow_clarification':True}}
        self.assertFalse(judge(case,{'selected':[],'errors':[],'user_responses':[]},{}))
        self.assertTrue(judge(case,{'selected':[],'errors':[],'user_responses':['Who is the teacher?']},{}))

    def test_saved_action_labels_override_retrieval_relevance(self):
        case={'case':'pause','candidate_names':['Weekly','Daily'],'new_task':False,'expected':['Weekly','Daily'], 'action':{'acceptable_existing_sets':[['Weekly']]}}
        self.assertTrue(judge(case,{'selected':['Weekly'],'errors':[]},{}))
        self.assertFalse(judge(case,{'selected':['Weekly','Daily'],'errors':[]},{}))

    def test_multiple_repeats_are_all_scored(self):
        import json
        from pathlib import Path
        import tempfile
        from evaluation.score import score
        result={'selected':['Alice'],'errors':[],'input_tokens':10,'provider_cost_usd':0.001,'requests':1,'latency_ms':1,'unnecessary_creation':False}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'fixture.json').write_text(json.dumps({'workers':[{'name':'Alice'}]}))
            (root/'rubric.json').write_text(json.dumps({'overrides':{}}))
            row={'case':'x','size':1,'candidate_names':['Alice'],'new_task':False,'expected':['Alice'],'live':[result,{**result,'selected':['Wrong']}]}
            (root/'result.json').write_text(json.dumps({'cases':[row]}))
            scored=score(root/'result.json',[],root/'fixture.json',root/'rubric.json')
            self.assertEqual(scored['cases'],2)
            self.assertEqual(scored['correct'],1)
            self.assertEqual(scored['route_accuracy'],0.5)

    def test_mismatched_fixture_is_rejected(self):
        import json
        from pathlib import Path
        import tempfile
        from evaluation.score import score
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'fixture.json').write_text(json.dumps({'workers':[]}))
            (root/'rubric.json').write_text(json.dumps({'overrides':{}}))
            (root/'result.json').write_text(json.dumps({'fixture_sha256':'wrong','cases':[]}))
            with self.assertRaises(ValueError):
                score(root/'result.json',[],root/'fixture.json',root/'rubric.json')
