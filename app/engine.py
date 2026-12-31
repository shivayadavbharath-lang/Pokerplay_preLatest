"""PokerKit-backed poker state creation and action adapter.

PokerKit owns all betting, turn order, legal-action, pot and settlement rules.
This module only validates requests against PokerKit and translates UI actions.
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


def apply_player_action(state, action: str, amount: int | None = None) -> None:
    """Apply one player action through PokerKit's public state operations.

    For raise_to, amount is the total target contribution for the current
    betting round, matching PokerKit's complete_bet_or_raise_to API.
    """
    if action == "fold":
        if amount is not None:
            raise ValueError("fold does not accept an amount")
        if not state.can_fold():
            raise ValueError("fold is not legal in the current PokerKit state")
        state.fold()
        return

    if action in ("check", "call"):
        if amount is not None:
            raise ValueError("check/call does not accept an amount")
        if not state.can_check_or_call():
            raise ValueError("check/call is not legal in the current PokerKit state")
        state.check_or_call()
        return

    if action == "raise_to":
        if amount is None or amount <= 0:
            raise ValueError("raise_to requires a positive target amount")
        if not state.can_complete_bet_or_raise_to(amount):
            raise ValueError("raise_to amount is not legal in the current PokerKit state")
        state.complete_bet_or_raise_to(amount)
        return

    raise ValueError("unsupported action; use fold, check, call, or raise_to")


def get_public_hand_state(state) -> dict:
    """Return public table state without exposing any player's private cards."""
    actor_index = state.actor_index
    can_check_or_call = state.can_check_or_call()
    can_fold = state.can_fold()
    can_raise = state.can_complete_bet_or_raise_to()

    runout_count = max((len(slot) for slot in state.board_cards), default=1)
    boards = [
        [str(slot[runout_index]) for slot in state.board_cards if len(slot) > runout_index]
        for runout_index in range(runout_count)
    ]

    result = {
        "status": "active" if state.status else "complete",
        "actor_index": actor_index,
        "stacks": list(state.stacks),
        "boards": boards,
        "board": boards[0],
        "pot_amounts": list(state.pot_amounts),
        "total_pot": state.total_pot_amount,
        "legal_actions": {
            "fold": can_fold,
            "check_or_call": can_check_or_call,
            "raise_to": can_raise,
        },
    }
    if can_raise:
        result["raise_to"] = {
            "minimum": state.min_completion_betting_or_raising_to_amount,
            "maximum": state.max_completion_betting_or_raising_to_amount,
        }
    return result
