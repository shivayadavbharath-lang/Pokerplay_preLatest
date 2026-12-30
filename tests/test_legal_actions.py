"""PokerKit legality and edge-case regression tests for NLHE."""

import pytest

from app.engine import create_holdem_state


def dealt_heads_up(starting_stack=1_000):
    state = create_holdem_state(player_count=2, starting_stack=starting_stack)
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")
    return state


def test_pokerkit_reports_available_actions_and_raise_bounds():
    state = dealt_heads_up()

    assert state.can_check_or_call()
    assert state.can_fold()
    assert state.can_complete_bet_or_raise_to()
    assert state.min_completion_betting_or_raising_to_amount is not None
    assert state.max_completion_betting_or_raising_to_amount is not None

    minimum = state.min_completion_betting_or_raising_to_amount
    maximum = state.max_completion_betting_or_raising_to_amount
    assert not state.can_complete_bet_or_raise_to(minimum - 1)
    assert not state.can_complete_bet_or_raise_to(maximum + 1)
    assert state.can_complete_bet_or_raise_to(minimum)
    assert state.can_complete_bet_or_raise_to(maximum)


def test_fold_ends_hand_and_awards_pot_without_showdown():
    state = dealt_heads_up()
    assert state.can_fold()

    state.fold()

    assert state.status is False
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == 2_000
    assert not state.can_fold()
    assert not state.can_check_or_call()
    assert not state.can_complete_bet_or_raise_to()


def test_call_then_check_advances_to_flop():
    state = dealt_heads_up()

    state.check_or_call()
    state.check_or_call()

    assert state.can_burn_card()
    state.burn_card("??")
    state.deal_board("2c3d4h")

    assert len(state.board_cards) == 3
    assert state.status is True


def test_duplicate_physical_card_is_rejected():
    state = create_holdem_state(player_count=2)
    state.deal_hole("AsAd")

    with pytest.raises(ValueError):
        state.deal_hole("AsKd")


@pytest.mark.parametrize("player_count", range(2, 11))
def test_supported_table_sizes_preserve_all_starting_chips(player_count):
    starting_stack = 500
    state = create_holdem_state(
        player_count=player_count,
        starting_stack=starting_stack,
    )

    assert len(state.stacks) == player_count
    assert sum(state.stacks) == (
        player_count * starting_stack - 5 - 10
    )


def test_showdown_awards_the_pot_to_the_best_hand():
    state = dealt_heads_up()

    # Pocket aces beat pocket kings on this fixed board.
    state.check_or_call()
    state.check_or_call()
    state.burn_card("??")
    state.deal_board("2c3d4h")
    state.check_or_call()
    state.check_or_call()
    state.burn_card("??")
    state.deal_board("5s")
    state.check_or_call()
    state.check_or_call()
    state.burn_card("??")
    state.deal_board("9c")
    state.check_or_call()
    state.check_or_call()

    assert state.status is False
    assert state.stacks == [1_010, 990]
    assert sum(state.stacks) == 2_000
    assert state.total_pot_amount == 0


def test_all_in_state_does_not_offer_further_betting_to_exhausted_player():
    state = create_holdem_state(
        player_count=2,
        starting_stack=100,
        small_blind=5,
        big_blind=10,
    )
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")

    state.complete_bet_or_raise_to(100)
    assert state.stacks[0] == 0
    assert state.can_check_or_call()

    state.check_or_call()
    assert state.total_pot_amount == 200
    assert sum(state.stacks) + state.total_pot_amount == 200
