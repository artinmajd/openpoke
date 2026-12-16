"""All model responses, worker executions, logs and external transports are fakes."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from server.work_chain import WorkChain, WorkStopped, current_chain
from server.agents.interaction_agent.runtime import InteractionAgentRuntime
from server.agents.interaction_agent import runtime as interaction, tools
from server.agents.execution_agent import batch_manager as batching
from server.agents.execution_agent.runtime import ExecutionResult
from server.openrouter_client.client import request_chat_completion


def message(name=None, args=None, content=''):
    m={'role':'assistant','content':content}
    if name:
        m['tool_calls']=[{'id':'call','type':'function','function':{'name':name,'arguments':json.dumps(args or {})}}]
    return {'choices':[{'message':m}]}


def runtime():
    r=InteractionAgentRuntime.__new__(InteractionAgentRuntime)
    r.api_key='test-only'
    r.model='test-model'
    r.tool_schemas=[]
    r.conversation_log=MagicMock()
    r._load_conversation_transcript=MagicMock(return_value='history')
    return r


class ChainTests(unittest.TestCase):
    def test_atomic_shared_limits(self):
        c=WorkChain(max_model_calls=3)
        def take(_):
            try: c.take_model_call(); return True
            except WorkStopped: return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(take,range(20))),3)
        self.assertEqual(c.model_calls,3)
        self.assertEqual(c.stop_reason,'model_budget')

    def test_notice_is_once_and_does_not_promise_rollback(self):
        c=WorkChain();c.stop('repeated_search');log=MagicMock()
        text=c.notify_once(log)
        self.assertIn('same worker search',text)
        self.assertIn('earlier actions may have completed',text)
        self.assertEqual(c.notify_once(log),'')
        log.assert_called_once()

    def test_failed_notice_write_can_retry(self):
        c=WorkChain();c.stop('iteration_limit')
        with self.assertRaises(OSError): c.notify_once(MagicMock(side_effect=OSError()))
        self.assertTrue(c.notify_once(MagicMock()))


class RuntimeSafeguards(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.stack.enter_context(patch.object(interaction,'prepare_message_with_history',return_value=[{'role':'user','content':'synthetic'}]))
    def tearDown(self): self.stack.close()

    async def test_identical_search_cached_then_stopped(self):
        r=runtime()
        r._make_llm_call=AsyncMock(side_effect=[message('search_workers',{'query':q}) for q in ['Alice  lunch',' alice lunch ','ALICE LUNCH']])
        r._execute_tool=MagicMock(return_value=tools.ToolResult(True,{'candidates':'Alice'}))
        result=await r.execute('Find Alice')
        self.assertFalse(result.success)
        self.assertEqual(result.error,'repeated_search')
        r._execute_tool.assert_called_once()
        self.assertEqual(r._make_llm_call.await_count,3)
        self.assertIn('cached_result',json.dumps(r._make_llm_call.call_args.args[1]))
        r.conversation_log.record_reply.assert_called_once()
        self.assertIsNone(current_chain.get())

    async def test_changed_query_is_allowed(self):
        r=runtime();r._make_llm_call=AsyncMock(side_effect=[message('search_workers',{'query':'Alice'}),message('search_workers',{'query':'Bob'}),message(content='Done')])
        r._execute_tool=MagicMock(return_value=tools.ToolResult(True,{}))
        self.assertTrue((await r.execute('Find people')).success)
        self.assertEqual(r._execute_tool.call_count,2)

    async def test_eight_iterations_have_helpful_error(self):
        r=runtime();r._make_llm_call=AsyncMock(return_value=message('wait',{'reason':'waiting'}))
        r._execute_tool=MagicMock(return_value=tools.ToolResult(True,{}))
        result=await r.execute('Do something')
        self.assertFalse(result.success)
        self.assertEqual(result.error,'iteration_limit')
        self.assertIn('allowed number of attempts',result.response)
        self.assertEqual(r._make_llm_call.await_count,8)
        r.conversation_log.record_reply.assert_called_once()

    async def test_internal_error_is_sanitized_and_visible(self):
        r=runtime();r._make_llm_call=AsyncMock(side_effect=RuntimeError('secret-sensitive-detail'))
        result=await r.execute('Do something')
        self.assertFalse(result.success)
        self.assertIn('internal step failed',result.response)
        self.assertNotIn('secret-sensitive-detail',result.response)

    async def test_new_user_request_and_standalone_notification_get_fresh_budgets(self):
        r=runtime();seen=[]
        async def respond(*args):
            seen.append(current_chain.get())
            return message(content='Done')
        r._make_llm_call=respond
        prior=WorkChain();prior.stop('model_budget')
        token=current_chain.set(prior)
        try:
            self.assertTrue((await r.execute('New request')).success)
            self.assertIs(current_chain.get(),prior)
        finally: current_chain.reset(token)
        self.assertTrue((await r.execute('Another request')).success)
        self.assertTrue((await r.handle_agent_message('Independent watcher notification')).success)
        self.assertEqual(len({c.id for c in seen}),3)

    async def test_tool_budget_stops_large_single_response(self):
        r=runtime();m=message('wait',{'reason':'waiting'})
        m['choices'][0]['message']['tool_calls']*=5
        r._make_llm_call=AsyncMock(return_value=m)
        r._execute_tool=MagicMock(return_value=tools.ToolResult(True,{}))
        with patch.object(interaction,'new_chain',return_value=WorkChain(max_tool_calls=2)):
            result=await r.execute('Request')
        self.assertEqual(result.error,'tool_budget')
        self.assertEqual(r._execute_tool.call_count,2)

    async def test_model_transport_guard_spans_callbacks_and_workers(self):
        c=WorkChain(max_model_calls=2)
        token=current_chain.set(c)
        client=MagicMock();client.post=AsyncMock(return_value=MagicMock(json=MagicMock(return_value=message(content='Done'))))
        context=MagicMock();context.__aenter__=AsyncMock(return_value=client);context.__aexit__=AsyncMock(return_value=False)
        try:
            with patch('server.openrouter_client.client.httpx.AsyncClient',return_value=context):
                # A worker or nested search consumes a call through the same client.
                await request_chat_completion(model='fake',messages=[],api_key='test-only')
                r=runtime()
                self.assertTrue((await r.handle_agent_message('Worker callback')).success)
                self.assertFalse((await r.handle_agent_message('Next callback')).success)
                self.assertFalse((await r.handle_agent_message('Another callback')).success)
                self.assertEqual(client.post.await_count,2)
                self.assertEqual(c.model_calls,2)
                # Successful reply plus one stop notice; subsequent callbacks are silent.
                self.assertEqual(r.conversation_log.record_reply.call_count,2)
        finally: current_chain.reset(token)

    async def test_dispatch_limit_is_rejected_before_roster_mutation(self):
        c=WorkChain(max_dispatches=1);c.take_dispatch();token=current_chain.set(c)
        try:
            with patch.object(tools,'get_agent_roster') as roster:
                with self.assertRaises(WorkStopped): tools.handle_tool_call('send_message_to_agent',{'agent_name':'Alice','instructions':'test'})
                roster.assert_not_called()
        finally: current_chain.reset(token)

    async def test_stopped_worker_does_not_execute_returned_tools(self):
        from server.agents.execution_agent.runtime import ExecutionAgentRuntime
        c=WorkChain();token=current_chain.set(c)
        r=ExecutionAgentRuntime.__new__(ExecutionAgentRuntime)
        r.agent=MagicMock();r.agent.name='Alice'
        async def stopped_response(*args,**kwargs):
            c.stop('model_budget')
            return message('gmail_execute_draft',{'draft_id':'fake'})
        r._make_llm_call=stopped_response
        r._execute_tool=AsyncMock()
        try:
            result=await r.execute('synthetic')
            self.assertFalse(result.success)
            r._execute_tool.assert_not_called()
        finally: current_chain.reset(token)


class CallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeated_dispatch_callback_chain_stops_and_notifies_once(self):
        manager=batching.ExecutionBatchManager()
        chain=WorkChain(max_dispatches=2)
        results=[];finished=asyncio.Event();r=runtime()
        r._make_llm_call=AsyncMock(side_effect=[
            message('send_message_to_agent',{'agent_name':'Alice','instructions':'again'}),
            message(content='Submitted'),
            message('send_message_to_agent',{'agent_name':'Alice','instructions':'again'}),
        ])
        count=0
        async def callback(payload):
            nonlocal count
            self.assertIs(current_chain.get(),chain)
            result=await r.handle_agent_message(payload)
            results.append(result)
            count+=1
            if not result.success: finished.set()
        # Fake worker finishes immediately; callbacks still use real asyncio tasks.
        async def fake_execute(_instructions):
            return ExecutionResult('Alice',True,'done')
        worker=MagicMock();worker.execute=fake_execute
        real_execute=r._execute_tool
        def dispatch(call):
            if call.name=='send_message_to_agent':
                current_chain.get().take_dispatch()
                asyncio.create_task(manager.execute_agent('Alice','again',dispatch_reserved=True))
                return tools.ToolResult(True,{'status':'submitted'})
            return real_execute(call)
        r._execute_tool=dispatch
        with patch.object(interaction,'prepare_message_with_history',return_value=[]),patch.object(batching,'ExecutionAgentRuntime',return_value=worker),patch.object(manager,'_dispatch_to_interaction_agent',side_effect=callback):
            token=current_chain.set(chain)
            try:
                await manager.execute_agent('Alice','start')
                await asyncio.wait_for(finished.wait(),timeout=2)
            finally: current_chain.reset(token)
        self.assertEqual(chain.dispatches,2)
        self.assertEqual(chain.stop_reason,'dispatch_budget')
        self.assertEqual(count,2)
        notices=[c.args[0] for c in r.conversation_log.record_reply.call_args_list if 'too many automated steps' in c.args[0]]
        self.assertEqual(len(notices),1)
        self.assertFalse(manager._batch_states)

    async def test_independent_overlapping_chains_do_not_share_batches(self):
        manager=batching.ExecutionBatchManager()
        ready=0;gate=asyncio.Event();seen=[]
        async def run_worker(instructions):
            nonlocal ready
            ready+=1
            if ready==2: gate.set()
            await gate.wait()
            return ExecutionResult(instructions,True,'done')
        worker=MagicMock();worker.execute=run_worker
        async def capture(payload): seen.append((current_chain.get().id,payload))
        a,b=WorkChain(),WorkChain()
        async def start(chain,name):
            token=current_chain.set(chain)
            try: return await manager.execute_agent(name,name)
            finally: current_chain.reset(token)
        with patch.object(batching,'ExecutionAgentRuntime',return_value=worker),patch.object(manager,'_dispatch_to_interaction_agent',side_effect=capture):
            await asyncio.wait_for(asyncio.gather(start(a,'Alice'),start(b,'Bob')),2)
        self.assertEqual(len(seen),2)
        self.assertEqual({x[0] for x in seen},{a.id,b.id})
        self.assertTrue(all(not ('Alice' in text and 'Bob' in text) for _,text in seen))

    async def test_real_callback_task_inherits_chain(self):
        manager=batching.ExecutionBatchManager();chain=WorkChain();seen=[];done=asyncio.Event()
        async def handle(payload): seen.append(current_chain.get());done.set()
        fake=MagicMock();fake.handle_agent_message=handle
        with patch.object(interaction,'InteractionAgentRuntime',return_value=fake):
            token=current_chain.set(chain)
            try: await manager._dispatch_to_interaction_agent('test')
            finally: current_chain.reset(token)
            await asyncio.wait_for(done.wait(),1)
        self.assertEqual(seen,[chain])

    async def test_scheduled_worker_starts_a_new_chain(self):
        manager=batching.ExecutionBatchManager();seen=[]
        async def execute(instructions):
            seen.append(current_chain.get())
            return ExecutionResult('Scheduled',True,'done')
        worker=MagicMock();worker.execute=execute
        with patch.object(batching,'ExecutionAgentRuntime',return_value=worker),patch.object(manager,'_dispatch_to_interaction_agent',new=AsyncMock()):
            await manager.execute_agent('Scheduled','trigger')
        self.assertIsNotNone(seen[0])
        self.assertEqual(seen[0].dispatches,1)
        self.assertIsNone(current_chain.get())


class AdditionalBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_stop_discards_inflight_model_response(self):
        chain=WorkChain();token=current_chain.set(chain)
        async def post(*args,**kwargs):
            chain.stop('dispatch_budget')
            return MagicMock(json=MagicMock(return_value=message('gmail_execute_draft',{})))
        client=MagicMock();client.post=AsyncMock(side_effect=post)
        context=MagicMock();context.__aenter__=AsyncMock(return_value=client);context.__aexit__=AsyncMock(return_value=False)
        try:
            with patch('server.openrouter_client.client.httpx.AsyncClient',return_value=context):
                with self.assertRaises(WorkStopped):
                    await request_chat_completion(model='fake',messages=[],api_key='fake')
            self.assertEqual(client.post.await_count,1)
        finally: current_chain.reset(token)

    async def test_failed_transport_attempt_still_consumes_budget(self):
        import httpx
        chain=WorkChain(max_model_calls=1);token=current_chain.set(chain)
        client=MagicMock();client.post=AsyncMock(side_effect=httpx.ConnectError('simulated'))
        context=MagicMock();context.__aenter__=AsyncMock(return_value=client);context.__aexit__=AsyncMock(return_value=False)
        try:
            with patch('server.openrouter_client.client.httpx.AsyncClient',return_value=context):
                with self.assertRaises(RuntimeError): await request_chat_completion(model='fake',messages=[],api_key='fake')
                with self.assertRaises(WorkStopped): await request_chat_completion(model='fake',messages=[],api_key='fake')
            self.assertEqual(client.post.await_count,1)
            self.assertEqual(chain.model_calls,1)
        finally: current_chain.reset(token)

    async def test_real_dispatch_reservation_is_not_double_counted(self):
        chain=WorkChain(max_dispatches=1);manager=batching.ExecutionBatchManager();done=asyncio.Event()
        roster=MagicMock();roster.get_agents.return_value=['Alice']
        worker=MagicMock();worker.execute=AsyncMock(return_value=ExecutionResult('Alice',True,'done'))
        seen=[]
        async def callback(payload): seen.append(current_chain.get());done.set()
        with patch.object(tools,'_EXECUTION_BATCH_MANAGER',manager),patch.object(tools,'get_agent_roster',return_value=roster),patch.object(tools,'get_worker_router'),patch.object(tools,'get_execution_agent_logs'),patch.object(batching,'ExecutionAgentRuntime',return_value=worker),patch.object(manager,'_dispatch_to_interaction_agent',side_effect=callback):
            token=current_chain.set(chain)
            try:
                self.assertTrue(tools.send_message_to_agent('Alice','test').success)
                await asyncio.wait_for(done.wait(),1)
            finally: current_chain.reset(token)
        self.assertEqual(chain.dispatches,1)
        self.assertIsNone(chain.stop_reason)
        self.assertEqual(seen,[chain])

    async def test_parallel_workers_in_one_chain_are_still_batched(self):
        chain=WorkChain();manager=batching.ExecutionBatchManager();gate=asyncio.Event();count=0
        async def execute(instructions):
            nonlocal count
            count+=1
            if count==2: gate.set()
            await gate.wait()
            return ExecutionResult(instructions,True,'done')
        worker=MagicMock();worker.execute=execute
        callback=AsyncMock()
        with patch.object(batching,'ExecutionAgentRuntime',return_value=worker),patch.object(manager,'_dispatch_to_interaction_agent',new=callback):
            token=current_chain.set(chain)
            try: await asyncio.wait_for(asyncio.gather(manager.execute_agent('Alice','Alice'),manager.execute_agent('Bob','Bob')),2)
            finally: current_chain.reset(token)
        callback.assert_awaited_once()
        payload=callback.call_args.args[0]
        self.assertIn('Alice',payload);self.assertIn('Bob',payload)
        self.assertEqual(chain.dispatches,2)
