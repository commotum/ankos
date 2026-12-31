"""Behavioral checks for the minimal composition values."""

from __future__ import annotations

import pickle
from types import MappingProxyType

import numpy as np
import pytest

from ca import (
    Clamp,
    Fixed,
    Periodic,
    Reflective,
    Rule,
    SimpleProgram,
    State,
    rollout,
    seeds,
    spaces,
)
from ca.rollout import validate_state


def _identity_rule(observed: tuple[object, ...]) -> object:
    return observed[0]


def _program() -> SimpleProgram:
    return SimpleProgram(
        space=spaces.cartesian(
            axes=("t", "x"),
            boundary=spaces.fixed(0),
        ),
        alphabet=(0, 1),
        neighborhood=((0, 0),),
        rule=_identity_rule,
    )


def test_one_program_accepts_two_realized_state_shapes() -> None:
    program = _program()
    short = rollout(program, seeds.dense([[0, 1, 0]]), 1)
    long = rollout(program, seeds.dense([[0, 0, 1, 0, 0]]), 1)

    assert short.program is program
    assert long.program is program
    assert short[:1].shape == (1, 3)
    assert long[:1].shape == (1, 5)
    assert short[1:].as_mapping() == {
        (1, 0): 0,
        (1, 1): 1,
        (1, 2): 0,
    }
    assert long[1:].as_mapping() == {
        (1, 0): 0,
        (1, 1): 0,
        (1, 2): 1,
        (1, 3): 0,
        (1, 4): 0,
    }

    delayed = seeds.dense([[1, 0]], start_time=7)
    assert delayed.as_mapping() == {(7, 0): 1, (7, 1): 0}
    assert isinstance(delayed.as_mapping(), MappingProxyType)


def test_state_detaches_mutable_support_values_and_relations() -> None:
    support = [("b",), ("a",)]
    values = {(3, "a"): [1, 0], (3, "b"): [0, 1]}
    adjacency = {"a": ["b"], "b": ["a"]}
    state = State(
        start_time=3,
        values=values,
        support=support,
        relations={"adjacent": adjacency},
    )

    support.reverse()
    values[(3, "a")][0] = 9
    adjacency["a"].append("a")

    assert not state.is_dense
    assert state.as_mapping() is state.values
    assert isinstance(state.values, MappingProxyType)
    assert state.shape == (1, 2)
    assert state.support == (("b",), ("a",))
    assert state[3, "a"] == (1, 0)
    assert isinstance(state.relations, MappingProxyType)
    frozen = state.relations["adjacent"]
    assert isinstance(frozen, MappingProxyType)
    assert frozen["a"] == ("b",)
    assert pickle.loads(pickle.dumps(state)) == state


def test_dense_state_copies_writable_arrays_and_reuses_read_only_views() -> None:
    source = np.array([[1, 0, 1]], dtype=np.uint8)
    state = seeds.dense(source, start_time=4, relations={"labels": ["a", "b"]})
    source[0] = 9

    assert state.time == 4
    assert state.relations["labels"] == ("a", "b")
    assert state.is_dense
    assert isinstance(state.values, np.ndarray)
    assert state.as_array() is state.values
    assert state.values.dtype == np.uint8
    assert not state.values.flags.writeable
    assert state[4, 0] == 1
    assert type(state[4, 0]) is int
    with pytest.raises(ValueError):
        state.values[0] = 9

    buffer = np.arange(12).reshape(3, 4).copy()
    buffer.setflags(write=False)
    view = buffer[1]
    assert seeds.dense(view).as_array() is view


def test_object_arrays_freeze_each_cell_without_expanding_tuple_values() -> None:
    source = np.empty(2, dtype=object)
    labels = {"labels": ["a"]}
    source[0] = (1, 2)
    source[1] = labels
    state = seeds.dense(source)

    labels["labels"].append("b")
    source[0] = None
    assert state.shape == (2,)
    assert state.as_array().dtype == object
    assert not state.as_array().flags.writeable
    assert state[(0,)] == (1, 2)
    assert state[(1,)] == {"labels": ("a",)}
    assert isinstance(state[(1,)], MappingProxyType)
    assert np.shares_memory(state[-1:].values, state.values)
    restored = pickle.loads(pickle.dumps(state))
    assert restored == state
    assert not restored.as_array().flags.writeable
    assert isinstance(restored[(1,)], MappingProxyType)


def test_read_only_object_storage_can_still_contain_mutable_cells() -> None:
    source = np.empty(1, dtype=object)
    cell = [1, 2]
    source[0] = cell
    source.setflags(write=False)
    state = seeds.dense(source)
    cell.append(3)

    assert state[(0,)] == (1, 2)
    assert not state.as_array().flags.writeable
    assert pickle.loads(pickle.dumps(state)) == state


def test_dense_builder_preserves_scalar_types_and_rectangular_shape() -> None:
    assert seeds.dense([True, False]).as_array().dtype == np.bool_
    assert seeds.dense(((1, 2), (3, 4))).as_array().dtype == np.int64
    assert seeds.dense([(1, 2), (3, 4)]).shape == (2, 2)
    for scalar in (1, np.int64(1), np.array(1)):
        with pytest.raises(ValueError, match="time axis"):
            seeds.dense(scalar)
    assert seeds.dense([[1.0], [2.0]]).as_array().dtype == np.float64
    assert seeds.dense(["a", "b"]).as_array().dtype == object
    mixed = seeds.dense([True, 1, 0.5, "a", {"x": [1]}])
    assert mixed.as_array().dtype == object
    assert type(mixed[(0,)]) is bool
    assert type(mixed[(1,)]) is int
    assert type(mixed[(2,)]) is float
    assert mixed[(3,)] == "a"
    assert mixed[(4,)] == {"x": (1,)}
    with pytest.raises(ValueError, match="nonempty"):
        seeds.dense([[], []])
    with pytest.raises(ValueError, match="rectangular"):
        seeds.dense([[1, 2], [3]])


def test_dense_state_rejects_negative_out_of_bounds_and_invalid_indices() -> None:
    state = seeds.dense([[0, 1], [2, 3]])
    assert (1, 0) in state
    assert state[(1, 0)] == 2
    for coordinate in (
        (),
        (True, 0),
        (1.0, 0),
        (-1, 0),
        (0, -1),
        (2, 1),
        (1, 2),
        (0,),
        (0, True),
        (0, 1.0),
    ):
        assert coordinate not in state
        with pytest.raises(KeyError):
            state[coordinate]
    assert 0 not in state
    with pytest.raises(KeyError):
        state[0]  # type: ignore[index]


def test_state_equality_and_array_conversion_across_backings() -> None:
    dense = seeds.dense([[0, 1]], start_time=2)
    mapped = State(2, {(2, 1): 1, (2, 0): 0})
    objects = State(2, np.array([[0, 1]], dtype=object))

    assert dense == seeds.dense(np.array([[0, 1]]), start_time=2)
    assert mapped == State(2, dense.as_mapping())
    assert dense == mapped == objects == dense
    assert mapped == dense
    assert dense != seeds.dense([[1, 0]], start_time=2)
    assert dense != seeds.dense([[0, 1]], start_time=3)
    assert dense != seeds.dense([0, 1], start_time=2)
    assert dense != State(2, mapped.values, relations={"meta": 1})
    assert dense != dense.as_mapping()
    with pytest.raises(TypeError):
        hash(dense)

    np.testing.assert_array_equal(mapped.as_array(), dense.as_array())
    assert not mapped.as_array().flags.writeable
    pairs = State(0, {(0,): (1, 2), (1,): (3, 4)})
    assert pairs.as_array().shape == (2,)
    assert pairs.as_array()[1] == (3, 4)
    for state in (dense, mapped, objects, pairs):
        assert pickle.loads(pickle.dumps(state)) == state


def test_read_only_views_with_a_writable_base_are_detached() -> None:
    source = np.array([[1, 0], [0, 1]])
    view = source[0:1]
    view.setflags(write=False)
    state = seeds.dense(view)
    source[0, 0] = 9

    assert state[0, 0] == 1
    assert not np.shares_memory(state.values, source)
    assert not state.values.flags.writeable


def test_relative_slices_and_absolute_coordinates_across_backings() -> None:
    dense = seeds.dense(
        np.arange(18).reshape(3, 2, 3), start_time=-2, relations={"tag": ["xyz"]}
    )
    mapped = State(-2, dense.as_mapping(), relations=dense.relations)
    assert mapped == dense
    assert mapped.shape == (3, 6) and mapped.as_array().shape == (3, 2, 3)
    assert spaces.box_coordinates(mapped) == spaces.box_coordinates(dense)
    for state in (dense, mapped):
        assert state[-1, 1, 2] == 11
        assert state.time == 0 and state.times == range(-2, 1)
        assert len(state) == 3
        assert (-3, 0, 1) not in state and (1, 0, 1) not in state
        assert state[-2:] == state[1:10:1] == dense[1:]
        assert state[-2:].start_time == -1
        assert state[:1].time == -2
        assert state[:].support == state.support
        assert state[:].relations == state.relations
        with pytest.raises(ValueError, match="empty"):
            state[2:2]
        with pytest.raises(ValueError, match="empty"):
            state[4:]
        for stride in (0, 2, -1):
            with pytest.raises(ValueError, match="step"):
                state[::stride]
    assert np.shares_memory(dense[-1:].values, dense.values)


def test_relational_builder_infers_first_slice_order_or_uses_vertices() -> None:
    values = {(4, "a"): 0, (3, "b"): 0, (3, "a"): 1, (4, "b"): 1}
    state = seeds.relational(values, {})
    assert state.shape == (2, 2)
    assert state.support == (("b",), ("a",))
    assert state.start_time == 3 and state.time == 4
    assert state.as_mapping() == values
    ordered = seeds.relational(values, {}, vertices=("a", "b"), start_time=3)
    assert spaces.relation_coordinates(ordered) == (("a",), ("b",))
    assert ordered == state
    assert ordered[-1:].support == ordered.support
    with pytest.raises(ValueError):
        state.as_array()
    with pytest.raises(ValueError, match="unique"):
        seeds.relational(values, {}, vertices=("a", "a"))
    with pytest.raises(ValueError, match="start_time"):
        seeds.relational(values, {}, start_time=4)
    for key in ("a", ("a",), (0, "a", 2), (True, "a"), (0.0, "a")):
        with pytest.raises(ValueError):
            seeds.relational({key: 1}, {})


def test_state_rejects_invalid_time_support_and_storage() -> None:
    with pytest.raises(ValueError, match="integer"):
        seeds.dense([1], start_time=True)
    assert State(0, np.array([[1]]), ((0,),)).support is None
    with pytest.raises(ValueError, match="support"):
        State(0, np.array([[1]]), ((1,),))
    with pytest.raises(ValueError, match="positive"):
        seeds.dense(np.empty((1, 0)))
    with pytest.raises(ValueError, match="at least one"):
        State(0, {})
    with pytest.raises(ValueError, match="tuples"):
        State(0, {"a": 1})  # type: ignore[dict-item]
    with pytest.raises(TypeError, match="values"):
        State(0, [1])  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="relations"):
        State(0, {(0,): 1}, relations=[])  # type: ignore[arg-type]
    for support in ((), (("a",), ("a",)), (("b",),), ("a",)):
        with pytest.raises(ValueError, match="support"):
            State(0, {(0, "a"): 1}, support)


@pytest.mark.parametrize(
    "values, message",
    [
        ({(): 0}, "nonempty"),
        ({(True,): 0}, "integer"),
        ({(1.0,): 0}, "integer"),
        ({(0,): 0, (1, 1): 1}, "rank"),
        ({(0,): 0, (2,): 1}, "consecutive"),
        ({(-1,): 1, (0,): 1}, "start_time"),
        ({(0, "a"): 0, (1, "b"): 1}, "support"),
        ({(0, "a"): 0, (0, "b"): 0, (1, "a"): 1}, "support"),
    ],
)
def test_mapped_state_requires_a_complete_spacetime_block(values, message):
    with pytest.raises(ValueError, match=message):
        State(0, values)


def test_program_rejects_incomplete_support_and_invalid_values() -> None:
    program = _program()
    for state in (State(0, {(0, 1): 1}), State(0, {(0, 0): 0, (0, 2): 1})):
        with pytest.raises(ValueError, match="complete Cartesian box"):
            validate_state(program, state)
        with pytest.raises(ValueError):
            state.as_array()

    invalid = State(0, {(0, 0): 0, (0, 1): 2, (0, 2): 0})
    with pytest.raises(ValueError, match="outside Alphabet"):
        validate_state(program, invalid)
    with pytest.raises(ValueError, match="rank"):
        validate_state(program, seeds.dense([1]))


def test_space_rank_and_axis_names() -> None:
    for axes in ((), ("x",), ("t", "x", "x")):
        with pytest.raises(ValueError):
            spaces.cartesian(axes)
    for axes in (("t",), ("t", "x", "v")):
        with pytest.raises(ValueError, match="vertex axis"):
            spaces.relational(axes)
    space = spaces.cartesian(("t", "z", "y", "x"))
    assert space.ndim == 4 and space.spatial_ndim == 3
    with pytest.raises(ValueError):
        spaces.relation_coordinates(seeds.dense([[0, 1]]))
    with pytest.raises(ValueError):
        spaces.relation_coordinates(State(0, {(0, 0, 0): 1}))


def test_boundaries_are_typed_and_fixed_values_must_match_the_alphabet() -> None:
    assert spaces.fixed(1) == Fixed(1)
    assert spaces.periodic() == Periodic(spaces.box_wrap)
    assert spaces.reflective() == Reflective(spaces.box_reflect)
    assert spaces.clamp() == Clamp(spaces.box_clamp)
    with pytest.raises(TypeError, match="Reflective normalization must be callable"):
        Reflective(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="Clamp normalization must be callable"):
        Clamp(None)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="boundary"):
        spaces.cartesian(("t", "x"), boundary=("fixed", 0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="fixed boundary"):
        SimpleProgram(
            space=spaces.cartesian(("t", "x"), boundary=Fixed(2)),
            alphabet=(0, 1),
            neighborhood=((0, 0),),
            rule=_identity_rule,
        )


def test_box_normalizers_require_matching_integer_addresses() -> None:
    state = seeds.dense([[[0, 1, 2]]])
    vertices = seeds.relational({(0, "a"): 1}, {})
    for normalize in (spaces.box_wrap, spaces.box_reflect, spaces.box_clamp):
        for address in ((True, 1), (0, 1.5), ("x", 0)):
            with pytest.raises(TypeError, match="integers"):
                normalize(address, state)
        for address in ((0,), (0, 1, 2)):
            with pytest.raises(ValueError, match="rank"):
                normalize(address, state)
        with pytest.raises(ValueError, match="Cartesian box"):
            normalize((0,), vertices)


@pytest.mark.parametrize("boundary", [Reflective(), Clamp()])
def test_boundary_survives_pickle(boundary: Reflective | Clamp) -> None:
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    program = SimpleProgram(space, (0, 1), ((0, -1),), _identity_rule)
    initial = seeds.dense([[0, 1, 0]])
    episode = rollout(program, initial, 3)

    assert pickle.loads(pickle.dumps(space)) == space
    assert pickle.loads(pickle.dumps(program)) == program
    restored = pickle.loads(pickle.dumps(episode))
    assert restored == episode
    assert rollout(restored.program, initial, 3, backend="numpy") == episode


@pytest.mark.parametrize("offset", [(), (0,), (0, 0, 1), [0, 0]])
def test_program_rejects_neighborhood_offsets_with_wrong_rank(offset):
    with pytest.raises(ValueError, match="rank"):
        SimpleProgram(
            space=spaces.cartesian(
                axes=("t", "x"),
                boundary=spaces.fixed(0),
            ),
            alphabet=(0, 1),
            neighborhood=(offset,),
            rule=_identity_rule,
        )


def test_rule_accepts_an_optional_vectorized_hook() -> None:
    rule = Rule("identity", _identity_rule, vectorized=np.negative)
    assert rule.vectorized is np.negative
    assert rule.__name__ == "identity"
    assert rule((1,)) == 1
    assert pickle.loads(pickle.dumps(rule)) == rule
    assert Rule("identity", _identity_rule).vectorized is None
    with pytest.raises(TypeError, match="vectorized"):
        Rule("identity", _identity_rule, vectorized=1)  # type: ignore[arg-type]
