"""Development-only in-memory hand sessions.

Production persistence and authenticated player identity will replace this
store before deployment. A process restart currently clears active sessions.
"""

from dataclasses import dataclass, field
from secrets import token_urlsafe
from threading import RLock
from uuid import uuid4


@dataclass
class HandSession:
    state: object
    seat_tokens: dict[str, int]
    lock: RLock = field(default_factory=RLock)


class HandSessionStore:
    def __init__(self):
        self._sessions: dict[str, HandSession] = {}
        self._lock = RLock()

    def create(self, state) -> tuple[str, HandSession, dict[str, str]]:
        hand_id = str(uuid4())
        tokens = {
            str(index): token_urlsafe(32)
            for index in range(len(state.stacks))
        }
        session = HandSession(
            state=state,
            seat_tokens={token: int(index) for index, token in tokens.items()},
        )
        with self._lock:
            self._sessions[hand_id] = session
        return hand_id, session, tokens

    def get(self, hand_id: str) -> HandSession | None:
        with self._lock:
            return self._sessions.get(hand_id)

    @staticmethod
    def resolve_player(session: HandSession, token: str | None) -> int | None:
        if not token:
            return None
        return session.seat_tokens.get(token)


HAND_SESSIONS = HandSessionStore()
