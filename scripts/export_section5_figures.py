"""Rebuild the Section 5 figures with Python 3.11+, Git and the visualization extra.

Run from the repository root after installing the project with the visualization extra:
    python scripts/export_section5_figures.py
"""

from argparse import ArgumentParser
from pathlib import Path

from vietmusicgraph.visualization.section5_figures import export_section5


def main() -> None:
    repository = Path(__file__).resolve().parents[1]
    parser = ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=repository / "figures/experiments")
    args = parser.parse_args()
    export_section5(repository, args.output)


if __name__ == "__main__":
    main()
