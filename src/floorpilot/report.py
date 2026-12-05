"""Write an answer to disk: markdown always, a PDF (text page + floor map) for PDF skills."""
from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import Polygon  # noqa: E402

from .layout import FLOOR, ZONES  # noqa: E402

COLOURS = {"dock": "#c7d2fe", "aisle": "#e5e7eb", "storage": "#fde68a", "walkway": "#bbf7d0", "charging": "#fbcfe8"}


def floor_map(ax, evidence: dict) -> None:
    for z in ZONES:
        ax.add_patch(Polygon(z.polygon, closed=True, facecolor=COLOURS.get(z.kind, "#eee"), edgecolor="#6b7280", lw=0.8))
        cx, cy = z.centre()
        label = z.name + (f"\n{z.speed_limit} m/s" if z.speed_limit else "\nno forklifts")
        ax.text(cx, cy, label, ha="center", va="center", fontsize=6, color="#374151")
    nm = evidence.get("near_misses") or []
    sv = evidence.get("speed_violations") or []
    if sv:
        ax.scatter([e["x"] for e in sv], [e["y"] for e in sv], s=14, c="#f59e0b", marker="o", label=f"speeding ({len(sv)})")
    if nm:
        ax.scatter([e["x"] for e in nm], [e["y"] for e in nm], s=22, c="#dc2626", marker="x", label=f"near miss ({len(nm)})")
    ax.set_xlim(0, FLOOR[0])
    ax.set_ylim(0, FLOOR[1])
    ax.set_aspect("equal")
    ax.set_xlabel("x (m)")
    ax.set_ylabel("y (m)")
    if nm or sv:
        ax.legend(loc="upper left", fontsize=7, framealpha=0.9)


def _plain(markdown: str) -> list[str]:
    lines = []
    for raw in markdown.splitlines():
        line = re.sub(r"[*_`]", "", raw)
        bold = line.startswith("#")
        line = line.lstrip("# ")
        wrapped = textwrap.wrap(line, 95, subsequent_indent="  " if line.startswith("- ") else "") or [""]
        lines += [("H" if bold else "") + "\t" + w for w in wrapped]
    return lines


def write_pdf(path: Path, markdown: str, evidence: dict) -> None:
    with PdfPages(path) as pdf:
        lines = _plain(markdown)
        per_page = 52
        for page in range(0, max(len(lines), 1), per_page):
            fig = plt.figure(figsize=(8.27, 11.69))
            y = 0.95
            for entry in lines[page:page + per_page]:
                style, text = entry.split("\t", 1)
                fig.text(0.07, y, text, fontsize=12 if style else 9, weight="bold" if style else "normal",
                         family="DejaVu Sans", va="top")
                y -= 0.024 if style else 0.017
            pdf.savefig(fig)
            plt.close(fig)
        fig, ax = plt.subplots(figsize=(11.69, 8.27))
        floor_map(ax, evidence)
        ax.set_title("Floor map: events in the window")
        pdf.savefig(fig)
        plt.close(fig)


def save(answer, out_dir: str | Path, pdf: bool) -> list[str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{answer.skill}-{answer.scope.start[:10]}-{answer.scope.label.replace(' ', '-')}"
    md = out / f"{stem}.md"
    md.write_text(answer.markdown, encoding="utf-8")
    run = out / f"{stem}.run.json"
    run.write_text(json.dumps({"question": answer.question, "skill": answer.skill, "scope": vars(answer.scope),
                               "tool_calls": answer.tool_calls, "written_by": answer.written_by,
                               "check": vars(answer.check), "rejected_draft": answer.rejected_draft}, indent=2))
    files = [str(md), str(run)]
    if pdf:
        path = out / f"{stem}.pdf"
        write_pdf(path, answer.markdown, answer.evidence)
        files.insert(0, str(path))
    answer.files = files
    return files
