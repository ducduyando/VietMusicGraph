# Research manuscript

The English manuscript uses author and affiliation placeholders. Figures contain reviewed aggregate statistics and executable plotting source is in `scripts/export_research_figures.py`. Item-level predictions, corpus text and graph payloads remain in the local research workspace.

To rebuild the figures and compile from the repository root with Tectonic available:

```powershell
python scripts/export_research_figures.py
Push-Location paper
tectonic main.tex
Pop-Location
```

The graph-derived QA reference and silver extraction labels have separate interpretations. Replace the author placeholders and review Wikimedia attribution and publication rights before submission.
