"""Behavioral checks for the shared coordinate-selection helpers."""

from __future__ import annotations

import pytest

from ca import selector


def test_selection_composes_named_axis_predicates_without_reordering() -> None:
    coordinates = (
        (0, -2),
        (0, -1),
        (0, 0),
        (0, 1),
        (0, 1),
        (0, 2),
        (1, 1),
    )
    axes = ("t", "x")
    interior_odd_at_t0 = selector.all_of(
        selector.axis_equal("t", 0, axes=axes),
        selector.axis_between("x", -1, 1, axes=axes),
        selector.negate(selector.mod_equal("x", 2, axes=axes)),
    )

    assert selector.select(coordinates, interior_odd_at_t0) == (
        (0, -1),
        (0, 1),
        (0, 1),
    )


def test_translation_and_relation_following_preserve_declared_order() -> None:
    assert selector.translate(
        (5, 10, 20),
        ((0, -1, 0), (0, 0, 0), (-1, 0, 2)),
    ) == (
        (5, 9, 20),
        (5, 10, 20),
        (4, 10, 22),
    )
    assert selector.follow_relation(
        (5, "b"),
        {"a": ("b",), "b": ("c", "a"), "c": ("b",)},
    ) == ((5, "c"), (5, "a"))


def test_metrics_construct_reusable_ball_and_shell_predicates() -> None:
    candidates = ((-1, -1), (-1, 0), (0, 0), (0, 1), (1, 0), (1, 1))

    assert selector.taxicab((3, -4)) == 7
    assert selector.euclidean((3, -4)) == 5
    assert selector.chebyshev((3, -4)) == 4
    assert selector.select(
        candidates,
        selector.within_radius(1, metric=selector.taxicab),
    ) == ((-1, 0), (0, 0), (0, 1), (1, 0))
    assert selector.select(
        candidates,
        selector.on_shell(1, metric=selector.chebyshev),
    ) == ((-1, -1), (-1, 0), (0, 1), (1, 0), (1, 1))


def test_shell_bounds_and_exact_distance_at_a_translated_center() -> None:
    center = (3, -4)
    diagonal = (4, -3)
    inner = (4, -4)
    outer = (5, -4)
    beyond = (5 + 1e-10, -4)
    points = (outer, diagonal, center, beyond, inner, diagonal)
    shell = selector.on_shell(2, metric=selector.euclidean, center=center)
    exact = selector.at_distance(2, metric=selector.euclidean, center=center)

    assert selector.select(points, shell) == (outer, diagonal, diagonal)
    assert selector.select(points, exact) == (outer, beyond)
    assert selector.on_shell(0, center=center)(center)
    assert selector.on_shell(2, center=center, thickness=2.5)(center)
    assert not selector.on_shell(2, center=center, thickness=2)(center)


def test_fractional_shell_uses_the_supplied_metric_once_per_displacement() -> None:
    calls = []

    def metric(delta):
        calls.append(delta)
        return 1.5 * selector.taxicab(delta)

    shell = selector.on_shell(3, metric=metric, center=(5,), thickness=1.5)
    assert selector.select(((6,), (7,), (8,)), shell) == ((7,),)
    assert calls == [(1,), (2,), (3,)]


@pytest.mark.parametrize(
    "invalid", [-1, float("inf"), float("-inf"), float("nan"), True]
)
def test_metric_predicates_reject_invalid_radii_at_construction(invalid):
    for predicate in (selector.within_radius, selector.on_shell, selector.at_distance):
        with pytest.raises(ValueError, match="radius"):
            predicate(invalid)


@pytest.mark.parametrize(
    "invalid", [0, -1, float("inf"), float("-inf"), float("nan"), True]
)
def test_shell_rejects_invalid_thickness_at_construction(invalid):
    with pytest.raises(ValueError, match="thickness"):
        selector.on_shell(2, thickness=invalid)


def test_predicate_alternatives_and_lexicographic_order_are_plain_functions() -> None:
    endpoint = selector.any_of(
        selector.axis_equal(1, -1),
        selector.axis_equal(1, 1),
    )

    assert selector.select(((0, 0), (0, 1), (0, -1)), endpoint) == (
        (0, 1),
        (0, -1),
    )
    assert selector.lexicographic_order(((0, 1), (0, -1), (0, 0))) == (
        (0, -1),
        (0, 0),
        (0, 1),
    )
