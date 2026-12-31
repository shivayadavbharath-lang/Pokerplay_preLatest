# PokerPlay Premium — clean rebuild

This repository is separate from the existing PokerPlay and AceGrid projects.
The old repositories, Render services, and databases are not modified.

## Current implementation

- FastAPI backend with PokerKit as the authoritative poker engine.
- No-Limit Texas Hold'em state creation for 2–10 seats.
- PokerKit automatic hole-card dealing, card burning, and community-card dealing.
- PokerKit-backed fold, check, call, and raise-to action adapter.
- Public table state and player-specific hole-card views.
- Development hand endpoints:
  - `GET /health`
  - `POST /hands`
  - `GET /hands/{hand_id}` — public state only
  - `GET /hands/{hand_id}/view` — own cards, using `X-Seat-Token`
  - `POST /hands/{hand_id}/actions` — turn-checked player action
- PokerKit regression coverage for NLHE betting, all-ins, side pots, short raises,
  odd chips, showdown, PLO4, and the PLO5 specialization.

## Development-only limitation

Hand sessions and seat tokens are currently held in process memory. They are
intended for local API/UI integration tests only. Restarting the process clears
hands, and this is not yet a secure multi-user production authentication system.
Do not deploy until durable persistence, real account/seat authentication,
multi-device synchronization, and the remaining security checks are implemented.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload
```

## Architecture rule

PokerPlay must not duplicate poker betting, turn order, legal actions, hand
evaluation, pot construction, or settlement. Those responsibilities belong to
PokerKit. The application layer adapts PokerKit state/actions to the API and UI.

## Next phases

1. Complete backend API, persistence, and multi-player synchronization.
2. Build the mobile-first PokerPlay table UI around the API.
3. Test the full player/owner flows across multiple devices.
4. Deploy to a new Render service only after verification. Existing Render
   resources must remain untouched.
