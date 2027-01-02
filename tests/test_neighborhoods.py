"""Behavioral checks for definite Neighborhood address resolution."""

from __future__ import annotations

import numpy as np
import pytest

from ca import SimpleProgram, State, neighborhoods, rollout, seeds, selector, spaces


def _relational_state(adjacency: dict[str, list[str]]) -> State:
    return seeds.relational(
        values={(7, "a"): 0, (7, "b"): 1, (7, "c"): 0},
        relations={"edge": adjacency},
    )


def test_resolve_accepts_offsets_and_address_functions() -> None:
    state = seeds.dense([[0, 1], [1, 0]], start_time=3)
    offsets = ((0, -1), (-1, 0), (0, 1))
    assert neighborhoods.resolve(offsets, (4, 10), state) == (
        (4, 9),
        (3, 10),
        (4, 11),
    )
    assert neighborhoods.resolve(neighborhoods.current, (4, 1), state) == ((4, 1),)
    assert neighborhoods.history_depth(offsets) == 2
    assert neighborhoods.history_depth(()) == 1
    assert neighborhoods.history_depth(neighborhoods.current) == 1


@pytest.mark.parametrize(
    "address, message",
    [
        ((1,), "rank"),
        ((5, 0, 1), "rank"),
        ([4, 0], "rank"),
        ((True, 0), "integer"),
        ((5.0, 0), "integer"),
        ((3, 0), "history"),
        ((6, 0), "history"),
    ],
)
def test_callable_neighborhood_must_preserve_rank_and_causality(address, message):
    state = seeds.dense([[1, 0], [0, 1]], start_time=4)

    def select(source, current):
        assert source == (5, 1)
        assert current is state
        return (address,)

    with pytest.raises(ValueError, match=message):
        neighborhoods.resolve(select, (5, 1), state)


def test_ball_shell_and_lags_keep_spatial_order_at_each_time() -> None:
    assert neighborhoods.ball(spatial_ndim=2, radius=1, metric=selector.taxicab) == (
        (0, -1, 0),
        (0, 0, -1),
        (0, 0, 0),
        (0, 0, 1),
        (0, 1, 0),
    )
    assert neighborhoods.ball(1, 1) == ((0, -1), (0, 0), (0, 1))
    assert neighborhoods.ball(1, 0, dt=-1) == ((-1, 0),)
    assert neighborhoods.shell(1, 1, dt=-2) == ((-2, -1), (-2, 1))
    assert neighborhoods.ball(0, 2) == ((0,),)
    assert neighborhoods.shell(0, 1) == ()
    assert neighborhoods.lags(0, -2, -2) == ((0,), (-2,), (-2,))
    assert neighborhoods.lags(-1, 0, spatial_ndim=2) == ((-1, 0, 0), (0, 0, 0))
    assert neighborhoods.lags() == ()


def test_euclidean_shell_offsets_preserve_order_and_history() -> None:
    ring = neighborhoods.shell(2, 2, metric=selector.euclidean, dt=-2)
    assert ring == (
        (-2, -2, 0),
        (-2, -1, -1),
        (-2, -1, 1),
        (-2, 0, -2),
        (-2, 0, 2),
        (-2, 1, -1),
        (-2, 1, 1),
        (-2, 2, 0),
    )
    assert neighborhoods.history_depth(ring) == 3
    assert len(neighborhoods.shell(2, 3, metric=selector.euclidean)) == 16
    assert len(neighborhoods.shell(3, 2, metric=selector.euclidean)) == 26


@pytest.mark.parametrize(
    "metric", [selector.taxicab, selector.euclidean, selector.chebyshev]
)
@pytest.mark.parametrize(
    "radius, thickness", [(2, 1), (3, 2), (1.5, 0.5), (1, 1.5), (0, 1)]
)
def test_shell_is_outer_ball_without_the_closed_inner_ball(metric, radius, thickness):
    outer = neighborhoods.ball(2, radius, metric=metric)
    inner = (
        neighborhoods.ball(2, radius - thickness, metric=metric)
        if radius >= thickness
        else ()
    )
    expected = tuple(offset for offset in outer if offset not in inner)
    shell = neighborhoods.shell(2, radius, metric=metric, thickness=thickness)
    assert shell == expected


def test_zero_radius_and_empty_shells() -> None:
    assert neighborhoods.shell(0, 0) == ((0,),)
    assert neighborhoods.shell(2, 0, dt=-1) == ((-1, 0, 0),)
    assert neighborhoods.shell(2, np.uint32(0)) == ((0, 0, 0),)
    assert neighborhoods.shell(1, 1, thickness=np.uint32(2)) == neighborhoods.ball(1, 1)
    empty = neighborhoods.shell(1, 1.5, thickness=0.5, dt=-1)
    assert empty == ()
    assert neighborhoods.history_depth(empty) == 1


def test_invalid_sizes_are_rejected_before_lattice_enumeration() -> None:
    for builder in (neighborhoods.ball, neighborhoods.shell):
        with pytest.raises(ValueError, match="radius"):
            builder(2, float("inf"))
    with pytest.raises(ValueError, match="thickness"):
        neighborhoods.shell(2, 1, thickness=0)


@pytest.mark.parametrize("invalid", [1, True, False, -1.0, "0"])
def test_relative_times_must_be_nonpositive_integers(invalid):
    for builder in (neighborhoods.ball, neighborhoods.shell):
        with pytest.raises(ValueError, match="dt"):
            builder(1, 0, dt=invalid)
    with pytest.raises(ValueError, match="dt"):
        neighborhoods.lags(0, invalid)
    with pytest.raises(ValueError, match="dt"):
        SimpleProgram(spaces.cartesian(0), (0, 1), ((invalid,),), sum)
    offsets = ((-1, 0), (invalid, 0))
    with pytest.raises(ValueError, match="dt"):
        neighborhoods.history_depth(offsets)
    with pytest.raises(ValueError, match="dt"):
        neighborhoods.resolve(offsets, (1, 0), seeds.dense([[0], [1]]))


@pytest.mark.parametrize("invalid", [-1, True, False, 1.0])
def test_spatial_dimension_must_be_a_nonnegative_integer(invalid):
    for builder in (neighborhoods.ball, neighborhoods.shell):
        with pytest.raises(ValueError, match="spatial_ndim"):
            builder(invalid, 1)
    with pytest.raises(ValueError, match="spatial_ndim"):
        neighborhoods.lags(0, spatial_ndim=invalid)


@pytest.mark.parametrize("history", [0, -1, True, False, 1.5, None])
def test_declared_callable_history_must_be_a_positive_integer(history):
    def select(source, state):
        return (source,)

    select.history = history
    with pytest.raises(ValueError, match="positive integer"):
        neighborhoods.history_depth(select)
    with pytest.raises(ValueError, match="positive integer"):
        SimpleProgram(spaces.cartesian(0), (0, 1), select, sum)


def test_relation_neighborhood_uses_state_data_and_preserves_order() -> None:
    state = _relational_state({"a": ["b"], "b": ["c", "a"], "c": ["b"]})
    edge = neighborhoods.relation("edge")

    assert edge.history == 1
    assert neighborhoods.resolve(edge, (7, "b"), state) == ((7, "c"), (7, "a"))
    with pytest.raises(ValueError, match="source"):
        edge(("b",), state)


def test_relation_neighborhood_requires_a_complete_relation() -> None:
    state = _relational_state({"a": ["b"], "b": ["a"]})
    with pytest.raises(ValueError, match="does not supply relation"):
        neighborhoods.resolve(neighborhoods.adjacent, (7, "b"), state)
    with pytest.raises(ValueError, match="every realized address"):
        neighborhoods.resolve(neighborhoods.relation("edge"), (7, "b"), state)


def test_relation_neighborhood_rejects_targets_outside_realized_support() -> None:
    state = _relational_state({"a": ["b"], "b": ["c", "missing"], "c": ["b"]})
    edge = neighborhoods.relation("edge")
    for vertex in ("a", "b"):
        with pytest.raises(ValueError, match="outside State support"):
            neighborhoods.resolve(edge, (7, vertex), state)


@pytest.mark.parametrize(
    "row", [{"c"}, frozenset({"c"}), {"c": 1}, None, iter(["c"]), (v for v in "bc")]
)
def test_relation_neighborhood_requires_ordered_replayable_rows(row):
    state = _relational_state({"a": ["b"], "b": row, "c": ["a"]})
    for _ in range(2):
        with pytest.raises(TypeError, match="row.*ordered replayable sequence"):
            neighborhoods.resolve(neighborhoods.relation("edge"), (7, "a"), state)


def test_relation_validation_is_once_per_step_and_preserves_duplicates(monkeypatch):
    size = 32
    edges = {i: [i, (i + 1) % size, i] for i in range(size)}
    edges[0] = range(3)
    state = seeds.relational({(0, i): i for i in edges}, {"edge": edges})
    edge = neighborhoods.relation("edge")
    assert state.relations["edge"][0] == (0, 1, 2)
    assert edge((0, 1), state) == ((0, 1), (0, 2), (0, 1))
    checked = []
    validate = type(edge)._validated_rows

    def record(self, window):
        checked.append(window.time)
        return validate(self, window)

    monkeypatch.setattr(type(edge), "_validated_rows", record)
    program = SimpleProgram(spaces.relational(), range(size), edge, max)
    episode = rollout(program, state, 3)
    assert checked == [0, 1, 2]
    assert episode[1, 0] == 2 and episode[1, 1] == 2
