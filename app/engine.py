"""PokerKit-backed poker state creation and action adapter.

PokerKit owns all betting, turn order, legal-action, pot and settlement rules.
This module only validates requests against PokerKit and translates UI actions.
"""

import warnings

from pokerkit import Automation, Mode, NoLimitTexasHoldem, PotLimitOmahaHoldem


MANUAL_DEALING_AUTOMATIONS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)

DEFAULT_AUTOMATIONS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.CARD_BURNING,
    Automation.HOLE_DEALING,
    Automation.BOARD_DEALING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)

class PotLimitOmahaFiveCardHoldem(PotLimitOmahaHoldem):
    """PLO5 using PokerKit's pot-limit Omaha rules and hand evaluator."""

    hole_dealing_count = 5


def _create_state(
    game_class,
    player_count: int,
    starting_stack: int,
    small_blind: int,
    big_blind: int,
    automations: tuple[Automation, ...],
):
    if not 2 <= player_count <= 10:
        raise ValueError("player_count must be between 2 and 10")
    if starting_stack <= 0:
        raise ValueError("starting_stack must be positive")
    if small_blind <= 0 or big_blind < small_blind:
        raise ValueError("blinds must be positive and big_blind >= small_blind")

    return game_class.create_state(
        automations,
        True,
        0,
        (small_blind, big_blind),
        big_blind,
        (starting_stack,) * player_count,
        player_count,
        mode=Mode.CASH_GAME,
    )


def create_holdem_state(
    player_count: int = 2,
    starting_stack: int = 1_000,
    small_blind: int = 5,
    big_blind: int = 10,
):
    """Create an automatically dealt No-Limit Texas Hold'em state.

    PokerKit automatically burns/deals hole cards and community cards.
    PokerKit remains responsible for the dealing and all game rules.
    """
    return _create_state(
        NoLimitTexasHoldem,
        player_count,
        starting_stack,
        small_blind,
        big_blind,
        DEFAULT_AUTOMATIONS,
    )


def create_manual_holdem_state(
    player_count: int = 2,
    starting_stack: int = 1_000,
    small_blind: int = 5,
    big_blind: int = 10,
):
    """Create a deterministic manual-dealing state for engine regression tests."""
    return _create_state(
        NoLimitTexasHoldem,
        player_count,
        starting_stack,
        small_blind,
        big_blind,
        MANUAL_DEALING_AUTOMATIONS,
    )


def create_omaha_state(
    variant: str = "PLO4",
    player_count: int = 2,
    starting_stack: int = 1_000,
    small_blind: int = 5,
    big_blind: int = 10,
):
    """Create an automatically dealt PokerKit pot-limit Omaha state."""
    game_class = {
        "PLO4": PotLimitOmahaHoldem,
        "PLO5": PotLimitOmahaFiveCardHoldem,
    }.get(variant)
    if game_class is None:
        raise ValueError("variant must be PLO4 or PLO5")
    return _create_state(
        game_class,
        player_count,
        starting_stack,
        small_blind,
        big_blind,
        DEFAULT_AUTOMATIONS,
    )


def create_manual_omaha_state(
    variant: str = "PLO4",
    player_count: int = 2,
    starting_stack: int = 1_000,
    small_blind: int = 5,
    big_blind: int = 10,
):
    """Create a manual-dealing Omaha state for deterministic regression tests."""
    game_class = {
        "PLO4": PotLimitOmahaHoldem,
        "PLO5": PotLimitOmahaFiveCardHoldem,
    }.get(variant)
    if game_class is None:
        raise ValueError("variant must be PLO4 or PLO5")
    return _create_state(
        game_class,
        player_count,
        starting_stack,
        small_blind,
        big_blind,
        MANUAL_DEALING_AUTOMATIONS,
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
    # PokerKit warns (but still returns True) when folding is possible but
    # there is no outstanding wager. That is an informational warning, not
    # an illegal state; suppress only this expected warning while reading UI.
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="There is no reason for this player to fold.",
            category=UserWarning,
        )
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
        "button_index": state.button_index,
        "stacks": list(state.stacks),
        "current_bet": max(state.bets, default=0),
        "actor_bet": state.bets[actor_index] if actor_index is not None else None,
        "to_call": state.checking_or_calling_amount if actor_index is not None else 0,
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



def get_player_hand_state(state, player_index: int) -> dict:
    """Return the public state plus only the requesting player's hole cards."""
    if not 0 <= player_index < len(state.hole_cards):
        raise ValueError("player_index is outside this hand")

    result = get_public_hand_state(state)
    result["player_index"] = player_index
    result["hole_cards"] = [str(card) for card in state.hole_cards[player_index]]
    return result
