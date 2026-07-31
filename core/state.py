"""
core/state.py — Shared Automation State

This module holds the shared in-process automation state objects that are used
by both the API layer (api/app.py) and the scheduler layer
(scheduler/quest_scheduler_service.py). Placing them here breaks the circular
import that previously existed between those two modules.
"""
import contextvars
from typing import Dict, List, Optional

# ---------------------------------------------------------------------------
# Per-request / per-task user context (asyncio ContextVar)
# ---------------------------------------------------------------------------

current_user_id: contextvars.ContextVar[int] = contextvars.ContextVar(
    "current_user_id", default=0
)


# ---------------------------------------------------------------------------
# Per-user automation state (in-process, single-worker)
# ---------------------------------------------------------------------------

class UserAutomationState:
    """Tracks the live automation state for a single user within the process."""

    def __init__(self, user_id: int):
        self.user_id = user_id
        self.is_running: bool = False
        self.task: Optional[object] = None  # asyncio.Task reference
        self.logs: List[dict] = []
        self.log_counter: int = 0
        self.waiting_for_input: bool = False
        self.input_prompt: str = ""
        self.input_options: List[str] = []
        self.user_response: str = ""
        self.cancel_auto_apply: bool = False  # User can cancel apply phase without stopping full run

    def add_log(self, message: str) -> None:
        """Append a log message. Auto-trims to 1 000 entries to prevent unbounded growth."""
        self.log_counter += 1
        self.logs.append({"id": self.log_counter, "message": message})
        if len(self.logs) > 1000:
            self.logs.pop(0)

    def reset(self) -> None:
        """Clear logs and counters for a fresh run."""
        self.logs = []
        self.log_counter = 0
        self.waiting_for_input = False
        self.input_prompt = ""
        self.input_options = []
        self.user_response = ""
        self.cancel_auto_apply = False


class AutomationStateManager:
    """Process-level registry of per-user automation states."""

    _states: Dict[int, UserAutomationState] = {}

    @classmethod
    def get_state(cls, user_id: int) -> UserAutomationState:
        """Return (or create) the automation state for *user_id*."""
        if user_id not in cls._states:
            cls._states[user_id] = UserAutomationState(user_id)
        return cls._states[user_id]

    @classmethod
    def all_running(cls) -> Dict[int, UserAutomationState]:
        """Return states that are currently active."""
        return {uid: s for uid, s in cls._states.items() if s.is_running}
