"""Behavioral checks for definite Neighborhood address resolution."""

from __future__ import annotations

from ca import State, neighborhoods, seeds, selector


def _relational_state(adjacency: dict[str, list[str]]) -> State:
    return seeds.relational(
        values={"a": 0, "b": 1, "c": 0},
        relations={"edge": adjacency},
        time=7,
    )


def test_resolve_accepts_offsets_and_address_functions() -> None:
    state = seeds.dense((0, 1), time=4)

    assert neighborhoods.resolve(((-1,), (0,), (1,)), (10,), state) == (
        (9,),
        (10,),
        (11,),
    )
    assert neighborhoods.resolve(neighborhoods.current, (1,), state) == ((1,),)


def test_callable_neighborhood_receives_state_and_must_preserve_rank() -> None:
    state = seeds.dense([[0, 1]], time=5)

    def wrong_rank(
        source: tuple[object, ...], current: State
    ) -> tuple[tuple[object, ...], ...]:
        assert source == (0, 1)
        assert current is state
        return ((current.time, *source),)

    try:
        neighborhoods.resolve(wrong_rank, (0, 1), state)
    except ValueError as error:
        assert "wrong rank" in str(error)
    else:
        raise AssertionError("a time-prefixed address was accepted")


def test_ball_is_a_definite_ordered_spatial_neighborhood() -> None:
    assert neighborhoods.ball(
        spatial_rank=2,
        radius=1,
        metric=selector.taxicab,
    ) == (
        (-1, 0),
        (0, -1),
        (0, 0),
        (0, 1),
        (1, 0),
    )


def test_relation_neighborhood_uses_state_data_and_preserves_order() -> None:
    state = _relational_state({"a": ["b"], "b": ["c", "a"], "c": ["b"]})
    edge = neighborhoods.relation("edge")

    assert neighborhoods.resolve(edge, ("b",), state) == (("c",), ("a",))


def test_relation_neighborhood_requires_a_complete_relation() -> None:
    state = _relational_state({"a": ["b"], "b": ["a"]})

    try:
        neighborhoods.resolve(neighborhoods.adjacent, ("b",), state)
    except ValueError as error:
        assert "does not supply relation" in str(error)
    else:
        raise AssertionError("a missing relation was accepted")

    try:
        neighborhoods.resolve(neighborhoods.relation("edge"), ("b",), state)
    except ValueError as error:
        assert "every realized address" in str(error)
    else:
        raise AssertionError("an incomplete relation was accepted")


def test_relation_neighborhood_rejects_targets_outside_realized_support() -> None:
    state = _relational_state(
        {"a": ["b"], "b": ["c", "missing"], "c": ["b"]}
    )
    edge = neighborhoods.relation("edge")

    try:
        neighborhoods.resolve(edge, ("b",), state)
    except ValueError as error:
        assert "outside State support" in str(error)
    else:
        raise AssertionError("relation target outside support was accepted")
