"""Advance immutable history windows and record finite Episodes."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import overload

import numpy as np

from ._numpy import (
    Backend,
    numpy_ineligibility_reason,
    rollout_numpy,
    step_numpy,
    validate_backend,
)
from .core import alphabets, neighborhoods, spaces
from .core.spaces import Space
from .core.states import (
    Coordinate,
    State,
    _cell_array,
    _frames,
    _is_int,
    _shift_window,
    _stack_arrays,
    _unwrap,
)
from .simpleprograms import SimpleProgram


@dataclass(frozen=True)
class Episode:
    """One SimpleProgram and the complete spacetime block of a finite run."""

    program: SimpleProgram
    data: State

    def __post_init__(self) -> None:
        if not isinstance(self.program, SimpleProgram):
            raise TypeError("Episode.program must be a SimpleProgram")
        if not isinstance(self.data, State):
            raise TypeError("Episode.data must be a State")

    @property
    def values(self) -> np.ndarray | Mapping[Coordinate, object]:
        return self.data.values

    @property
    def start_time(self) -> int:
        return self.data.start_time

    @property
    def time(self) -> int:
        return self.data.time

    @property
    def shape(self) -> tuple[int, ...]:
        return self.data.shape

    @property
    def relations(self) -> Mapping[str, object]:
        return self.data.relations

    def __len__(self) -> int:
        return len(self.data)

    @overload
    def __getitem__(self, key: slice) -> State: ...

    @overload
    def __getitem__(self, key: Coordinate) -> object: ...

    def __getitem__(self, key: Coordinate | slice) -> object:
        return self.data[key]

    def to_array(self) -> np.ndarray:
        """Return the complete read-only Cartesian timeline."""

        return self.data.as_array()


def _support(space: Space, state: State) -> set[Coordinate]:
    spatial = tuple(space.coordinates(state))
    if any(
        not isinstance(item, tuple) or len(item) != space.spatial_ndim
        for item in spatial
    ):
        raise ValueError("realized coordinates do not match Space axes")
    expected = set(spatial)
    if len(expected) != len(spatial):
        raise ValueError("Space produced duplicate realized coordinates")
    return expected


def validate_state(program: SimpleProgram, state: State) -> None:
    """Check the exact history, realized support and values required to step."""

    if not isinstance(program, SimpleProgram):
        raise TypeError("program must be a SimpleProgram")
    if not isinstance(state, State):
        raise TypeError("state must be a State")

    history = program.history
    if len(state) != history:
        raise ValueError(
            f"program requires exactly {history} history slice(s), got {len(state)}"
        )
    space = program.space
    if space.coordinates is spaces.box_coordinates and state.is_dense:
        array = state.as_array()
        if array.ndim != space.ndim:
            raise ValueError("dense State rank does not match Space axes")
        if not alphabets.accepts_array(program.alphabet, array):
            raise ValueError("State values outside Alphabet")
        return

    # State guarantees this support at every time. A custom enumerator must
    # agree on the entire window and on each slice viewed in isolation.
    expected = _support(space, state)
    actual = set(
        state.support if state.support is not None else spaces.box_coordinates(state)
    )
    if actual != expected:
        raise ValueError(
            "State must cover the complete realized Space support "
            f"(missing={len(expected - actual)}, extra={len(actual - expected)})"
        )
    if space.coordinates not in (spaces.box_coordinates, spaces.relation_coordinates):
        for i in range(len(state)):
            if _support(space, state[i : i + 1]) != expected:
                raise ValueError("Space support must be identical at every time")

    invalid = sum(
        not alphabets.accepts(program.alphabet, value)
        for value in state.as_mapping().values()
    )
    if invalid:
        raise ValueError(f"State values outside Alphabet at {invalid} coordinate(s)")


def _step_python(program: SimpleProgram, state: State) -> State:
    coordinates = tuple(program.space.coordinates(state))
    dense = program.space.coordinates is spaces.box_coordinates and state.is_dense
    cells: list[object] = []
    for spatial in coordinates:
        source = (state.time, *spatial)
        addresses = neighborhoods.resolve(program.neighborhood, source, state)
        observed = tuple(
            spaces.read(program.space, state, address) for address in addresses
        )
        value = program.rule(observed)
        if not alphabets.accepts(program.alphabet, value):
            raise ValueError(f"Rule output at {spatial!r} is outside Alphabet")
        cells.append(_unwrap(value))

    if dense:
        window = state.as_array()
        frame = _cell_array(cells, window.shape[1:], dtype=window.dtype)
        return State(
            state.start_time + 1,
            _shift_window(window, frame),
            relations=state.relations,
        )

    values = {
        (t, *point): state[(t, *point)]
        for t in state.times[1:]
        for point in coordinates
    }
    values.update(
        ((state.time + 1, *point), value) for point, value in zip(coordinates, cells)
    )
    return State(
        state.start_time + 1, values, state.support or coordinates, state.relations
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
    """Slide the program's history window forward by one time slice."""

    advance = _select_step(program, state, backend)
    return advance(program, state)


def _states(program: SimpleProgram, state: State, advance: _Step) -> Iterator[State]:
    while True:
        yield state
        state = advance(program, state)


def evolve(
    program: SimpleProgram, initial: State, *, backend: Backend = "auto"
) -> Iterator[State]:
    """Validate immediately, then yield the initial window and lazy successors."""

    advance = _select_step(program, initial, backend)
    return _states(program, initial, advance)


def rollout(
    program: SimpleProgram, initial: State, limit: int, *, backend: Backend = "auto"
) -> Episode:
    """Record the initial history followed by exactly limit new time slices."""

    if not _is_int(limit) or limit < 0:
        raise ValueError("rollout limit must be a nonnegative integer")
    advance = _select_step(program, initial, backend)
    if limit == 0:
        return Episode(program, initial)
    if advance is step_numpy:
        return rollout_numpy(program, initial, limit)

    state = initial
    if program.space.coordinates is spaces.box_coordinates and initial.is_dense:
        frames = _frames(initial.as_array())
        for _ in range(limit):
            state = advance(program, state)
            # Retain only the new frame, not its entire history window.
            frames.append(state.as_array()[-1, ...].copy())
        data = State(
            initial.start_time, _stack_arrays(frames), relations=initial.relations
        )
    else:
        values = dict(initial.as_mapping())
        for _ in range(limit):
            state = advance(program, state)
            assert state.support is not None
            for point in state.support:
                key = (state.time, *point)
                values[key] = state[key]
        data = State(initial.start_time, values, state.support, initial.relations)
    return Episode(program, data)


__all__ = ["Episode", "evolve", "rollout", "step", "validate_state"]
