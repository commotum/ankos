# ANKoS API

[Overview](../api.md) · [Getting started](../README-V2.md)

## Data flow

```text
SPACES        -> SPACE
ALPHABETS     -> ALPHABET
NEIGHBORHOODS -> NEIGHBORHOOD
RULES         -> RULE

SPACE + ALPHABET + NEIGHBORHOOD + RULE -> SIMPLEPROGRAM
SEEDS                                  -> STATE (initial time, usually t=0)
step(SIMPLEPROGRAM, STATE)             -> STATE (time + 1)
evolve(SIMPLEPROGRAM, STATE)           -> lazy Iterator[STATE]
rollout(SIMPLEPROGRAM, STATE, limit)   -> EPISODE(program, states)
```

## Reference

| Document | Contract |
| --- | --- |
| [Spaces](SPACES.md) | Axes, spatial support and typed boundaries |
| [Alphabets](ALPHABETS.md) | Membership checks and finite symbol order |
| [Neighborhoods](NEIGHBORHOODS.md) | Spatial offsets and callable address selection |
| [Rules](RULES.md) | Scalar transitions, lookup tables and vectorized hooks |
| [SimpleProgram](SIMPLEPROGRAM.md) | Four reusable dynamics values |
| [States](STATES.md) | Explicit time, immutable storage and conversions |
| [Seeds](SEEDS.md) | Dense and relational initial State builders |
| [Episode](EPISODE.md) | Execution, backends, consecutive States and shared arrays |
| [Presets](PRESET.md) | Catalog sources and elementary cellular automata |

## Package layers

`ca.core` contains `spaces`, `alphabets`, `neighborhoods`, `rules`, `states`
and `seeds`. The `ca.simpleprograms` module defines `SimpleProgram`. The
`ca.rollout` module defines `Episode`, `step`, `evolve`, `rollout` and
`validate_state`.

Import the records, builder modules and execution functions directly from `ca`.
For explicit validation use `from ca.rollout import validate_state`.
The type aliases `Boundary` and `Coordinate` are available from `ca.core`.

`ca.selector` exposes the coordinate helpers in `ca.utils.selector`.
`ca.utils.viz` supplies optional viewer tools. Named families live under
`ca.catalog`.
