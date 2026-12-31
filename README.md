# PokerPlay Premium — clean rebuild

This repository is separate from the existing PokerPlay and AceGrid projects.
The old repositories, Render services, and databases are not modified.

## Current implementation

- FastAPI backend with PokerKit as the authoritative poker engine.
- NLHE, PLO4, and PLO5 state creation for 2–10 seats through PokerKit.
- PokerKit automatic hole-card dealing, card burning, and community-card dealing.
- PokerKit-backed fold, check, call, and raise-to action adapter.
- Public table state and player-specific hole-card views.
- Development hand endpoints:
  - `GET /health`
  - `POST /hands`
  - `GET /hands/{hand_id}` — public state only
  - `GET /hands/{hand_id}/view` — own cards, using `X-Seat-Token`
  - `POST /hands/{hand_id}/actions` — turn-checked player action
- React/Vite web app with a polished lobby/dashboard and responsive poker table UI connected to the development API.
- UI includes a responsive 9/10-seat layout, private-card display, board cards,
  PokerKit-driven action availability, raise presets/custom raise-to, and
  authenticated development WebSocket chat bubbles.
- Lobby includes Player, Owner, and Find-a-game dashboard views, with demo-table
  creation and lobby/table navigation. These are visual preview views, not yet
  connected to real account roles or table discovery.
- The development API supports 9/10-seat capacity changes and Sit requests that
  enter a zero-buy-in waiting list for the next hand.
- PokerKit regression coverage for NLHE betting, all-ins, side pots, short raises,
  odd chips, showdown, PLO4, and the PLO5 specialization.

## Development-only limitations

Hand sessions and seat tokens are currently held in process memory. They are
intended for local API/UI integration tests only. Restarting the process clears
hands, and this is not yet a secure multi-user production authentication system.
The Sit request now records a seat in the next-hand waiting list, but it does not
seat a player into an active PokerKit hand yet. Chat broadcasts between connected
seats but is held in memory only; dealer-button positioning and owner/player
dashboards are not yet connected. Do not deploy until durable persistence, real account/seat
authentication, multi-device synchronization, and the remaining security checks
are implemented.

## Local setup

Backend:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload
```

Frontend (in a second terminal):

```bash
cd web
npm install
npm run dev
```

Set `VITE_API_BASE_URL` if the backend is not running at
`http://localhost:8000`. Set `FRONTEND_ORIGINS` on the API to the exact
frontend origins allowed to call it.

## Architecture rule

PokerPlay must not duplicate poker betting, turn order, legal actions, hand
evaluation, pot construction, or settlement. Those responsibilities belong to
PokerKit. The application layer adapts PokerKit state/actions to the API and UI.

## Next phases

1. Replace in-memory sessions and development seat tokens with durable storage
   and authenticated player identity.
2. Implement real seat admission/waiting lists, dealer position, and synchronized
   chat.
3. Build owner/player dashboards and full table lifecycle.
4. Test the full player/owner flows across multiple devices.
5. Deploy to a new Render service only after verification. Existing Render
   resources must remain untouched.
