# Releasing fastapi-rs

This guide explains how a new version of `fastapi-rs` is built and published to
[PyPI](https://pypi.org/project/fastapi-rs/), so users can install it with:

```bash
pip install fastapi-rs
```

Releases are automated by [`.github/workflows/publish.yml`](.github/workflows/publish.yml).
Pushing a tag matching `v*` runs the test suite, builds wheels for every supported
platform plus an sdist, and publishes everything to PyPI using
[PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/) (OIDC, no API token
stored in GitHub).

## One-time setup (before the first release)

### 1. Configure a pending trusted publisher on PyPI

1. Log in to PyPI (with 2FA enabled) and open
   <https://pypi.org/manage/account/publishing/>.
2. Under **Add a new pending publisher**, fill in:

   | Field | Value |
   | --- | --- |
   | PyPI Project Name | `fastapi-rs` |
   | Owner | `NikanHitech` |
   | Repository name | `fastapi-rs` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

   The workflow filename must be exactly `publish.yml` (it is
   `.github/workflows/publish.yml`), and the environment name must match the
   `environment: pypi` in the publish job.

### 2. Create the GitHub environment (optional but recommended)

In the GitHub repository go to **Settings → Environments → New environment** and
create `pypi`. You can add required reviewers or restrict it to tags under
**Deployment branches and tags** (`v*`).

## Release checklist

1. **Choose the version** using [SemVer](https://semver.org/). The version must match in
   all three places:
   - `Cargo.toml` → `[package] version`
   - `pyproject.toml` → `[project] version`
   - `CHANGELOG.md` → add a new `## [X.Y.Z] - YYYY-MM-DD` section

   > `fastapi_rs.__version__` is read from `Cargo.toml` at compile time, so the two
   > versions must not drift apart. The release workflow refuses to publish if the pushed
   > tag (`vX.Y.Z`) does not equal the `pyproject.toml` version.

2. **Run the tests locally**:

   ```bash
   source .venv/bin/activate
   maturin develop --release
   PYTHONPATH=. pytest tests -q
   ```

3. **Build and inspect the distributions locally** (optional sanity check):

   ```bash
   rm -rf dist
   maturin build --release --out dist
   maturin sdist --out dist

   # check metadata and README rendering
   python -m pip install twine
   python -m twine check dist/*

   # install the built wheel into a clean venv
   python -m venv /tmp/fastapi-rs-check
   /tmp/fastapi-rs-check/bin/pip install dist/*.whl
   /tmp/fastapi-rs-check/bin/python -c "import fastapi_rs; print(fastapi_rs.__version__)"
   ```

   PyO3 is compiled with `abi3-py311`, so a single `cp311-abi3` wheel per platform works
   on CPython 3.11 and newer.

4. **Commit, tag and push**:

   ```bash
   git add -A
   git commit -m "release: vX.Y.Z"
   git tag -a vX.Y.Z -m "vX.Y.Z"
   git push origin main
   git push origin vX.Y.Z
   ```

5. **Watch the release workflow**. Pushing the tag triggers
   `.github/workflows/publish.yml`, which:

   - verifies the tag matches the package version and runs the test suite;
   - builds wheels for:
     - Linux x86_64 (manylinux)
     - Linux aarch64 (manylinux)
     - macOS x86_64
     - macOS arm64 (Apple Silicon)
     - Windows x86_64
   - builds a source distribution (`fastapi_rs-X.Y.Z.tar.gz`);
   - runs `twine check` on every artifact;
   - publishes all artifacts to PyPI via Trusted Publishing.

6. **Verify the published release**:

   ```bash
   python -m venv /tmp/fastapi-rs-pypi
   /tmp/fastapi-rs-pypi/bin/pip install "fastapi-rs==X.Y.Z"
   /tmp/fastapi-rs-pypi/bin/python -c "import fastapi_rs; print(fastapi_rs.__version__)"
   ```

   Check <https://pypi.org/project/fastapi-rs/> and the GitHub release page. Creating a
   GitHub release (`gh release create vX.Y.Z --notes-file ...`) is optional; the PyPI
   publish is triggered by the tag itself.

## Manual publishing (fallback)

If you cannot use Trusted Publishing, build locally or download artifacts from the
workflow run and upload with an API token scoped to the `fastapi-rs` project:

```bash
# build wheels for the current platform + sdist
maturin build --release --out dist
maturin sdist --out dist

# upload with an API token (stored in ~/.pypirc or passed via env)
TWINE_USERNAME=__token__ TWINE_PASSWORD=pypi-... twine upload dist/*
```

You can also trigger the workflow manually from **Actions → Publish to PyPI → Run
workflow** (`workflow_dispatch`). This skips the tag check, so make sure the version in
`pyproject.toml` and `Cargo.toml` is new before running it.

## Troubleshooting

- **`tag 'v...' does not match package version`** — bump the version in both
  `Cargo.toml` and `pyproject.toml` before tagging.
- **`Trusted publishing failed` / `invalid-publisher`** — the owner, repository,
  workflow filename (`publish.yml`) and environment name (`pypi`) on PyPI must match
  this repository exactly.
- **`File already exists`** — PyPI rejects re-uploading an existing version. Bump the
  version and create a new tag; never reuse a published version.
- **Building from source fails** — users installing the sdist need a Rust toolchain.
  Make sure wheels were built for their platform; add a matrix entry in `publish.yml`
  if a new target is needed.
