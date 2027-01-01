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
    _freeze,
    _is_int,
    _shift_window,
    _spatial_box_shape,
    _stack_arrays,
)
from .simpleprograms import SimpleProgram
from .utils import selector


@dataclass(frozen=True)
class Episode:
    """One SimpleProgram and the complete spacetime block of a finite run."""

    program: SimpleProgram
    data: State

    __hash__ = None  # type: ignore[assignment]
    __iter__ = None
    __reversed__ = None

    def __post_init__(self) -> None:
        if not isinstance(self.program, SimpleProgram):
            raise TypeError("Episode.program must be a SimpleProgram")
        if not isinstance(self.data, State):
            raise TypeError("Episode.data must be a State")
        if len(self.data) < self.program.history:
            raise ValueError(
                f"Episode requires at least {self.program.history} history slice(s)"
            )
        _validate_compatibility(self.program, self.data)

    @classmethod
    def _from_trusted(cls, program: SimpleProgram, data: State) -> Episode:
        """Rollouts already checked the initial window and every new cell."""

        episode = object.__new__(cls)
        object.__setattr__(episode, "program", program)
        object.__setattr__(episode, "data", data)
        return episode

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
    def times(self) -> range:
        return self.data.times

    @property
    def shape(self) -> tuple[int, ...]:
        return self.data.shape

    @property
    def is_dense(self) -> bool:
        return self.data.is_dense

    @property
    def support(self) -> tuple[Coordinate, ...] | None:
        return self.data.support

    @property
    def relations(self) -> Mapping[str, object]:
        return self.data.relations

    def __len__(self) -> int:
        return len(self.data)

    def __contains__(self, coordinate: object) -> bool:
        return coordinate in self.data

    @overload
    def __getitem__(self, key: slice) -> State: ...

    @overload
    def __getitem__(self, key: Coordinate) -> object: ...

    def __getitem__(self, key: Coordinate | slice) -> object:
        return self.data[key]

    def as_array(self) -> np.ndarray:
        """Return the complete read-only Cartesian timeline."""

        return self.data.as_array()

    def as_mapping(self) -> Mapping[Coordinate, object]:
        return self.data.as_mapping()


def _coordinates(space: Space, state: State) -> tuple[Coordinate, ...]:
    spatial = tuple(space.coordinates(state))
    if space.coordinates is spaces.box_coordinates:
        return spatial
    if any(
        not isinstance(item, tuple) or len(item) != space.spatial_ndim
        for item in spatial
    ):
        raise ValueError("realized coordinates do not match Space spatial rank")
    expected = set(spatial)
    if len(expected) != len(spatial):
        raise ValueError("Space produced duplicate realized coordinates")
    actual = set(
        state.support if state.support is not None else spaces.box_coordinates(state)
    )
    if actual != expected or any(
        (state.time, *point) not in state for point in spatial
    ):
        raise ValueError(
            "State must cover the complete realized Space support "
            f"(missing={len(expected - actual)}, extra={len(actual - expected)})"
        )
    return spatial


def _validate_support(space: Space, state: State) -> None:
    if space.coordinates is spaces.box_coordinates:
        if len(_spatial_box_shape(state)) != space.spatial_ndim:
            raise ValueError("State rank does not match Space rank")
        return

    _coordinates(space, state)
    # Custom enumerators must agree with the State both as a whole and
    # when each time slice is viewed in isolation.
    if space.coordinates is not spaces.relation_coordinates and len(state) > 1:
        for i in range(len(state)):
            _coordinates(space, state[i : i + 1])


def _validate_compatibility(program: SimpleProgram, state: State) -> None:
    _validate_support(program.space, state)
    if state.is_dense:
        if not alphabets.accepts_array(program.alphabet, state.as_array()):
            raise ValueError("State values outside Alphabet")
    elif not all(
        alphabets.accepts(program.alphabet, value)
        for value in state.as_mapping().values()
    ):
        raise ValueError("State values outside Alphabet")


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
    _validate_compatibility(program, state)


def _step_python(program: SimpleProgram, state: State) -> State:
    space = program.space
    coordinates = _coordinates(space, state)
    neighborhood = program.neighborhood
    rows = (
        neighborhood._validated_rows(state)
        if isinstance(neighborhood, neighborhoods._Relation)
        else None
    )
    cells: list[object] = []
    for spatial in coordinates:
        source = (state.time, *spatial)
        addresses = (
            selector.follow_relation(source, rows)
            if rows is not None
            else neighborhoods.resolve(neighborhood, source, state)
        )
        observed = tuple(spaces.read(space, state, address) for address in addresses)
        value = _freeze(program.rule(observed))
        if not alphabets.accepts(program.alphabet, value):
            raise ValueError(f"Rule output at {spatial!r} is outside Alphabet")
        cells.append(value)

    if state.is_dense:
        if space.coordinates is not spaces.box_coordinates:
            by_point = dict(zip(coordinates, cells))
            cells = [by_point[p] for p in spaces.box_coordinates(state)]
        window = state.as_array()
        frame = _cell_array(cells, window.shape[1:], dtype=window.dtype)
        successor = state._with_values(
            state.start_time + 1, _shift_window(window, frame)
        )
    else:
        values = {
            (t, *point): state[(t, *point)]
            for t in state.times[1:]
            for point in coordinates
        }
        values.update(
            ((state.time + 1, *point), value)
            for point, value in zip(coordinates, cells)
        )
        successor = state._with_values(state.start_time + 1, values)
    if space.coordinates not in (spaces.box_coordinates, spaces.relation_coordinates):
        _validate_support(space, successor)
    return successor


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
        return Episode._from_trusted(program, initial)
    if advance is step_numpy:
        return rollout_numpy(program, initial, limit)

    state = initial
    if initial.is_dense:
        frames = _frames(initial.as_array())
        for _ in range(limit):
            state = advance(program, state)
            # Retain only the new frame, not its entire history window.
            frames.append(state.as_array()[-1, ...].copy())
        data = initial._with_values(initial.start_time, _stack_arrays(frames))
    else:
        values = dict(initial.as_mapping())
        for _ in range(limit):
            state = advance(program, state)
            assert state.support is not None
            for point in state.support:
                key = (state.time, *point)
                values[key] = state[key]
        data = initial._with_values(initial.start_time, values)
    return Episode._from_trusted(program, data)


__all__ = ["Episode", "evolve", "rollout", "step", "validate_state"]
