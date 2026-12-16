"""Process-local limits shared by a request and all its asynchronous callbacks."""
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import RLock
from uuid import uuid4


class WorkStopped(RuntimeError):
    """A deliberate stop; must not be converted into a retryable tool error."""


@dataclass
class WorkChain:
    max_model_calls: int = 24
    max_dispatches: int = 12
    max_tool_calls: int = 64
    id: str = field(default_factory=lambda: uuid4().hex)
    model_calls: int = 0
    dispatches: int = 0
    tool_calls: int = 0
    stop_reason: str | None = None
    _notice_sent: bool = False
    _lock: RLock = field(default_factory=RLock, repr=False)

    def check(self):
        with self._lock:
            if self.stop_reason:
                raise WorkStopped(self.stop_reason)

    def stop(self, reason):
        with self._lock:
            self.stop_reason = self.stop_reason or reason
            return WorkStopped(self.stop_reason)

    def _take(self, counter, maximum, reason):
        with self._lock:
            self.check()
            if getattr(self, counter) >= getattr(self, maximum):
                raise self.stop(reason)
            setattr(self, counter, getattr(self, counter) + 1)

    def take_model_call(self):
        self._take('model_calls', 'max_model_calls', 'model_budget')

    def take_dispatch(self):
        self._take('dispatches', 'max_dispatches', 'dispatch_budget')

    def take_tool_call(self):
        self._take('tool_calls', 'max_tool_calls', 'tool_budget')

    def notify_once(self, write):
        # Reserve only after writing succeeds, so a temporary log failure can retry.
        with self._lock:
            if self._notice_sent:
                return ''
            messages = {
                'repeated_search': 'I stopped because the same worker search kept repeating without progress. Please specify the person or task more precisely.',
                'iteration_limit': 'I could not finish this step within the allowed number of attempts. Please narrow the request or specify which task to continue.',
                'processing_error': 'I could not complete this request because an internal step failed. Please try again or narrow the request.',
            }
            message = messages.get(self.stop_reason, 'I stopped because this request generated too many automated steps. Please narrow the request or specify which task to continue.')
            message += ' Some earlier actions may have completed; review the latest results before trying again.'
            write(message)
            self._notice_sent = True
            return message


current_chain: ContextVar[WorkChain | None] = ContextVar('openpoke_work_chain', default=None)


def new_chain():
    from .config import get_settings
    settings = get_settings()
    return WorkChain(max_model_calls=settings.chain_model_calls,
                     max_dispatches=settings.chain_dispatches,
                     max_tool_calls=settings.chain_tool_calls)
