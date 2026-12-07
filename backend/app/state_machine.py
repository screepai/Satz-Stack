"""Tiny, zero-dependency finite-state machine specification for Satz Stack backend lifecycles.

Design goals:
- UX: eliminates transition drift and silent illegal state corruption across endpoints and background tasks.
- DX: one declarative, immutable transition table per domain lifecycle; works even under ``python -O`` (unlike ``assert``).
- AX: every legal state and edge is inspectable in one frozen mapping without scanning 10 handlers.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping


class IllegalTransition(RuntimeError):
    """Raised when code attempts a state transition not declared in the machine's table."""

    def __init__(self, name: str, current: str, target: str):
        self.machine = name
        self.current = current
        self.target = target
        super().__init__(f"{name}: illegal transition {current!r} -> {target!r}")


@dataclass(frozen=True)
class StateMachine:
    name: str
    transitions: Mapping[str, frozenset[str]]

    @classmethod
    def define(cls, name: str, transitions: Mapping[str, Iterable[str]]) -> "StateMachine":
        known = set(transitions)
        frozen: dict[str, frozenset[str]] = {}
        for state, targets in transitions.items():
            target_set = frozenset(targets)
            unknown = target_set - known
            if unknown:
                raise ValueError(f"{name}: unknown target states from {state!r}: {sorted(unknown)}")
            frozen[state] = target_set
        return cls(name=name, transitions=frozen)

    @property
    def states(self) -> frozenset[str]:
        return frozenset(self.transitions)

    def can(self, current: str, target: str) -> bool:
        return current in self.transitions and target in self.transitions[current]

    def require_transition(self, current: str, target: str) -> str:
        """Validate ``current -> target`` and return ``target``, or raise ``IllegalTransition``."""
        if not self.can(current, target):
            raise IllegalTransition(self.name, current, target)
        return target

    def require_state(self, current: str, *allowed: str) -> str:
        """Ensure ``current`` is one of ``allowed``, or raise ``IllegalTransition``."""
        if current not in allowed:
            raise IllegalTransition(self.name, current, "|".join(allowed))
        return current
