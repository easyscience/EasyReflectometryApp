# Development workflow

All development of `EasyReflectometryApp` happens on the `develop` branch of the git repository.
This branch holds the most up-to-date version of the application, which may include bugs; for production use, the [latest release](https://github.com/easyScience/EasyReflectometryApp/releases/latest) is advised.
Released versions are on the `master` branch.

Installation instructions for development are given in the [installation documentation](./INSTALLATION.md#development-installation).

## Related repositories

Many features need changes in more than one repository:

- [`reflectometry-lib`](https://github.com/easyscience/reflectometry-lib) (the `easyreflectometry` package): models, data loading, calculators and fitting.
- [`core`](https://github.com/easyscience/core) (the `easyscience` package): parameters, constraints and minimizers.
- [`gui-components`](https://github.com/easyscience/gui-components) (the `EasyApplication` package): shared QML components and styling.


## Feature and bug-fix contributions

To contribute a feature or bug fix, fork the GitHub repository, clone your fork to your local machine and add the upstream repository:

```
git clone git@github.com:<your-github-username>/EasyReflectometryApp.git
cd EasyReflectometryApp
git remote add upstream https://github.com/easyScience/EasyReflectometryApp.git
```

Create a feature branch from the up-to-date `develop` branch:

```
git fetch upstream
git switch -c my-feature-branch upstream/develop
```

Before opening a pull request:

- Run the test suite, which CI also runs on Windows, macOS and Linux with Python 3.12 and 3.13:
  ```
  python -m pytest tests
  ```
- Add or update tests for the behaviour you changed.
- Check the code style with [ruff](https://docs.astral.sh/ruff/) (`pip install ruff`), configured in `pyproject.toml`:
  ```
  ruff check src tests
  ```
- Add a line describing the change to the `Unreleased` section of [CHANGELOG.md](./CHANGELOG.md).
- Update the user documentation in `docs/docs` if the change is visible to users. To preview the
  site while you edit it, and to build and check it as CI does:
  ```bash
  pip install -e ".[docs]"
  mkdocs serve -f docs/mkdocs.yml    # http://127.0.0.1:8000/
  python tools/build_docs.py         # strict build into docs/site, then checks the Read more links
  ```
- If you edited a `{tutorial-step}` block in `docs/docs` (the interactive tutorials), regenerate
  the app's copy with `python tools/make_tutorials.py`; `tests/integration/test_tutorials.py` fails until
  you do. A renamed control that a tutorial points at (its `objectName`) fails the same test.
  The step format is described in the docstring of `tools/tutorial_steps.py`.

Then push the branch to your fork and open a pull request against `develop` of the upstream repository.
Every push also builds the installers; a branch's builds are attached to a draft prerelease named after the branch, so they can be tested before merging.

## Release workflow

Periodically, or after major new features, a stable release of `EasyReflectometryApp` is made:

1. On `develop`, bump the version:
    ```bash
    python tools/bump_version.py <version-number>                    # released today
    python tools/bump_version.py <version-number> --date "12 Dec 2026"
    ```
    This sets `version` and `release_date` in `pyproject.toml`, and renames the `Unreleased` section of
    [CHANGELOG.md](./CHANGELOG.md) to `Version <version-number> (<date>)`. Nothing else names the version:
    the app, the installer scripts and the documentation (`{{ app_version }}` in `docs/docs`) read it from
    `pyproject.toml`, and `tests/unit/test_version.py` fails if a copy creeps in.

    If the release needs a released version of `reflectometry-lib`, change its dependency in `pyproject.toml` from the `develop` branch to that version.
    Let CI build the installers for `develop` and test them.
2. Open a pull request from `develop` to `master`, and paste the CHANGELOG section of the release into its description.
3. Once the pull request is merged, CI builds the installers from `master` and uploads them to a draft prerelease tagged `v<version-number>` and titled `Version <version-number> (<build date>)`. The release description is taken from [RELEASE.md](./RELEASE.md).
4. Test the installers from the draft release.
5. Edit the draft release: add the CHANGELOG section of the release to its description, untick _Set as a pre-release_, and publish it.
6. Publish the documentation: the release's tag is created by CI, which does not trigger other workflows, so run the _Build Documentation and Push to gh-pages Branch_ workflow (`documentation-build.yml`) by hand (Actions tab, _Run workflow_) on the release tag `v<version-number>`. Check the published site at <https://easyscience.github.io/EasyReflectometryApp/>.
7. Start a new, empty `Unreleased` section in CHANGELOG.md on `develop`.
