"""Composition of four definite mechanics values into a SimpleProgram."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .core import alphabets, neighborhoods
from .core.spaces import Constant, Space


@dataclass(frozen=True)
class SimpleProgram:
    """A reusable set of dynamics independent of the initial State."""

    space: Space
    alphabet: object
    neighborhood: object
    rule: Callable[[tuple[object, ...]], object]

    def __post_init__(self) -> None:
        if not isinstance(self.space, Space):
            raise TypeError("SimpleProgram.space must be a Space")
        if isinstance(self.neighborhood, tuple):
            for offset in self.neighborhood:
                if not isinstance(offset, tuple) or len(offset) != self.space.ndim:
                    raise ValueError("Neighborhood offsets must match Space rank")
                neighborhoods._validate_dt(offset[0])
        else:
            neighborhoods.history_depth(self.neighborhood)
        if not callable(self.rule):
            raise TypeError("Rule must be callable")

        boundary = self.space.boundary
        if isinstance(boundary, Constant) and not alphabets.accepts(
            self.alphabet, boundary.value
        ):
            raise ValueError("constant boundary value is not admitted by Alphabet")

    @property
    def history(self) -> int:
        """The exact number of time slices needed to advance this program."""

        return neighborhoods.history_depth(self.neighborhood)


__all__ = ["SimpleProgram"]
