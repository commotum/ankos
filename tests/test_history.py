"""History windows, observation order and resumption across program families."""

from __future__ import annotations

import pickle
from itertools import islice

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
    evolve,
    neighborhoods,
    rollout,
    seeds,
    selector,
    spaces,
    step,
)
from ca.catalog.automata import elementary_ca as eca


def _check_windows(
    program: SimpleProgram, initial: State, limit: int, backend: str
) -> Episode:
    history = program.history
    episode = rollout(program, initial, limit, backend=backend)
    assert len(episode) == history + limit
    assert episode.start_time == initial.start_time
    assert episode.time == initial.time + limit
    assert episode[:history] == initial
    assert episode[1 : history + 1] == step(program, initial, backend=backend)
    stream = evolve(program, initial, backend=backend)
    assert tuple(islice(stream, limit + 1)) == tuple(
        episode[i : i + history] for i in range(limit + 1)
    )

    resumed = rollout(program, episode[-history:], 7, backend=backend)
    uninterrupted = rollout(program, initial, limit + 7, backend=backend)
    assert resumed.data == uninterrupted[limit:]
    assert pickle.loads(pickle.dumps(episode)) == episode
    return episode


def _lagcounts(observed, table):
    current = observed[0]
    recent = sum(observed[1:4])
    middle = sum(observed[4:7])
    oldest = sum(observed[7:10])
    return table[current | (recent << 1) | (middle << 3) | (oldest << 5)]


def _lagcounts_vectorized(neighbors, table):
    assert neighbors.shape == (10,)
    recent, middle, oldest = neighbors[1:].reshape(3, 3).sum(axis=1, dtype=np.intp)
    index = int(neighbors[0]) | (recent << 1) | (middle << 3) | (oldest << 5)
    return np.asarray(table[index], dtype=neighbors.dtype)


def _lagcounts_program(table: tuple[int, ...]) -> SimpleProgram:
    return SimpleProgram(
        spaces.cartesian(("t",)),
        tuple(sorted(set(table))),
        neighborhoods.lags(*range(0, -10, -1)),
        Rule("lagcounts", _lagcounts, (table,), vectorized=_lagcounts_vectorized),
    )


def test_lagcounts_maps_all_ten_bit_histories_to_the_128_band_contexts():
    # An identity table makes the full context index observable in one step.
    program = _lagcounts_program(tuple(range(128)))
    assert program.history == 10
    contexts = set()
    for packed in range(1024):
        bits = [(packed >> shift) & 1 for shift in reversed(range(10))]
        initial = seeds.dense(bits, start_time=-9)
        expected = (
            (packed & 1)
            | ((packed & 0b0000001110).bit_count() << 1)
            | ((packed & 0b0001110000).bit_count() << 3)
            | ((packed & 0b1110000000).bit_count() << 5)
        )
        python = step(program, initial, backend="python")
        numpy = step(program, initial, backend="numpy")
        assert python == numpy
        assert numpy.start_time == -8 and numpy.time == 1
        assert numpy.values.tolist() == [*bits[1:], expected]
        contexts.add(numpy[1,])
    assert contexts == set(range(128))


def test_lagcounts_stream_and_restart_use_the_last_ten_values():
    table = tuple((i * 91).bit_count() % 2 for i in range(128))
    program = _lagcounts_program(table)
    initial = seeds.dense([0, 1, 1, 0, 1, 0, 0, 1, 1, 1])
    python = _check_windows(program, initial, 35, "python")
    numpy = _check_windows(program, initial, 35, "numpy")
    assert python == numpy
    assert numpy.shape == (45,)
    assert np.shares_memory(numpy[-10:].values, numpy.values)


def _ar2(observed, a, b):
    current, previous = observed
    return (a * current + b * previous) % 97


def _ar2_vectorized(neighbors, a, b):
    current, previous = neighbors.astype(np.int64, copy=False)
    return np.asarray((a * current + b * previous) % 97, dtype=np.uint8)


@pytest.mark.parametrize("a, b", [(1, 1), (89, 61)])
def test_ar2_chronological_seed_current_first_reads_and_wide_arithmetic(a, b):
    program = SimpleProgram(
        spaces.cartesian(("t",)),
        tuple(range(97)),
        neighborhoods.lags(0, -1),
        Rule("ar2", _ar2, (a, b), vectorized=_ar2_vectorized),
    )
    initial = seeds.dense(np.array([2, 3], dtype=np.uint8), start_time=-1)
    assert initial.shape == (2,) and program.history == 2
    assert initial[-1,] == 2 and initial[0,] == 3
    reads = neighborhoods.resolve(program.neighborhood, (0,), initial)
    assert reads == ((0,), (-1,))
    assert tuple(initial[key] for key in reads) == (3, 2)

    expected = [2, 3]
    for _ in range(40):
        expected.append((a * expected[-1] + b * expected[-2]) % 97)
    python = _check_windows(program, initial, 40, "python")
    numpy = _check_windows(program, initial, 40, "numpy")
    assert numpy == python
    assert numpy.as_array().dtype == np.uint8
    assert numpy.as_array().tolist() == expected
    if (a, b) == (1, 1):
        assert numpy[1:3] == seeds.dense([3, 5])
        assert numpy[2:4] == seeds.dense([5, 8], start_time=1)
    else:
        assert numpy[1,] != ((a * 3 + b * 2) % 256) % 97


def _reversible(observed, rule):
    return rule(observed[:3]) ^ observed[3]


def _reversible_vectorized(neighbors, rule):
    return rule.vectorized(neighbors[:3], *rule.parameters) ^ neighbors[3]


@pytest.mark.parametrize(
    "boundary", [Constant(0), Constant(1), Wrap(), Edge(), Reflect(), Symmetric()]
)
def test_second_order_eca_recovers_previous_row_and_resumes(boundary):
    space = spaces.cartesian(("t", "x"), boundary=boundary)
    program = SimpleProgram(
        space,
        eca.ALPHABET,
        neighborhoods.ball(1, 1) + neighborhoods.ball(1, 0, dt=-1),
        Rule(
            "reversible_30",
            _reversible,
            (eca.rule(30),),
            vectorized=_reversible_vectorized,
        ),
    )
    initial = seeds.dense([[1, 0, 1, 1, 0, 0, 1], [0, 0, 0, 1, 0, 0, 0]], start_time=-1)
    assert program.history == 2
    python = _check_windows(program, initial, 12, "python")
    numpy = _check_windows(program, initial, 12, "numpy")
    assert numpy == python

    first_order = eca.program(30, space=space)
    for i in range(1, len(numpy) - 1):
        current = numpy[i : i + 1]
        transformed = step(first_order, current, backend="python").values[0]
        recovered = transformed ^ numpy.values[i + 1]
        np.testing.assert_array_equal(recovered, numpy.values[i - 1])


def _previous_neighbors(source, state):
    t, vertex = source
    return selector.follow_relation((t - 1, vertex), state.relations["adjacent"])


_previous_neighbors.history = 2


@pytest.mark.parametrize("history", [1, 2])
def test_graph_neighborhoods_read_the_selected_time_and_preserve_vertex_order(history):
    neighborhood = neighborhoods.adjacent if history == 1 else _previous_neighbors
    program = SimpleProgram(spaces.relational(), (0, 1), neighborhood, sum)
    assert program.history == history
    values = {(0, "a"): 1, (0, "b"): 0, (0, "c"): 0}
    if history == 2:
        values.update({(-1, "a"): 0, (-1, "b"): 1, (-1, "c"): 0})
    initial = seeds.relational(
        values,
        {"adjacent": {"a": ("b",), "b": ("c",), "c": ("a",)}},
        vertices=("c", "a", "b"),
    )
    episode = _check_windows(program, initial, 8, "auto")
    assert episode == _check_windows(program, initial, 8, "python")
    assert episode.relations == initial.relations
    assert episode.data.support == (("c",), ("a",), ("b",))
    assert episode.shape == (8 + history, 3)
    for t in range(1, 9):
        assert episode[t, "a"] == episode[t - history, "b"]
        assert episode[t, "b"] == episode[t - history, "c"]
        assert episode[t, "c"] == episode[t - history, "a"]


def test_mapped_cartesian_history_compares_by_coordinates_and_resumes():
    program = SimpleProgram(
        spaces.cartesian(("t", "y", "x"), boundary=Wrap()),
        range(100),
        ((-1, 1, 0), (0, 0, 1)),
        max,
    )
    dense = seeds.dense(np.arange(12).reshape(2, 2, 3), start_time=-1)
    mapped = State(
        -1, dense.as_mapping(), tuple(reversed(spaces.box_coordinates(dense)))
    )
    episode = _check_windows(program, mapped, 4, "auto")
    assert episode == rollout(program, dense, 4, backend="numpy")
    assert episode.data.support == mapped.support
    assert episode.shape == (6, 2, 3)
    assert episode.as_array().shape == (6, 2, 3)
    assert not episode.as_array().flags.writeable
