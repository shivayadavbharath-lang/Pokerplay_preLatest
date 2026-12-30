"""Minimal PokerPlay API; PokerKit remains the poker rules engine."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.engine import create_holdem_state

app = FastAPI(title="PokerPlay Premium API", version="0.1.0")


class NewHandRequest(BaseModel):
    player_count: int = Field(default=2, ge=2, le=10)
    starting_stack: int = Field(default=1_000, gt=0)
    small_blind: int = Field(default=5, gt=0)
    big_blind: int = Field(default=10, gt=0)


@app.get("/health")
def health():
    return {"status": "ok", "engine": "PokerKit", "variant": "No-Limit Texas Hold'em"}


@app.post("/hands")
def create_hand(request: NewHandRequest):
    try:
        state = create_holdem_state(
            player_count=request.player_count,
            starting_stack=request.starting_stack,
            small_blind=request.small_blind,
            big_blind=request.big_blind,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "status": "created",
        "engine": "PokerKit",
        "variant": "No-Limit Texas Hold'em",
        "player_count": request.player_count,
        "starting_stacks": list(state.stacks),
        "small_blind": request.small_blind,
        "big_blind": request.big_blind,
    }
