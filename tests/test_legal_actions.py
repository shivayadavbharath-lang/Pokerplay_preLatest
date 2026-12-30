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


def test_duplicate_physical_card_deal_emits_pokerkit_warning():
    state = create_holdem_state(player_count=2)
    state.deal_hole("AsAd")

    # PokerKit warns for a manually dealt card that is no longer dealable;
    # manual dealing is not guaranteed to raise an exception.
    with pytest.warns(UserWarning, match="not recommended"):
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


def test_all_in_raise_and_call_conserve_chips():
    state = create_holdem_state(
        player_count=2,
        starting_stack=100,
        small_blind=5,
        big_blind=10,
    )
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")

    acting_player = state.actor_index
    maximum_raise_to = state.max_completion_betting_or_raising_to_amount
    assert maximum_raise_to is not None
    assert state.can_complete_bet_or_raise_to(maximum_raise_to)

    state.complete_bet_or_raise_to(maximum_raise_to)

    assert state.stacks[acting_player] == 0
    assert state.can_check_or_call()

    state.check_or_call()
    assert state.total_pot_amount == 200
    assert sum(state.stacks) + state.total_pot_amount == 200

def test_board_play_ties_split_the_pot_and_conserve_chips():
    """When the board is the best five-card hand, PokerKit splits the pot."""
    state = dealt_heads_up()

    state.check_or_call()
    state.check_or_call()
    state.burn_card("??")
    state.deal_board("AhKhQh")
    state.check_or_call()
    state.check_or_call()
    state.burn_card("??")
    state.deal_board("Jh")
    state.check_or_call()
    state.check_or_call()
    state.burn_card("??")
    state.deal_board("Th")
    state.check_or_call()
    state.check_or_call()

    assert state.status is False
    assert state.stacks == [1_000, 1_000]
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == 2_000


def test_three_way_side_pots_are_awarded_only_to_eligible_players():
    """A short-stack winner takes the main pot; a deeper stack wins the side pot."""
    from pokerkit import (
        Automation,
        Mode,
        NoLimitTexasHoldem,
    )

    state = NoLimitTexasHoldem.create_state(
        (
            Automation.ANTE_POSTING,
            Automation.BET_COLLECTION,
            Automation.BLIND_OR_STRADDLE_POSTING,
            Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
            Automation.HAND_KILLING,
            Automation.CHIPS_PUSHING,
            Automation.CHIPS_PULLING,
        ),
        True,
        0,
        (5, 10),
        10,
        (50, 100, 400),
        3,
        mode=Mode.CASH_GAME,
    )
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")
    state.deal_hole("QsQd")

    # The 200-chip player makes the largest wager; shorter stacks are all-in.
    state.complete_bet_or_raise_to(200)
    state.check_or_call()
    state.check_or_call()
    street_index = state.street_index
    while state.actor_index is not None and state.street_index == street_index:
        state.check_or_call()

    assert tuple(state.pot_amounts) == (150, 100)
    assert tuple(pot.player_indices for pot in state.pots) == ((0, 1, 2), (1, 2))

    # Run out a board where AA wins the main pot and KK wins the side pot.
    state.burn_card("??")
    state.deal_board("2c3d4h")
    state.burn_card("??")
    state.deal_board("5s")
    state.burn_card("??")
    state.deal_board("9c")

    assert state.status is False
    assert state.stacks == [150, 100, 300]
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == 550

