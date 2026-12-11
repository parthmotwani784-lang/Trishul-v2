# Phase 1 development and acceptance

The foundation packages `trishul-v2` with no runtime dependencies. The import name is `trishul`. The pinned target is CPython 3.12.16 and uv 0.13.7, on x86-64 Windows and Linux. The repository lock pins setuptools, pytest, Ruff, mypy and their transitive dependencies. [Foundation specification](PHASE_01_FOUNDATION.md)

## Prepare the interpreter and wheel bundle

Use an isolated checkout and an approved uv 0.13.7 executable. Confirm `uv --version` first. Run the following preparation steps from the repository root with dependency download authorization. Both the managed interpreter and download cache stay within `.foundation/`. The wheel manifest records source URLs, hashes, locked versions and license declarations read from wheel metadata.

PowerShell

```powershell
$env:UV_PYTHON_INSTALL_DIR = [IO.Path]::GetFullPath('.foundation/python')
$env:UV_CACHE_DIR = [IO.Path]::GetFullPath('.foundation/download-cache')
uv python install --no-bin 3.12.16
$python = uv python find --managed-python --no-python-downloads 3.12.16
& $python -I -B scripts/wheel_bundle.py prepare .foundation/bundle
uv venv --offline --no-python-downloads --python $python .foundation/acceptance
```

Bash

```bash
export UV_PYTHON_INSTALL_DIR="$PWD/.foundation/python"
export UV_CACHE_DIR="$PWD/.foundation/download-cache"
uv python install --no-bin 3.12.16
python="$(uv python find --managed-python --no-python-downloads 3.12.16)"
"$python" -I -B scripts/wheel_bundle.py prepare .foundation/bundle
uv venv --offline --no-python-downloads --python "$python" .foundation/acceptance
```

Review the generated `wheel-manifest.json` and changes to `uv.lock` before using an updated bundle. The harness verifies wheel hashes and names against the committed lock. Reuse it for the matching target and lock only. For a subsequent acceptance run create a new empty virtual environment at a different path.

## Run acceptance

On Windows the local software-offline run is

```powershell
& .foundation/acceptance/Scripts/python.exe -I -B scripts/accept_foundation.py --uv (Get-Command uv).Source --bundle .foundation/bundle
```

On Linux with approved namespace support, run

```bash
sudo unshare --net --setgid "$(id -g)" --setuid "$(id -u)" -- \
  "$PWD/.foundation/acceptance/bin/python" -I -B scripts/accept_foundation.py \
  --uv "$(command -v uv)" --bundle .foundation/bundle --linux-netns
```

The harness verifies the bundle, exports locked hash requirements with uv offline, confirms an empty wheelhouse is denied, syncs from the reviewed wheelhouse without an index or cache, runs format/lint/types/import checks, and performs two independent builds with a fixed timestamp. It installs the wheel without dependency resolution, checks compatibility and runs pytest from a temporary working directory. The fresh-process sentinel exercises denials using inert Python audit events. An ordinary local Windows run proves only these application and installer controls. Hosted Windows CI installs executable-scoped outbound block rules for the uv executable, both Python executables and the Ruff executable, verifies the rules are active and removes its rules in a finally block. The wrapper requires a disposable GitHub-hosted runner. Linux CI uses an isolated network namespace with no external interface. The install/prepare and artifact upload steps run outside that isolation. [Workflow](../../.github/workflows/foundation.yml)

Runtime configuration is explicit and offline-only. Event JSON accepts a fixed event vocabulary, UTC timestamp and optional nonnegative monotonic duration. Use internal synthetic correlation counters. The envelope has no arbitrary string body or account fields.

## Rollback

Keep the review branch separate from `main`. For a rollback rehearsal, use an isolated detached checkout of the pre-foundation commit and compare the preserved audit/governance blobs. That baseline contains no application wheel or Phase 1 suite. If the reviewed change is eventually merged and rollback is needed, use a reviewed revert and verify the baseline without rewriting history.
