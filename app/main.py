"""PokerPlay API backed by PokerKit.

The in-memory session/token layer is for development and automated tests only.
Do not deploy this API until durable storage and real user authentication are
implemented.
"""

import os
import secrets
import uuid
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.engine import (
    apply_player_action,
    create_holdem_state,
    create_omaha_state,
    get_player_hand_state,
    get_public_hand_state,
)
from app.sessions import HAND_SESSIONS

app = FastAPI(title="PokerPlay Premium API", version="0.2.0")

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class NewHandRequest(BaseModel):
    variant: Literal["NLHE", "PLO4", "PLO5"] = "NLHE"
    player_count: int = Field(default=2, ge=2, le=10)
    starting_stack: int = Field(default=1_000, gt=0)
    small_blind: int = Field(default=5, gt=0)
    big_blind: int = Field(default=10, gt=0)
    table_capacity: int = Field(default=9, ge=2, le=10)
    minimum_buy_in: int = Field(default=100, ge=1)


class PlayerActionRequest(BaseModel):
    action: Literal["fold", "check", "call", "raise_to"]
    amount: int | None = Field(default=None, gt=0)


class SitRequest(BaseModel):
    seat_index: int = Field(ge=0, le=9)
    player_name: str = Field(default="Guest", min_length=1, max_length=32)
    buy_in: int = Field(gt=0)


class TableCapacityRequest(BaseModel):
    table_capacity: int = Field(ge=2, le=10)


def get_hand_session(hand_id: str):
    session = HAND_SESSIONS.get(hand_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Hand not found")
    return session


def get_seat_index(session, seat_token: str | None) -> int:
    player_index = HAND_SESSIONS.resolve_player(session, seat_token)
    if player_index is None:
        raise HTTPException(status_code=401, detail="A valid seat token is required")
    return player_index


@app.get("/health")
def health():
    return {
        "status": "ok",
        "engine": "PokerKit",
        "supported_variants": ["NLHE", "PLO4", "PLO5"],
    }


@app.post("/_ops/db-write-test")
def database_write_test(
    x_db_test_token: str | None = Header(default=None, alias="X-DB-Test-Token"),
):
    """Verify INSERT/SELECT permissions against the real rake ledger, then roll back.

    This temporary operational probe never leaves a row behind. It is disabled
    unless both DATABASE_URL and DATABASE_WRITE_TEST_TOKEN are configured.
    """
    expected_token = os.getenv("DATABASE_WRITE_TEST_TOKEN")
    database_url = os.getenv("DATABASE_URL")
    if not expected_token or not database_url:
        raise HTTPException(status_code=404, detail="Not found")
    if not x_db_test_token or not secrets.compare_digest(x_db_test_token, expected_token):
        raise HTTPException(status_code=404, detail="Not found")

    try:
        import psycopg
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="Database driver is unavailable") from exc

    probe_id = "__write_probe__:" + str(uuid.uuid4())
    try:
        with psycopg.connect(database_url, connect_timeout=8) as connection:
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO public.pokerkit_rake_ledger
                            (table_id, owner_phone, room_code, owner_id,
                             hand_number, variant, gross_pot, rake)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING table_id, gross_pot, rake
                        """,
                        (probe_id, "__write_probe__", "__write_probe__",
                         "__write_probe__", 0, "TEST", 100, 5),
                    )
                    inserted = cursor.fetchone()
                    cursor.execute(
                        "SELECT COUNT(*) FROM public.pokerkit_rake_ledger WHERE table_id = %s",
                        (probe_id,),
                    )
                    visible_count = cursor.fetchone()[0]
                if not inserted or inserted[0] != probe_id or visible_count != 1:
                    raise RuntimeError("Write/read-back verification failed")
            finally:
                connection.rollback()

            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM public.pokerkit_rake_ledger WHERE table_id = %s",
                    (probe_id,),
                )
                remaining_count = cursor.fetchone()[0]
        if remaining_count != 0:
            raise RuntimeError("Probe rollback verification failed")
    except Exception as exc:
        # Do not return connection details, SQL, or credentials to the caller.
        raise HTTPException(
            status_code=503,
            detail=f"Database write test failed ({type(exc).__name__})",
        ) from exc

    return {
        "status": "passed",
        "database": "connected",
        "insert_permission": "verified",
        "read_after_write": "verified",
        "rollback": "verified",
        "persistent_probe_rows": 0,
    }


@app.on_event("startup")
def run_startup_database_write_probe():
    """Run the one-off staging probe when explicitly enabled by an env flag."""
    if os.getenv("DATABASE_WRITE_TEST_ON_STARTUP", "").lower() != "true":
        return
    try:
        result = database_write_test(os.getenv("DATABASE_WRITE_TEST_TOKEN"))
        print(
            "DATABASE_WRITE_TEST passed: "
            f"insert={result['insert_permission']}, "
            f"read_after_write={result['read_after_write']}, "
            f"rollback={result['rollback']}, "
            f"persistent_rows={result['persistent_probe_rows']}"
        )
    except Exception as exc:
        print(f"DATABASE_WRITE_TEST failed: {type(exc).__name__}")


@app.post("/hands")
def create_hand(request: NewHandRequest):
    if request.player_count > request.table_capacity:
        raise HTTPException(status_code=422, detail="player_count cannot exceed table_capacity")

    try:
        if request.variant == "NLHE":
            state = create_holdem_state(
                player_count=request.player_count,
                starting_stack=request.starting_stack,
                small_blind=request.small_blind,
                big_blind=request.big_blind,
            )
        else:
            state = create_omaha_state(
                variant=request.variant,
                player_count=request.player_count,
                starting_stack=request.starting_stack,
                small_blind=request.small_blind,
                big_blind=request.big_blind,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    hand_id, _, seat_tokens = HAND_SESSIONS.create(state, request.table_capacity, request.variant, request.minimum_buy_in)
    return {
        "hand_id": hand_id,
        "status": "created",
        "engine": "PokerKit",
        "variant": request.variant,
        "player_count": request.player_count,
        "table_capacity": request.table_capacity,
        "seat_tokens": seat_tokens,
        "state": get_public_hand_state(state),
    }


@app.get("/tables")
def list_active_tables():
    """List active tables with only public discovery and seat-availability data."""
    tables = []
    for hand_id, session in HAND_SESSIONS.list_sessions():
        with session.lock:
            public_state = get_public_hand_state(session.state)
            if public_state["status"] != "active":
                continue
            occupied_seats = len(session.state.stacks)
            waiting_seats = {item["seat_index"] for item in session.waiting_list}
            available_seats = [
                seat for seat in range(session.table_capacity)
                if seat >= occupied_seats and seat not in waiting_seats
            ]
            tables.append({
                "table_id": hand_id,
                "variant": session.variant,
                "minimum_buy_in": session.minimum_buy_in,
                "status": public_state["status"],
                "players_seated": occupied_seats,
                "table_capacity": session.table_capacity,
                "waiting_count": len(session.waiting_list),
                "available_seats": available_seats,
            })
    return {"tables": tables}


@app.get("/hands/{hand_id}")
def get_hand(hand_id: str):
    session = get_hand_session(hand_id)
    with session.lock:
        return get_public_hand_state(session.state)


@app.get("/hands/{hand_id}/view")
def get_player_view(
    hand_id: str,
    seat_token: str | None = Header(default=None, alias="X-Seat-Token"),
):
    session = get_hand_session(hand_id)
    player_index = get_seat_index(session, seat_token)
    with session.lock:
        return get_player_hand_state(session.state, player_index)


@app.post("/hands/{hand_id}/actions")
def submit_player_action(
    hand_id: str,
    request: PlayerActionRequest,
    seat_token: str | None = Header(default=None, alias="X-Seat-Token"),
):
    session = get_hand_session(hand_id)
    player_index = get_seat_index(session, seat_token)

    with session.lock:
        if session.state.actor_index != player_index:
            raise HTTPException(status_code=409, detail="It is not this player's turn")

        try:
            apply_player_action(session.state, request.action, request.amount)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return get_player_hand_state(session.state, player_index)



@app.get("/hands/{hand_id}/table")
def get_table(hand_id: str):
    session = get_hand_session(hand_id)
    with session.lock:
        return {
            "state": get_public_hand_state(session.state),
            "table_capacity": session.table_capacity,
            "minimum_buy_in": session.minimum_buy_in,
            "waiting_list": [
                {
                    "seat_index": item["seat_index"],
                    "player_name": item["player_name"],
                    "status": item["status"],
                    "buy_in": item["buy_in"],
                }
                for item in session.waiting_list
            ],
        }


@app.post("/hands/{hand_id}/capacity")
def update_table_capacity(hand_id: str, request: TableCapacityRequest):
    session = get_hand_session(hand_id)
    with session.lock:
        try:
            HAND_SESSIONS.change_capacity(session, request.table_capacity)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"table_capacity": session.table_capacity}


@app.post("/hands/{hand_id}/sit")
def request_table_seat(hand_id: str, request: SitRequest):
    session = get_hand_session(hand_id)
    with session.lock:
        try:
            result = HAND_SESSIONS.request_seat(
                session,
                request.seat_index,
                request.player_name,
                request.buy_in,
                session.minimum_buy_in,
            )
        except ValueError as exc:
            status_code = 422 if "minimum buy-in" in str(exc) else 409
            raise HTTPException(status_code=status_code, detail=str(exc)) from exc
        return result



@app.websocket("/hands/{hand_id}/chat")
async def hand_chat(websocket: WebSocket, hand_id: str):
    session = HAND_SESSIONS.get(hand_id)
    if session is None:
        await websocket.close(code=4404)
        return

    player_index = HAND_SESSIONS.resolve_player(
        session,
        websocket.query_params.get("seat_token"),
    )
    if player_index is None:
        await websocket.close(code=4401)
        return

    await websocket.accept()
    with session.lock:
        session.connections[websocket] = player_index
        history = list(session.chat_history[-20:])

    for message in history:
        await websocket.send_json(message)

    try:
        while True:
            payload = await websocket.receive_json()
            message_text = payload.get("text") if isinstance(payload, dict) else None
            if not isinstance(message_text, str) or not message_text.strip():
                continue
            if len(message_text.strip()) > 120:
                await websocket.send_json({
                    "type": "error",
                    "detail": "Chat messages must be 120 characters or fewer",
                })
                continue

            message = {
                "type": "chat",
                "seat": player_index,
                "text": message_text.strip(),
            }
            with session.lock:
                session.chat_history.append(message)
                recipients = list(session.connections)

            for recipient in recipients:
                try:
                    await recipient.send_json(message)
                except Exception:
                    with session.lock:
                        session.connections.pop(recipient, None)
    except WebSocketDisconnect:
        pass
    finally:
        with session.lock:
            session.connections.pop(websocket, None)
