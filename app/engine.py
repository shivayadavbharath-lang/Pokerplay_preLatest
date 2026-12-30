"""PokerKit-backed poker state creation.

PokerKit owns the game state and rules. This module only configures a
No-Limit Texas Hold'em hand; it does not implement betting rules itself.
"""

from pokerkit import Automation, Mode, NoLimitTexasHoldem


DEFAULT_AUTOMATIONS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)


def create_holdem_state(
    player_count: int = 2,
    starting_stack: int = 1_000,
    small_blind: int = 5,
    big_blind: int = 10,
):
    """Create a fresh No-Limit Texas Hold'em state using PokerKit."""
    if not 2 <= player_count <= 10:
        raise ValueError("player_count must be between 2 and 10")
    if starting_stack <= 0:
        raise ValueError("starting_stack must be positive")
    if small_blind <= 0 or big_blind < small_blind:
        raise ValueError("blinds must be positive and big_blind >= small_blind")

    return NoLimitTexasHoldem.create_state(
        DEFAULT_AUTOMATIONS,
        True,
        0,
        (small_blind, big_blind),
        big_blind,
        (starting_stack,) * player_count,
        player_count,
        mode=Mode.CASH_GAME,
    )
