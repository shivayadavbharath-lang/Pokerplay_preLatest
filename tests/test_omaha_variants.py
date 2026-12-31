"""PokerKit Omaha regression coverage for four- and five-card variants.

PokerKit 0.7.9 ships PotLimitOmahaHoldem with four hole cards. PLO5 is
configured by specializing PokerKit's Omaha game class; the betting and
Omaha hand evaluator remain PokerKit's.
"""

import pytest

from pokerkit import (
    Automation,
    OmahaHoldemHand,
    PotLimitOmahaHoldem,
)

MANUAL_OMAHA_AUTOMATIONS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)


class PotLimitOmahaFiveCardHoldem(PotLimitOmahaHoldem):
    """PLO5 configuration using PokerKit's Omaha implementation."""

    hole_dealing_count = 5


@pytest.mark.parametrize(
    ("game_class", "hole_cards"),
    [
        (PotLimitOmahaHoldem, "AsKsQsJs"),
        (PotLimitOmahaFiveCardHoldem, "AsKsQsJsTs"),
    ],
    ids=("plo4", "plo5"),
)
def test_omaha_variant_deals_configured_number_of_hole_cards(game_class, hole_cards):
    state = game_class.create_state(
        MANUAL_OMAHA_AUTOMATIONS,
        True,
        0,
        (1, 2),
        2,
        1_000,
        2,
    )

    state.deal_hole(hole_cards)

    assert len(state.operations[-1].cards) == game_class.hole_dealing_count
    assert state.total_pot_amount == 3
    assert sum(state.stacks) + state.total_pot_amount == 2_000


@pytest.mark.parametrize(
    ("game_class", "hole_cards"),
    [
        (PotLimitOmahaHoldem, ("AsKsQsJs", "AhKhQhJh")),
        (PotLimitOmahaFiveCardHoldem, ("AsKsQsJsTs", "AhKhQhJhTh")),
    ],
    ids=("plo4", "plo5"),
)
def test_omaha_variants_enforce_pot_limit_using_pokerkit(game_class, hole_cards):
    # PokerKit's own PLO regression vector uses a 3-chip opening pot and
    # verifies the maximum pot-limit raise-to amount is 7.
    state = game_class.create_state(
        tuple(Automation),
        True,
        0,
        (1, 2),
        2,
        1_000,
        4,
    )

    assert state.total_pot_amount == 3
    assert state.can_complete_bet_or_raise_to(7)
    state.complete_bet_or_raise_to(7)
    assert state.total_pot_amount == 10
    assert not state.can_complete_bet_or_raise_to(1_000)
    assert sum(state.stacks) + state.total_pot_amount == 4_000

@pytest.mark.parametrize(
    ("game_class", "hole_cards"),
    [
        (PotLimitOmahaHoldem, "6c7c8c9c"),
        (PotLimitOmahaFiveCardHoldem, "6c7c8c9c2d"),
    ],
    ids=("plo4", "plo5"),
)
def test_omaha_evaluator_uses_exactly_two_hole_and_three_board_cards(
    game_class, hole_cards
):
    # PokerKit's published OmahaHoldemHand.from_game example: the evaluator
    # must select two private cards and three community cards, not Texas
    # Hold'em's best five from all available cards.
    hand = OmahaHoldemHand.from_game(hole_cards, "8s9sTc")

    assert hand == OmahaHoldemHand("6c7c8s9sTc")
    assert game_class.hole_dealing_count in (4, 5)



@pytest.mark.parametrize(
    ("game_class", "player_one_hole", "player_two_hole"),
    [
        (PotLimitOmahaHoldem, "AsAdKcKd", "QhQdJcJh"),
        (PotLimitOmahaFiveCardHoldem, "AsAdKcKdQs", "QhQdJcJhTs"),
    ],
    ids=("plo4-full-showdown", "plo5-full-showdown"),
)
def test_plo4_and_plo5_game_states_evaluate_and_settle_showdown(
    game_class, player_one_hole, player_two_hole
):
    """Verify the actual PokerKit game state evaluates PLO4 and PLO5 hands."""
    state = game_class.create_state(
        MANUAL_OMAHA_AUTOMATIONS,
        True,
        0,
        (1, 2),
        2,
        1_000,
        2,
    )
    # PokerKit determines the first dealee from button position; do not
    # assume player index 0 receives the first dealt hand.
    player_one_index = state.hole_dealee_index
    state.deal_hole(player_one_hole)
    player_two_index = state.hole_dealee_index
    state.deal_hole(player_two_hole)

    # Complete pre-flop and all three post-flop betting rounds.
    state.check_or_call()
    state.check_or_call()
    for cards in ("2c4d6h", "8s", "Tc"):
        state.burn_card("??")
        state.deal_board(cards)
        state.check_or_call()
        state.check_or_call()

    assert state.status is False
    assert state.stacks[player_one_index] > state.stacks[player_two_index]
    assert sum(state.stacks) == 2_000
    assert state.total_pot_amount == 0
