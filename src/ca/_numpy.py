"""Dense Cartesian execution for programs with fixed integer offsets."""

from __future__ import annotations

from collections.abc import Callable
from math import prod
from typing import TYPE_CHECKING, Literal, cast

import numpy as np

from .core import alphabets, spaces
from .core.rules import Rule
from .core.spaces import Boundary, Clamp, Fixed, Periodic, Reflective
from .core.states import (
    State,
    _cell_array,
    _frames,
    _freeze_array,
    _is_int,
    _shift_window,
    _stack_arrays,
    _stack_dtype,
    _unwrap,
)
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
    if any(not _is_int(delta) for offset in program.neighborhood for delta in offset):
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


def _spatial_neighbors(
    grid: np.ndarray, offsets: Offsets, boundary: Boundary
) -> np.ndarray:
    """Stack reads at x + offset, keeping the Neighborhood order."""

    if not any(map(any, offsets)):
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


def gather_neighbors(
    window: np.ndarray, offsets: Offsets, boundary: Boundary
) -> np.ndarray:
    """Gather detached spatial frames in the exact order of the offsets."""

    if not offsets:
        return np.empty((0, *window.shape[1:]), dtype=window.dtype)
    spatial = tuple(offset[1:] for offset in offsets)
    if not any(map(any, spatial)):
        indices = [-1 + offset[0] for offset in offsets]
        return window[indices].copy()
    dt = offsets[0][0]
    if all(offset[0] == dt for offset in offsets):
        return _spatial_neighbors(window[-1 + dt], spatial, boundary)

    groups: dict[int, list[int]] = {}
    for i, offset in enumerate(offsets):
        groups.setdefault(offset[0], []).append(i)
    # Fixed padding can promote just one group. Choose the dtype across
    # all groups before scattering the reads back into their original order.
    reads = [
        _spatial_neighbors(
            window[-1 + dt], tuple(spatial[i] for i in indices), boundary
        )
        for dt, indices in groups.items()
    ]
    neighbors = np.empty((len(offsets), *window.shape[1:]), dtype=_stack_dtype(reads))
    for indices, group in zip(groups.values(), reads):
        neighbors[indices] = group
    return neighbors


def step_frame_array(program: SimpleProgram, window: np.ndarray) -> np.ndarray:
    """Compute one spatial frame from a validated history window."""

    offsets = cast(Offsets, program.neighborhood)
    boundary = program.space.boundary
    shape = window.shape[1:]
    rule = program.rule
    if isinstance(rule, Rule) and rule.vectorized is not None:
        neighbors = gather_neighbors(window, offsets, boundary)
        result = rule.vectorized(neighbors, *rule.parameters)
        if not isinstance(result, np.ndarray):
            raise TypeError("vectorized Rule must return an ndarray")
        if result.shape != shape:
            raise ValueError("vectorized Rule output shape must match the spatial grid")
        if not alphabets.accepts_array(program.alphabet, result):
            raise ValueError("Rule output is outside Alphabet")
        return _freeze_array(result) if result.dtype == object else result

    source = window
    if (
        isinstance(boundary, Fixed)
        and window.dtype.kind in "biufc"
        and type(_unwrap(boundary.value)) is not type(window.dtype.type(0).item())
    ):
        # Scalar rules may distinguish a float exterior from integer cells.
        source = window.astype(object)
    neighbors = gather_neighbors(source, offsets, boundary)
    cells: list[object] = []
    # The explicit cell count also works for a Neighborhood with zero rows.
    for observed in neighbors.reshape(len(offsets), prod(shape)).T:
        value = rule(tuple(map(_unwrap, observed)))
        if not alphabets.accepts(program.alphabet, value):
            raise ValueError("Rule output is outside Alphabet")
        cells.append(_unwrap(value))
    return _cell_array(cells, shape, dtype=window.dtype)


def step_numpy(program: SimpleProgram, state: State) -> State:
    window = state.as_array()
    frame = step_frame_array(program, window)
    return State(
        state.start_time + 1, _shift_window(window, frame), relations=state.relations
    )


def rollout_numpy(program: SimpleProgram, initial: State, limit: int) -> Episode:
    """Record the entire timeline in one buffer while the dtype is stable."""

    from .rollout import Episode

    if limit == 0:
        return Episode(program, initial)

    window = initial.as_array()
    history = len(initial)
    total = history + limit
    buffer = None
    frames: list[np.ndarray] = []
    if window.dtype == object:
        frames = _frames(window)
    else:
        buffer = np.empty((total, *window.shape[1:]), dtype=window.dtype)
        buffer[:history] = window

    for i in range(history, total):
        if buffer is not None:
            window = buffer[i - history : i]
        frame = step_frame_array(program, window)
        if buffer is not None:
            if frame.dtype == buffer.dtype:
                buffer[i] = frame
                continue
            # Keep the completed prefix and the new frame. Never replay a hook.
            prefix = buffer[:i].copy()
            frames = _frames(prefix)
            window = prefix[-history:]
            buffer = None

        frame = _freeze_array(frame)
        frames.append(frame)
        if i + 1 < total:
            window = _shift_window(window, frame)

    if buffer is None:
        buffer = _stack_arrays(frames)
    else:
        buffer.setflags(write=False)
    return Episode(
        program, State(initial.start_time, buffer, relations=initial.relations)
    )
