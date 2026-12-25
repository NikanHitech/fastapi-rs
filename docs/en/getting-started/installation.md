# Installation

## Install from PyPI

`fastapi-rs` is published on [PyPI](https://pypi.org/project/fastapi-rs/) with prebuilt
wheels, so no Rust toolchain is needed for a normal install.

Requirements:

- **Python ≥ 3.11** (CPython)
- `pydantic>=2.7` — installed automatically
- Linux or macOS for multi-worker mode (`workers > 1` uses `fork`)

Prebuilt wheels are available for:

| Platform | Architectures |
| --- | --- |
| Linux (manylinux) | x86_64, aarch64 |
| macOS | x86_64 (Intel), arm64 (Apple Silicon) |
| Windows | x86_64 |

Create a virtual environment and install the package:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

python -m pip install --upgrade pip
pip install fastapi-rs
```

Verify the installation:

```bash
python -c "import fastapi_rs; print(fastapi_rs.__version__)"
```

The wheels are built with PyO3's `abi3-py311` ABI, so the same wheel works on CPython
3.11, 3.12, 3.13 and newer.

Common commands:

```bash
pip install "fastapi-rs==0.2.0"   # pin a version
pip install --upgrade fastapi-rs  # upgrade
pip uninstall fastapi-rs          # uninstall
```

!!! note "No wheel for your platform?"

    If pip cannot find a wheel for your OS/architecture, it will fall back to the source
    distribution and build the Rust extension locally — see
    [Build from source](#build-from-source) for the required tools. You can also build the
    project from a clone with `pip install .`.

## Build from source

Requirements:

- Python ≥ 3.11
- Rust toolchain (stable) — install it with [rustup](https://rustup.rs)
- [maturin](https://maturin.rs) — builds and installs the Rust extension

```bash
git clone https://github.com/NikanHitech/fastapi-rs.git
cd fastapi-rs

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

python -m pip install --upgrade pip maturin "pydantic>=2.7"
# optional: test and benchmark dependencies
python -m pip install pytest httpx websockets

maturin develop --release
```

`maturin develop --release` compiles the Rust core in release mode and installs
`fastapi_rs` into the active virtual environment.

Verify the installation:

```bash
python -c "import fastapi_rs; print(fastapi_rs.__version__)"
```

!!! tip "Crates.io mirror"

    If `static.crates.io` is unreachable on your network, add a crates.io mirror to
    `.cargo/config.toml` (this file is intentionally git-ignored).

## Run the demo app

```bash
python examples/basic.py
```

The demo listens on `http://127.0.0.1:8015`:

- Interactive docs: <http://127.0.0.1:8015/docs>
- ReDoc: <http://127.0.0.1:8015/redoc>
- OpenAPI schema: <http://127.0.0.1:8015/openapi.json>

## Run the test suite

```bash
PYTHONPATH=. pytest tests -q
```

## Documentation site

The documentation you are reading is built with [MkDocs Material](https://squidfunk.github.io/mkdocs-material/)
and the [mkdocs-static-i18n](https://ultrabug.github.io/mkdocs-static-i18n/) plugin, with
English as the default language and a Persian translation under `/fa/`.

```bash
python -m pip install -r requirements-docs.txt
mkdocs serve          # live preview at http://127.0.0.1:8000/fastapi-rs/
mkdocs build --strict # production build into ./site
```

The `.github/workflows/docs.yml` workflow builds the site on every push to `main` that
touches the docs and deploys it to GitHub Pages. To enable it, open
**Settings → Pages** in the repository and set **Source** to **GitHub Actions**.

See [`RELEASING.md`](https://github.com/NikanHitech/fastapi-rs/blob/main/RELEASING.md)
for how new versions are published to PyPI.
