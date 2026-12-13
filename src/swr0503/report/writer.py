"""Write a validated report to disk.

The JSON Schema gate is applied again here, immediately before writing, so even
a programmatically tampered document cannot be persisted.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from swr0503.report.build import render_json
from swr0503.report.schema_validate import validate_report


def write_report(
    document: dict[str, Any],
    markdown: str,
    out_dir: str | Path,
) -> tuple[Path, Path]:
    """Validate and atomically write `<report_id>.json` and `<report_id>.md`."""
    validate_report(document)
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    report_id = document["report_id"]
    json_path = directory / f"{report_id}.json"
    markdown_path = directory / f"{report_id}.md"
    json_tmp = json_path.with_suffix(".json.tmp")
    markdown_tmp = markdown_path.with_suffix(".md.tmp")

    try:
        json_tmp.write_text(render_json(document), encoding="utf-8", newline="\n")
        markdown_tmp.write_text(
            markdown.rstrip() + "\n", encoding="utf-8", newline="\n"
        )
        json_tmp.replace(json_path)
        markdown_tmp.replace(markdown_path)
    finally:
        for temporary in (json_tmp, markdown_tmp):
            if temporary.exists():
                temporary.unlink()

    return json_path, markdown_path
