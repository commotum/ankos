"""Plural ordinary sources compose definite values without a Preset class."""

from __future__ import annotations

from collections.abc import Callable, Iterator

from ca import Episode, SimpleProgram, Space, State, rollout, seeds, spaces


def spaces_source() -> Iterator[Space]:
    yield spaces.cartesian(
        spatial_ndim=1,
        boundary=spaces.constant(0),
    )
    yield spaces.cartesian(
        spatial_ndim=1,
        boundary=spaces.wrap(),
    )


def alphabets_source() -> Iterator[tuple[int, ...]]:
    yield (0, 1)
    yield (0, 1, 2)


def neighborhoods_source(space: Space) -> Iterator[tuple[tuple[int, ...], ...]]:
    if space.spatial_ndim != 1 or space.coordinates is not spaces.box_coordinates:
        return
    yield ((0, 0),)
    yield ((0, -1), (0, 0))


def rules_source(
    alphabet: tuple[int, ...],
    neighborhood: tuple[tuple[int, ...], ...],
) -> Iterator[Callable[[tuple[object, ...]], object]]:
    del alphabet, neighborhood

    def first(observed: tuple[object, ...]) -> object:
        return observed[0]

    def largest(observed: tuple[object, ...]) -> object:
        return max(observed)

    yield first
    yield largest


def programs_source() -> Iterator[SimpleProgram]:
    for space in spaces_source():
        for alphabet in alphabets_source():
            for neighborhood in neighborhoods_source(space):
                for rule in rules_source(alphabet, neighborhood):
                    yield SimpleProgram(space, alphabet, neighborhood, rule)


def seeds_source() -> Iterator[State]:
    yield seeds.dense([[0, 1, 0]])
    yield seeds.dense([[0, 0, 1, 0, 0]])
    yield seeds.dense([[0, 2, 0]])


def test_plain_sources_yield_fully_selected_values() -> None:
    programs = tuple(programs_source())
    seeds = tuple(seeds_source())

    assert len({program.space.boundary for program in programs}) == 2
    assert len({program.rule.__name__ for program in programs}) == 2
    assert {seed.shape for seed in seeds} == {(1, 3), (1, 5)}
    assert all(callable(program.rule) for program in programs)
    assert all(program.neighborhood for program in programs)


def test_initial_state_compatibility_is_decided_at_rollout() -> None:
    programs = tuple(programs_source())
    seeds = tuple(seeds_source())
    binary_program = next(program for program in programs if program.alphabet == (0, 1))

    compatible = rollout(binary_program, seeds[0], 1)
    assert len(compatible) == 2

    try:
        rollout(binary_program, seeds[2], 0)
    except ValueError as error:
        assert "outside Alphabet" in str(error)
    else:
        raise AssertionError("an incompatible initial State was accepted")

    ternary_program = next(
        program for program in programs if program.alphabet == (0, 1, 2)
    )
    assert rollout(ternary_program, seeds[2], 0).data is seeds[2]


def test_explicit_loops_are_enough_to_produce_episodes() -> None:
    episodes: list[Episode] = []
    rejected = 0
    for program in programs_source():
        for seed in seeds_source():
            try:
                episodes.append(rollout(program, seed, 1))
            except ValueError:
                rejected += 1

    assert len(episodes) == 40
    assert rejected == 8
    assert {episode[:1].shape for episode in episodes} == {(1, 3), (1, 5)}
