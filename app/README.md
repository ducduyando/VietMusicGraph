# VietMusicGraph application

The local application has five Vietnamese-language views for network analysis, Artist 360°, graph exploration, communities and GraphRAG. React, TypeScript and Cytoscape render the frontend. FastAPI serves the production build and the versioned API on loopback.

## Run on Windows

Use Python 3.11+ and a Vite-compatible Node.js runtime (20.19+ or 22.12+). From the repository root in PowerShell, install the app dependencies and start the server.

```powershell
py -3.11 -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[app]"
.\app\start.ps1
```

Open `http://127.0.0.1:8000`. After the frontend has been built, `.\app\start.ps1` may be run with `-SkipBuild` and `-Port` to reuse the build and choose a port. The versioned API reference is at `http://127.0.0.1:8000/docs`.

The backend reads verified snapshot directories at `data/snapshots/G0` and `data/snapshots/G2`, and optionally uses the verified corpus in `data/canonical/corpus`. It reads snapshot-matched analytics from `results/network_analysis/{g0,g2}` or the matching immutable run in `data/runs/`. Override paths using `VMG_APP_G0_SNAPSHOT`, `VMG_APP_G2_SNAPSHOT`, `VMG_APP_G0_ANALYTICS` or `VMG_APP_G2_ANALYTICS`. A missing snapshot or missing matching analytics is shown as an unavailable state.

The assistant uses bounded graph retrieval and network analytics. Installing the `graphrag` extra and preparing the local E5 assets enables dense retrieval alongside lexical retrieval. To enable local model planning and answer generation, set `VMG_APP_MODEL` to an installed Ollama tag of at most 9B parameters before startup. The API distinguishes verified model answers, deterministic fallback and insufficient evidence. The interface shows query intent, reasoning paths, citations and validation status. See the [reproduction commands](../reports/research_execution/reproduction_commands.md).

Use `VMG_APP_G2_IMPROVED_SNAPSHOT` and `VMG_APP_G2_IMPROVED_ANALYTICS` to add the improved snapshot alongside G0 and historical G2. Each analytics directory must match the snapshot's manifest.

## Offline demo without private inputs

The demo creates authored synthetic fixtures and computes analytics from them. It runs without a corpus, a model, or access to the archive. Its output is for application verification.

```powershell
python -m pip install -e ".[app,analytics,visualization]"
vietmusicgraph research run --config configs/evidence_experiments.yaml --run-id app-demo --task application_demo
$env:VMG_APP_G0_SNAPSHOT='data/runs/app-demo/demo_snapshots/G0'
$env:VMG_APP_G2_SNAPSHOT='data/runs/app-demo/demo_snapshots/G2'
$env:VMG_APP_G0_ANALYTICS='results/app-demo/application_demo/demo_network/g0'
$env:VMG_APP_G2_ANALYTICS='results/app-demo/application_demo/demo_network/g2'
.\app\start.ps1
```

## Browser check

Start the app against the local research data. In another PowerShell session run the Chromium checks for all five screens and mobile layout.

```powershell
.venv/Scripts/python.exe -m pip install playwright
.venv/Scripts/python.exe -m playwright install chromium
.venv/Scripts/python.exe app/browser_smoke.py
```

The browser check records aggregate results and captures screenshots in the ignored `results/application/` directory. The screenshots show local research data. The [application report](../reports/application/application_report.md) records which checks were run.
