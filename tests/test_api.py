import pytest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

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


def test_active_table_discovery_lists_open_seats_without_private_cards():
    first = client.post(
        "/hands",
        json={"variant": "PLO4", "player_count": 2, "table_capacity": 9},
    ).json()
    second = client.post(
        "/hands",
        json={"variant": "PLO5", "player_count": 2, "table_capacity": 10},
    ).json()

    response = client.get("/tables")

    assert response.status_code == 200
    tables = response.json()["tables"]
    by_id = {table["table_id"]: table for table in tables}
    assert first["hand_id"] in by_id
    assert second["hand_id"] in by_id
    assert by_id[first["hand_id"]]["variant"] == "PLO4"
    assert by_id[first["hand_id"]]["minimum_buy_in"] == 100
    assert by_id[first["hand_id"]]["players_seated"] == 2
    assert by_id[first["hand_id"]]["available_seats"] == list(range(2, 9))
    assert by_id[second["hand_id"]]["table_capacity"] == 10
    assert "hole_cards" not in by_id[first["hand_id"]]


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



def test_sit_request_adds_player_to_waiting_list_with_declared_buy_in():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]

    response = client.post(
        f"/hands/{hand_id}/sit",
        json={"seat_index": 3, "player_name": "New Player", "buy_in": 100},
    )

    assert response.status_code == 200
    request = response.json()
    assert request["seat_index"] == 3
    assert request["player_name"] == "New Player"
    assert request["status"] == "waiting_for_next_hand"
    assert request["buy_in"] == 100
    assert request["request_token"]

    table = client.get(f"/hands/{hand_id}/table").json()
    assert table["table_capacity"] == 9
    assert table["waiting_list"] == [
        {
            "seat_index": 3,
            "player_name": "New Player",
            "status": "waiting_for_next_hand",
            "buy_in": 100,
        }
    ]
    assert "request_token" not in table["waiting_list"][0]


def test_sit_request_rejects_occupied_or_already_requested_seats():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]

    occupied = client.post(
        f"/hands/{hand_id}/sit",
        json={"seat_index": 0, "buy_in": 100},
    )
    first_request = client.post(
        f"/hands/{hand_id}/sit",
        json={"seat_index": 4, "buy_in": 100},
    )
    duplicate = client.post(
        f"/hands/{hand_id}/sit",
        json={"seat_index": 4, "buy_in": 100},
    )

    assert occupied.status_code == 409
    assert first_request.status_code == 200
    assert duplicate.status_code == 409


def test_seat_request_rejects_buy_in_below_owner_minimum():
    hand = client.post("/hands", json={"player_count": 2, "minimum_buy_in": 300}).json()
    rejected = client.post(f"/hands/{hand['hand_id']}/sit", json={"seat_index": 2, "player_name": "Player", "buy_in": 299})
    accepted = client.post(f"/hands/{hand['hand_id']}/sit", json={"seat_index": 2, "player_name": "Player", "buy_in": 300})
    assert rejected.status_code == 422
    assert "minimum buy-in" in rejected.json()["detail"]
    assert accepted.status_code == 200
    assert accepted.json()["buy_in"] == 300


def test_table_capacity_can_change_from_nine_to_ten():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]

    response = client.post(
        f"/hands/{hand_id}/capacity",
        json={"table_capacity": 10},
    )
    sit = client.post(
        f"/hands/{hand_id}/sit",
        json={"seat_index": 9, "buy_in": 100},
    )
    table = client.get(f"/hands/{hand_id}/table").json()

    assert response.status_code == 200
    assert response.json()["table_capacity"] == 10
    assert sit.status_code == 200
    assert table["table_capacity"] == 10
    assert table["waiting_list"][0]["seat_index"] == 9


def test_table_capacity_cannot_drop_below_active_players_or_waiting_seats():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]

    too_small_for_active = client.post(
        f"/hands/{hand_id}/capacity",
        json={"table_capacity": 1},
    )
    client.post(
        f"/hands/{hand_id}/sit",
        json={"seat_index": 8, "buy_in": 100},
    )
    too_small_for_waiting = client.post(
        f"/hands/{hand_id}/capacity",
        json={"table_capacity": 8},
    )

    assert too_small_for_active.status_code == 422
    assert too_small_for_waiting.status_code == 422



def test_table_chat_broadcasts_messages_between_authenticated_seats():
    hand = create_two_player_hand()
    hand_id = hand["hand_id"]
    tokens = hand["seat_tokens"]

    with client.websocket_connect(
        f"/hands/{hand_id}/chat?seat_token={tokens['0']}"
    ) as seat_zero:
        with client.websocket_connect(
            f"/hands/{hand_id}/chat?seat_token={tokens['1']}"
        ) as seat_one:
            seat_zero.send_json({"text": "Good luck"})
            from_sender = seat_zero.receive_json()
            from_other_player = seat_one.receive_json()

    assert from_sender == {
        "type": "chat",
        "seat": 0,
        "text": "Good luck",
    }
    assert from_other_player == from_sender


def test_table_chat_rejects_invalid_seat_token():
    hand = create_two_player_hand()

    with pytest.raises(WebSocketDisconnect) as disconnected:
        with client.websocket_connect(
            f"/hands/{hand['hand_id']}/chat?seat_token=invalid"
        ):
            pass

    assert disconnected.value.code == 4401


def test_table_chat_limits_message_length():
    hand = create_two_player_hand()
    token = hand["seat_tokens"]["0"]

    with client.websocket_connect(
        f"/hands/{hand['hand_id']}/chat?seat_token={token}"
    ) as socket:
        socket.send_json({"text": "x" * 121})
        response = socket.receive_json()

    assert response["type"] == "error"
    assert "120 characters" in response["detail"]



@pytest.mark.parametrize(
    ("variant", "hole_card_count"),
    [("PLO4", 4), ("PLO5", 5)],
)
def test_hand_api_creates_automatic_omaha_variants(variant, hole_card_count):
    response = client.post(
        "/hands",
        json={
            "variant": variant,
            "player_count": 2,
            "starting_stack": 1_000,
            "small_blind": 5,
            "big_blind": 10,
            "table_capacity": 9,
        },
    )

    assert response.status_code == 200
    hand = response.json()
    actor = hand["state"]["actor_index"]
    token = hand["seat_tokens"][str(actor)]
    view = client.get(
        f"/hands/{hand['hand_id']}/view",
        headers={"X-Seat-Token": token},
    )

    assert hand["variant"] == variant
    assert view.status_code == 200
    assert len(view.json()["hole_cards"]) == hole_card_count


def test_hand_api_rejects_unsupported_game_variant():
    response = client.post("/hands", json={"variant": "OMAHA"})
    assert response.status_code == 422
