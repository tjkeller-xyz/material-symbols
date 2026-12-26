# material-symbols

Publishes static SVGs of every [Material Symbols](https://fonts.google.com/icons) variation to npm:
one package for each weight, grade and optical size, 84 in total.

    @tjkeller/material-symbols-w400-g0-o24
    @tjkeller/material-symbols-w400-gn25-o24     (grade -25)

| Axis | Values |
|---|---|
| weight | 100, 200, 300, 400, 500, 600, 700 |
| grade | -25, 0, 200 |
| optical size | 20, 24, 40, 48 |

Each package has `{outlined,rounded,sharp}/<icon>.svg` and `<icon>-fill.svg`, and a `manifest.json` with
the font versions, icon versions and deprecated names.

## How it works

The SVGs are drawn from Google's live variable fonts. They are not taken from the `google/material-design-icons`
repo, because many of its SVGs are years behind what Google serves (185 icons on 2026-12-26).

Every day the [workflow](.github/workflows/publish.yml):

1. runs `scripts/plan.py`, which gets the fonts and icon list, then builds and checks all 84 packages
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
python scripts/build.py w400-g0-o24    # writes dist/w400-g0-o24
```

## First release

npm only accepts trusted publishing for packages that already exist, so the first release is done by hand.
You need an npm account with 2FA that can publish to `@tjkeller`.

1. Create the public GitHub repo `tjkeller-xyz/material-symbols`.
2. Build the release, then publish it and set up trusted publishing:

   ```sh
   npm login
   python scripts/plan.py
   python scripts/bootstrap.py
   ```

   npm asks for 2FA. Choose to skip it for 5 minutes, or it asks for every package. If the script stops, run it again.
3. Commit everything including `state/released.json`, tag it `v0.1.0` and push both to the repo's default branch.
4. **Within 2 days**, run the `publish` workflow with `dry_run` off and `version` set to `0.1.1`. npm drops a trusted
   publishing setup that has not been used within 2 days, and this uses all 84. If some expire, delete them on
   npmjs.com, delete `.cache/trusted.json` and run `python scripts/bootstrap.py` again.
5. Optional: in each package's settings on npmjs.com, disallow tokens.

## License

[Apache-2.0](LICENSE). The icons are by Google. The package layout and versioning follow
[marella/material-symbols](https://github.com/marella/material-symbols). This is not a Google product.
