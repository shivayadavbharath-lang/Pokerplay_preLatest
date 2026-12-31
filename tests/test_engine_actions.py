import warnings

import pytest

from app.engine import (
    apply_player_action,
    create_manual_holdem_state,
    get_player_hand_state,
    get_public_hand_state,
)


def _state_with_hole_cards():
    state = create_manual_holdem_state(player_count=2, starting_stack=1_000)
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")
    return state


def test_action_adapter_routes_raise_and_call_through_pokerkit():
    state = _state_with_hole_cards()
    before = sum(state.stacks) + state.total_pot_amount

    apply_player_action(state, "raise_to", 30)
    apply_player_action(state, "call")

    assert sum(state.stacks) + state.total_pot_amount == before
    assert state.total_pot_amount > 0


def test_action_adapter_routes_fold_through_pokerkit():
    state = _state_with_hole_cards()

    # Make the acting player face a bet so folding is a meaningful action.
    apply_player_action(state, "raise_to", 30)
    apply_player_action(state, "fold")

    assert state.status is False
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == 2_000


def test_action_adapter_rejects_illegal_raise_without_mutating_state():
    state = _state_with_hole_cards()
    stacks_before = tuple(state.stacks)
    pot_before = state.total_pot_amount

    with pytest.raises(ValueError, match="not legal"):
        apply_player_action(state, "raise_to", 10_000)

    assert tuple(state.stacks) == stacks_before
    assert state.total_pot_amount == pot_before


@pytest.mark.parametrize("action", ["all_in", "bet", "check_check"])
def test_action_adapter_rejects_unsupported_action(action):
    state = _state_with_hole_cards()

    with pytest.raises(ValueError, match="unsupported action"):
        apply_player_action(state, action)


def test_public_state_does_not_expose_private_hole_cards():
    state = _state_with_hole_cards()

    view = get_public_hand_state(state)

    assert view["actor_index"] is not None
    assert view["total_pot"] == state.total_pot_amount
    assert view["to_call"] == state.checking_or_calling_amount
    assert view["current_bet"] == max(state.bets)
    assert "hole_cards" not in view
    assert "As" not in str(view)
    assert "Kc" not in str(view)


def test_public_state_serializes_pokerkit_boards_as_card_strings():
    state = _state_with_hole_cards()

    view = get_public_hand_state(state)

    assert view["boards"] == [[]]
    assert view["board"] == []


def test_action_adapter_completes_preflop_through_river_checkdown():
    """The app action adapter drives every betting street through PokerKit."""
    state = _state_with_hole_cards()
    initial_chips = sum(state.stacks) + state.total_pot_amount

    # Pre-flop: complete the small blind and check the big blind.
    apply_player_action(state, "call")
    apply_player_action(state, "check")

    # Flop, turn, and river. PokerKit still owns dealing and street state;
    # the adapter translates each player decision into PokerKit operations.
    for cards in ("2c3d4h", "5s", "9c"):
        state.burn_card("??")
        state.deal_board(cards)
        apply_player_action(state, "check")
        apply_player_action(state, "check")

    assert state.status is False
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == initial_chips
    assert len(get_public_hand_state(state)["board"]) == 5



def test_player_view_includes_only_that_players_private_cards():
    state = _state_with_hole_cards()

    player_view = get_player_hand_state(state, 0)
    opponent_cards = [str(card) for card in state.hole_cards[1]]

    assert player_view["hole_cards"] == [
        str(card) for card in state.hole_cards[0]
    ]
    assert player_view["player_index"] == 0
    assert not set(opponent_cards).intersection(player_view["hole_cards"])
    assert "hole_cards" not in get_public_hand_state(state)


def test_player_view_rejects_invalid_player_index():
    state = _state_with_hole_cards()

    with pytest.raises(ValueError, match="outside this hand"):
        get_player_hand_state(state, 2)



def test_public_state_read_suppresses_only_pokerkit_no_reason_fold_warning():
    state = _state_with_hole_cards()
    apply_player_action(state, "call")

    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always")
        view = get_public_hand_state(state)

    assert view["actor_index"] is not None
    assert not any(
        "There is no reason for this player to fold." in str(item.message)
        for item in recorded
    )


def test_public_state_exposes_pokerkit_dealer_button_position():
    state = _state_with_hole_cards()

    view = get_public_hand_state(state)

    assert view["button_index"] == state.button_index
