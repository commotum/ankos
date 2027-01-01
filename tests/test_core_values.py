"""Behavioral checks for the minimal composition values."""

from __future__ import annotations

import pickle
from dataclasses import FrozenInstanceError, fields
from types import MappingProxyType

import numpy as np
import pytest

from ca import (
    Constant,
    Edge,
    Reflect,
    Rule,
    SimpleProgram,
    State,
    Symmetric,
    Wrap,
    rollout,
    seeds,
    spaces,
)
from ca.core import Boundary
from ca.rollout import validate_state


def _identity_rule(observed: tuple[object, ...]) -> object:
    return observed[0]


def _program() -> SimpleProgram:
    return SimpleProgram(
        space=spaces.cartesian(
            spatial_ndim=1,
            boundary=spaces.constant(0),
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


def test_dense_state_copies_external_arrays_and_shares_internal_views() -> None:
    source = np.array([[1, 0, 1]], dtype=np.uint8)
    state = seeds.dense(source, start_time=4, relations={"labels": ["a", "b"]})
    source[0] = 9

    assert state.time == 4
    assert state.relations["labels"] == ("a", "b")
    assert state.is_dense
    assert isinstance(state.values, np.ndarray)
    assert np.shares_memory(state.as_array(), state.values)
    assert state.values.dtype == np.uint8
    assert not state.values.flags.writeable
    assert state[4, 0] == 1
    assert type(state[4, 0]) is int
    with pytest.raises(ValueError):
        state.values[0] = 9

    buffer = np.arange(12).reshape(3, 4).copy()
    sibling = buffer.view()
    buffer.setflags(write=False)
    view = buffer[1]
    states = State(0, view), seeds.dense(view)
    sibling[1, 0] = -1
    for detached in states:
        assert detached[0,] == 4
        assert not np.shares_memory(detached.values, buffer)


def test_state_fields_repr_and_view_metadata_are_independent() -> None:
    assert [f.name for f in fields(State)] == [
        "start_time",
        "values",
        "support",
        "relations",
    ]
    dense = seeds.dense(np.arange(320).reshape(10, 32))
    mapped = State(0, dense.as_mapping())
    assert repr(dense) == "State(times=range(0, 10), shape=(10, 32), dense=int64)"
    assert repr(mapped) == "State(times=range(0, 10), shape=(10, 32), mapped)"
    with pytest.raises(FrozenInstanceError):
        dense.values = np.empty(1)
    for state in (dense, dense[:], pickle.loads(pickle.dumps(dense))):
        original = state.as_array()
        for view in (state.values, state.as_array(), state[-1:].values):
            assert view is not original and not view.flags.writeable
            assert np.shares_memory(original, view)
            view.shape = (view.size,)
        assert original.shape == state.shape == state.values.shape == (10, 32)
        assert state.time == 9 and state[9, 31] == 319
        assert state == mapped


def test_nested_proxies_arrays_and_bytearrays_are_detached_everywhere():
    data = bytearray(b"abc")
    nested = np.array([[np.int8(5)]])
    backing = {"payload": [data, nested, {np.int32(3)}]}
    proxy = MappingProxyType(backing)
    array = np.empty(1, dtype=object)
    array[0] = proxy
    array.setflags(write=False)
    dense = State(0, array, relations=MappingProxyType({"tag": proxy}))
    mapped = State(0, MappingProxyType({(0,): proxy}), relations={"tag": proxy})
    constant = Constant(proxy)
    backing.clear()
    nested.fill(0)
    data.clear()
    for cell in (dense[0,], mapped[0,], dense.relations["tag"], constant.value):
        assert isinstance(cell, MappingProxyType)
        assert cell["payload"] == (b"abc", ((5,),), frozenset({3}))
        assert type(cell["payload"][0]) is bytes
        assert type(cell["payload"][1][0][0]) is int
    assert pickle.loads(pickle.dumps(constant)) == constant
    assert pickle.loads(pickle.dumps(dense)) == mapped


@pytest.mark.parametrize(
    "scalar, kind",
    [
        (np.bool_(True), bool),
        (np.int8(-1), int),
        (np.uint64(2**63), int),
        (np.float32(0.5), float),
        (np.complex64(1j), complex),
        (np.longdouble(0.5), float),
        (np.clongdouble(1j), complex),
        (np.str_("abc"), str),
        (np.bytes_(b"abc"), bytes),
    ],
)
def test_scalars_have_the_same_python_type_at_every_ingestion_point(scalar, kind):
    cells = np.empty(1, dtype=object)
    cells[0] = scalar
    state = State(0, cells, relations={"meta": [scalar]})
    for value in (
        state.values[0],
        state[0,],
        state.relations["meta"][0],
        seeds.dense([scalar])[0,],
        seeds.dense(np.array([scalar]))[0,],
        State(0, {(0,): scalar})[0,],
        Constant(scalar).value,
    ):
        assert type(value) is kind and value == scalar.item()


@pytest.mark.parametrize(
    "bad, message",
    [
        (np.zeros(1, dtype=[("item", object)]), "structured"),
        (np.zeros(1, dtype="V4"), "void"),
        (np.ma.array([1], mask=[True]), "MaskedArray"),
    ],
)
def test_unsupported_arrays_are_rejected_even_in_object_cells(bad, message):
    for build in (seeds.dense, lambda values: State(0, values)):
        with pytest.raises(TypeError, match=message):
            build(bad)
        array = np.empty(1, dtype=object)
        array[0] = bad
        with pytest.raises(TypeError, match=message):
            build(array)
        if bad.dtype.kind == "V":
            array[0] = bad[0]
            with pytest.raises(TypeError, match="void"):
                build(array)


def test_seed_builders_reject_nested_arrays_and_default_to_no_relations():
    for nested in ([np.arange(2), np.arange(3)], ((np.array(1),),)):
        with pytest.raises(TypeError, match="ndarray directly.*object array"):
            seeds.dense(nested)
    graph = seeds.relational({(-2, "v"): 1})
    assert graph.relations == {} and isinstance(graph.relations, MappingProxyType)
    assert graph.start_time == -2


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
    with pytest.raises(TypeError, match="positional"):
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
    assert pairs.shape == pairs.as_array().shape == (2,)
    assert pairs.as_array()[1] == (3, 4)
    for state in (dense, mapped, objects, pairs):
        assert pickle.loads(pickle.dumps(state)) == state


@pytest.mark.parametrize(
    "values",
    [
        np.array([np.nan, 0.0], dtype=np.float32),
        np.array([np.nan, 1], dtype=np.longdouble),
        np.array([complex(np.nan, 1), complex(2, np.nan)], dtype=np.clongdouble),
        np.array([complex(np.nan, 1), complex(2, np.nan)], dtype=np.complex128),
        np.array(["NaT", "2024-01-01"], dtype="datetime64[ns]"),
        np.array(["NaT", 1], dtype="timedelta64[D]"),
    ],
)
def test_missing_value_equality_across_storage_slices_and_pickle(values):
    dense = State(-1, values)
    mapped = State(-1, dense.as_mapping())
    objects = np.empty(2, dtype=object)
    objects[0], objects[1] = values
    states = (
        dense,
        dense[:],
        mapped,
        State(-1, objects),
        pickle.loads(pickle.dumps(mapped)),
    )
    for a in states:
        for b in states:
            assert a == a and a == b and b == a
            assert a[:1] == b[:1]
    if values.dtype.kind in "mM":
        assert dense[:1] != State(-1, {(-1,): None})


@pytest.mark.parametrize("imaginary_nan", [True, False])
def test_complex_nan_does_not_hide_the_other_component(imaginary_nan):
    def versions(x):
        number = complex(x, np.nan) if imaginary_nan else complex(np.nan, x)
        dense = seeds.dense(np.array([number]))
        return (
            dense,
            State(0, dense.as_mapping()),
            seeds.dense(np.array([number], object)),
        )

    for a in versions(1):
        for b in versions(1):
            assert a == b and b == a
        for b in versions(2):
            assert a != b and b != a


def test_recursive_nan_equality_in_cells_and_relations():
    def metadata(x):
        return {
            "data": [(float("nan"), {complex(x, np.nan), 4})],
            "lookup": {float("nan"): (float("nan"),)},
        }

    state = State(0, {(0,): metadata(1)}, relations=metadata(1))
    other = State(0, state.as_array(), relations=metadata(1))
    restored = pickle.loads(pickle.dumps(other))
    assert state == other == restored == state
    assert state != State(0, state.values, relations=metadata(2))
    assert state != State(0, {(0,): metadata(2)}, relations=metadata(1))

    x, y = float("nan"), float("nan")
    left = State(0, {(0,): {x: 1, y: 2}})
    right = State(0, {(0,): {y: 1, x: 2}})
    assert left == pickle.loads(pickle.dumps(left)) == right == left


@pytest.mark.parametrize("address", [0.0, False, True, np.int64(0)])
def test_box_support_requires_python_integer_keys_on_every_slice(address):
    index = int(address)
    dense = seeds.dense([[0, 1]])
    mapped = State(0, dense.as_mapping())
    keys = (0, address) if index else (address, 1)
    support = tuple((key,) for key in keys)
    invalid = State(0, {(0, key): i for i, key in enumerate(keys)})
    assert invalid != mapped and invalid != dense and dense != invalid
    with pytest.raises(ValueError, match="Cartesian box"):
        invalid.as_array()
    with pytest.raises(ValueError, match="Cartesian box"):
        validate_state(_program(), invalid)
    with pytest.raises(ValueError, match="support"):
        State(0, dense.values, support)
    with pytest.raises(ValueError, match="support"):
        State(0, mapped.values, support)
    with pytest.raises(ValueError, match="support"):
        State(0, {(0, index): 0, (1, address): 0})
    for state in (dense, mapped):
        assert (0, address) not in state
        with pytest.raises(KeyError):
            state[0, address]
        for boundary in (None, Constant(0), Wrap(), Edge(), Reflect(), Symmetric()):
            space = spaces.cartesian(1, boundary=boundary)
            with pytest.raises(TypeError, match="integers"):
                spaces.read(space, state, (0, address))
            with pytest.raises(KeyError, match="history"):
                spaces.read(space, state, (1, address))
            with pytest.raises(ValueError, match="Cartesian box"):
                spaces.read(space, invalid, (0, index))


def test_irregular_support_shape_uses_site_count_and_slices_keep_it():
    state = State(4, {(t, i, i): i for t in (4, 5) for i in (0, 2, 5)})
    assert state.shape == (2, 3)
    assert state[1:].shape == (1, 3)
    with pytest.raises(ValueError, match="Cartesian box"):
        state.as_array()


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
    assert mapped.shape == mapped.as_array().shape == dense.shape == (3, 2, 3)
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


@pytest.mark.parametrize(
    "invalid", [-1, True, False, 1.0, np.int64(2), None, ("t", "x")]
)
def test_space_rejects_invalid_spatial_rank(invalid) -> None:
    with pytest.raises(ValueError, match="spatial_ndim"):
        spaces.cartesian(invalid)


def test_space_takes_spatial_rank_without_axis_labels() -> None:
    assert [field.name for field in fields(spaces.Space)] == [
        "spatial_ndim",
        "boundary",
        "coordinates",
    ]
    with pytest.raises(TypeError, match="axes"):
        spaces.cartesian(axes=("t", "x"))  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        spaces.relational(("t", "v"))  # type: ignore[call-arg]

    for rank in (0, 1, 2, 3, 6):
        space = spaces.cartesian(spatial_ndim=rank)
        assert space == spaces.Space(rank, None, spaces.box_coordinates)
        assert space.spatial_ndim == rank
        assert space.ndim == rank + 1
        state = seeds.dense(np.zeros((1,) * space.ndim, dtype=int))
        assert space.coordinates(state) == ((0,) * rank,)
        assert spaces.read(space, state, (0,) * space.ndim) == 0


def test_relational_space_uses_one_ordered_vertex_component() -> None:
    vertices = spaces.relational()
    line = spaces.cartesian(1)
    assert vertices.spatial_ndim == line.spatial_ndim == 1
    assert vertices != line
    state = seeds.relational({(4, "b"): 1, (4, "a"): 0})
    assert vertices.coordinates(state) == (("b",), ("a",))
    with pytest.raises(ValueError, match="vertex component"):
        spaces.Space(2, None, spaces.relation_coordinates)
    with pytest.raises(ValueError):
        spaces.relation_coordinates(seeds.dense([[0, 1]]))
    with pytest.raises(ValueError):
        spaces.relation_coordinates(State(0, {(0, 0, 0): 1}))


def test_boundary_types_and_constant_alphabet_validation() -> None:
    assert Boundary is spaces.Boundary
    assert Boundary == Constant | Wrap | Edge | Reflect | Symmetric | None
    assert spaces.constant(1) == Constant(1)
    with pytest.raises(TypeError, match="boundary"):
        spaces.cartesian(1, boundary=("constant", 0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="constant boundary"):
        SimpleProgram(
            space=spaces.cartesian(1, boundary=Constant(2)),
            alphabet=(0, 1),
            neighborhood=((0, 0),),
            rule=_identity_rule,
        )


@pytest.mark.parametrize(
    "kind, helper, normalize",
    [
        (Wrap, spaces.wrap, spaces.box_wrap),
        (Edge, spaces.edge, spaces.box_edge),
        (Reflect, spaces.reflect, spaces.box_reflect),
        (Symmetric, spaces.symmetric, spaces.box_symmetric),
    ],
)
def test_boundary_helpers_and_box_normalizers(kind, helper, normalize):
    assert helper() == kind() == kind(normalize)
    with pytest.raises(
        TypeError, match=f"{kind.__name__} normalization must be callable"
    ):
        kind(None)

    state = seeds.dense([[[0, 1, 2]]])
    vertices = seeds.relational({(0, "a"): 1}, {})
    for address in ((True, 1), (0, 1.5), ("x", 0)):
        with pytest.raises(TypeError, match="integers"):
            normalize(address, state)
    for address in ((0,), (0, 1, 2)):
        with pytest.raises(ValueError, match="rank"):
            normalize(address, state)
    with pytest.raises(ValueError, match="Cartesian box"):
        normalize((0,), vertices)


@pytest.mark.parametrize(
    "boundary", [Constant(0), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_boundary_survives_pickle(boundary: Boundary) -> None:
    space = spaces.cartesian(1, boundary=boundary)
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
                spatial_ndim=1,
                boundary=spaces.constant(0),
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
