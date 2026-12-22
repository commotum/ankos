"""Construct complete immutable States and record finite Episodes."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from itertools import islice

import numpy as np

from ._numpy import (
    Backend,
    numpy_ineligibility_reason,
    rollout_numpy,
    step_numpy,
    validate_backend,
)
from .core import alphabets, neighborhoods, spaces
from .core.states import Coordinate, State, _cell_array, _unwrap
from .simpleprograms import SimpleProgram


def _shared_buffer(states: tuple[State, ...]) -> np.ndarray | None:
    """Recognize a complete, ordered sequence of slices of one time buffer."""

    first = states[0].values
    if not isinstance(first, np.ndarray) or not isinstance(first.base, np.ndarray):
        return None
    base = first.base
    if (
        base.flags.writeable
        or not base.flags.c_contiguous
        or base.shape != (len(states), *first.shape)
    ):
        return None
    start = base.ctypes.data
    for i, state in enumerate(states):
        view = state.values
        if (
            not isinstance(view, np.ndarray)
            or view.base is not base
            or view.dtype != base.dtype
            or view.shape != first.shape
            or view.strides != base.strides[1:]
            or view.ctypes.data != start + i * base.strides[0]
        ):
            return None
    return base


@dataclass(frozen=True)
class Episode:
    """One SimpleProgram and the consecutive States produced by its rollout."""

    program: SimpleProgram
    states: tuple[State, ...]
    _buffer: np.ndarray | None = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.program, SimpleProgram):
            raise TypeError("Episode.program must be a SimpleProgram")
        if not isinstance(self.states, tuple) or not all(
            isinstance(state, State) for state in self.states
        ):
            raise TypeError("Episode.states must be a tuple of States")
        if not self.states:
            raise ValueError("Episode must contain at least its initial State")
        if any(
            later.time != earlier.time + 1
            for earlier, later in zip(self.states, self.states[1:])
        ):
            raise ValueError("Episode States must have consecutive explicit times")
        object.__setattr__(self, "_buffer", _shared_buffer(self.states))

    def __reduce__(self) -> tuple[type[Episode], tuple[object, ...]]:
        # Recompute the view relationship instead of serializing a second array.
        return Episode, (self.program, self.states)

    def to_array(self) -> np.ndarray:
        """Stack the spatial slices along a leading time axis."""

        if self._buffer is not None:
            return self._buffer
        array = np.stack([state.as_array() for state in self.states])
        array.setflags(write=False)
        return array


def validate_state(program: SimpleProgram, state: State) -> None:
    """Require exactly the realized support and values admitted by a program."""

    if not isinstance(program, SimpleProgram):
        raise TypeError("program must be a SimpleProgram")
    if not isinstance(state, State):
        raise TypeError("state must be a State")

    spatial_rank = len(program.space.axes) - 1
    if program.space.coordinates is spaces.box_coordinates and state.is_dense:
        array = state.as_array()
        if array.ndim != spatial_rank:
            raise ValueError("dense State rank does not match Space axes")
        if state.shape != array.shape:
            raise ValueError("dense State shape must match values.shape")
        if not alphabets.accepts_array(program.alphabet, array):
            raise ValueError("State values outside Alphabet")
        return

    spatial = tuple(program.space.coordinates(state))
    if any(
        not isinstance(item, tuple) or len(item) != spatial_rank for item in spatial
    ):
        raise ValueError("realized coordinates do not match Space axes")
    expected = set(spatial)
    if len(expected) != len(spatial):
        raise ValueError("Space produced duplicate realized coordinates")
    mapping = state.as_mapping()
    actual = set(mapping)
    if actual != expected:
        missing = len(expected - actual)
        extra = len(actual - expected)
        raise ValueError(
            "State must cover the complete realized Space support "
            f"(missing={missing}, extra={extra})"
        )
    invalid = sum(
        not alphabets.accepts(program.alphabet, value) for value in mapping.values()
    )
    if invalid:
        raise ValueError(f"State values outside Alphabet at {invalid} coordinate(s)")


def _step_python(program: SimpleProgram, state: State) -> State:
    coordinates = tuple(program.space.coordinates(state))
    dense = program.space.coordinates is spaces.box_coordinates and state.is_dense
    cells: list[object] = []
    for spatial in coordinates:
        addresses = neighborhoods.resolve(program.neighborhood, spatial, state)
        observed = tuple(
            spaces.read(program.space, state, address) for address in addresses
        )
        value = program.rule(observed)
        if not alphabets.accepts(program.alphabet, value):
            raise ValueError(f"Rule output at {spatial!r} is outside Alphabet")
        cells.append(_unwrap(value) if dense else value)

    values: np.ndarray | Mapping[Coordinate, object]
    if dense:
        array = state.as_array()
        values = _cell_array(cells, array.shape, dtype=array.dtype)
    else:
        values = dict(zip(coordinates, cells))
    return State(
        time=state.time + 1,
        shape=state.shape,
        values=values,
        relations=state.relations,
    )


_Step = Callable[[SimpleProgram, State], State]


def _select_step(program: SimpleProgram, state: State, backend: Backend) -> _Step:
    validate_backend(backend)
    validate_state(program, state)
    if backend != "python":
        reason = numpy_ineligibility_reason(program, state)
        if reason is None:
            return step_numpy
        if backend == "numpy":
            raise ValueError(f"Cannot use numpy backend because {reason}")
    return _step_python


def step(program: SimpleProgram, state: State, *, backend: Backend = "auto") -> State:
    """Construct one complete new State without altering the source State."""

    advance = _select_step(program, state, backend)
    return advance(program, state)


def _states(program: SimpleProgram, state: State, advance: _Step) -> Iterator[State]:
    while True:
        yield state
        state = advance(program, state)


def evolve(
    program: SimpleProgram, initial: State, *, backend: Backend = "auto"
) -> Iterator[State]:
    """Validate immediately, then yield the initial State and lazy successors."""

    advance = _select_step(program, initial, backend)
    return _states(program, initial, advance)


def rollout(
    program: SimpleProgram, initial: State, limit: int, *, backend: Backend = "auto"
) -> Episode:
    """Return the initial State followed by exactly ``limit`` complete successors."""

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise ValueError("rollout limit must be a nonnegative integer")
    advance = _select_step(program, initial, backend)
    if advance is step_numpy:
        return rollout_numpy(program, initial, limit)
    states = tuple(islice(_states(program, initial, advance), limit + 1))
    return Episode(program=program, states=states)


__all__ = ["Episode", "evolve", "rollout", "step", "validate_state"]
