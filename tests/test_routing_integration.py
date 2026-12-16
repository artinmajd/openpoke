import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from server.agents.interaction_agent import tools
from server.agents.interaction_agent.runtime import InteractionAgentRuntime, _LoopSummary
from server.services.execution.retrieval import WorkerRouter


class RoutingIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_preserves_existing_name_and_records_recency(self):
        with tempfile.TemporaryDirectory() as temp:
            router=WorkerRouter(Path(temp)/'catalog.sqlite',mode='keyword')
            roster=MagicMock(); roster.get_agents.return_value=['Email to Alice']
            logs=MagicMock()
            done=AsyncMock(return_value=type('Result',(),{'success':True})())
            with patch.object(tools,'get_agent_roster',return_value=roster),patch.object(tools,'get_execution_agent_logs',return_value=logs),patch.object(tools,'get_worker_router',return_value=router),patch.object(tools._EXECUTION_BATCH_MANAGER,'execute_agent',done):
                result=tools.send_message_to_agent('Email to Alice','Check lunch replies')
                await asyncio.sleep(0)
                self.assertFalse(result.payload['new_agent_created'])
                roster.add_agent.assert_not_called()
                done.assert_awaited_once_with('Email to Alice','Check lunch replies',dispatch_reserved=False)
                logs.record_request.assert_called_once()
                self.assertEqual(router.select('Send it').workers[0].name,'Email to Alice')

    async def test_user_and_background_runtime_use_new_context_builder(self):
        runtime=InteractionAgentRuntime.__new__(InteractionAgentRuntime)
        runtime.conversation_log=MagicMock()
        runtime._load_conversation_transcript=MagicMock(return_value='prior history')
        runtime._run_interaction_loop=AsyncMock(return_value=_LoopSummary(last_assistant_text='ok'))
        with patch('server.agents.interaction_agent.runtime.prepare_message_with_history',return_value=[{'role':'user','content':'bounded context'}]) as builder:
            result=await runtime.execute('user request')
            self.assertTrue(result.success)
            builder.assert_called_with('user request','prior history',message_type='user')
            result=await runtime.handle_agent_message('[SUCCESS] Alice: done')
            self.assertTrue(result.success)
            builder.assert_called_with('[SUCCESS] Alice: done','prior history',message_type='agent')


if __name__=='__main__': unittest.main()
