"""Regression checks based on PokerKit 0.7.9's published WSOP rule tests.

These tests exercise PokerKit directly so application code cannot mask engine
behavior. PokerKit remains the sole authority for betting and pot settlement.
"""

from copy import deepcopy

from pokerkit import Automation, NoLimitTexasHoldem, PotLimitOmahaHoldem


MANUAL_DEALING_AUTOMATIONS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)


def burn_and_deal_board(state, cards):
    state.burn_card("??")
    state.deal_board(cards)


def check_or_call_street(state):
    street_index = state.street_index
    while state.actor_index is not None and state.street_index == street_index:
        state.check_or_call()


def pushed_amounts(state):
    from pokerkit import ChipsPushing

    return [
        operation.amounts
        for operation in state.operations
        if isinstance(operation, ChipsPushing)
    ]


def test_unequal_all_ins_create_correct_main_and_side_pot_eligibility():
    """PokerKit's published multiway all-in vector: three distinct pot layers."""
    state = NoLimitTexasHoldem.create_state(
        MANUAL_DEALING_AUTOMATIONS,
        True,
        0,
        (1, 2),
        2,
        (200, 300, 100, 1000),
        4,
    )
    for cards in ("AsAh", "3c4d", "9c9d", "QsQh"):
        state.deal_hole(cards)

    state.complete_bet_or_raise_to(100)
    state.complete_bet_or_raise_to(1000)
    state.check_or_call()
    state.check_or_call()

    pots = tuple(state.pots)
    assert tuple((pot.amount, pot.player_indices) for pot in pots) == (
        (400, (0, 1, 2, 3)),
        (300, (0, 1, 3)),
        (200, (1, 3)),
    )

    burn_and_deal_board(state, "2c7d9h")
    burn_and_deal_board(state, "Js")
    burn_and_deal_board(state, "Kc")

    assert pushed_amounts(state) == [
        (0, 0, 400, 0),
        (300, 0, 0, 0),
        (0, 0, 0, 200),
    ]
    assert state.stacks == [300, 0, 400, 900]
    assert sum(state.stacks) == 1_600


def test_short_all_in_raise_does_not_reopen_action_for_player_who_already_acted():
    """2024 WSOP Rule 96: a short all-in raise does not reopen betting."""
    state = NoLimitTexasHoldem.create_state(
        tuple(Automation),
        True,
        0,
        (100, 200),
        200,
        (650, 20_000, 20_000),
        3,
    )

    state.complete_bet_or_raise_to(600)
    state.complete_bet_or_raise_to(650)
    state.check_or_call()

    assert not state.can_complete_bet_or_raise_to()


def test_two_consecutive_short_all_ins_can_reopen_betting_under_rule_96a():
    """PokerKit's published Rule 96a exception regression vector."""
    state = NoLimitTexasHoldem.create_state(
        tuple(Automation),
        True,
        1,
        0,
        1,
        (20_001, 20_001, 20_001, 1_301, 1_701),
        5,
    )

    state.complete_bet_or_raise_to(500)
    state.complete_bet_or_raise_to(1000)
    state.check_or_call()
    state.complete_bet_or_raise_to(1300)
    state.complete_bet_or_raise_to(1700)

    hypothetical_state = deepcopy(state)
    hypothetical_state.check_or_call()
    assert hypothetical_state.can_complete_bet_or_raise_to()
    assert hypothetical_state.min_completion_betting_or_raising_to_amount == 2200
    assert hypothetical_state.max_completion_betting_or_raising_to_amount == 20_000


def test_odd_chip_in_button_game_goes_to_first_player_left_of_button():
    """Integer chip division awards the odd chip by button-game position."""
    state = NoLimitTexasHoldem.create_state(
        MANUAL_DEALING_AUTOMATIONS,
        True,
        0,
        (1, 2),
        2,
        200,
        4,
    )
    for cards in ("5h6h", "2c2d", "Th3c", "Td4c"):
        state.deal_hole(cards)

    state.check_or_call()
    state.check_or_call()
    state.fold()
    state.check_or_call()
    burn_and_deal_board(state, "AsKsQd")
    check_or_call_street(state)
    burn_and_deal_board(state, "Jc")
    check_or_call_street(state)
    burn_and_deal_board(state, "2h")
    check_or_call_street(state)

    assert state.stacks == [199, 198, 202, 201]
    assert sum(state.stacks) == 800


def test_pot_limit_omaha_raise_cap_is_enforced_by_pokerkit():
    """The same PokerKit legal-action API enforces PLO pot-limit sizing."""
    state = PotLimitOmahaHoldem.create_state(
        tuple(Automation),
        True,
        0,
        (1, 2),
        2,
        1000,
        4,
    )

    assert state.total_pot_amount == 3
    assert state.can_complete_bet_or_raise_to(7)
    state.complete_bet_or_raise_to(7)
    assert state.total_pot_amount == 10
    assert not state.can_complete_bet_or_raise_to(1000)
