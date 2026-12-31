"""Behavioral tests for the first concrete simple-program preset."""

from __future__ import annotations

import pickle

import numpy as np
import pytest

from ca import State, rollout, seeds, spaces
from ca.catalog.automata import elementary_ca as eca


def _row(state: State, width: int) -> tuple[object, ...]:
    return tuple(state[state.time, x] for x in range(width))


def test_rule_30_uses_wolfram_left_self_right_numbering() -> None:
    rule_30 = eca.rule(30)
    expected = {
        (1, 1, 1): 0,
        (1, 1, 0): 0,
        (1, 0, 1): 0,
        (1, 0, 0): 1,
        (0, 1, 1): 1,
        (0, 1, 0): 1,
        (0, 0, 1): 1,
        (0, 0, 0): 0,
    }

    assert {pattern: rule_30(pattern) for pattern in expected} == expected
    assert eca.ALPHABET == (0, 1)
    assert eca.NEIGHBORHOOD == ((0, -1), (0, 0), (0, 1))
    assert eca.rule(30) == rule_30
    assert pickle.loads(pickle.dumps(rule_30)) == rule_30
    assert pickle.loads(pickle.dumps(eca.program(30))) == eca.program(30)


def test_rule_30_rollout_and_seed_width_remain_independent() -> None:
    program = eca.program(30)
    initial, wider = eca.centered_seeds((7, 9))
    episode = rollout(program, initial, limit=2)

    assert episode.program is program
    assert episode[:1] == initial
    assert initial.shape == (1, 7)
    assert tuple(episode.data.times) == (0, 1, 2)
    assert _row(episode[:1], 7) == (0, 0, 0, 1, 0, 0, 0)
    assert _row(episode[1:2], 7) == (0, 0, 1, 1, 1, 0, 0)
    assert _row(episode[2:3], 7) == (0, 1, 1, 0, 0, 1, 0)
    assert rollout(program, wider, 2).as_array().shape == (3, 9)

    restored = pickle.loads(pickle.dumps(episode))
    assert restored == episode
    assert not restored.values.flags.writeable


def test_rollout_can_resume_at_any_intermediate_state() -> None:
    program = eca.program(30)
    initial = seeds.dense([[0, 0, 1, 0, 0]], start_time=7)
    episode = rollout(program, initial, limit=5)

    for index in range(len(episode) - 2):
        state = episode[index : index + 1]
        resumed = rollout(episode.program, state, limit=2)
        assert resumed[:1] == state
        assert resumed.data == episode[index : index + 3]
        np.testing.assert_array_equal(
            resumed.as_array(), episode.as_array()[index : index + 3]
        )


def test_boundary_choice_changes_edge_reads_without_changing_seed() -> None:
    seed = seeds.dense([[1, 0, 0, 0, 0]])
    constant_zero = spaces.cartesian(
        axes=("t", "x"),
        boundary=spaces.constant(0),
    )
    constant_one = spaces.cartesian(
        axes=("t", "x"),
        boundary=spaces.constant(1),
    )
    wrapped = spaces.cartesian(
        axes=("t", "x"),
        boundary=spaces.wrap(),
    )
    constant = rollout(eca.program(90), seed, limit=1)
    wrap = rollout(eca.program(90, space=wrapped), seed, limit=1)
    one = rollout(
        eca.program(90, space=constant_one),
        seeds.dense([[0] * 5]),
        limit=1,
    )

    assert eca.DEFAULT_SPACE == constant_zero
    assert tuple(
        eca.programs(numbers=(90,), spaces=(constant_zero, constant_one, wrapped))
    ) == (
        eca.program(90, space=constant_zero),
        eca.program(90, space=constant_one),
        eca.program(90, space=wrapped),
    )
    assert _row(constant[1:2], 5) == (0, 1, 0, 0, 0)
    assert _row(wrap[1:2], 5) == (0, 1, 0, 0, 1)
    assert _row(one[1:2], 5) == (1, 0, 0, 0, 1)


def test_elementary_program_requires_a_cartesian_line_with_any_axis_name() -> None:
    line = spaces.cartesian(("t", "i"))
    assert eca.program(30, space=line).space is line
    for space in (
        spaces.relational(("t", "x")),
        spaces.cartesian(("t",)),
        spaces.cartesian(("t", "x", "y")),
    ):
        with pytest.raises(ValueError, match="1D Cartesian Space"):
            eca.program(30, space=space)
