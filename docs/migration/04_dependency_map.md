# Dependency map

## Runtime and build inventory

| Boundary | Dependencies declared or imported | Audit implications |
|---|---|---|
| Trishul root Python | `requirements.txt` includes PyYAML, ruamel.yaml, NumPy, pandas, SciPy, aiohttp/aiofiles/requests/httpx, FastAPI/Uvicorn/WebSockets, Beautiful Soup/lxml, Jinja2, Pydantic, dotenv, tqdm/psutil and test/lint tools. | Lower bounds permit drift. Workflows select Python 3.11. CI dependency resolution and binary wheel compatibility require clean builds. |
| Quant Dash/data | NumPy, pandas, Polars and a Parquet backend; SciPy statistics; optional CVXPY for CDaR optimizer; SQLite standard library. `dash/quant_dash/ui/requirements.txt` pins FastAPI, Uvicorn, PyYAML, httpx, watchfiles, websockets and python-multipart. | Pin numeric/data stack, choose a Parquet engine explicitly, and lock optimization solver/version. Resolve duplicated UI/root constraints before packaging. |
| Dashboard frontend | `dash/quant_dash/ui/react/package.json` and `package-lock.json`; React, React DOM, Vite, TypeScript, Recharts, Zustand, Lucide, date-fns, Tailwind/PostCSS. | Build static client on pinned Node. Dashboard API and WS client require a scoped session/auth contract. |
| MetaEA sidecar | `bridges/metaea_bridge/server/requirements.txt` declares gRPC, grpcio-tools, protobuf, Pydantic, PyYAML, structlog, pandas/NumPy, Redis and MQTT clients. `connector/MetaEABridgeConnector.csproj` targets .NET 8 and uses C# protobuf/gRPC tooling and logging. | Installed/deployed Redis/MQTT and their use as persistence were not evidenced by the inspected server path. Keep generated stubs reproducible from one protocol source. MQL requires the tracked EA/includes and a working transport. |
| MT5 research connector | `bridges/mt5/mcp_server/mcp_server.py` imports aiohttp/aiohttp_cors and ruamel.yaml; .NET `bridges/mt5/connector/MT5Connector.csproj`; MetaTrader terminal/MetaEditor and Windows paths; `unified_backtest.py` imports Polars and `strategytester5`. | These dependencies cross separate SDK, OS and installer boundaries. Isolate tester processes and treat their reports as untrusted data. |
| NT8 | NinjaTrader runtime for NinjaScript C# add-on, Python `pywinauto`, Windows desktop, local JSON/files, Jinja templates. | Interactive tester jobs and compile artifacts need isolated workers and provenance. Mock output is useful test data with no validation authority. |
| LEAN | `bridges/lean/pyproject.toml` has Python ≥3.10, setuptools/wheel, LEAN CLI, pandas/NumPy, Pydantic/settings, structlog, PyYAML and dateutil. `lean_engine.py` checks Docker and parses outputs into Quant Dash TradeList. | Pin Docker image/CLI, data adapter contracts and translator versions. Docker and temp-project lifecycle are Cold Path. |
| NautilusTrader | `scripts/backtest/run_nautilus_backtests.py:13–38` imports NautilusTrader APIs, Polars and locally referenced DeMark/VWAP, Brooks and session ORB strategies. | Off-repo modules/configs make the prototype nonportable. Installed SDK version and runtime behavior remain unverified. |
| Firm intelligence/data capture | Dukascopy + converters, optional Scrapling and HTTP/HTML fallback, YAML, task schedulers, notification channels and environment configuration. | External providers change independently. Freeze inputs, preserve provenance and treat scrape confidence/write authorization as separate. |
| ROLEX | Stage 4/5/Full and Stage 10 requirements declare MetaTrader5, pandas, NumPy and PyYAML. Fib and 2A/2B experiment manifests list MetaTrader5/pandas/NumPy. Some modules rely on `sqlite3`, `zoneinfo` or Windows launchers. | Separate pure Stage 6 logic from MT5 library and terminal initialization. Pin timezone data for reproducible Windows/container runs. No Python lockfile or CI configuration found. |

Declared dependencies show potential requirements. Import statements indicate source-level use. No environment installation, dependency vulnerability scan or resolution was performed. Examples of imports to reconcile with the selected package manifests include Polars, aiohttp-cors, CVXPY, strategytester5, pywinauto, Scrapling and NautilusTrader. Their presence can depend on entry point or optional features.

## Observed dependency flows

```mermaid
flowchart LR
    EA["Trishul MetaEA"] --> Router["EA router and risk manager"]
    EA -. "MQL transport unresolved in unpacked source" .-> Side["C# named-pipe sidecar"]
    Side -->|gRPC| Bridge["Python bridge"]
    Bridge --> Rules["Firm YAML and volatile state"]
    Bridge --> JSON["Strategy/date trade files"]
    JSON -. "layout mismatch" .-> Audit["Audit reader"]
    UI["Dashboard API"] --> Tester["MT5 / NT8 research tooling"]
    Research["Hypotheses and validation"] --> Analytics["Quant Dash engines"]
    Research --> Lean["LEAN CLI / Docker"]
    Watch["Rules Watcher"] --> Rules
    R5["ROLEX Stage 5 bot"] --> MT["MT5 Python API / terminal"]
    R5 --> Journal["SQLite trade journal"]
    R6["ROLEX Stage 6 integration"] --> MT
    R6 --> Math["Pure tick/sizing math"]
```

## Proposed V2 interface dependencies

- **Cold Path.** Data Factory produces immutable data manifests. Vishnu Strategist and Brahma Predictor consume versioned inputs. Research Factory runs isolated adapters and submits results to Validation Factory. Artifact approval writes content digests and attestations to Strategy Registry. Firm Intelligence publishes approved rules with effective times and source evidence.
- **Hot Path.** Decision Engine consumes a pinned, approved strategy/model and a typed market event. Multi-Account Manager binds account identity and terminal lease. Account Guardian and Portfolio Risk Manager supply ledger state and constraints. Risk Authority reserves capacity before Shiva Execution Engine can submit. Execution and reconciliation apply idempotent transitions to the same authoritative ledger.
- **Operations.** Trishul Control Plane sets environment, approvals and policy activation. Monitoring and Reconciliation reads durable events, detects drift and publishes status to the Dashboard. Outbound monitoring, dashboards, optimizer, scraper and research workloads have no broker order capability. Migration design decisions are in [10_open_architecture_decisions.md](10_open_architecture_decisions.md).
