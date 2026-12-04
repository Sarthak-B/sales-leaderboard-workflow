"""
Sync HR-approved hours into the Working Hours Discipline sheet.

Reads the "Daily Reports" tab (written by the dashboard through Apps Script),
takes every report with Status = approved that hasn't been synced yet, and
writes its accepted hours into the matching person/date cell of the current
"FLEXI DISCIPLINE <period>" tab. The leaderboard tab in that sheet then
updates the way it always has.

Safety
- Dry run unless SYNC_WRITE=true: nothing is written, only counted.
- Never overwrites a cell that already holds a different value; the report is
  marked "conflict" instead so HR can decide.
- The repo is public, so Actions logs are public: logs contain counts and row
  numbers only, never names or hours.

Env
  GOOGLE_SA_JSON   service-account key JSON (GitHub secret)
  REPORTS_ID       spreadsheet ID of "HR Reporting Desk" (has the Daily Reports tab)
  DISCIPLINE_ID    spreadsheet ID of "Working Hours Discipline Leaderboard - Sales"
  SYNC_WRITE       "true" to write; anything else = dry run
  NAME_ALIASES     optional JSON {"full name": "sheet name"}; keep it in a secret
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

REPORTS_TAB = "Daily Reports"
DISC_TAB_RE = re.compile(r"^\s*FLEXI DISCIPLINE\s+\d", re.I)
DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
IST = timezone(timedelta(hours=5, minutes=30))


# ---------------- pure helpers (unit-tested) ----------------
def norm_date(s: str) -> str | None:
    m = DATE_RE.match(str(s or "").strip().lstrip("'"))
    if not m:
        return None
    return f"{int(m[1]):02d}/{int(m[2]):02d}/{m[3]}"


def name_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def match_row(report_name: str, sheet_names: list[str], aliases: dict[str, str]) -> int | None:
    """Index into sheet_names for the person, or None. Exact, alias, then unique first name."""
    want = name_key(report_name)
    if not want:
        return None
    want = name_key(aliases.get(want, want))
    keys = [name_key(n) for n in sheet_names]
    if want in keys:
        return keys.index(want)
    first = want.split(" ")[0]
    hits = [i for i, k in enumerate(keys) if k and k.split(" ")[0] == first]
    return hits[0] if len(hits) == 1 else None


def to_hms(minutes: int) -> str:
    minutes = max(0, int(minutes))
    return f"{minutes // 60:02d}:{minutes % 60:02d}:00"


def cell_minutes(v: str) -> int | None:
    m = re.match(r"^\s*(\d+):(\d{1,2})", str(v or ""))
    return int(m[1]) * 60 + int(m[2]) if m else None


def decide(existing: str, minutes: int) -> str:
    """'write' if empty, 'same' if it already matches, 'conflict' otherwise."""
    cur = cell_minutes(existing)
    if str(existing or "").strip() == "":
        return "write"
    if cur == minutes:
        return "same"
    return "conflict"


def find_target(tabs: dict[str, list[list[str]]], date: str):
    """(tab_name, col_index) of the discipline tab whose header has this date."""
    for name, rows in tabs.items():
        if not DISC_TAB_RE.match(name) or not rows:
            continue
        for ci, h in enumerate(rows[0]):
            if norm_date(h) == date:
                return name, ci
    return None, None


def col_letter(i: int) -> str:
    s, i = "", i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def read_minutes(v: str):
    """'6h 04m' (how the sheet shows durations), '6:04' or a plain minute count -> minutes."""
    t = str(v or "").strip()
    m = re.match(r"^(\d+)h\s*(\d+)m$", t) or re.match(r"^(\d+):(\d{2})(?::\d{2})?$", t)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    return int(round(float(t))) if re.match(r"^\d+(\.\d+)?$", t) else None


def plan(report_rows: list[list[str]], header: list[str], tabs: dict, aliases: dict):
    """Return (actions, report_marks). Pure: no I/O."""
    h = {name: i for i, name in enumerate(header)}
    need = ["Name", "Date", "Status", "Accepted", "Synced"]
    missing = [n for n in need if n not in h]
    if missing:
        raise SystemExit(f"Daily Reports is missing columns: {missing}. Update Code.gs and run setup().")
    actions, marks = [], []
    for ri, r in enumerate(report_rows, start=2):
        r = r + [""] * (len(header) - len(r))
        if r[h["Status"]].strip().lower() != "approved" or r[h["Synced"]].strip():
            continue
        acc = read_minutes(r[h["Accepted"]])
        if acc is None:
            marks.append((ri, "skipped: no accepted time"))
            continue
        date = norm_date(r[h["Date"]])
        tab, col = find_target(tabs, date) if date else (None, None)
        if not tab:
            marks.append((ri, "skipped: no discipline tab has this date"))
            continue
        rows = tabs[tab]
        pi = match_row(r[h["Name"]], [x[0] if x else "" for x in rows[1:]], aliases)
        if pi is None:
            marks.append((ri, "skipped: name not found in discipline tab"))
            continue
        srow = pi + 2
        existing = rows[srow - 1][col] if col < len(rows[srow - 1]) else ""
        d = decide(existing, acc)
        if d == "write":
            actions.append({"tab": tab, "a1": f"{col_letter(col)}{srow}", "value": to_hms(acc), "report_row": ri})
        elif d == "same":
            marks.append((ri, "already in sheet"))
        else:
            marks.append((ri, f"conflict: sheet already has {existing}"))
    return actions, marks


# ---------------- I/O ----------------
def main() -> int:
    import gspread
    from google.oauth2.service_account import Credentials

    write = os.environ.get("SYNC_WRITE", "").lower() == "true"
    info = json.loads(os.environ["GOOGLE_SA_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    gc = gspread.authorize(creds)
    aliases = {name_key(k): v for k, v in json.loads(os.environ.get("NAME_ALIASES") or "{}").items()}

    rep_ss = gc.open_by_key(os.environ["REPORTS_ID"])
    rep_ws = rep_ss.worksheet(REPORTS_TAB)
    values = rep_ws.get_all_values()
    if not values:
        print("Daily Reports is empty.")
        return 0
    header, rows = values[0], values[1:]

    disc = gc.open_by_key(os.environ["DISCIPLINE_ID"])
    tabs = {ws.title: ws.get_all_values() for ws in disc.worksheets() if DISC_TAB_RE.match(ws.title)}

    actions, marks = plan(rows, header, tabs, aliases)
    print(f"Mode: {'WRITE' if write else 'DRY RUN'} | approved & unsynced -> {len(actions)} to write, {len(marks)} marked")
    for ri, why in marks:
        print(f"  report row {ri}: {why.split(':')[0]}")

    if not write:
        print("Dry run: nothing written. Set the repo variable SYNC_WRITE=true to write.")
        return 0

    stamp = datetime.now(IST).strftime("%d/%m/%Y %H:%M")
    by_tab: dict[str, list[dict]] = {}
    for a in actions:
        by_tab.setdefault(a["tab"], []).append({"range": a["a1"], "values": [[a["value"]]]})
    for tab, data in by_tab.items():
        disc.worksheet(tab).batch_update(data, value_input_option="USER_ENTERED")
        print(f"  wrote {len(data)} cell(s) in one discipline tab")

    sync_col = col_letter(header.index("Synced"))
    updates = [{"range": f"{sync_col}{a['report_row']}", "values": [[f"'synced {stamp}"]]} for a in actions]
    updates += [{"range": f"{sync_col}{ri}", "values": [[why]]} for ri, why in marks if why.startswith(("conflict", "already"))]
    if updates:
        rep_ws.batch_update(updates, value_input_option="USER_ENTERED")
    print(f"Marked {len(updates)} report row(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
