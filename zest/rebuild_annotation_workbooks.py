"""Rebuild the 300-trajectory Manual, V1, and V2 Excel workbooks using native ATIF steps.

Each row represents one raw ATIF agent turn with its original ATIF ``step_id``
(no artificial splitting of multi-tool-call turns). Uses the streamlined 12-column
layout (A-L):
  A: Model
  B: Harness
  C: Trial ID
  D: Resolved
  E: Trajectory steps
  F: Step
  G: Thought
  H: Action
  I: Observation
  J: Decision details
  K: Taxonomy category
  L: Visibility

Preserves exact 15 sheets, 300 trial IDs, header layout, compact row heights
(61.95pt), and valid Excel Table definitions (resized cleanly to A13:L<last_row>
with matching 12 tableColumns and zero empty trailing rows).
"""

from __future__ import annotations

import copy
import json
import os
import re
from collections import Counter
from pathlib import Path

import openpyxl
from openpyxl.styles import PatternFill
from openpyxl.worksheet.table import TableColumn

from .paths import CURATED_TBENCH21

ROOT = Path(__file__).resolve().parents[1]
FINAL_ANN_DIR = ROOT / "annotations" / "Final Annotations"
MANUAL_PATH = FINAL_ANN_DIR / "terminalbench21_task_annotated_manual.xlsx"
V1_PATH = FINAL_ANN_DIR / "terminalbench21_task_annotated_v1.xlsx"
V2_PATH = FINAL_ANN_DIR / "TerminalBench21_task_annotated_v2.xlsx"

EXCEL_MAX_CHARS = 32_767
DEFAULT_DATA_ROW_HEIGHT = 61.95
HEADERS_12 = [
    "Model",
    "Harness",
    "Trial ID",
    "Resolved",
    "Trajectory steps",
    "Step",
    "Thought",
    "Action",
    "Observation",
    "Decision details",
    "Taxonomy category",
    "Visibility",
]
_ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]")
_NO_FILL = PatternFill(fill_type=None)


def _excel_text(value: str | None) -> str:
    if value is None:
        return "—"
    cleaned = _ILLEGAL_XML_RE.sub("", str(value))
    if not cleaned.strip():
        return "—"
    if len(cleaned) > EXCEL_MAX_CHARS:
        suffix = f"\n...[clipped for Excel {len(cleaned) - EXCEL_MAX_CHARS} chars]"
        cleaned = cleaned[: EXCEL_MAX_CHARS - len(suffix)] + suffix
    return cleaned


def _set_text_cell(cell, text: str) -> None:
    """Write literal text so Excel/openpyxl never treats leading '=' as a formula."""
    cell.value = text
    cell.data_type = "s"
    if text.startswith(("=", "+", "-", "@")):
        cell.quotePrefix = True


def _copy_cell_style(src, dst) -> None:
    if src.has_style:
        dst.font = copy.copy(src.font)
        dst.border = copy.copy(src.border)
        dst.fill = copy.copy(src.fill)
        dst.number_format = src.number_format
        dst.protection = copy.copy(src.protection)
        dst.alignment = copy.copy(src.alignment)


def _load_curated_by_trial(curated_path: Path, needed_ids: set[str]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    with curated_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            rec = json.loads(line)
            tid = str(rec.get("trial_id") or "").strip()
            rid = str(rec.get("id") or "").strip()
            if tid in needed_ids:
                found[tid] = rec
            elif rid in needed_ids:
                found[rid] = rec
            if len(found) == len(needed_ids):
                break
    missing = needed_ids - set(found)
    if missing:
        raise ValueError(f"Missing {len(missing)} trial IDs in {curated_path}: {sorted(missing)[:5]}")
    return found


def _save_atomic(wb: openpyxl.Workbook, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    wb.save(tmp)
    os.replace(tmp, dest)


def rebuild() -> dict:
    wb = openpyxl.load_workbook(V1_PATH)

    # 1. Read exact 15 sheets and 300 trial metadata entries in order.
    sheet_trials: dict[str, list[dict]] = {}
    needed_ids: set[str] = set()
    for name in wb.sheetnames:
        ws = wb[name]
        seen: set[str] = set()
        trials: list[dict] = []
        for r in range(14, ws.max_row + 1):
            tid_val = ws.cell(r, 3).value
            if not isinstance(tid_val, str) or not tid_val.strip():
                continue
            tid = tid_val.strip()
            needed_ids.add(tid)
            if tid not in seen:
                seen.add(tid)
                trials.append(
                    {
                        "trial_id": tid,
                        "model": str(ws.cell(r, 1).value or "").strip(),
                        "harness": str(ws.cell(r, 2).value or "").strip(),
                        "resolved": str(ws.cell(r, 4).value or "").strip(),
                    }
                )
        sheet_trials[name] = trials

    curated = _load_curated_by_trial(CURATED_TBENCH21, needed_ids)

    # 2. Rebuild every sheet cleanly with 12 columns (A-L), native ATIF steps, and valid Table XML.
    total_rows = 0
    by_harness_steps = Counter()
    by_harness_thought = Counter()
    table_bounds: dict[str, str] = {}

    for name in wb.sheetnames:
        ws = wb[name]

        # Capture clean template styles for the 12 kept columns:
        # old cols 1..10 -> new 1..10; old cols 12..13 -> new 11..12 (dropping old col 11 'Design label').
        has_13_cols = str(ws.cell(13, 11).value or "").strip().lower() == "design label"
        src_col_map = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13] if has_13_cols else list(range(1, 13))

        header_styles = [copy.copy(ws.cell(13, c)) for c in src_col_map]
        data_styles = [copy.copy(ws.cell(14, c)) for c in src_col_map]
        for st_cell in data_styles:
            st_cell.fill = copy.copy(_NO_FILL)

        # Capture widths for the 12 mapped columns before removing col M.
        col_letters_13 = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"]
        mapped_widths = [ws.column_dimensions[col_letters_13[c - 1]].width for c in src_col_map]

        # Shrink merged header ranges from A..M to A..L.
        merged_ranges = list(ws.merged_cells.ranges)
        for mr in merged_ranges:
            if mr.max_col > 12:
                ws.unmerge_cells(str(mr))
                ws.merge_cells(
                    start_row=mr.min_row,
                    start_column=mr.min_col,
                    end_row=mr.max_row,
                    end_column=12,
                )

        # Drop any cells in col >= 13 and all old data rows (r >= 14).
        for coord in [k for k in ws._cells if k[0] >= 14 or k[1] >= 13]:
            del ws._cells[coord]
        for r_idx in [r_idx for r_idx in ws.row_dimensions if r_idx >= 14]:
            del ws.row_dimensions[r_idx]
        if "M" in ws.column_dimensions:
            del ws.column_dimensions["M"]

        # Apply mapped column widths to A..L (give Decision details J a comfortable width).
        for idx, width in enumerate(mapped_widths):
            letter = col_letters_13[idx]
            if width is not None:
                ws.column_dimensions[letter].width = width

        # Write clean 12-column headers on row 13.
        for col_idx, (hdr_text, hdr_style) in enumerate(zip(HEADERS_12, header_styles), start=1):
            cell = ws.cell(13, col_idx)
            _copy_cell_style(hdr_style, cell)
            _set_text_cell(cell, hdr_text)

        sheet_step_count = 0
        out_row = 14
        for trial in sheet_trials[name]:
            tid = trial["trial_id"]
            steps = curated[tid].get("steps") or []
            n_steps = len(steps)

            for st in steps:
                sid = int(st["index"])
                t_val = _excel_text(st.get("thought"))
                a_val = _excel_text(st.get("action"))
                o_val = _excel_text(st.get("observation"))

                for col_idx, st_cell in enumerate(data_styles, start=1):
                    _copy_cell_style(st_cell, ws.cell(out_row, col_idx))
                ws.row_dimensions[out_row].height = DEFAULT_DATA_ROW_HEIGHT

                _set_text_cell(ws.cell(out_row, 1), trial["model"])
                _set_text_cell(ws.cell(out_row, 2), trial["harness"])
                _set_text_cell(ws.cell(out_row, 3), tid)
                _set_text_cell(ws.cell(out_row, 4), trial["resolved"])
                ws.cell(out_row, 5).value = n_steps
                ws.cell(out_row, 6).value = sid
                _set_text_cell(ws.cell(out_row, 7), t_val)
                _set_text_cell(ws.cell(out_row, 8), a_val)
                _set_text_cell(ws.cell(out_row, 9), o_val)
                for c in range(10, 13):
                    ws.cell(out_row, c).value = None

                out_row += 1
                sheet_step_count += 1
                total_rows += 1
                by_harness_steps[trial["harness"]] += 1
                if t_val != "—":
                    by_harness_thought[trial["harness"]] += 1

        last_data_row = out_row - 1
        new_ref = f"A13:L{last_data_row}"
        for tbl in ws.tables.values():
            tbl.ref = new_ref
            if tbl.autoFilter is not None:
                tbl.autoFilter.ref = new_ref
            tbl.tableColumns = [
                TableColumn(id=i, name=hdr) for i, hdr in enumerate(HEADERS_12, start=1)
            ]
            table_bounds[name] = new_ref

        if str(ws.cell(7, 9).value or "").strip().lower() == "recorded steps":
            ws.cell(7, 10).value = sheet_step_count

    for dest in (MANUAL_PATH, V1_PATH, V2_PATH):
        _save_atomic(wb, dest)
    wb.close()

    return {
        "trajectories": len(needed_ids),
        "sheets": len(sheet_trials),
        "columns": HEADERS_12,
        "native_atif_rows": total_rows,
        "row_height": DEFAULT_DATA_ROW_HEIGHT,
        "table_bounds_sample": dict(list(table_bounds.items())[:5]),
        "outputs": [str(MANUAL_PATH), str(V1_PATH), str(V2_PATH)],
    }


def main() -> None:
    summary = rebuild()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
