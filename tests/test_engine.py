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
