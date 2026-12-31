from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def create_two_player_hand():
    response = client.post(
        "/hands",
        json={
            "player_count": 2,
            "starting_stack": 1_000,
            "small_blind": 5,
            "big_blind": 10,
        },
    )
    assert response.status_code == 200
    return response.json()


def test_health_reports_pokerkit_engine():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["engine"] == "PokerKit"


def test_create_hand_returns_seat_tokens_and_public_state():
    hand = create_two_player_hand()

    assert hand["hand_id"]
    assert hand["engine"] == "PokerKit"
    assert set(hand["seat_tokens"]) == {"0", "1"}
    assert hand["state"]["status"] == "active"
    assert "hole_cards" not in hand["state"]


def test_player_view_only_returns_the_authenticated_seats_hole_cards():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]
    tokens = hand["seat_tokens"]

    view_zero = client.get(
        f"/hands/{hand_id}/view",
        headers={"X-Seat-Token": tokens["0"]},
    )
    view_one = client.get(
        f"/hands/{hand_id}/view",
        headers={"X-Seat-Token": tokens["1"]},
    )

    assert view_zero.status_code == 200
    assert view_one.status_code == 200
    assert len(view_zero.json()["hole_cards"]) == 2
    assert len(view_one.json()["hole_cards"]) == 2
    assert set(view_zero.json()["hole_cards"]).isdisjoint(
        view_one.json()["hole_cards"]
    )

    public_view = client.get(f"/hands/{hand_id}")
    assert "hole_cards" not in public_view.json()


def test_only_the_current_actor_can_submit_an_action():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]
    tokens = hand["seat_tokens"]
    actor = hand["state"]["actor_index"]
    other = 1 - actor

    rejected = client.post(
        f"/hands/{hand_id}/actions",
        headers={"X-Seat-Token": tokens[str(other)]},
        json={"action": "call"},
    )
    assert rejected.status_code == 409

    accepted = client.post(
        f"/hands/{hand_id}/actions",
        headers={"X-Seat-Token": tokens[str(actor)]},
        json={"action": "call"},
    )
    assert accepted.status_code == 200
    assert accepted.json()["player_index"] == actor


def test_two_player_preflop_actions_advance_to_flop():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]
    tokens = hand["seat_tokens"]

    actor = hand["state"]["actor_index"]
    first = client.post(
        f"/hands/{hand_id}/actions",
        headers={"X-Seat-Token": tokens[str(actor)]},
        json={"action": "call"},
    )
    assert first.status_code == 200

    next_actor = first.json()["actor_index"]
    second = client.post(
        f"/hands/{hand_id}/actions",
        headers={"X-Seat-Token": tokens[str(next_actor)]},
        json={"action": "check"},
    )

    assert second.status_code == 200
    assert len(second.json()["board"]) == 3


def test_illegal_raise_is_rejected_without_changing_hand_state():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]
    actor = hand["state"]["actor_index"]
    token = hand["seat_tokens"][str(actor)]

    before = client.get(f"/hands/{hand_id}").json()
    response = client.post(
        f"/hands/{hand_id}/actions",
        headers={"X-Seat-Token": token},
        json={"action": "raise_to", "amount": 100_000},
    )
    after = client.get(f"/hands/{hand_id}").json()

    assert response.status_code == 422
    assert after["stacks"] == before["stacks"]
    assert after["total_pot"] == before["total_pot"]


def test_missing_or_invalid_seat_token_is_rejected():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]

    missing = client.get(f"/hands/{hand_id}/view")
    invalid = client.get(
        f"/hands/{hand_id}/view",
        headers={"X-Seat-Token": "not-a-valid-token"},
    )

    assert missing.status_code == 401
    assert invalid.status_code == 401


def test_unknown_hand_returns_not_found():
    response = client.get("/hands/not-a-real-hand")

    assert response.status_code == 404



def test_local_vite_frontend_can_make_cors_preflight_request():
    response = client.options(
        "/hands",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
