# PokerPlay Premium — new backend

This is a clean project, separate from the existing PokerPlay and AceGrid deployments.

## Current scope

- FastAPI backend.
- PokerKit is the authoritative poker state/rules engine.
- Initial variant: No-Limit Texas Hold'em.
- Initial API: `GET /health` and `POST /hands`.
- Initial automated tests cover PokerKit state creation for 2–10 seats and invalid seat counts.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload
```

## Important architecture rule

PokerPlay must not duplicate poker betting, turn-order, hand-evaluation, or action-legality rules. Those responsibilities belong to PokerKit. The application layer will adapt PokerKit state/actions to the API and UI.

## Deployment

Do not deploy this scaffold until the test suite and a complete hand lifecycle have been verified. Render resources for this new project will be created separately; existing services and databases must remain untouched.
