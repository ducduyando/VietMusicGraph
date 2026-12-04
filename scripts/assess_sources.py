"""Current source diagnostics; public iTunes + Wikipedia/Wikidata only."""
from _bootstrap import ROOT
import sys
sys.path.insert(0,str(ROOT))
from src.main import main
if __name__ == "__main__":
    raise SystemExit(main(["--diagnose"]))
