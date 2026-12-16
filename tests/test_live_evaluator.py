"""The paid evaluator itself is tested with fake HTTP responses."""
import httpx
import unittest
from unittest.mock import patch
from evaluation import run
from server.agents.interaction_agent import agent, tools


def response(url, name=None, args=None, content=''):
    import json
    m={'role':'assistant','content':content}
    if name:
        m['tool_calls']=[{'id':'fake','type':'function','function':{'name':name,'arguments':json.dumps(args or {})}}]
    return httpx.Response(200,request=httpx.Request('POST',url),json={'choices':[{'message':m}], 'usage':{'prompt_tokens':10,'completion_tokens':5,'cost':0.001}})


class LiveEvaluatorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        run.LIVE_SPEND['cost']=0
        run.LIVE_SPEND['limit']=5

    async def test_uses_real_runtime_but_never_dispatches_a_worker(self):
        count=0
        async def post(client,url,**kwargs):
            nonlocal count
            count+=1
            if count==1: return response(url,'send_message_to_agent',{'agent_name':'Alice','instructions':'fake'})
            return response(url,content='Done')
        with patch.object(httpx.AsyncClient,'post',new=post),patch.object(tools,'send_message_to_agent',side_effect=AssertionError('Must not dispatch')) as dispatch:
            result=await run.live_route(agent,tools,[{'role':'user','content':'synthetic'}],{'Alice':'Lunch'},'fake','fake',0)
        self.assertEqual(result['selected'],['Alice'])
        self.assertEqual(result['requests'],2)
        self.assertEqual(result['errors'],[])
        self.assertEqual(result['user_responses'],['Done'])
        dispatch.assert_not_called()

    async def test_current_runtime_repeat_guard_is_exercised(self):
        from unittest.mock import MagicMock
        async def post(client,url,**kwargs): return response(url,'search_workers',{'query':'Alice'})
        router=MagicMock();router.select.return_value.render.return_value='Alice'
        with patch.object(httpx.AsyncClient,'post',new=post),patch.object(tools,'get_worker_router',return_value=router),patch.object(tools,'sync_router'):
            result=await run.live_route(agent,tools,[{'role':'user','content':'synthetic'}],{'Alice':'Lunch'},'fake','fake',0)
        self.assertIn('repeated_search',result['errors'])
        self.assertEqual(result['requests'],3)
        router.select.assert_called_once()
        self.assertTrue(result['user_responses'])
