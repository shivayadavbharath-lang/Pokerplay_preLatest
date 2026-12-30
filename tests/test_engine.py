import pytest

from app.engine import create_holdem_state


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
    state = create_holdem_state(player_count=2, starting_stack=1_000)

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
