import pytest

from app.engine import create_holdem_state, create_manual_holdem_state


def test_creates_two_player_holdem_state_and_posts_blinds():
    state = create_holdem_state(player_count=2, starting_stack=1_000)
    assert len(state.stacks) == 2
    # PokerKit's automatic setup posts the small and big blinds.
    assert sum(state.stacks) == 2_000 - 5 - 10


def test_supports_ten_seat_holdem_table_and_posts_blinds():
    state = create_holdem_state(player_count=10, starting_stack=2_000)
    assert len(state.stacks) == 10
    assert sum(state.stacks) == 10 * 2_000 - 5 - 10


@pytest.mark.parametrize("player_count", [1, 11, 0])
def test_rejects_player_counts_outside_supported_range(player_count):
    with pytest.raises(ValueError):
        create_holdem_state(player_count=player_count)


@pytest.mark.parametrize(
    ("starting_stack", "small_blind", "big_blind"),
    [(0, 5, 10), (100, 0, 10), (100, 10, 5)],
)
def test_rejects_invalid_stack_or_blind_configuration(
    starting_stack, small_blind, big_blind
):
    with pytest.raises(ValueError):
        create_holdem_state(
            starting_stack=starting_stack,
            small_blind=small_blind,
            big_blind=big_blind,
        )


def test_two_player_hand_completes_all_streets_and_settles_chips():
    """Exercise a deterministic check-through hand using PokerKit operations."""
    state = create_manual_holdem_state(player_count=2, starting_stack=1_000)

    state.deal_hole("AsAd")
    state.deal_hole("KcKd")

    # Pre-flop: the small blind completes and the big blind checks.
    state.check_or_call()
    state.check_or_call()

    # PokerKit controls action order and betting-round transitions.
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

    # Configured PokerKit automations handle showdown and chip settlement.
    assert len(state.board_cards) == 5
    assert sum(state.stacks) == 2_000
    assert state.total_pot_amount == 0


def test_raise_reraise_call_then_fold_settles_hand():
    """PokerKit validates raise sizing, calls, fold, and automatic settlement."""
    state = create_manual_holdem_state(player_count=2, starting_stack=1_000)
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")

    state.complete_bet_or_raise_to(30)
    state.complete_bet_or_raise_to(90)
    state.check_or_call()

    state.burn_card("??")
    state.deal_board("2c3d4h")
    state.complete_bet_or_raise_to(30)
    state.fold()

    assert state.status is False
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == 2_000


def test_all_in_call_keeps_chip_conservation():
    """Both players can commit their full stacks and PokerKit settles the pot."""
    state = create_manual_holdem_state(
        player_count=2,
        starting_stack=100,
        small_blind=5,
        big_blind=10,
    )
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")

    state.complete_bet_or_raise_to(100)
    state.check_or_call()

    assert state.total_pot_amount == 200
    assert sum(state.stacks) + state.total_pot_amount == 200


def test_three_player_all_in_creates_main_and_side_pots():
    """Unequal all-in stacks produce PokerKit main and side pots."""
    state = create_holdem_state(
        player_count=3,
        starting_stack=100,
        small_blind=5,
        big_blind=10,
    )
    # Recreate with unequal stacks while keeping PokerKit as the rules engine.
    from pokerkit import Automation, Mode, NoLimitTexasHoldem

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
        (50, 100, 200),
        3,
        mode=Mode.CASH_GAME,
    )
    state.deal_hole("AsAd")
    state.deal_hole("KcKd")
    state.deal_hole("QsQd")

    state.complete_bet_or_raise_to(200)
    state.check_or_call()
    state.check_or_call()

    pot_amounts = tuple(state.pot_amounts)
    assert pot_amounts == (150, 100)
    assert tuple(pot.player_indices for pot in state.pots) == ((0, 1, 2), (1, 2))
    assert sum(state.stacks) + sum(pot_amounts) == 350



def test_default_state_automatically_deals_and_runs_out_community_cards():
    """Production state uses PokerKit automation for dealing and all streets."""
    from app.engine import get_public_hand_state

    state = create_holdem_state(player_count=2, starting_stack=1_000)

    assert [len(cards) for cards in state.hole_cards] == [2, 2]
    assert get_public_hand_state(state)["board"] == []

    # Pre-flop call/check automatically starts the flop.
    state.check_or_call()
    state.check_or_call()
    assert len(state.board_cards) == 3

    # PokerKit automatically burns/deals the turn and river after each round.
    for expected_count in (4, 5):
        state.check_or_call()
        state.check_or_call()
        assert len(state.board_cards) == expected_count

    # Complete the river betting round after the fifth community card.
    state.check_or_call()
    state.check_or_call()

    assert state.status is False
    assert state.total_pot_amount == 0
    assert sum(state.stacks) == 2_000
