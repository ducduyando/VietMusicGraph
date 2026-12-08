"""Write deterministic UTF-8 research tables with portable CSV quoting."""

import csv
import io
import json
from pathlib import Path

from .io import atomic_text


def write_table(path: Path, rows, *, fields=None) -> None:
    rows = list(rows)
    columns = list(fields or dict.fromkeys(key for row in rows for key in row))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                key: json.dumps(value, ensure_ascii=False, sort_keys=True)
                if isinstance(value, (dict, list))
                else value
                for key, value in row.items()
            }
        )
    atomic_text(path, stream.getvalue())
