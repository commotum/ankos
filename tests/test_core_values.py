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
        neighborhood=((0,),),
        rule=_identity_rule,
    )


def test_one_program_accepts_two_realized_state_shapes() -> None:
    program = _program()
    short = rollout(program, seeds.dense([0, 1, 0]), 1)
    long = rollout(program, seeds.dense([0, 0, 1, 0, 0]), 1)

    assert short.program is program
    assert long.program is program
    assert short.states[0].shape == (3,)
    assert long.states[0].shape == (5,)
    assert short.states[1].spacetime_values() == {
        (1, 0): 0,
        (1, 1): 1,
        (1, 2): 0,
    }
    assert long.states[1].spacetime_values() == {
        (1, 0): 0,
        (1, 1): 0,
        (1, 2): 1,
        (1, 3): 0,
        (1, 4): 0,
    }

    delayed = seeds.dense([1, 0], time=7)
    assert delayed.as_mapping() == {(0,): 1, (1,): 0}
    assert delayed.spacetime_values() == {(7, 0): 1, (7, 1): 0}
    assert isinstance(delayed.as_mapping(), MappingProxyType)
    assert isinstance(delayed.spacetime_values(), MappingProxyType)


def test_state_detaches_mutable_shape_values_and_relations() -> None:
    shape = {"a": [1], "b": [2]}
    values = {("a",): [1, 0], ("b",): [0, 1]}
    adjacency = {"a": ["b"], "b": ["a"]}
    state = State(
        time=3,
        shape=shape,
        values=values,
        relations={"adjacent": adjacency},
    )

    shape["a"].append(3)
    values[("a",)][0] = 9
    adjacency["a"].append("a")

    assert not state.is_dense
    assert state.as_mapping() is state.values
    assert isinstance(state.values, MappingProxyType)
    assert isinstance(state.shape, MappingProxyType)
    assert state.shape["a"] == (1,)
    assert state[("a",)] == (1, 0)
    assert isinstance(state.relations, MappingProxyType)
    frozen = state.relations["adjacent"]
    assert isinstance(frozen, MappingProxyType)
    assert frozen["a"] == ("b",)
    assert pickle.loads(pickle.dumps(state)) == state


def test_dense_state_copies_writable_arrays_and_reuses_read_only_views() -> None:
    source = np.array([1, 0, 1], dtype=np.uint8)
    state = seeds.from_array(source, time=4, relations={"labels": ["a", "b"]})
    source[0] = 9

    assert state.time == 4
    assert state.relations["labels"] == ("a", "b")
    assert state.is_dense
    assert isinstance(state.values, np.ndarray)
    assert state.as_array() is state.values
    assert state.values.dtype == np.uint8
    assert not state.values.flags.writeable
    assert state[(0,)] == 1
    assert type(state[(0,)]) is int
    with pytest.raises(ValueError):
        state.values[0] = 9

    buffer = np.arange(12).reshape(3, 4)
    buffer.setflags(write=False)
    view = buffer[1]
    assert seeds.from_array(view).values is view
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
    restored = pickle.loads(pickle.dumps(state))
    assert restored == state
    assert not restored.as_array().flags.writeable
    assert isinstance(restored[(1,)], MappingProxyType)


def test_read_only_object_storage_can_still_contain_mutable_cells() -> None:
    source = np.empty(1, dtype=object)
    cell = [1, 2]
    source[0] = cell
    source.setflags(write=False)
    state = seeds.from_array(source)
    cell.append(3)

    assert state[(0,)] == (1, 2)
    assert not state.as_array().flags.writeable
    assert pickle.loads(pickle.dumps(state)) == state


def test_dense_builder_preserves_scalar_types_and_rectangular_shape() -> None:
    assert seeds.dense([True, False]).as_array().dtype == np.bool_
    assert seeds.dense(((1, 2), (3, 4))).as_array().dtype == np.int64
    assert seeds.dense([(1, 2), (3, 4)]).shape == (2, 2)
    assert seeds.dense(np.int64(1)).as_array().dtype == np.int64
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
    for coordinate in ((-1, 0), (0, -1), (2, 1), (1, 2), (0,), (0, True), (0, 1.0)):
        assert coordinate not in state
        with pytest.raises(KeyError):
            state[coordinate]
    assert 0 not in state
    with pytest.raises(KeyError):
        state[0]  # type: ignore[index]


def test_state_equality_and_array_conversion_across_backings() -> None:
    dense = seeds.dense([[0, 1]], time=2)
    mapped = State(2, (1, 2), {(0, 1): 1, (0, 0): 0})
    objects = State(2, (1, 2), np.array([[0, 1]], dtype=object))

    assert dense == seeds.from_array(np.array([[0, 1]]), time=2)
    assert mapped == State(2, (1, 2), dense.as_mapping())
    assert dense == mapped == objects == dense
    assert mapped == dense
    assert dense != seeds.dense([[1, 0]], time=2)
    assert dense != seeds.dense([[0, 1]], time=3)
    assert dense != seeds.dense([0, 1], time=2)
    assert dense != State(2, (1, 2), mapped.values, {"meta": 1})
    assert dense != dense.as_mapping()
    with pytest.raises(TypeError):
        hash(dense)

    np.testing.assert_array_equal(mapped.as_array(), dense.as_array())
    assert not mapped.as_array().flags.writeable
    pairs = State(0, (2,), {(0,): (1, 2), (1,): (3, 4)})
    assert pairs.as_array().shape == (2,)
    assert pairs.as_array()[1] == (3, 4)
    for state in (dense, mapped, objects, pairs):
        assert pickle.loads(pickle.dumps(state)) == state


def test_relational_builder_normalizes_addresses_and_preserves_order() -> None:
    state = seeds.relational({("b",): 0, "a": 1}, {}, time=3)
    assert state.shape == ("b", "a")
    assert state.as_mapping() == {("b",): 0, ("a",): 1}
    assert state.spacetime_values() == {(3, "b"): 0, (3, "a"): 1}
    ordered = seeds.relational({"b": 0, "a": 1}, {}, shape=("a", "b"))
    assert spaces.relation_coordinates(ordered) == (("a",), ("b",))
    with pytest.raises(ValueError):
        state.as_array()
    with pytest.raises(ValueError, match="unique"):
        seeds.relational({"a": 0, ("a",): 1}, {})


def test_state_rejects_invalid_time_shape_and_storage() -> None:
    with pytest.raises(ValueError, match="integer"):
        seeds.dense([1], time=True)
    with pytest.raises(ValueError, match="shape"):
        State(0, (2,), np.array([1]))
    with pytest.raises(ValueError, match="positive"):
        seeds.from_array(np.empty((1, 0)))
    with pytest.raises(ValueError, match="at least one"):
        State(0, (), {})
    with pytest.raises(ValueError, match="tuples"):
        State(0, (1,), {"a": 1})  # type: ignore[dict-item]
    with pytest.raises(TypeError, match="values"):
        State(0, (1,), [1])  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="relations"):
        State(0, (), {(): 1}, [])  # type: ignore[arg-type]


def test_program_rejects_incomplete_support_and_invalid_values() -> None:
    program = _program()
    incomplete = State(0, (3,), {(0,): 0, (1,): 1})
    misplaced = State(0, (2,), {(0,): 0, (2,): 1})
    for state in (incomplete, misplaced):
        with pytest.raises(ValueError, match="complete realized Space support"):
            validate_state(program, state)
        with pytest.raises(ValueError):
            state.as_array()

    invalid = State(0, (3,), {(0,): 0, (1,): 2, (2,): 0})
    with pytest.raises(ValueError, match="outside Alphabet"):
        validate_state(program, invalid)
    with pytest.raises(ValueError, match="rank"):
        validate_state(program, seeds.dense([[0, 1]]))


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
            neighborhood=((0,),),
            rule=_identity_rule,
        )


def test_box_normalizers_require_matching_integer_addresses() -> None:
    state = seeds.dense([[0, 1, 2]])
    vertices = seeds.relational({"a": 1}, {})
    for normalize in (spaces.box_wrap, spaces.box_reflect, spaces.box_clamp):
        for address in ((True, 1), (0, 1.5), ("x", 0)):
            with pytest.raises(TypeError, match="integers"):
                normalize(address, state)
        for address in ((0,), (0, 1, 2)):
            with pytest.raises(ValueError, match="rank"):
                normalize(address, state)
        with pytest.raises(ValueError, match="box State shape"):
            normalize((0,), vertices)


@pytest.mark.parametrize("boundary", [Reflective(), Clamp()])
def test_boundary_survives_pickle(boundary: Reflective | Clamp) -> None:
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    program = SimpleProgram(space, (0, 1), ((-1,),), _identity_rule)
    initial = seeds.dense([0, 1, 0])
    episode = rollout(program, initial, 3)

    assert pickle.loads(pickle.dumps(space)) == space
    assert pickle.loads(pickle.dumps(program)) == program
    restored = pickle.loads(pickle.dumps(episode))
    assert restored == episode
    assert rollout(restored.program, initial, 3, backend="numpy") == episode


def test_program_rejects_neighborhood_offsets_with_wrong_rank() -> None:
    with pytest.raises(ValueError, match="rank"):
        SimpleProgram(
            space=spaces.cartesian(
                axes=("t", "x"),
                boundary=spaces.fixed(0),
            ),
            alphabet=(0, 1),
            neighborhood=((0, 1),),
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
