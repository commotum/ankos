"""Cross-check Cartesian execution against the scalar coordinate semantics."""

from __future__ import annotations

import pickle
from itertools import islice, product
from time import perf_counter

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
    State,
    alphabets,
    evolve,
    neighborhoods,
    rollout,
    rules,
    seeds,
    spaces,
    step,
)
from ca._numpy import gather_neighbors, numpy_ineligibility_reason
from ca.catalog.automata import elementary_ca as eca
from ca.core.states import _cell_array


def _parity(program: SimpleProgram, initial: State, limit: int = 4) -> Episode:
    expected = rollout(program, initial, limit, backend="python")
    actual = rollout(program, initial, limit, backend="numpy")
    assert actual == expected
    np.testing.assert_array_equal(actual.to_array(), expected.to_array())
    return actual


@pytest.mark.parametrize(
    "boundary", [Fixed(0), Fixed(1), Periodic(), Reflective(), Clamp()]
)
@pytest.mark.parametrize("width", [1, 2, 7, 15])
def test_all_elementary_rules(width, boundary):
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    initial = seeds.dense(([1, 0, 0, 0, 1, 0, 1, 1] * 2)[:width])
    for program in eca.programs(spaces=(space,)):
        _parity(program, initial, 3)


@pytest.mark.parametrize("shape", [(), (5,), (1, 4), (3, 4), (2, 1, 3), (2, 3, 4)])
@pytest.mark.parametrize(
    "boundary", [Fixed(0), Fixed(1), Periodic(), Reflective(), Clamp()]
)
def test_scalar_rules_in_box_order(shape, boundary):
    rank = len(shape)
    space = spaces.cartesian(("t", "z", "y", "x")[: rank + 1], boundary=boundary)
    offsets = ((1, -1, 2)[:rank], (-1, 2, 0)[:rank], (0,) * rank)
    initial = seeds.dense(np.arange(24)[: int(np.prod(shape))].reshape(shape) % 7)
    program = SimpleProgram(
        space,
        tuple(range(7)),
        offsets,
        lambda obs: (obs[0] + 2 * obs[1] + 3 * obs[2]) % 7,
    )
    _parity(program, initial)


def test_strict_boundaries():
    space = spaces.cartesian(("t", "x"))
    initial = seeds.dense([1, 0])
    center = SimpleProgram(space, (0, 1), ((0,),), lambda obs: obs[0])
    _parity(center, initial)
    for offset in (-1, 1):
        exterior = SimpleProgram(space, (0, 1), ((offset,),), lambda obs: obs[0])
        for backend in ("auto", "numpy", "python"):
            with pytest.raises(KeyError):
                step(exterior, initial, backend=backend)


@pytest.mark.parametrize("boundary", [Fixed(1), Periodic(), Reflective(), Clamp()])
def test_offsets_larger_than_the_grid(boundary):
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=boundary),
        tuple(range(7)),
        ((10,), (-10,), (11,), (-12,), (0,), (100,), (-100,)),
        lambda obs: sum(i * v for i, v in enumerate(obs, 1)) % 7,
    )
    _parity(program, seeds.dense([1, 3, 2, 5, 0]))


@pytest.mark.parametrize("boundary", [Periodic(), Reflective(), Clamp()])
@pytest.mark.parametrize(
    "shape", [(1,), (2,), (4,), (3, 3), (1, 4), (3, 3, 3), (2, 1, 3), (1, 2, 3, 2)]
)
def test_gather_matches_each_spatial_read(shape, boundary):
    rank = len(shape)
    space = spaces.cartesian(("t", "w", "z", "y", "x")[: rank + 1], boundary=boundary)
    # Each cell stores its own coordinate so every axis of a read is observable.
    initial = seeds.dense(_cell_array(list(np.ndindex(shape)), shape))
    offsets = tuple(product((-1, 0, 1), repeat=rank)) + (
        (100, -10, 0, 1)[:rank],
        (-100, 10, -1, 0)[:rank],
        (2**100 + 1,) * rank,
        (-(2**100 + 1),) * rank,
    )
    neighbors = gather_neighbors(initial.values, offsets, boundary)
    assert neighbors.shape == (len(offsets), *shape)
    assert neighbors.dtype == object
    for source in space.coordinates(initial):
        addresses = neighborhoods.resolve(offsets, source, initial)
        expected = [spaces.read(space, initial, point) for point in addresses]
        assert neighbors[(slice(None), *source)].tolist() == expected


@pytest.mark.parametrize("shape", [(), (2, 3)])
def test_empty_neighborhood(shape):
    def constant(observed):
        assert observed == ()
        return 1

    space = spaces.cartesian(("t", "y", "x")[: len(shape) + 1])
    initial = seeds.dense(np.zeros(shape, dtype=np.int64))
    assert gather_neighbors(initial.values, (), None).shape == (0, *shape)
    for rule in (constant, rules.lookup_table("one", [1], (0, 1))):
        program = SimpleProgram(space, (0, 1), (), rule)
        assert _parity(program, initial).to_array()[1:].all()


@pytest.mark.parametrize(
    "value, dtype", [(0.5, np.float64), ("x", object), ((0, 0), object)]
)
def test_fixed_padding_preserves_exterior_values(value, dtype):
    initial = seeds.dense([1, 0, 0])
    neighbors = gather_neighbors(initial.values, ((-1,), (1,)), Fixed(value))
    assert neighbors.dtype == dtype
    assert neighbors.tolist() == [[value, 1, 0], [0, 0, value]]
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Fixed(value)),
        (0, 1, value),
        ((-1,),),
        lambda obs: obs[0],
    )
    episode = _parity(program, initial)
    assert type(episode.states[1][(1,)]) is int


def test_vectorized_fixed_float_boundary():
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Fixed(0.5)),
        (0, 1, 0.5),
        ((-1,),),
        Rule("shift", lambda obs: obs[0], vectorized=lambda neighbors: neighbors[0]),
    )
    episode = _parity(program, seeds.dense([1, 0, 1]))
    assert episode.states[1].values.dtype == np.float64
    assert episode.states[1].values.tolist() == [0.5, 1, 0]


def test_mixed_integer_reads_stay_exact():
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Fixed(-1)),
        lambda value: type(value) is int,
        ((-1,),),
        lambda obs: obs[0] ^ 1,
    )
    initial = seeds.dense(np.array([0, 1, 0], dtype=np.uint64))
    assert _parity(program, initial).states[1].values.tolist() == [-2, 1, 0]
    large = np.array([2**53 + 1])
    neighbors = gather_neighbors(large, ((-1,), (0,)), Fixed(0.5))
    assert neighbors.tolist() == [[0.5], [2**53 + 1]]


@pytest.mark.parametrize("start", [125, 127])
def test_integer_widening_on_first_or_later_steps(start):
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda x: type(x) is int,
        ((0,),),
        lambda obs: obs[0] + 1,
    )
    initial = seeds.dense(np.array([start], dtype=np.int8), time=-3)
    episode = _parity(program, initial, 5)
    for i, state in enumerate(episode.states):
        assert state.time == i - 3
        assert state[(0,)] == start + i
        assert state.values.dtype == (np.int8 if start + i < 128 else np.int64)
        assert not state.values.flags.writeable
    huge = _cell_array([2**80], (1,), dtype=np.dtype(np.int8))
    assert huge.dtype == object and huge[0] == 2**80


def test_vectorized_dtype_change_keeps_completed_steps_without_replaying():
    inputs = []

    def advance(neighbors):
        inputs.append(neighbors[0, 0].item())
        return neighbors[0] + (1 if neighbors[0, 0] < 2 else 0.25)

    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda value: True,
        ((0,),),
        Rule(
            "advance",
            lambda obs: obs[0] + (1 if obs[0] < 2 else 0.25),
            vectorized=advance,
        ),
    )
    episode = _parity(program, seeds.dense([0]), 5)
    assert inputs == [0, 1, 2, 2.25, 2.5]
    assert episode.states[2].values.dtype == np.int64
    assert episode.states[3].values.dtype == np.float64
    assert episode.states[-1][(0,)] == 2.75
    assert all(not state.values.flags.writeable for state in episode.states)


@pytest.mark.parametrize(
    "boundary, left",
    [
        (Fixed(("bg", 0)), ("bg", 0)),
        (Reflective(), ("inactive", 1)),
        (Clamp(), ("active", 0)),
    ],
)
def test_tuple_cells_at_boundaries_and_pickle(boundary, left):
    cells = [("active", 0), ("inactive", 1)]
    alphabet = (*cells, ("bg", 0))
    initial = seeds.dense(_cell_array(cells, (2,)))
    assert initial.values.shape == (2,)
    assert initial.values.tolist() == cells
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    for rule in (lambda obs: obs[0], rules.lookup_table("shift", alphabet, alphabet)):
        episode = _parity(SimpleProgram(space, alphabet, ((-1,),), rule), initial)
        assert episode.states[1].values.tolist() == [left, ("active", 0)]
        for state in episode.states:
            restored = pickle.loads(pickle.dumps(state))
            assert restored == state
            assert restored.values.dtype == object
            assert not restored.values.flags.writeable


@pytest.mark.parametrize("alphabet", [(0, 1), (0, 1, 2), (2, 0, 1), ("r", "g", "b")])
def test_lookup_table_big_endian_indexing_and_pickle(alphabet):
    size = len(alphabet)
    table = [alphabet[(i + i // size) % size] for i in range(size**3)]
    rule = rules.lookup_table("colors", table, alphabet, index=17)
    assert rule.index == 17
    assert pickle.loads(pickle.dumps(rule)) == rule
    patterns = list(product(alphabet, repeat=3))
    assert [rule(obs) for obs in patterns] == table
    result = rule.vectorized(np.asarray(patterns).T, *rule.parameters)
    assert result.tolist() == table
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Periodic()),
        alphabet,
        eca.NEIGHBORHOOD,
        rule,
    )
    _parity(program, seeds.dense([*alphabet, alphabet[-1]]))


def test_lookup_table_validation_and_singleton_alphabet():
    for alphabet in ((), [0, 1], (0, 1, 0), (False, 0), ([1], [1])):
        with pytest.raises(ValueError):
            rules.lookup_table("bad", (0,), alphabet)
    for alphabet, length in (((0, 1), 0), ((0, 1), 3), ((0, 1, 2), 8), ((0,), 2)):
        with pytest.raises(ValueError):
            rules.lookup_table("bad", [0] * length, alphabet)
    rule = rules.lookup_table("singleton", ["a"], ("a",))
    assert rule(()) == rule(("a", "a", "a")) == "a"
    program = SimpleProgram(spaces.cartesian(("t", "x")), ("a",), ((0,), (0,)), rule)
    _parity(program, seeds.dense(["a", "a"]))
    binary = rules.lookup_table("binary", (1, 0), (0, 1))
    for obs in ((0, 0), (-1,), (2,)):
        with pytest.raises(ValueError):
            binary(obs)
        with pytest.raises(ValueError):
            binary.vectorized(np.array(obs), *binary.parameters)


def test_vectorized_eca_identity_and_pickle():
    rule = eca.rule(30)
    assert rule.vectorized is not None
    assert rule.parameters == ((0, 1, 1, 1, 1, 0, 0, 0),)
    assert pickle.loads(pickle.dumps(rule)) == rule
    assert pickle.loads(pickle.dumps(eca.program(30))) == eca.program(30)
    table = rules.lookup_table("30", rule.parameters[0], eca.ALPHABET)
    for obs in product(eca.ALPHABET, repeat=3):
        assert table(obs) == rule(obs)


@pytest.mark.parametrize(
    "alphabet, values, valid",
    [
        ((0, 1), np.array([False, True]), True),
        ([0, 1], np.array([0, 2], dtype=np.uint8), False),
        (tuple(range(4)), np.array([0, 1, 3]), True),
        (tuple(range(4)), np.array([0, -1, 2]), False),
        (tuple(range(4)), np.array(4), False),
        (frozenset({0, 3, 7}), np.array([0, 7]), True),
        ((0.5, 2.5), np.array([0.5, 1.5]), False),
        ((0, np.nan), np.array([np.nan]), False),
        ((2**53 + 1, 0.5), np.array([2**53]), False),
        ((2**63 + 1, -1), np.array([2**63], dtype=np.uint64), False),
        (("a", "b"), np.array(["b", "a"]), True),
        ((1j, 0), np.array([1j, 2j]), False),
        ((0, "b"), np.array([0, "b"], dtype=object), True),
        (lambda x: type(x) is int, np.array([0, 1], dtype=np.int32), True),
    ],
)
def test_array_membership(alphabet, values, valid):
    assert alphabets.accepts_array(alphabet, values) is valid


@pytest.mark.parametrize("backend", ["numpy", "python"])
def test_evolve_validates_once_and_advances_on_demand(backend):
    checked = []

    def accepts(value):
        checked.append(value)
        return value in (0, 1)

    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Periodic()),
        accepts,
        eca.NEIGHBORHOOD,
        eca.rule(30),
    )
    initial = seeds.dense([1, 0, 1], time=5)
    stream = evolve(program, initial, backend=backend)
    assert checked == [1, 0, 1]
    assert next(stream) is initial
    assert len(checked) == 3
    states = tuple(islice(stream, 6))
    assert len(checked) == 7 * 3
    assert states == rollout(program, initial, 6, backend="python").states[1:]


def test_auto_calls_vectorized_hook_and_python_bypasses_it():
    calls = []

    def invert(neighbors):
        calls.append(neighbors.shape)
        neighbors[0] ^= 1
        return neighbors[0]

    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        (0, 1),
        ((0,),),
        Rule("invert", lambda obs: 1 - obs[0], vectorized=invert),
    )
    initial = seeds.dense([0, 1])
    expected = rollout(program, initial, 4, backend="python")
    assert not calls
    assert step(program, initial) == expected.states[1]
    assert rollout(program, initial, 4) == expected
    assert calls == [(1, 2)] * 5
    assert initial.values.tolist() == [0, 1]


@pytest.mark.parametrize(
    "result, error, message",
    [
        ([0, 1], TypeError, "ndarray"),
        (np.zeros((1, 2)), ValueError, "shape"),
        (np.array([0, 2]), ValueError, "outside Alphabet"),
    ],
)
def test_invalid_vectorized_results_are_rejected(result, error, message):
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        (0, 1),
        ((0,),),
        Rule("broken", lambda obs: obs[0], vectorized=lambda neighbors: result),
    )
    initial = seeds.dense([0, 1])
    for backend in ("auto", "numpy"):
        with pytest.raises(error, match=message):
            step(program, initial, backend=backend)
    assert step(program, initial, backend="python").values.tolist() == [0, 1]


@pytest.mark.parametrize(
    "boundary, reason",
    [
        (Periodic, "Periodic boundaries must use box_wrap"),
        (Reflective, "Reflective boundaries must use box_reflect"),
        (Clamp, "Clamp boundaries must use box_clamp"),
    ],
)
def test_custom_normalizers_require_python(boundary, reason):
    space = spaces.cartesian(("t", "x"), boundary=boundary(lambda address, state: (2,)))
    program = SimpleProgram(space, (0, 1, 2, 3), ((-1,),), lambda obs: obs[0])
    initial = seeds.dense([0, 1, 2, 3])
    assert numpy_ineligibility_reason(program, initial) == reason
    expected = rollout(program, initial, 2, backend="python")
    assert expected.states[1].values.tolist() == [2, 0, 1, 2]
    assert rollout(program, initial, 2, backend="auto") == expected
    with pytest.raises(ValueError, match=reason):
        step(program, initial, backend="numpy")
    with pytest.raises(ValueError, match=reason):
        evolve(program, initial, backend="numpy")
    with pytest.raises(ValueError, match=reason):
        rollout(program, initial, 0, backend="numpy")


def test_numpy_rejects_ineligible_inputs_and_auto_falls_back():
    line = spaces.cartesian(("t", "x"), boundary=Fixed(0))
    dense = seeds.dense([1, 0])
    mapped = State(0, (2,), dense.as_mapping())
    relational = seeds.relational({"a": 0, "b": 1}, {})
    for space, neighborhood, initial in (
        (spaces.relational(), neighborhoods.current, relational),
        (line, neighborhoods.current, dense),
        (line, ((0.5,),), dense),
        (line, ((True,),), dense),
        (line, ((0,),), mapped),
    ):
        program = SimpleProgram(space, (0, 1), neighborhood, lambda obs: obs[0])
        assert numpy_ineligibility_reason(program, initial)
        assert rollout(program, initial, 2) == rollout(
            program, initial, 2, backend="python"
        )
        with pytest.raises(ValueError, match="numpy"):
            step(program, initial, backend="numpy")
        with pytest.raises(ValueError, match="numpy"):
            evolve(program, initial, backend="numpy")
        with pytest.raises(ValueError, match="numpy"):
            rollout(program, initial, 0, backend="numpy")


@pytest.mark.parametrize("operation, args", [(step, ()), (evolve, ()), (rollout, (0,))])
def test_backend_validation_is_eager(operation, args):
    with pytest.raises(ValueError, match="backend"):
        operation(eca.program(30), eca.centered_seed(3), *args, backend="gpu")


@pytest.mark.parametrize("shape", [(), (5,), (2, 3)])
@pytest.mark.parametrize("boundary", [None, Reflective(), Clamp()])
@pytest.mark.parametrize("backend", ["numpy", "auto"])
def test_numeric_episodes_share_one_read_only_buffer(shape, boundary, backend):
    space = spaces.cartesian(("t", "x", "y")[: len(shape) + 1], boundary=boundary)
    rule = rules.lookup_table("invert", (1, 0), (0, 1))
    offset = (0,) * len(shape) if boundary is None else (-1,) * len(shape)
    program = SimpleProgram(space, (0, 1), (offset,), rule)
    initial = seeds.dense(np.zeros(shape, dtype=np.int64), time=8, relations={"k": [0]})
    episode = rollout(program, initial, 4, backend=backend)
    buffer = episode.to_array()
    assert buffer is episode.to_array()
    assert buffer.flags.c_contiguous and not buffer.flags.writeable
    assert buffer.shape == (5, *shape)
    for i, state in enumerate(episode.states):
        assert state.time == 8 + i and state.relations == initial.relations
        assert state.values.base is buffer
        assert not state.values.flags.writeable
        assert np.shares_memory(state.values, buffer[i, ...])
        np.testing.assert_array_equal(state.values, buffer[i])
        assert (state.values == i % 2).all()
        with pytest.raises(ValueError):
            state.values[...] = 0
    with pytest.raises(ValueError):
        buffer[...] = 0
    restored = pickle.loads(pickle.dumps(episode))
    assert restored == episode
    assert not restored.to_array().flags.writeable


def test_to_array_stacks_out_of_order_views():
    program = eca.program(30)
    buffer = rollout(program, eca.centered_seed(7), 3, backend="numpy").to_array()
    states = tuple(State(i, (7,), buffer[j]) for i, j in enumerate((0, 2, 1, 3)))
    array = Episode(program, states).to_array()
    np.testing.assert_array_equal(array, buffer[[0, 2, 1, 3]])
    assert not array.flags.writeable


def test_short_rollouts_keep_the_seed_and_detach_hook_results():
    result = np.array([1, 0])
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        (0, 1),
        ((0,),),
        Rule("invert", lambda obs: 1 - obs[0], vectorized=lambda neighbors: result),
    )
    initial = seeds.dense([0, 1])
    assert rollout(program, initial, 0, backend="numpy").states[0] is initial
    episode = rollout(program, initial, 1, backend="numpy")
    assert episode.states[0] is initial
    result[:] = 0
    assert episode.states[1].values.tolist() == [1, 0]
    assert not episode.states[1].values.flags.writeable


def test_object_hook_results_freeze_mutable_cells():
    cell = {"labels": ["a"]}
    result = np.empty(1, dtype=object)
    result[0] = cell
    result.setflags(write=False)
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda value: True,
        (),
        Rule("label", lambda obs: cell, vectorized=lambda neighbors: result),
    )
    episode = rollout(program, seeds.dense([0]), 3, backend="numpy")
    cell["labels"].append("b")
    for state in episode.states[1:]:
        assert state[(0,)] == {"labels": ("a",)}
        with pytest.raises(TypeError):
            state[(0,)]["labels"] = ()


def test_rule_30_speed_and_scalar_prefix():
    program = eca.program(30)
    initial = seeds.dense([0] * 128 + [1] + [0] * 127)
    start = perf_counter()
    episode = rollout(program, initial, 200, backend="numpy")
    assert perf_counter() - start < 1.0
    assert episode.to_array().shape == (201, 256)
    assert episode.states[:6] == rollout(program, initial, 5, backend="python").states
