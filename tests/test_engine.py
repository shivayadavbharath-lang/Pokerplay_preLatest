import pytest

from app.engine import create_holdem_state


def test_creates_two_player_holdem_state_with_requested_stacks():
    state = create_holdem_state(player_count=2, starting_stack=1_000)
    assert len(state.stacks) == 2
    assert tuple(state.stacks) == (1_000, 1_000)


def test_supports_ten_seat_holdem_table():
    state = create_holdem_state(player_count=10, starting_stack=2_000)
    assert len(state.stacks) == 10
    assert tuple(state.stacks) == (2_000,) * 10


@pytest.mark.parametrize("player_count", [1, 11, 0])
def test_rejects_player_counts_outside_supported_range(player_count):
    with pytest.raises(ValueError):
        create_holdem_state(player_count=player_count)
