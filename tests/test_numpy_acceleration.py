"""Cross-check Cartesian execution against the scalar coordinate semantics."""

from __future__ import annotations

import pickle
from itertools import islice, product
from time import perf_counter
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
    State,
    Symmetric,
    Wrap,
    alphabets,
    evolve,
    neighborhoods,
    rollout,
    rules,
    seeds,
    spaces,
    step,
)
from ca._numpy import _symmetric_indices, gather_neighbors, numpy_ineligibility_reason
from ca.catalog.automata import elementary_ca as eca
from ca.core.states import _cell_array, _stack_arrays


def _parity(program: SimpleProgram, initial: State, limit: int = 4) -> Episode:
    expected = rollout(program, initial, limit, backend="python")
    actual = rollout(program, initial, limit, backend="numpy")
    assert actual == expected
    np.testing.assert_array_equal(actual.as_array(), expected.as_array())
    return actual


@pytest.mark.parametrize(
    "boundary", [Constant(0), Constant(1), Wrap(), Edge(), Reflect(), Symmetric()]
)
@pytest.mark.parametrize("width", [1, 2, 7, 15])
def test_all_elementary_rules(width, boundary):
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    initial = seeds.dense([([1, 0, 0, 0, 1, 0, 1, 1] * 2)[:width]])
    for program in eca.programs(spaces=(space,)):
        _parity(program, initial, 3)


@pytest.mark.parametrize("shape", [(), (5,), (1, 4), (3, 4), (2, 1, 3), (2, 3, 4)])
@pytest.mark.parametrize(
    "boundary", [Constant(0), Constant(1), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_scalar_rules_in_box_order(shape, boundary):
    rank = len(shape)
    space = spaces.cartesian(("t", "z", "y", "x")[: rank + 1], boundary=boundary)
    spatial = ((1, -1, 2)[:rank], (-1, 2, 0)[:rank], (0,) * rank)
    initial = seeds.dense(np.arange(24)[: int(np.prod(shape))].reshape(1, *shape) % 7)
    program = SimpleProgram(
        space,
        tuple(range(7)),
        tuple((0, *offset) for offset in spatial),
        lambda obs: (obs[0] + 2 * obs[1] + 3 * obs[2]) % 7,
    )
    _parity(program, initial)


def test_strict_boundaries():
    space = spaces.cartesian(("t", "x"))
    initial = seeds.dense([[1, 0]])
    center = SimpleProgram(space, (0, 1), ((0, 0),), lambda obs: obs[0])
    _parity(center, initial)
    for offset in (-1, 1):
        exterior = SimpleProgram(space, (0, 1), ((0, offset),), lambda obs: obs[0])
        for backend in ("auto", "numpy", "python"):
            with pytest.raises(KeyError):
                step(exterior, initial, backend=backend)


@pytest.mark.parametrize(
    "boundary", [None, Constant(0), Wrap(), Edge(), Reflect(), Symmetric()]
)
@pytest.mark.parametrize("dt", [-3, 1])
def test_gather_checks_every_time_before_spatial_reads(boundary, dt):
    window = np.arange(6).reshape(2, 3)
    for offsets in (((dt, 0),), ((0, -1), (dt, 99))):
        with pytest.raises(KeyError, match="outside State history"):
            gather_neighbors(window, offsets, boundary)


@pytest.mark.parametrize(
    "boundary, mode",
    [
        (Constant(0), "constant"),
        (Wrap(), "wrap"),
        (Edge(), "edge"),
        (Reflect(), "reflect"),
        (Symmetric(), "symmetric"),
    ],
)
@pytest.mark.parametrize(
    "shape", [(1,), (2,), (5,), (1, 4), (4, 1), (3, 5), (1, 2, 1), (2, 3, 5)]
)
def test_cartesian_reads_and_gathers_match_numpy_pad(shape, boundary, mode):
    grid = np.arange(1, np.prod(shape) + 1).reshape(shape)
    state = seeds.dense(grid[None], start_time=7)
    axes = ("t", "z", "y", "x")[: grid.ndim + 1]
    space = spaces.cartesian(axes, boundary=boundary)

    # Cross several widths on every axis, including mixed-sign corners.
    pad = 13
    kwargs = (
        {"constant_values": boundary.value} if isinstance(boundary, Constant) else {}
    )
    padded = np.pad(grid, pad, mode=mode, **kwargs)
    shifts = (-pad, -2, -1, 0, 1, 2, pad)
    offsets = tuple((0, *delta) for delta in product(shifts, repeat=grid.ndim))
    gathered = gather_neighbors(state.as_array(), offsets, boundary)
    assert gathered.shape == (len(offsets), *shape)
    for source in np.ndindex(shape):
        for i, offset in enumerate(offsets):
            address = tuple(x + d for x, d in zip(source, offset[1:]))
            expected = padded[tuple(pad + x for x in address)]
            assert spaces.read(space, state, (7, *address)) == expected
            assert gathered[(i, *source)] == expected


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7])
def test_symmetric_indices_at_arbitrary_distance(size):
    grid = np.arange(size)
    state = seeds.dense(grid[None])
    # Read a full row from a bounded sample of NumPy's repeating pattern.
    period = 2 * size
    padded = np.pad(grid, (0, period), mode="symmetric")
    for delta in (-(10**100), -(10**30), -17, 17, 10**30, 10**100):
        start = delta % period
        expected = padded[start : start + size]
        indices = _symmetric_indices(size, delta)
        assert indices.dtype == np.intp
        np.testing.assert_array_equal(indices, expected)
        for i in range(size):
            assert spaces.box_symmetric((i + delta,), state) == (expected[i],)


@pytest.mark.parametrize(
    "boundary", [Constant(1), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_offsets_larger_than_the_grid(boundary):
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=boundary),
        tuple(range(7)),
        tuple(
            (0, d)
            for d in (10, -10, 11, -12, 0, 10**30, -(10**30), 10**100, -(10**100))
        ),
        lambda obs: sum(i * v for i, v in enumerate(obs, 1)) % 7,
    )
    _parity(program, seeds.dense([[1, 3, 2, 5, 0]]))


@pytest.mark.parametrize(
    "boundary", [Constant(()), Wrap(), Edge(), Reflect(), Symmetric()]
)
@pytest.mark.parametrize(
    "shape", [(1,), (2,), (4,), (3, 3), (1, 4), (3, 3, 3), (2, 1, 3), (1, 2, 3, 2)]
)
def test_gather_matches_each_spatial_read(shape, boundary):
    rank = len(shape)
    space = spaces.cartesian(("t", "w", "z", "y", "x")[: rank + 1], boundary=boundary)
    # Each cell stores its own coordinate so every axis of a read is observable.
    initial = seeds.dense(_cell_array(list(np.ndindex(shape)), (1, *shape)))
    spatial = tuple(product((-1, 0, 1), repeat=rank)) + (
        (100, -10, 0, 1)[:rank],
        (-100, 10, -1, 0)[:rank],
        (2**100 + 1,) * rank,
        (-(2**100 + 1),) * rank,
        (10**100, -(10**100), 10**30, -(10**30))[:rank],
        (-(10**100), 10**100, -(10**30), 10**30)[:rank],
    )
    offsets = tuple((0, *offset) for offset in spatial)
    neighbors = gather_neighbors(initial.values, offsets, boundary)
    assert neighbors.shape == (len(offsets), *shape)
    assert neighbors.dtype == object
    for source in space.coordinates(initial):
        addresses = neighborhoods.resolve(offsets, (0, *source), initial)
        expected = [spaces.read(space, initial, point) for point in addresses]
        assert neighbors[(slice(None), *source)].tolist() == expected


@pytest.mark.parametrize("shape", [(), (2, 3)])
def test_empty_neighborhood(shape):
    def constant(observed):
        assert observed == ()
        return 1

    space = spaces.cartesian(("t", "y", "x")[: len(shape) + 1])
    initial = seeds.dense(np.zeros((1, *shape), dtype=np.int64))
    assert gather_neighbors(initial.values, (), None).shape == (0, *shape)
    for rule in (constant, rules.lookup_table("one", [1], (0, 1))):
        program = SimpleProgram(space, (0, 1), (), rule)
        assert _parity(program, initial).as_array()[1:].all()


@pytest.mark.parametrize(
    "value, dtype", [(0.5, object), (10**100, object), ("x", object), ((0, 0), object)]
)
def test_constant_padding_preserves_exterior_values(value, dtype):
    initial = seeds.dense([[1, 0, 0]])
    neighbors = gather_neighbors(initial.values, ((0, -1), (0, 1)), Constant(value))
    assert neighbors.dtype == dtype
    assert neighbors.tolist() == [[value, 1, 0], [0, 0, value]]
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Constant(value)),
        (0, 1, value),
        ((0, -1),),
        lambda obs: obs[0],
    )
    episode = _parity(program, initial)
    assert type(episode[1, 1]) is int


def test_vectorized_constant_float_boundary():
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Constant(0.5)),
        (0, 1, 0.5),
        ((0, -1),),
        Rule("shift", lambda obs: obs[0], vectorized=lambda neighbors: neighbors[0]),
    )
    episode = _parity(program, seeds.dense([[1, 0, 1]]))
    assert episode.values.dtype == object
    assert episode.values[1].tolist() == [0.5, 1, 0]
    assert [type(v) for v in episode.values[1]] == [float, int, int]


@pytest.mark.parametrize(
    "interior, exterior", [(True, 1), (1, False), (0.5, 1j), (1j, 1), (0.5, 1)]
)
def test_constant_mixed_categories_stay_distinct_for_every_lag(interior, exterior):
    window = np.full((2, 2), interior)
    neighbors = gather_neighbors(window, ((0, -1), (-1, 0)), Constant(exterior))
    assert neighbors.dtype == object
    assert type(neighbors[0, 0]) is type(exterior)
    assert all(type(x) is type(interior) for x in neighbors.flat[1:])


def test_mixed_integer_reads_stay_exact():
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Constant(-1)),
        lambda value: type(value) is int,
        ((0, -1),),
        lambda obs: obs[0] ^ 1,
    )
    initial = seeds.dense(np.array([[0, 1, 0]], dtype=np.uint64))
    assert _parity(program, initial).values[1].tolist() == [-2, 1, 0]
    large = np.array([[2**53 + 1]])
    neighbors = gather_neighbors(large, ((0, -1), (0, 0)), Constant(0.5))
    assert neighbors.tolist() == [[0.5], [2**53 + 1]]


@pytest.mark.parametrize("start", [125, 127])
def test_integer_widening_on_first_or_later_steps(start):
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda x: type(x) is int,
        ((0, 0),),
        lambda obs: obs[0] + 1,
    )
    initial = seeds.dense(np.array([[start]], dtype=np.int8), start_time=-3)
    episode = _parity(program, initial, 5)
    assert episode.values.dtype == np.int64
    assert not episode.values.flags.writeable
    for i in range(len(episode)):
        state = episode[i : i + 1]
        assert state.time == i - 3
        assert state[i - 3, 0] == start + i
    stream = evolve(program, initial)
    for i in range(6):
        assert next(stream).values.dtype == (np.int8 if start + i < 128 else np.int64)
    huge = _cell_array([2**80], (1,), dtype=np.dtype(np.int8))
    assert huge.dtype == object and huge[0] == 2**80


def test_vectorized_dtype_change_keeps_completed_steps_without_replaying():
    inputs = []

    def advance(neighbors):
        inputs.append(neighbors[0, 0])
        return neighbors[0] + (1 if neighbors[0, 0] < 2 else 0.25)

    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda value: True,
        ((0, 0),),
        Rule(
            "advance",
            lambda obs: obs[0] + (1 if obs[0] < 2 else 0.25),
            vectorized=advance,
        ),
    )
    episode = _parity(program, seeds.dense([[0]]), 5)
    assert inputs == [0, 1, 2, 2.25, 2.5]
    assert episode.values.dtype == object
    assert [type(episode[t, 0]) for t in episode.times] == [int] * 3 + [float] * 3
    assert episode[5, 0] == 2.75
    assert not episode.values.flags.writeable
    resumed = rollout(program, episode[-1:], 2, backend="numpy")
    assert resumed.data == rollout(program, seeds.dense([[0]]), 7, backend="numpy")[5:]
    assert all(type(resumed[t, 0]) is float for t in resumed.times)


@pytest.mark.parametrize("backend", ["python", "numpy"])
@pytest.mark.parametrize("history", [1, 2])
@pytest.mark.parametrize("limit", [1, 3, 5])
def test_restart_keeps_exact_categories_across_heterogeneous_frames(
    backend, history, limit
):
    # Every transition depends on the observed Python type, including 1 vs True.
    cycle = {int: 0.5, float: 1j, complex: "on", str: True, bool: 1}

    def advance(observed):
        return cycle[type(observed[0])]

    def vectorized(neighbors):
        return np.asarray([cycle[type(x)] for x in neighbors[0].tolist()])

    rule = Rule("cycle", advance, vectorized=vectorized)
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda x: type(x) in cycle,
        ((0, 0), (1 - history, 0)),
        rule,
    )
    initial = seeds.dense([[1]] * history, start_time=1 - history)
    episode = rollout(program, initial, limit, backend=backend)
    assert episode.values.dtype == object
    extra = 6
    resumed = rollout(program, episode[-history:], extra, backend=backend)
    full = rollout(program, initial, limit + extra, backend=backend)
    assert resumed.data == full[limit:]
    for timeline in (episode, resumed, full):
        for t in timeline.times:
            expected = (int, float, complex, str, bool)[max(0, t) % 5]
            assert type(timeline[t, 0]) is type(full[t, 0]) is expected
            assert type(timeline.as_array()[t - timeline.start_time, 0]) is expected


@pytest.mark.parametrize("backend", ["python", "numpy"])
@pytest.mark.parametrize(
    "dtype, output, expected",
    [
        (np.float16, 0.1, np.float64),
        (np.float32, 0.1, np.float64),
        (np.float32, 1e100, np.float64),
        (np.float32, 0.25, np.float32),
        (np.complex64, complex(np.nan, 0.1), np.complex128),
        (np.complex64, complex(0.1, np.nan), np.complex128),
        (np.complex64, complex(np.nan, 0.25), np.complex64),
        (np.complex64, complex(0.25, np.nan), np.complex64),
    ],
)
def test_narrow_float_and_complex_cells_widen_only_when_needed(
    backend, dtype, output, expected
):
    program = SimpleProgram(
        spaces.cartesian(("t",)), lambda x: True, ((0,),), lambda observed: output
    )
    initial = seeds.dense(np.array([0], dtype=dtype))
    later = step(program, initial, backend=backend)
    assert later.values.dtype == expected
    assert later == seeds.dense([output], start_time=1)
    for part in ("real", "imag"):
        actual = getattr(later[1,], part)
        exact = getattr(output, part)
        assert actual == exact or (np.isnan(actual) and np.isnan(exact))
    if isinstance(output, complex):
        assert seeds.dense([output]).values.dtype == np.complex128


@pytest.mark.parametrize(
    "boundary, left",
    [
        (Constant(("bg", 0)), ("bg", 0)),
        (Wrap(), ("inactive", 1)),
        (Edge(), ("active", 0)),
        (Reflect(), ("inactive", 1)),
        (Symmetric(), ("active", 0)),
    ],
)
def test_tuple_cells_at_boundaries_and_pickle(boundary, left):
    cells = [("active", 0), ("inactive", 1)]
    alphabet = (*cells, ("bg", 0))
    initial = seeds.dense(_cell_array(cells, (1, 2)))
    assert initial.values.shape == (1, 2)
    assert initial.values.tolist() == [cells]
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    for rule in (lambda obs: obs[0], rules.lookup_table("shift", alphabet, alphabet)):
        episode = _parity(SimpleProgram(space, alphabet, ((0, -1),), rule), initial)
        assert episode.values[1].tolist() == [left, ("active", 0)]
        for i in range(len(episode)):
            state = episode[i : i + 1]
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
        spaces.cartesian(("t", "x"), boundary=Wrap()),
        alphabet,
        eca.NEIGHBORHOOD,
        rule,
    )
    _parity(program, seeds.dense([[*alphabet, alphabet[-1]]]))


def test_lookup_table_validation_and_singleton_alphabet():
    for alphabet in ((), [0, 1], (0, 1, 0), (False, 0), ([1], [1])):
        with pytest.raises(ValueError):
            rules.lookup_table("bad", (0,), alphabet)
    for alphabet, length in (((0, 1), 0), ((0, 1), 3), ((0, 1, 2), 8), ((0,), 2)):
        with pytest.raises(ValueError):
            rules.lookup_table("bad", [0] * length, alphabet)
    rule = rules.lookup_table("singleton", ["a"], ("a",))
    assert rule(()) == rule(("a", "a", "a")) == "a"
    program = SimpleProgram(
        spaces.cartesian(("t", "x")), ("a",), ((0, 0), (0, 0)), rule
    )
    _parity(program, seeds.dense([["a", "a"]]))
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
        spaces.cartesian(("t", "x"), boundary=Wrap()),
        accepts,
        eca.NEIGHBORHOOD,
        eca.rule(30),
    )
    initial = seeds.dense([[1, 0, 1]], start_time=5)
    stream = evolve(program, initial, backend=backend)
    assert checked == [1, 0, 1]
    assert next(stream) is initial
    assert len(checked) == 3
    states = tuple(islice(stream, 6))
    assert len(checked) == 7 * 3
    episode = rollout(program, initial, 6, backend="python")
    assert states == tuple(episode[i : i + 1] for i in range(1, 7))


def test_auto_calls_vectorized_hook_and_python_bypasses_it():
    calls = []

    def invert(neighbors):
        calls.append(neighbors.shape)
        neighbors[0] ^= 1
        return neighbors[0]

    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        (0, 1),
        ((0, 0),),
        Rule("invert", lambda obs: 1 - obs[0], vectorized=invert),
    )
    initial = seeds.dense([[0, 1]])
    expected = rollout(program, initial, 4, backend="python")
    assert not calls
    assert step(program, initial) == expected[1:2]
    assert rollout(program, initial, 4) == expected
    assert calls == [(1, 2)] * 5
    assert initial.values.tolist() == [[0, 1]]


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
        ((0, 0),),
        Rule("broken", lambda obs: obs[0], vectorized=lambda neighbors: result),
    )
    initial = seeds.dense([[0, 1]])
    for backend in ("auto", "numpy"):
        with pytest.raises(error, match=message):
            step(program, initial, backend=backend)
    assert step(program, initial, backend="python").values.tolist() == [[0, 1]]


@pytest.mark.parametrize(
    "boundary, reason",
    [
        (Wrap, "Wrap boundaries must use box_wrap"),
        (Edge, "Edge boundaries must use box_edge"),
        (Reflect, "Reflect boundaries must use box_reflect"),
        (Symmetric, "Symmetric boundaries must use box_symmetric"),
    ],
)
def test_custom_normalizers_require_python(boundary, reason):
    space = spaces.cartesian(("t", "x"), boundary=boundary(lambda address, state: (2,)))
    program = SimpleProgram(space, (0, 1, 2, 3), ((0, -1),), lambda obs: obs[0])
    initial = seeds.dense([[0, 1, 2, 3]])
    assert numpy_ineligibility_reason(program, initial) == reason
    expected = rollout(program, initial, 2, backend="python")
    assert expected.values[1].tolist() == [2, 0, 1, 2]
    assert rollout(program, initial, 2, backend="auto") == expected
    with pytest.raises(ValueError, match=reason):
        step(program, initial, backend="numpy")
    with pytest.raises(ValueError, match=reason):
        evolve(program, initial, backend="numpy")
    with pytest.raises(ValueError, match=reason):
        rollout(program, initial, 0, backend="numpy")


def test_numpy_rejects_ineligible_inputs_and_auto_falls_back():
    line = spaces.cartesian(("t", "x"), boundary=Constant(0))
    dense = seeds.dense([[1, 0]])
    mapped = State(0, dense.as_mapping())
    relational = seeds.relational({(0, "a"): 0, (0, "b"): 1}, {})
    for space, neighborhood, initial in (
        (spaces.relational(), neighborhoods.current, relational),
        (line, neighborhoods.current, dense),
        (line, ((0, True),), dense),
        (line, ((0, 0),), mapped),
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


def test_fractional_offsets_cannot_be_resolved_as_constant_exterior_reads():
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Constant(0)), (0, 1), ((0, 0.5),), sum
    )
    initial = seeds.dense([[0, 1]])
    for backend in ("auto", "python"):
        with pytest.raises(TypeError, match="integers"):
            step(program, initial, backend=backend)
    with pytest.raises(ValueError, match="offsets must contain integers"):
        step(program, initial, backend="numpy")


@pytest.mark.parametrize("operation, args", [(step, ()), (evolve, ()), (rollout, (0,))])
def test_backend_validation_is_eager(operation, args):
    with pytest.raises(ValueError, match="backend"):
        operation(eca.program(30), eca.centered_seed(3), *args, backend="gpu")


@pytest.mark.parametrize("shape", [(), (5,), (2, 3)])
@pytest.mark.parametrize("boundary", [None, Wrap(), Edge(), Reflect(), Symmetric()])
@pytest.mark.parametrize("backend", ["numpy", "auto"])
def test_numeric_episodes_share_one_read_only_buffer(shape, boundary, backend):
    space = spaces.cartesian(("t", "x", "y")[: len(shape) + 1], boundary=boundary)
    rule = rules.lookup_table("invert", (1, 0), (0, 1))
    offset = (0,) * len(shape) if boundary is None else (-1,) * len(shape)
    program = SimpleProgram(space, (0, 1), ((0, *offset),), rule)
    initial = seeds.dense(
        np.zeros((1, *shape), dtype=np.int64), start_time=8, relations={"k": [0]}
    )
    episode = rollout(program, initial, 4, backend=backend)
    buffer = episode.as_array()
    assert np.shares_memory(buffer, episode.as_array())
    assert buffer.flags.c_contiguous and not buffer.flags.writeable
    assert buffer.shape == (5, *shape)
    for i in range(len(episode)):
        state = episode[i : i + 1]
        assert state.time == 8 + i and state.relations == initial.relations
        assert not state.values.flags.writeable
        assert np.shares_memory(state.values, buffer[i : i + 1])
        np.testing.assert_array_equal(state.values, buffer[i : i + 1])
        assert (state.values == i % 2).all()
        with pytest.raises(ValueError):
            state.values[...] = 0
    with pytest.raises(ValueError):
        buffer[...] = 0
    restored = pickle.loads(pickle.dumps(episode))
    assert restored == episode
    assert not restored.as_array().flags.writeable


def test_stable_numpy_rollout_retains_the_allocated_timeline(monkeypatch):
    initial = eca.centered_seed(7)
    allocate = np.empty
    buffers = []

    def track(shape, *args, **kwargs):
        result = allocate(shape, *args, **kwargs)
        if result.shape == (6, 7):
            buffers.append(result)
        return result

    monkeypatch.setattr(np, "empty", track)
    episode = rollout(eca.program(30), initial, 5, backend="numpy")
    assert len(buffers) == 1 and not buffers[0].flags.writeable
    assert np.shares_memory(buffers[0], episode.values)
    assert np.shares_memory(buffers[0], episode[1:].as_array())


def test_as_array_preserves_order_of_noncontiguous_input():
    program = eca.program(30)
    buffer = rollout(program, eca.centered_seed(7), 3, backend="numpy").as_array()
    data = State(0, buffer[::-1])
    array = Episode(program, data).as_array()
    assert np.shares_memory(array, data.values)
    np.testing.assert_array_equal(array, buffer[[3, 2, 1, 0]])
    assert not array.flags.writeable


def test_short_rollouts_keep_the_seed_and_detach_hook_results():
    result = np.array([1, 0])
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        (0, 1),
        ((0, 0),),
        Rule("invert", lambda obs: 1 - obs[0], vectorized=lambda neighbors: result),
    )
    initial = seeds.dense([[0, 1]])
    assert rollout(program, initial, 0, backend="numpy").data is initial
    episode = rollout(program, initial, 1, backend="numpy")
    assert episode[:1] == initial
    assert np.shares_memory(episode.values, episode.as_array())
    assert episode.values.flags.c_contiguous
    result[:] = 0
    assert episode.values[1].tolist() == [1, 0]
    assert not episode.values.flags.writeable


@pytest.mark.parametrize("dtype", [np.int8, np.int64])
def test_vectorized_read_only_result_with_a_writable_sibling_is_never_retained(dtype):
    owner = np.empty(2, dtype=dtype)
    scratch = owner.view()
    owner.setflags(write=False)
    result = owner.view()

    def advance(neighbors):
        scratch[:] = neighbors[0] + 1
        return result

    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        range(10),
        ((0, 0),),
        Rule("increment", lambda obs: obs[0] + 1, vectorized=advance),
    )
    initial = seeds.dense(np.array([[0, 1]], dtype=np.int8))
    first = step(program, initial, backend="numpy")
    episode = rollout(program, initial, 3, backend="numpy")
    scratch.fill(9)
    assert first.values.tolist() == [[1, 2]]
    assert episode.values.tolist() == [[0, 1], [1, 2], [2, 3], [3, 4]]
    for state in (first, episode):
        assert not np.shares_memory(state.values, result)
        assert not state.values.flags.writeable
    view = episode.values
    view.shape = (8,)
    assert episode.shape == episode.as_array().shape == (4, 2)


def test_object_hook_freezes_all_cells_before_checking_the_alphabet():
    mutable = {"tag": [np.int8(1)]}
    result = np.empty(3, dtype=object)
    result[0] = np.int32(7)
    result[1] = MappingProxyType(mutable)
    result[2] = [np.bool_(True)]
    result.setflags(write=False)

    def accepts(value):
        if type(value) is int:
            if value == 7:
                mutable.clear()
            return True
        if type(value) is tuple:
            return value[0] is True
        return isinstance(value, MappingProxyType) and type(value["tag"][0]) is int

    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        accepts,
        (),
        Rule("object", lambda obs: 0, vectorized=lambda neighbors: result),
    )
    episode = rollout(program, seeds.dense([[0, 0, 0]]), 1, backend="numpy")
    assert type(episode.values[1, 0]) is int
    assert episode[1, 1] == {"tag": (1,)} and episode[1, 2] == (True,)
    assert isinstance(episode[1, 1], MappingProxyType)
    assert not np.shares_memory(episode.values, result)


@pytest.mark.parametrize(
    "result", [np.ma.array([1], mask=[True]), np.zeros(1, dtype="V1")]
)
def test_vectorized_output_rejects_unsupported_array_storage(result):
    program = SimpleProgram(
        spaces.cartesian(("t", "x")),
        lambda x: True,
        (),
        Rule("invalid", lambda obs: 0, vectorized=lambda neighbors: result),
    )
    initial = seeds.dense([[0]])
    with pytest.raises(TypeError, match="MaskedArray|void"):
        step(program, initial)
    with pytest.raises(TypeError, match="MaskedArray|void"):
        rollout(program, initial, 1)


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
    episode = rollout(program, seeds.dense([[0]]), 3, backend="numpy")
    cell["labels"].append("b")
    for t in range(1, 4):
        assert episode[t, 0] == {"labels": ("a",)}
        with pytest.raises(TypeError):
            episode[t, 0]["labels"] = ()


def test_rule_30_speed_and_scalar_prefix():
    program = eca.program(30)
    initial = seeds.dense([[0] * 128 + [1] + [0] * 127])
    start = perf_counter()
    episode = rollout(program, initial, 200, backend="numpy")
    assert perf_counter() - start < 1.0
    assert episode.as_array().shape == (201, 256)
    assert episode[:6] == rollout(program, initial, 5, backend="python").data


@pytest.mark.parametrize(
    "left, right, dtype",
    [
        (np.uint64(2**63 + 1), np.int64(-1), object),
        (np.uint64(1), np.int64(-1), object),
        (np.int64(2**53 + 1), np.float64(0.5), object),
        (np.int64(-(2**53 + 1)), np.float64(0.5), object),
        (np.int8(-1), np.uint8(255), np.int16),
        (np.float32(0.125), np.int64(3), object),
        (np.bool_(True), np.int64(1), object),
        (np.float64(1.25), np.complex64(1j), object),
        (np.int8(1), np.str_("1"), object),
        (np.str_("a"), np.bytes_(b"a"), object),
        (np.float32(0.5), np.float64(0.1), np.float64),
        (np.complex64(1j), np.complex128(0.1j), np.complex128),
        (np.str_("a"), np.str_("abc"), np.dtype("U3")),
        (np.bytes_(b"a"), np.bytes_(b"abc"), np.dtype("S3")),
    ],
)
def test_frame_stacking_is_lossless_and_read_only(left, right, dtype):
    array = _stack_arrays([np.asarray(left), np.asarray(right)])
    assert array.dtype == dtype
    assert array.tolist() == [left.item(), right.item()]
    assert not array.flags.writeable
    if dtype is object:
        assert type(array[0]) is type(left.item())
        assert type(array[1]) is type(right.item())


@pytest.mark.parametrize("history", [1, 2])
@pytest.mark.parametrize("limit", [1, 4])
def test_timeline_does_not_round_large_unsigned_seed_values(history, limit):
    large = 2**63 + 1
    initial = seeds.dense(np.full(history, large, dtype=np.uint64))
    rule = Rule(
        "negative",
        lambda observed: -1,
        vectorized=lambda neighbors: np.array(-1, dtype=np.int64),
    )
    program = SimpleProgram(
        spaces.cartesian(("t",)), (large, -1), ((1 - history,),), rule
    )
    episode = _parity(program, initial, limit)
    assert episode.values.dtype == object
    assert episode.values.tolist() == [large] * history + [-1] * limit
    assert episode[0,] == large and type(episode[0,]) is int
    assert episode[:history] == initial
    assert episode[1 : history + 1] == step(program, initial)
    assert initial != seeds.dense(np.full(history, float(large)))


@pytest.mark.parametrize(
    "boundary", [Constant(0), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_mixed_spacetime_gather_preserves_duplicates_and_order(boundary):
    window = np.arange(18).reshape(3, 2, 3)
    state = seeds.dense(window, start_time=-1)
    space = spaces.cartesian(("t", "y", "x"), boundary=boundary)
    offsets = ((-1, 1, 0), (0, 0, -1), (-2, 0, 0), (-1, 1, 0), (0, 0, 1))
    neighbors = gather_neighbors(window, offsets, boundary)
    for point in space.coordinates(state):
        addresses = neighborhoods.resolve(offsets, (state.time, *point), state)
        expected = [spaces.read(space, state, address) for address in addresses]
        assert neighbors[(slice(None), *point)].tolist() == expected
    assert not np.shares_memory(neighbors, window)


def test_constant_padding_promotes_only_one_lag_without_rounding_other_lags():
    large = 2**63 + 1
    window = np.array([[large, 0], [1, 0]], dtype=np.uint64)
    offsets = ((0, -1), (-1, 0), (0, 0), (-1, 0))
    neighbors = gather_neighbors(window, offsets, Constant(0.5))
    assert neighbors.dtype == object
    assert neighbors.tolist() == [[0.5, 1], [large, 0], [1, 0], [large, 0]]


@pytest.mark.parametrize("dtype", ["datetime64[ns]", "timedelta64[D]"])
def test_temporal_cells_survive_padding_and_mixed_object_timelines(dtype):
    initial = seeds.dense(np.array([["NaT", 1], [2, "NaT"]], dtype=dtype))
    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Constant("edge")),
        lambda value: isinstance(value, (str, tuple, np.datetime64, np.timedelta64)),
        ((0, -1), (-1, 0)),
        lambda observed: observed,
    )
    episode = rollout(program, initial, 1, backend="numpy")
    assert episode == rollout(program, initial, 1, backend="python")
    assert episode[:2] == initial
    assert np.isnat(episode[2, 0][1])
    assert episode[2, 1] == (initial[1, 0], initial[0, 1])


@pytest.mark.parametrize(
    "offsets",
    [
        ((0, 0), (-1, 0), (0, 0)),
        ((0, -1), (0, 0), (0, 1)),
        ((0, -1), (-1, 0), (0, 1)),
    ],
)
def test_mutating_vectorized_hooks_cannot_edit_history_or_retained_rows(offsets):
    gathered = []

    def mutate(neighbors):
        gathered.append(neighbors)
        output = neighbors[0].copy()
        neighbors[...] = 9
        return output

    program = SimpleProgram(
        spaces.cartesian(("t", "x"), boundary=Wrap()),
        (0, 1),
        offsets,
        Rule("copy", lambda obs: obs[0], vectorized=mutate),
    )
    values = [[0, 1, 0], [1, 0, 1]][-program.history :]
    initial = seeds.dense(values)
    episode = _parity(program, initial, 6)
    assert len(gathered) == 6
    for array in gathered:
        assert not np.shares_memory(array, episode.values)
        assert not np.shares_memory(array, initial.values)
    assert initial.values.tolist() == values
    assert episode[: program.history] == initial


def test_mid_run_widening_detaches_reused_results_without_replaying_history():
    seen = []
    scratch = np.empty((), dtype=np.int64)

    def add(neighbors):
        current, previous = map(int, neighbors)
        seen.append((current, previous))
        total = current + previous
        if total < 128:
            return np.array(total, dtype=np.int8)
        scratch[()] = total
        return scratch

    program = SimpleProgram(
        spaces.cartesian(("t",)),
        range(1000),
        neighborhoods.lags(0, -1),
        Rule("sum", sum, vectorized=add),
    )
    initial = seeds.dense(np.array([21, 34], dtype=np.int8), start_time=-1)
    episode = _parity(program, initial, 6)
    scratch[()] = 0
    assert seen == [(34, 21), (55, 34), (89, 55), (144, 89), (233, 144), (377, 233)]
    assert episode.values.tolist() == [21, 34, 55, 89, 144, 233, 377, 610]
    assert episode.values.dtype == np.int64
