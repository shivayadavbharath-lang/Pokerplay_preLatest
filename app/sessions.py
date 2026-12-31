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
    table_capacity: int
    variant: str = "NLHE"
    minimum_buy_in: int = 100
    waiting_list: list[dict] = field(default_factory=list)
    connections: dict[object, int] = field(default_factory=dict)
    chat_history: list[dict] = field(default_factory=list)
    lock: RLock = field(default_factory=RLock)


class HandSessionStore:
    def __init__(self):
        self._sessions: dict[str, HandSession] = {}
        self._lock = RLock()

    def create(self, state, table_capacity: int, variant: str = "NLHE", minimum_buy_in: int = 100) -> tuple[str, HandSession, dict[str, str]]:
        hand_id = str(uuid4())
        tokens = {
            str(index): token_urlsafe(32)
            for index in range(len(state.stacks))
        }
        session = HandSession(
            state=state,
            seat_tokens={token: int(index) for index, token in tokens.items()},
            table_capacity=table_capacity,
            variant=variant,
            minimum_buy_in=minimum_buy_in,
        )
        with self._lock:
            self._sessions[hand_id] = session
        return hand_id, session, tokens

    def get(self, hand_id: str) -> HandSession | None:
        with self._lock:
            return self._sessions.get(hand_id)

    def list_sessions(self) -> list[tuple[str, HandSession]]:
        with self._lock:
            return list(self._sessions.items())

    @staticmethod
    def resolve_player(session: HandSession, token: str | None) -> int | None:
        if not token:
            return None
        return session.seat_tokens.get(token)

    @staticmethod
    def change_capacity(session: HandSession, table_capacity: int) -> None:
        if not 2 <= table_capacity <= 10:
            raise ValueError("table_capacity must be between 2 and 10")
        if table_capacity < len(session.state.stacks):
            raise ValueError("capacity cannot be smaller than the number of active players")
        if any(item["seat_index"] >= table_capacity for item in session.waiting_list):
            raise ValueError("capacity would exclude a player on the waiting list")
        session.table_capacity = table_capacity

    @staticmethod
    def request_seat(
        session: HandSession,
        seat_index: int,
        player_name: str,
        buy_in: int,
        minimum_buy_in: int,
    ) -> dict:
        if buy_in < minimum_buy_in:
            raise ValueError(f"minimum buy-in for this table is {minimum_buy_in} chips")
        if not 0 <= seat_index < session.table_capacity:
            raise ValueError("seat_index is outside the table capacity")
        if seat_index < len(session.state.stacks):
            raise ValueError("that seat is already occupied")
        if any(item["seat_index"] == seat_index for item in session.waiting_list):
            raise ValueError("that seat already has a waiting request")

        request = {
            "seat_index": seat_index,
            "player_name": player_name,
            "status": "waiting_for_next_hand",
            "buy_in": buy_in,
            "request_token": token_urlsafe(24),
        }
        session.waiting_list.append(request)
        return request


HAND_SESSIONS = HandSessionStore()
