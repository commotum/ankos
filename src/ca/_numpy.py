"""Dense Cartesian execution for programs with fixed integer offsets."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Literal, cast

import numpy as np

from .core import alphabets, spaces
from .core.rules import Rule
from .core.spaces import Boundary, Clamp, Fixed, Periodic, Reflective
from .core.states import State, _cell_array, _freeze_array, _unwrap
from .simpleprograms import SimpleProgram

if TYPE_CHECKING:
    from .rollout import Episode


Backend = Literal["auto", "numpy", "python"]
Offsets = tuple[tuple[int, ...], ...]


def validate_backend(backend: str) -> Backend:
    if not isinstance(backend, str) or backend not in ("auto", "numpy", "python"):
        raise ValueError("backend must be 'auto', 'numpy', or 'python'")
    return cast(Backend, backend)


def numpy_ineligibility_reason(program: SimpleProgram, state: State) -> str | None:
    if program.space.coordinates is not spaces.box_coordinates:
        return "a Cartesian Space is required"
    if not state.is_dense:
        return "a dense State is required"
    if not isinstance(program.neighborhood, tuple):
        return "the Neighborhood must be a tuple of offsets"
    if any(
        isinstance(delta, bool) or not isinstance(delta, int)
        for offset in program.neighborhood
        for delta in offset
    ):
        return "Neighborhood offsets must contain integers"
    boundary = program.space.boundary
    if isinstance(boundary, Periodic) and boundary.normalize is not spaces.box_wrap:
        return "Periodic boundaries must use box_wrap"
    if (
        isinstance(boundary, Reflective)
        and boundary.normalize is not spaces.box_reflect
    ):
        return "Reflective boundaries must use box_reflect"
    if isinstance(boundary, Clamp) and boundary.normalize is not spaces.box_clamp:
        return "Clamp boundaries must use box_clamp"
    return None


def _fixed_dtype(grid: np.ndarray, value: object) -> np.dtype:
    """Promote numeric reads without coercing symbols or rounding integers."""

    if grid.dtype.kind not in "biufc" or not np.isscalar(value):
        return np.dtype(object)
    scalar = np.asarray(value)
    if scalar.dtype.kind not in "biufc":
        return np.dtype(object)
    if grid.dtype.kind in "iu" and scalar.dtype.kind in "iu":
        bounds = np.iinfo(grid.dtype)
        if bounds.min <= scalar.item() <= bounds.max:
            return grid.dtype
    dtype = np.result_type(grid.dtype, scalar.dtype)
    if dtype.kind in "fc":
        # Incompatible signed and unsigned reads must still be integers.
        if scalar.dtype.kind in "iu" and (
            grid.dtype.kind in "iu" or scalar.astype(dtype).item() != scalar.item()
        ):
            return np.dtype(object)
        if grid.dtype.kind in "iu" and grid.dtype.itemsize == 8:
            if grid.max() > 2**53 or grid.min() < -(2**53):
                return np.dtype(object)
    return dtype


def _fixed_neighbors(grid: np.ndarray, offsets: Offsets, value: object) -> np.ndarray:
    # A displacement of a whole axis already puts every read outside the box.
    offsets = tuple(
        tuple(max(-size, min(size, d)) for d, size in zip(offset, grid.shape))
        for offset in offsets
    )
    before = tuple(max(0, -min(axis)) for axis in zip(*offsets))
    after = tuple(max(0, max(axis)) for axis in zip(*offsets))
    shape = tuple(n + b + a for n, b, a in zip(grid.shape, before, after))
    padded = np.empty(shape, dtype=_fixed_dtype(grid, value))
    # fill treats a tuple as one object, including at the padded corners.
    padded.fill(value)

    def window(offset: tuple[int, ...]) -> tuple[slice, ...]:
        return tuple(
            slice(b + d, b + d + n) for b, d, n in zip(before, offset, grid.shape)
        )

    padded[window((0,) * grid.ndim)] = grid
    return np.stack([padded[window(offset)] for offset in offsets])


def _reflect_indices(size: int, delta: int) -> np.ndarray:
    if size == 1:
        return np.zeros(1, dtype=np.intp)
    period = 2 * size - 2
    # Reduce arbitrary Python integers before adding them to intp indices.
    delta %= period
    pos = (np.arange(size, dtype=np.intp) + delta) % period
    return np.where(pos < size, pos, period - pos)


def _clamp_indices(size: int, delta: int) -> np.ndarray:
    # A shift by the full span already sends every read to the same edge.
    delta = max(1 - size, min(size - 1, delta))
    return np.clip(np.arange(size, dtype=np.intp) + delta, 0, size - 1)


def _indexed_neighbors(
    grid: np.ndarray,
    offsets: Offsets,
    axis_index_fn: Callable[[int, int], np.ndarray],
) -> np.ndarray:
    """Gather each offset with one index vector per axis, independent of distance."""

    reads: list[np.ndarray] = []
    for offset in offsets:
        if not any(offset):
            reads.append(grid)
        elif grid.ndim == 1:
            reads.append(grid[axis_index_fn(grid.shape[0], offset[0])])
        else:
            axis_indices = [
                np.arange(n, dtype=np.intp) if d == 0 else axis_index_fn(n, d)
                for n, d in zip(grid.shape, offset)
            ]
            reads.append(grid[np.ix_(*axis_indices)])
    return np.stack(reads)


def gather_neighbors(
    grid: np.ndarray, offsets: Offsets, boundary: Boundary
) -> np.ndarray:
    """Stack reads at x + offset, keeping the Neighborhood order."""

    if not offsets:
        return np.empty((0, *grid.shape), dtype=grid.dtype)
    if grid.ndim == 0 or not any(map(any, offsets)):
        return np.stack([grid] * len(offsets))
    if boundary is None:
        raise KeyError("Neighborhood reads outside realized support")
    if isinstance(boundary, Fixed):
        return _fixed_neighbors(grid, offsets, boundary.value)
    if isinstance(boundary, Reflective):
        return _indexed_neighbors(grid, offsets, _reflect_indices)
    if isinstance(boundary, Clamp):
        return _indexed_neighbors(grid, offsets, _clamp_indices)

    axes = tuple(range(grid.ndim))
    return np.stack(
        [
            np.roll(grid, tuple(-d % n for d, n in zip(offset, grid.shape)), axes)
            if any(offset)
            else grid
            for offset in offsets
        ]
    )


def step_array(program: SimpleProgram, grid: np.ndarray) -> np.ndarray:
    """Advance a validated dense grid with either the hook or the scalar Rule."""

    offsets = cast(Offsets, program.neighborhood)
    boundary = program.space.boundary
    rule = program.rule
    if isinstance(rule, Rule) and rule.vectorized is not None:
        neighbors = gather_neighbors(grid, offsets, boundary)
        result = rule.vectorized(neighbors, *rule.parameters)
        if not isinstance(result, np.ndarray):
            raise TypeError("vectorized Rule must return an ndarray")
        if result.shape != grid.shape:
            raise ValueError("vectorized Rule output shape must match the grid")
        if not alphabets.accepts_array(program.alphabet, result):
            raise ValueError("Rule output is outside Alphabet")
        return _freeze_array(result) if result.dtype == object else result

    source = grid
    if (
        isinstance(boundary, Fixed)
        and grid.dtype.kind in "biufc"
        and type(_unwrap(boundary.value)) is not type(grid.dtype.type(0).item())
    ):
        # Scalar rules may distinguish a float exterior from integer cells.
        source = grid.astype(object)
    neighbors = gather_neighbors(source, offsets, boundary)
    cells: list[object] = []
    # The explicit cell count also works for a Neighborhood with zero rows.
    for observed in neighbors.reshape(len(offsets), grid.size).T:
        value = rule(tuple(map(_unwrap, observed)))
        if not alphabets.accepts(program.alphabet, value):
            raise ValueError("Rule output is outside Alphabet")
        cells.append(_unwrap(value))
    return _cell_array(cells, grid.shape, dtype=grid.dtype)


def _state_at(initial: State, index: int, values: np.ndarray) -> State:
    # State freezes writable outputs and reuses read-only buffer views.
    return State(initial.time + index, initial.shape, values, initial.relations)


def step_numpy(program: SimpleProgram, state: State) -> State:
    return _state_at(state, 1, step_array(program, state.as_array()))


def rollout_numpy(program: SimpleProgram, initial: State, limit: int) -> Episode:
    """Record a validated rollout, sharing one time-major buffer when possible."""

    from .rollout import Episode

    if limit == 0:
        return Episode(program, (initial,))

    grid = initial.as_array()
    first = step_array(program, grid)
    states = [initial]
    if limit >= 2 and first.dtype == grid.dtype and first.dtype != object:
        buffer = np.empty((limit + 1, *grid.shape), dtype=first.dtype)
        buffer[0] = grid
        buffer[1] = first
        for i in range(2, limit + 1):
            nxt = step_array(program, buffer[i - 1, ...])
            if nxt.dtype != buffer.dtype:
                # Detach the completed prefix and keep the new dtype from here on.
                states.extend(
                    _state_at(initial, j, buffer[j, ...]) for j in range(1, i)
                )
                states.append(_state_at(initial, i, nxt))
                del buffer
                break
            buffer[i] = nxt
        else:
            buffer.setflags(write=False)
            return Episode(
                program,
                tuple(_state_at(initial, i, buffer[i, ...]) for i in range(limit + 1)),
            )
    else:
        states.append(_state_at(initial, 1, first))

    while len(states) <= limit:
        states.append(step_numpy(program, states[-1]))
    return Episode(program, tuple(states))
