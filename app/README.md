# VietMusicGraph application

The local application has five Vietnamese-language views for network analysis, Artist 360°, graph exploration, communities and GraphRAG. React, TypeScript and Cytoscape render the frontend. FastAPI serves the production build and the versioned API on loopback.

## Run against the official snapshot

See [Frontend Handover](../docs/FRONTEND_HANDOVER.md) for verified setup paths, model options and API examples.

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
