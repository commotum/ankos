"""Behavioral tests for complete immutable successor construction."""

from __future__ import annotations

import pickle
from collections.abc import Callable, Hashable
from itertools import islice
from types import MappingProxyType

import numpy as np
import pytest

from ca import (
    Constant,
    Edge,
    Episode,
    Reflect,
    Rule,
    SimpleProgram,
    Space,
    State,
    Symmetric,
    Wrap,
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
            spatial_ndim=1,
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
    program = _binary_line(boundary=spaces.constant(0), rule=_any_observed)
    initial = seeds.dense([[1, 0, 0]], relations={"labels": ["a", "b", "c"]})
    episode = rollout(program, initial, 2)

    assert episode.program is program
    assert episode[:1] == initial
    assert episode.shape == (3, 3)
    assert episode.start_time == 0 and episode.time == 2
    assert np.shares_memory(episode.values, episode.data.values)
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
    with pytest.raises(TypeError, match="positional"):
        episode[0]

    array = episode.as_array()
    assert array.shape == (3, 3)
    assert array.dtype == np.int64
    np.testing.assert_array_equal(array, [[1, 0, 0], [1, 1, 0], [1, 1, 1]])
    assert not array.flags.writeable
    with pytest.raises(ValueError):
        array[0, 0] = 0
    assert initial[0, 0] == 1


def test_wrap_and_constant_boundaries_differ_at_edge() -> None:
    initial = seeds.dense([[0, 0, 1]])
    constant = _binary_line(
        boundary=Constant(0),
        neighborhood=((0, -1),),
        rule=_left_value,
    )
    wrap = _binary_line(
        boundary=Wrap(),
        neighborhood=((0, -1),),
        rule=_left_value,
    )

    assert step(constant, initial)[1, 0] == 0
    assert step(wrap, initial)[1, 0] == 1
    assert spaces.read(wrap.space, initial, (0, -4)) == 1
    assert spaces.read(wrap.space, initial, (0, 3)) == 0


@pytest.mark.parametrize("values", [[0, 1, 2, 3], ["a", "b", "c", "d"]])
@pytest.mark.parametrize(
    "boundary, left",
    [
        (Reflect(), (1, 2, 3, 2, 1, 0, 1, 2, 3)),
        (Symmetric(), (0, 1, 2, 3, 3, 2, 1, 0, 0)),
        (Edge(), (0,) * 9),
    ],
)
def test_reflection_and_edge_repetition_at_both_ends(values, boundary, left):
    row = seeds.dense([values])
    space = spaces.cartesian(1, boundary=boundary)

    # Walk outward past a full reflection period on each side.
    for distance, i in enumerate(left, 1):
        assert spaces.read(space, row, (0, -distance)) == values[i]
        assert spaces.read(space, row, (0, 3 + distance)) == values[3 - i]


@pytest.mark.parametrize(
    "boundary, expected",
    [
        (Reflect(), (3, 1, 4, 4)),
        (Symmetric(), (0, 0, 0, 8)),
        (Edge(), (0, 0, 0, 8)),
        (Wrap(), (6, 2, 8, 0)),
    ],
)
def test_square_edges_and_corners(
    boundary: Boundary, expected: tuple[int, ...]
) -> None:
    square = seeds.dense(np.arange(9).reshape(1, 3, 3))
    space = spaces.cartesian(2, boundary=boundary)
    addresses = ((-1, 0), (0, -1), (-1, -1), (3, 3))
    assert (
        tuple(spaces.read(space, square, (0, *point)) for point in addresses)
        == expected
    )


@pytest.mark.parametrize(
    "boundary, expected",
    [
        (Reflect(), (9, 12, 13, 13)),
        (Symmetric(), (0, 0, 0, 26)),
        (Edge(), (0, 0, 0, 26)),
        (Wrap(), (18, 24, 26, 0)),
    ],
)
def test_cube_faces_edges_and_corners(
    boundary: Boundary, expected: tuple[int, ...]
) -> None:
    cube = seeds.dense(np.arange(27).reshape(1, 3, 3, 3))
    space = spaces.cartesian(3, boundary=boundary)
    addresses = ((-1, 0, 0), (-1, -1, 0), (-1, -1, -1), (3, 3, 3))
    assert (
        tuple(spaces.read(space, cube, (0, *point)) for point in addresses) == expected
    )


def test_exterior_reads_are_distinct_from_missing_realized_values() -> None:
    state = State(7, {(7, 0): 1, (7, 2): 0})
    space = Space(1, Constant(0), lambda state: ((0,), (1,), (2,)))

    assert spaces.read(space, state, (7, 0)) == 1
    assert spaces.read(space, state, (7, -1)) == 0
    with pytest.raises(ValueError, match="incomplete at a realized coordinate"):
        spaces.read(space, state, (7, 1))
    with pytest.raises(ValueError, match="rank"):
        spaces.read(space, state, (0,))
    with pytest.raises(KeyError):
        spaces.read(Space(space.spatial_ndim, None, space.coordinates), state, (7, 3))
    with pytest.raises(ValueError, match="complete realized Space support"):
        validate_state(SimpleProgram(space, (0, 1), ((0, 0),), sum), state)

    def normalize(address: Coordinate, current: State) -> Coordinate:
        assert address == (3,)
        assert current is state
        return (0,)

    for boundary in (spaces.wrap, spaces.edge, spaces.reflect, spaces.symmetric):
        custom = Space(space.spatial_ndim, boundary(normalize), space.coordinates)
        assert spaces.read(custom, state, (7, 3)) == 1
        with pytest.raises(KeyError, match="history"):
            spaces.read(custom, state, (8, -1))
        invalid = Space(
            space.spatial_ndim, boundary(lambda a, s: a), space.coordinates
        )
        with pytest.raises(ValueError, match="normalization"):
            spaces.read(invalid, state, (7, 3))


@pytest.mark.parametrize(
    "boundary", [None, Constant(0), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_time_is_validated_before_spatial_boundaries(boundary):
    state = seeds.dense([[1, 0], [0, 1]], start_time=-1)
    space = spaces.cartesian(1, boundary=boundary)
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
        episode.as_array()


@pytest.mark.parametrize(
    "boundary", [None, Constant(0), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_scalar_cartesian_states_have_one_empty_spatial_coordinate(
    boundary: Boundary,
) -> None:
    space = Space(spatial_ndim=0, boundary=boundary, coordinates=spaces.box_coordinates)
    program = SimpleProgram(
        space, (0, 1), ((0,),), lambda observed: int(not observed[0])
    )
    initial = State(0, np.array([1]))

    assert seeds.dense([1]) == initial
    assert spaces.box_coordinates(initial) == ((),)
    assert spaces.box_wrap((), initial) == ()
    assert spaces.box_edge((), initial) == ()
    assert spaces.box_reflect((), initial) == ()
    assert spaces.box_symmetric((), initial) == ()
    assert (0,) in initial
    assert initial[0,] == 1
    assert initial.as_mapping() == {(0,): 1}
    mapped = State(0, {(0,): 1})
    assert mapped == initial
    assert mapped.as_array().shape == (1,)
    for state in (initial, mapped):
        episode = rollout(program, state, 3)
        assert episode.as_array().shape == (4,)
        assert episode.as_array().tolist() == [1, 0, 1, 0]
        assert episode[-1:].is_dense == state.is_dense


def test_multidimensional_step_keeps_box_order_and_spatial_axes() -> None:
    program = SimpleProgram(
        space=spaces.cartesian(2, boundary=Wrap()),
        alphabet=lambda value: type(value) is int,
        neighborhood=((0, -1, 1),),
        rule=_left_value,
    )
    initial = seeds.dense([[[0, 1, 2], [3, 4, 5]]], start_time=-1)
    episode = rollout(program, initial, 1)

    assert program.space.coordinates(initial) == (
        (0, 0),
        (0, 1),
        (0, 2),
        (1, 0),
        (1, 1),
        (1, 2),
    )
    assert episode.as_array().shape == (2, 2, 3)
    assert episode[1:].time == 0
    assert episode.as_array()[1].tolist() == [[4, 5, 3], [1, 2, 0]]
    mapped = State(-1, initial.as_mapping())
    successor = step(program, mapped)
    assert not successor.is_dense
    assert successor == episode[1:]


def test_custom_support_preserves_dense_storage_and_coordinate_order() -> None:
    state = seeds.dense([[1, 0]])
    custom = Space(1, None, lambda current: ((1,), (0,)))
    seen = []

    def observe(values):
        seen.append(values[0])
        return values[0]

    program = SimpleProgram(custom, (0, 1), neighborhoods.current, observe)
    successor = step(program, state)
    assert seen == [0, 1]
    assert successor.is_dense
    assert successor.as_mapping() == {(1, 1): 0, (1, 0): 1}
    assert rollout(program, state, 3).is_dense
    mapped = State(0, state.as_mapping())
    assert not rollout(program, mapped, 3).is_dense

    duplicate = Space(1, None, lambda current: ((0,), (0,)))
    wrong_rank = Space(1, None, lambda current: ((0, 0),))
    for space, message in ((duplicate, "duplicate"), (wrong_rank, "rank")):
        invalid = SimpleProgram(space, (0, 1), neighborhoods.current, _left_value)
        with pytest.raises(ValueError, match=message):
            validate_state(invalid, state)


def test_dense_successors_preserve_native_values_and_use_scalar_rules() -> None:
    def unused_hook(*args: object) -> np.ndarray:
        raise AssertionError("the vectorized hook was invoked")

    program = SimpleProgram(
        space=spaces.cartesian(1),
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
        space=spaces.cartesian(1),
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
        (np.float32, 0.1, np.float64),
    ):
        program = SimpleProgram(
            space=spaces.cartesian(1),
            alphabet=(0, output),
            neighborhood=neighborhoods.current,
            rule=lambda observed: output,
        )
        initial = seeds.dense(np.array([[0]], dtype=dtype))
        later = step(program, initial)
        assert later.as_array().dtype == expected_dtype
        assert later[1, 0] == output


def test_rule_output_outside_alphabet_is_rejected() -> None:
    program = _binary_line(boundary=Constant(0), rule=lambda observed: 2)
    with pytest.raises(ValueError, match="Rule output.*outside Alphabet"):
        step(program, seeds.dense([[0, 1, 0]]))


def test_zero_limit_preserves_the_initial_state_and_still_validates_it() -> None:
    program = _binary_line(boundary=Constant(0), rule=_any_observed)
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
    program = _binary_line(boundary=Constant(0), rule=_any_observed)
    initial = seeds.dense([[1]])
    with pytest.raises(TypeError, match="SimpleProgram"):
        Episode(None, initial)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="State"):
        Episode(program, (initial,))  # type: ignore[arg-type]


@pytest.mark.parametrize("mapped", [False, True])
def test_episode_and_state_index_coordinates_without_a_sequence_protocol(mapped):
    program = SimpleProgram(spaces.cartesian(0), (0, 1), ((0,),), _left_value)
    state = seeds.dense([1, 0, 1], start_time=-1, relations={"label": ["x"]})
    if mapped:
        state = State(-1, state.as_mapping(), relations=state.relations)
    episode = Episode(program, state)
    assert episode.data is state
    for value in (state, episode):
        assert not isinstance(value, Hashable)
        assert value.times == range(-1, 2)
        assert value.start_time == -1 and value.time == 1
        assert value.is_dense is not mapped
        assert value.shape == (3,) and len(value) == 3
        assert value.support == (((),) if mapped else None)
        assert value.relations is state.relations
        assert (-1,) in value and (2,) not in value and 0 not in value
        assert value[-1,] == 1 and value[-1:] == state[2:]
        assert value.as_mapping() == state.as_mapping()
        assert value.as_array().tolist() == [1, 0, 1]
        for operation in (iter, reversed):
            with pytest.raises(TypeError):
                operation(value)
        for index in (0, -1, True, False):
            with pytest.raises(TypeError, match=r"state\[t,\].*state\[-1:\]"):
                value[index]


def test_direct_episode_validates_minimum_history_rank_support_and_all_cells():
    program = _binary_line(boundary=None, neighborhood=((-1, 0),), rule=_left_value)
    with pytest.raises(ValueError, match="at least 2"):
        Episode(program, seeds.dense([[0]]))
    for state in (seeds.dense([1, 0]), State(0, {(0,): 1, (1,): 0})):
        with pytest.raises(ValueError, match="rank"):
            Episode(program, state)
    with pytest.raises(ValueError, match="Cartesian box"):
        Episode(program, State(0, {(0, 2): 1, (1, 2): 0}))
    for cells in ([[1], [0], [2]], [[2], [0], [1]]):
        dense = seeds.dense(cells)
        for state in (dense, State(0, dense.as_mapping())):
            with pytest.raises(ValueError, match="outside Alphabet"):
                Episode(program, state)
    data = seeds.dense([[1], [0], [1]])
    assert Episode(program, data).data is data
    with pytest.raises(ValueError, match="exactly 2"):
        validate_state(program, data)


@pytest.mark.parametrize("backend", ["python", "numpy"])
@pytest.mark.parametrize("limit", [0, 3])
def test_rollout_validates_the_alphabet_once_per_retained_cell(backend, limit):
    seen = []

    def admits(cell):
        seen.append(cell)
        return type(cell) is int

    program = SimpleProgram(
        spaces.cartesian(1),
        admits,
        ((0, 0), (-1, 0)),
        Rule("add", sum, vectorized=lambda neighbors: neighbors.sum(axis=0)),
    )
    episode = rollout(program, seeds.dense([[1, 2], [3, 4]]), limit, backend=backend)
    assert seen == episode.as_array().ravel().tolist()
    assert len(seen) == 2 * (limit + 2)


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_scalar_outputs_are_frozen_before_validation_and_the_next_call(backend):
    scratch = []

    def change(observed):
        assert type(observed[0]) is int
        scratch[:] = [np.int8(observed[0])]
        return scratch

    def accepts(value):
        return type(value) is int or (type(value) is tuple and type(value[0]) is int)

    program = SimpleProgram(spaces.cartesian(1), accepts, ((0, 0),), change)
    state = seeds.dense([[1, 2, 3]])
    result = step(program, state, backend=backend)
    scratch.clear()
    assert result.as_array().tolist() == [[(1,), (2,), (3,)]]
    if backend == "python":
        assert step(program, State(0, state.as_mapping())) == result

    # Accepting a mutable list alone cannot admit a tuple in the next window.
    invalid = SimpleProgram(
        program.space, lambda x: isinstance(x, (int, list)), ((0, 0),), change
    )
    with pytest.raises(ValueError, match="Rule output.*outside Alphabet"):
        step(invalid, state, backend=backend)


@pytest.mark.parametrize("backend", ["python", "numpy"])
def test_constant_and_scalar_rule_numpy_integers_have_python_arithmetic(backend):
    boundary = Constant(np.int8(127))
    program = SimpleProgram(
        spaces.cartesian(1, boundary=boundary),
        lambda value: type(value) is int,
        ((0, -1),),
        lambda observed: np.int16(observed[0] + 1),
    )
    initial = seeds.dense(np.array([[1, 2]], dtype=np.int8))
    result = step(program, initial, backend=backend)
    assert result.as_array().tolist() == [[128, 2]]
    assert type(result[1, 0]) is int


@pytest.mark.parametrize("mapped", [False, True])
@pytest.mark.parametrize(
    "bad, message",
    [(((0,), (0,)), "duplicate"), (((0, 1),), "rank"), (((1,),), "support")],
)
def test_custom_space_validates_successor_windows_and_slices(mapped, bad, message):
    dense = seeds.dense([[0, 1], [1, 0]])
    initial = State(0, dense.as_mapping()) if mapped else dense
    for length in (1, 2):

        def coordinates(state):
            assert state.is_dense == initial.is_dense
            return bad if state.time == 2 and len(state) == length else ((1,), (0,))

        program = SimpleProgram(
            Space(1, None, coordinates), (0, 1), ((-1, 0),), _left_value
        )
        with pytest.raises(ValueError, match=message):
            step(program, initial)
        with pytest.raises(ValueError, match=message):
            rollout(program, initial, 1)
        stream = evolve(program, initial)
        assert next(stream) is initial
        with pytest.raises(ValueError, match=message):
            next(stream)


def test_custom_space_must_agree_with_every_slice_of_the_window() -> None:
    def changing_coordinates(state):
        return ((0,),) if state.times == range(4, 5) else ((0,), (1,))

    space = Space(1, None, changing_coordinates)
    program = SimpleProgram(space, (0, 1), ((-1, 0),), _left_value)
    dense = seeds.dense([[1, 0], [0, 1]], start_time=3)
    for state in (dense, State(3, dense.as_mapping())):
        with pytest.raises(ValueError, match="support"):
            validate_state(program, state)


@pytest.mark.parametrize("operation, args", [(step, ()), (evolve, ()), (rollout, (0,))])
def test_execution_eagerly_requires_exact_history(operation, args):
    program = SimpleProgram(spaces.cartesian(0), (0, 1), ((-1,),), _left_value)
    for values in ([1], [1, 0, 1]):
        for backend in ("auto", "python", "numpy"):
            with pytest.raises(ValueError, match="exactly 2 history"):
                operation(program, seeds.dense(values), *args, backend=backend)
    with pytest.raises(ValueError, match="outside Alphabet"):
        operation(program, seeds.dense([2, 0]), *args)
