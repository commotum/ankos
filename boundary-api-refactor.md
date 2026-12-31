# ANKOS types-3 — Boundary API Refactor

Repository: `/home/jake/Developer/ankos`  
Branch: `types-3`

Refactor the Boundary API to adopt NumPy's padding terminology and semantics, adding support for symmetric reflection.

Reference: [numpy.pad](https://numpy.org/doc/stable/reference/generated/numpy.pad.html)

## 1. Boundary Types

Replace the existing boundary types with the following.

| Existing    | New       | NumPy mode |
|-------------|-----------|------------|
| Fixed       | Constant  | constant   |
| Periodic    | Wrap      | wrap       |
| Clamp       | Edge      | edge       |
| Reflective  | Reflect   | reflect    |
| —           | Symmetric | symmetric  |

The resulting API should have this hierarchy.

```text
Boundary
├── Constant
│   └── value
├── Wrap
│   └── normalize
├── Edge
│   └── normalize
├── Reflect
│   └── normalize
├── Symmetric
│   └── normalize
└── None
```

Preserve `None` and its existing behavior.

## 2. Boundary Behavior

Given a spatial domain containing five cells and two exterior positions on either side, the reads should be as follows.

```text
Constant(0)   0 0 | A B C D E | 0 0
Wrap          D E | A B C D E | A B
Edge          A A | A B C D E | E E
Reflect       C B | A B C D E | D C
Symmetric     B A | A B C D E | E D
```

The distinction between Reflect and Symmetric is important.

- Reflect mirrors through the center of the edge cell, excluding the edge cell from the reflection.
- Symmetric mirrors across the outer boundary of the edge cell, including the edge cell in the reflection.

Match NumPy's default even reflection semantics.

## 3. Public API

Update the boundary constructors accordingly.

```python
spaces.constant(value)
spaces.wrap()
spaces.edge()
spaces.reflect()
spaces.symmetric()
```

Update the corresponding default normalizers.

```text
box_wrap
box_edge
box_reflect
box_symmetric
```

Preserve support for custom normalization functions and existing validation behavior, including Alphabet validation of Constant values.

## 4. Implementation

Update the entire active codebase consistently, including the following files and their callers.

- `src/ca/core/spaces.py`
- `src/ca/core/__init__.py`
- `src/ca/__init__.py`
- `src/ca/simpleprograms.py`
- `src/ca/_numpy.py`
- Catalog programs and examples
- Tests
- `api.md` and `API/` documentation
- Any other affected implementation or documentation

Maintain parity between the Python and accelerated NumPy execution paths. Preserve efficient coordinate mapping for arbitrarily distant exterior reads.

Boundary laws apply exclusively to spatial axes. Preserve the existing temporal history semantics.

## 5. Scope

This is a clean breaking refactor.

- No backwards compatibility.
- No deprecated aliases or legacy constructors.
- No changes to the surrounding Space architecture.
- No changes to unrelated API concepts.
- No implementation of infinite spaces.

Leave the following NumPy padding modes out of scope.

- `linear_ramp`
- `maximum`
- `mean`
- `median`
- `minimum`
- `empty`

Do not introduce odd reflection or additional reflection parameters.

## 6. Verification

Use `numpy.pad` as a reference oracle for the default Cartesian boundary behaviors.

Cover the following cases in tests.

- All five boundary types.
- Single-cell axes.
- Positive and negative exterior coordinates.
- Coordinates extending multiple domain widths beyond the boundary.
- Multidimensional edges and corners.
- Non-square and non-cubic domains.
- Custom normalization functions.
- Temporal history restrictions.
- Python and NumPy execution parity.
- Existing 0D behavior.

Run the complete test suite and resolve any regressions.

Finish by reporting the updated API hierarchy, files changed, test results, and any downstream migration requirements.

Keep changes confined to the ANKOS `types-3` branch. Do not modify PE or Serious Putty.
