"""Behavioral tests for complete immutable successor construction."""

from __future__ import annotations

import pickle
from collections.abc import Callable
from itertools import islice
from types import MappingProxyType

import numpy as np
import pytest

from ca import (
    Clamp,
    Episode,
    Fixed,
    Periodic,
    Reflective,
    Rule,
    SimpleProgram,
    Space,
    State,
    evolve,
    neighborhoods,
    rollout,
    seeds,
    spaces,
    step,
)
from ca.core.spaces import Boundary
from ca.core.states import Coordinate
from ca.rollout import validate_state


def _binary_line(
    *,
    boundary: Boundary,
    neighborhood: object = ((0, -1), (0, 0), (0, 1)),
    rule: Callable[[tuple[object, ...]], object],
) -> SimpleProgram:
    return SimpleProgram(
        space=spaces.cartesian(
            axes=("t", "x"),
            boundary=boundary,
        ),
        alphabet=(0, 1),
        neighborhood=neighborhood,
        rule=rule,
    )


def _any_observed(observed: tuple[object, ...]) -> int:
    return int(any(observed))


def _left_value(observed: tuple[object, ...]) -> object:
    return observed[0]


def test_cartesian_rollout_constructs_complete_immutable_slices() -> None:
    program = _binary_line(boundary=spaces.fixed(0), rule=_any_observed)
    initial = seeds.dense([[1, 0, 0]], relations={"labels": ["a", "b", "c"]})
    episode = rollout(program, initial, 2)

    assert episode.program is program
    assert episode[:1] == initial
    assert episode.shape == (3, 3)
    assert episode.start_time == 0 and episode.time == 2
    assert episode.values is episode.data.values
    assert episode.relations == initial.relations
    assert episode.data.is_dense
    assert tuple(episode[:1].as_mapping().items()) == (
        ((0, 0), 1),
        ((0, 1), 0),
        ((0, 2), 0),
    )
    assert episode[1:2].as_mapping() == {(1, 0): 1, (1, 1): 1, (1, 2): 0}
    assert episode[-1:].as_mapping() == {(2, 0): 1, (2, 1): 1, (2, 2): 1}
    assert episode[2, 1] == 1
    with pytest.raises(ValueError, match="empty"):
        episode[1:1]
    with pytest.raises(ValueError, match="step"):
        episode[::-1]
    with pytest.raises(KeyError):
        episode[0]

    array = episode.to_array()
    assert array.shape == (3, 3)
    assert array.dtype == np.int64
    np.testing.assert_array_equal(array, [[1, 0, 0], [1, 1, 0], [1, 1, 1]])
    assert not array.flags.writeable
    with pytest.raises(ValueError):
        array[0, 0] = 0
    assert initial[0, 0] == 1


def test_periodic_and_fixed_boundaries_differ_at_edge() -> None:
    initial = seeds.dense([[0, 0, 1]])
    fixed = _binary_line(
        boundary=Fixed(0),
        neighborhood=((0, -1),),
        rule=_left_value,
    )
    periodic = _binary_line(
        boundary=Periodic(),
        neighborhood=((0, -1),),
        rule=_left_value,
    )

    assert step(fixed, initial)[1, 0] == 0
    assert step(periodic, initial)[1, 0] == 1
    assert spaces.read(periodic.space, initial, (0, -4)) == 1
    assert spaces.read(periodic.space, initial, (0, 3)) == 0


@pytest.mark.parametrize("values", [[0, 1, 2, 3], ["a", "b", "c", "d"]])
def test_reflection_and_clamping_at_both_ends(values: list[object]) -> None:
    row = seeds.dense([values])
    mirror = spaces.cartesian(("t", "x"), boundary=Reflective())
    clamped = spaces.cartesian(("t", "x"), boundary=Clamp())

    # Walk outward past a full reflection period on each side.
    left = (1, 2, 3, 2, 1, 0, 1)
    right = (2, 1, 0, 1, 2, 3, 2)
    for distance, (i, j) in enumerate(zip(left, right), 1):
        assert spaces.read(mirror, row, (0, -distance)) == values[i]
        assert spaces.read(mirror, row, (0, 3 + distance)) == values[j]
        assert spaces.read(clamped, row, (0, -distance)) == values[0]
        assert spaces.read(clamped, row, (0, 3 + distance)) == values[3]


@pytest.mark.parametrize(
    "boundary, expected",
    [
        (Reflective(), (3, 1, 4, 4)),
        (Clamp(), (0, 0, 0, 8)),
        (Periodic(), (6, 2, 8, 0)),
    ],
)
def test_square_edges_and_corners(
    boundary: Boundary, expected: tuple[int, ...]
) -> None:
    square = seeds.dense(np.arange(9).reshape(1, 3, 3))
    space = spaces.cartesian(("t", "y", "x"), boundary=boundary)
    addresses = ((-1, 0), (0, -1), (-1, -1), (3, 3))
    assert (
        tuple(spaces.read(space, square, (0, *point)) for point in addresses)
        == expected
    )


@pytest.mark.parametrize(
    "boundary, expected",
    [
        (Reflective(), (9, 12, 13, 13)),
        (Clamp(), (0, 0, 0, 26)),
        (Periodic(), (18, 24, 26, 0)),
    ],
)
def test_cube_faces_edges_and_corners(
    boundary: Boundary, expected: tuple[int, ...]
) -> None:
    cube = seeds.dense(np.arange(27).reshape(1, 3, 3, 3))
    space = spaces.cartesian(("t", "z", "y", "x"), boundary=boundary)
    addresses = ((-1, 0, 0), (-1, -1, 0), (-1, -1, -1), (3, 3, 3))
    assert (
        tuple(spaces.read(space, cube, (0, *point)) for point in addresses) == expected
    )


def test_exterior_reads_are_distinct_from_missing_realized_values() -> None:
    state = State(7, {(7, 0): 1, (7, 2): 0})
    space = Space(("t", "x"), Fixed(0), lambda state: ((0,), (1,), (2,)))

    assert spaces.read(space, state, (7, 0)) == 1
    assert spaces.read(space, state, (7, -1)) == 0
    with pytest.raises(ValueError, match="incomplete at a realized coordinate"):
        spaces.read(space, state, (7, 1))
    with pytest.raises(ValueError, match="axes"):
        spaces.read(space, state, (0,))
    with pytest.raises(KeyError):
        spaces.read(Space(space.axes, None, space.coordinates), state, (7, 3))
    with pytest.raises(ValueError, match="complete realized Space support"):
        validate_state(SimpleProgram(space, (0, 1), ((0, 0),), sum), state)

    def normalize(address: Coordinate, current: State) -> Coordinate:
        assert address == (3,)
        assert current is state
        return (0,)

    for boundary in (spaces.periodic, spaces.reflective, spaces.clamp):
        custom = Space(space.axes, boundary(normalize), space.coordinates)
        assert spaces.read(custom, state, (7, 3)) == 1
        invalid = Space(space.axes, boundary(lambda a, s: a), space.coordinates)
        with pytest.raises(ValueError, match="normalization"):
            spaces.read(invalid, state, (7, 3))


@pytest.mark.parametrize(
    "boundary", [None, Fixed(0), Periodic(), Reflective(), Clamp()]
)
def test_time_is_validated_before_spatial_boundaries(boundary):
    state = seeds.dense([[1, 0], [0, 1]], start_time=-1)
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    for t in (-2, 1):
        for x in (0, 99):
            with pytest.raises(KeyError, match=f"time {t} is outside State history"):
                spaces.read(space, state, (t, x))
    for t in (False, 0.0, "0"):
        with pytest.raises(ValueError, match="integer"):
            spaces.read(space, state, (t, -1))
    if boundary is not None:
        assert spaces.read(space, state, (-1, -1)) == spaces.read(
            space, state[:1], (-1, -1)
        )


def test_relational_rollout_preserves_ordered_adjacency_and_can_resume() -> None:
    program = SimpleProgram(
        space=spaces.relational(),
        alphabet=(0, 1),
        neighborhood=neighborhoods.adjacent,
        rule=_any_observed,
    )
    initial = seeds.relational(
        values={(4, "a"): 1, (4, "b"): 0, (4, "c"): 0},
        relations={
            "adjacent": {
                "a": ("b",),
                "b": ("a", "c"),
                "c": ("b",),
            }
        },
        start_time=4,
    )
    episode = rollout(program, initial, 1)
    later = episode[-1:]

    assert not later.is_dense
    assert isinstance(later.values, MappingProxyType)
    assert later.time == 5
    assert later.shape == initial.shape
    assert later.relations == initial.relations
    assert later.as_mapping() == {(5, "a"): 0, (5, "b"): 1, (5, "c"): 0}
    assert tuple(islice(evolve(program, initial), 2)) == (initial, later)
    restored = pickle.loads(pickle.dumps(episode))
    assert restored == episode
    resumed = rollout(restored.program, restored[-1:], limit=2)
    assert resumed.data == rollout(program, initial, 3)[1:]
    with pytest.raises(ValueError):
        episode.to_array()


def test_scalar_cartesian_states_have_one_empty_spatial_coordinate() -> None:
    space = Space(axes=("t",), boundary=None, coordinates=spaces.box_coordinates)
    program = SimpleProgram(
        space, (0, 1), ((0,),), lambda observed: int(not observed[0])
    )
    initial = State(0, np.array([1]))

    assert seeds.dense([1]) == initial
    assert spaces.box_coordinates(initial) == ((),)
    assert spaces.box_wrap((), initial) == ()
    assert spaces.box_reflect((), initial) == ()
    assert spaces.box_clamp((), initial) == ()
    assert (0,) in initial
    assert initial[0,] == 1
    assert initial.as_mapping() == {(0,): 1}
    mapped = State(0, {(0,): 1})
    assert mapped == initial
    assert mapped.as_array().shape == (1,)
    for state in (initial, mapped):
        episode = rollout(program, state, 3)
        assert episode.to_array().shape == (4,)
        assert episode.to_array().tolist() == [1, 0, 1, 0]
        assert episode[-1:].is_dense == state.is_dense


def test_multidimensional_step_keeps_box_order_and_spatial_axes() -> None:
    program = SimpleProgram(
        space=spaces.cartesian(("t", "y", "x"), boundary=Periodic()),
        alphabet=lambda value: type(value) is int,
        neighborhood=((0, -1, 1),),
        rule=_left_value,
    )
    initial = seeds.dense([[[0, 1, 2], [3, 4, 5]]], start_time=-1)
    episode = rollout(program, initial, 1)

    assert episode.to_array().shape == (2, 2, 3)
    assert episode[1:].time == 0
    assert episode.to_array()[1].tolist() == [[4, 5, 3], [1, 2, 0]]
    mapped = State(-1, initial.as_mapping())
    successor = step(program, mapped)
    assert not successor.is_dense
    assert successor == episode[1:]


def test_custom_support_is_validated_and_uses_mapping_successors() -> None:
    state = seeds.dense([[1, 0]])
    custom = Space(("t", "x"), None, lambda current: ((1,), (0,)))
    program = SimpleProgram(custom, (0, 1), neighborhoods.current, _left_value)
    successor = step(program, state)
    assert not successor.is_dense
    assert tuple(successor.as_mapping().items()) == (((1, 1), 0), ((1, 0), 1))

    duplicate = Space(("t", "x"), None, lambda current: ((0,), (0,)))
    wrong_rank = Space(("t", "x"), None, lambda current: ((0, 0),))
    for space, message in ((duplicate, "duplicate"), (wrong_rank, "axes")):
        invalid = SimpleProgram(space, (0, 1), neighborhoods.current, _left_value)
        with pytest.raises(ValueError, match=message):
            validate_state(invalid, state)


def test_dense_successors_preserve_native_values_and_use_scalar_rules() -> None:
    def unused_hook(*args: object) -> np.ndarray:
        raise AssertionError("the vectorized hook was invoked")

    program = SimpleProgram(
        space=spaces.cartesian(("t", "x")),
        alphabet=(0, 1),
        neighborhood=neighborhoods.current,
        rule=Rule("identity", _left_value, vectorized=unused_hook),
    )
    for dtype in (np.bool_, np.int64, np.uint8, np.float32, np.float64):
        initial = seeds.dense(np.array([[0, 1]], dtype=dtype))
        later = step(program, initial)
        assert later.is_dense
        assert later.as_array().dtype == dtype
        assert later.as_mapping() == {(1, 0): 0, (1, 1): 1}


def test_dense_successors_preserve_mixed_symbols_and_tuple_cells() -> None:
    program = SimpleProgram(
        space=spaces.cartesian(("t", "x")),
        alphabet=lambda value: True,
        neighborhood=neighborhoods.current,
        rule=lambda observed: "on" if observed[0] else 0,
    )
    initial = seeds.dense([[0, 1]])
    mixed = step(program, initial)
    assert mixed.as_array().dtype == object
    assert mixed.as_mapping() == {(1, 0): 0, (1, 1): "on"}
    pairs = SimpleProgram(
        program.space, program.alphabet, ((0, 0), (0, 0)), lambda observed: observed
    )
    later = step(pairs, initial)
    assert later.shape == (1, 2)
    assert later.as_array().dtype == object
    assert later.as_mapping() == {(1, 0): (0, 0), (1, 1): (1, 1)}
    assert not later.as_array().flags.writeable


def test_dense_successors_never_truncate_wider_rule_outputs() -> None:
    for dtype, output, expected_dtype in (
        (np.uint8, 256, np.int64),
        (np.int64, 0.5, object),
        (np.float32, 0.1, object),
    ):
        program = SimpleProgram(
            space=spaces.cartesian(("t", "x")),
            alphabet=(0, output),
            neighborhood=neighborhoods.current,
            rule=lambda observed: output,
        )
        initial = seeds.dense(np.array([[0]], dtype=dtype))
        later = step(program, initial)
        assert later.as_array().dtype == expected_dtype
        assert later[1, 0] == output


def test_rule_output_outside_alphabet_is_rejected() -> None:
    program = _binary_line(boundary=Fixed(0), rule=lambda observed: 2)
    with pytest.raises(ValueError, match="Rule output.*outside Alphabet"):
        step(program, seeds.dense([[0, 1, 0]]))


def test_zero_limit_preserves_the_initial_state_and_still_validates_it() -> None:
    program = _binary_line(boundary=Fixed(0), rule=_any_observed)
    initial = seeds.dense([[1, 0, 1]])
    episode = rollout(program, initial, 0)

    assert episode.data is initial
    assert len(episode) == program.history
    with pytest.raises(ValueError, match="outside Alphabet"):
        rollout(program, seeds.dense([[2]]), 0)
    for limit in (-1, True, 1.5):
        with pytest.raises(ValueError, match="nonnegative integer"):
            rollout(program, initial, limit)  # type: ignore[arg-type]


def test_evolve_validates_immediately_and_only_steps_on_demand() -> None:
    calls: list[tuple[object, ...]] = []

    def record(observed: tuple[object, ...]) -> int:
        calls.append(observed)
        return int(not observed[0])

    program = _binary_line(boundary=None, neighborhood=((0, 0),), rule=record)
    with pytest.raises(ValueError, match="outside Alphabet"):
        evolve(program, seeds.dense([[2]]))
    with pytest.raises(TypeError, match="SimpleProgram"):
        evolve(None, seeds.dense([[0]]))  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="State"):
        evolve(program, {})  # type: ignore[arg-type]

    initial = seeds.dense([[1]], start_time=3)
    stream = evolve(program, initial)
    assert iter(stream) is stream
    assert next(stream) is initial
    assert not calls
    assert tuple(islice(stream, 3)) == (
        seeds.dense([[0]], start_time=4),
        seeds.dense([[1]], start_time=5),
        seeds.dense([[0]], start_time=6),
    )
    assert calls == [(1,), (0,), (1,)]


def test_episode_requires_a_program_and_a_state() -> None:
    program = _binary_line(boundary=Fixed(0), rule=_any_observed)
    initial = seeds.dense([[1]])
    with pytest.raises(TypeError, match="SimpleProgram"):
        Episode(None, initial)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="State"):
        Episode(program, (initial,))  # type: ignore[arg-type]


def test_custom_space_must_agree_with_every_slice_of_the_window() -> None:
    def changing_coordinates(state):
        return ((0,),) if state.times == range(4, 5) else ((0,), (1,))

    space = Space(("t", "x"), None, changing_coordinates)
    program = SimpleProgram(space, (0, 1), ((-1, 0),), _left_value)
    dense = seeds.dense([[1, 0], [0, 1]], start_time=3)
    for state in (dense, State(3, dense.as_mapping())):
        with pytest.raises(ValueError, match="support"):
            validate_state(program, state)


@pytest.mark.parametrize("operation, args", [(step, ()), (evolve, ()), (rollout, (0,))])
def test_execution_eagerly_requires_exact_history(operation, args):
    program = SimpleProgram(spaces.cartesian(("t",)), (0, 1), ((-1,),), _left_value)
    for values in ([1], [1, 0, 1]):
        for backend in ("auto", "python", "numpy"):
            with pytest.raises(ValueError, match="exactly 2 history"):
                operation(program, seeds.dense(values), *args, backend=backend)
    with pytest.raises(ValueError, match="outside Alphabet"):
        operation(program, seeds.dense([2, 0]), *args)
