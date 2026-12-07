import pytest

from app.state_machine import IllegalTransition, StateMachine


def test_state_machine_enforces_declared_edges():
    fsm = StateMachine.define("order", {
        "draft": ("open", "cancelled"),
        "open": ("closed",),
        "closed": (),
        "cancelled": (),
    })
    assert fsm.states == frozenset({"draft", "open", "closed", "cancelled"})
    assert fsm.can("draft", "open")
    assert not fsm.can("closed", "open")
    assert fsm.require_transition("draft", "open") == "open"
    assert fsm.require_state("open", "open", "closed") == "open"

    with pytest.raises(IllegalTransition, match="order: illegal transition 'closed' -> 'open'"):
        fsm.require_transition("closed", "open")
    with pytest.raises(IllegalTransition):
        fsm.require_state("cancelled", "open")


def test_state_machine_rejects_unknown_targets_at_definition_time():
    with pytest.raises(ValueError, match="unknown target states"):
        StateMachine.define("broken", {"idle": ("ghost",)})
