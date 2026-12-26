# material-symbols

Publishes static SVGs of every [Material Symbols](https://fonts.google.com/icons) variation to npm:
one package for each weight and grade, 21 in total.

    @tjkeller/material-symbols-w400-g0
    @tjkeller/material-symbols-w400-gn25     (grade -25)

| Axis | Values |
|---|---|
| weight | 100, 200, 300, 400, 500, 600, 700 |
| grade | -25, 0, 200 |
| optical size | 20, 24, 40, 48 |

Each package has `{20,24,40,48}/{outlined,rounded,sharp}/<icon>.svg` and `<icon>-fill.svg`, where the first folder is
the optical size. Its `manifest.json` has the font versions, icon versions and deprecated names.

## How it works

The SVGs are drawn from Google's live variable fonts. They are not taken from the `google/material-design-icons`
repo, because many of its SVGs are years behind what Google serves (185 icons on 2026-12-26).

Every day the [workflow](.github/workflows/publish.yml):

1. runs `scripts/plan.py`, which gets the fonts and icon list, then builds and checks all 21 packages
2. compares the SVGs with the last release, and stops if nothing changed
3. runs `scripts/compare.py`, which reports differences from `@material-symbols/svg-400`
4. commits `state/pending.json`, which pins the fonts and icon list for this release
5. runs `scripts/publish.py`, then commits `state/released.json` and tags the release

If publishing fails halfway, the next run finishes the same release before starting another.

Icons in the font that Google does not list are published as deprecated names. A replacement is named
only if its outline is identical.

## Versions

All packages share one number.

- patch: icons added or changed
- minor: icons removed or renamed
- major: only by hand, with the workflow's `version` input

If more than 50 icons disappear at once the workflow fails, and a person has to decide.

## Working on it

Needs Python 3.12+, and Node with npm 11.15+ for publishing.

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover tests
python scripts/build.py w400-g0    # writes dist/w400-g0
```

## License

[Apache-2.0](LICENSE). The icons are by Google. The package layout and versioning follow
[marella/material-symbols](https://github.com/marella/material-symbols). This is not a Google product.
