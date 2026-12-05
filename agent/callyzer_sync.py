"""Callyzer → HR Reporting Desk.

Does what HR does by hand in Callyzer (Reports → Periodic Reports → pick the day →
select every number a person uses → read the Employee Summary row), using
Callyzer's official API, and saves one row per person per day in the
"Callyzer" tab of the HR Reporting Desk sheet:

    calls, connected calls, talk time (connected call duration),
    working hours (first-to-last call, idle included), idle, WhatsApp calls/talk.

The dashboard checks each Phone claim against the talk time.

Environment
    CALLYZER_API_TOKEN  Callyzer → Connectors → API & Webhook → Generate API Access Key   (secret)
    AGENT_TOKEN         from the Apps Script (run makeAgentToken once)                        (secret)
    HR_ENDPOINT         the Apps Script /exec URL                                             (variable)
    NAME_ALIASES        optional JSON, e.g. {"sourav kumar": "Sourav"}                       (secret)
    CALLYZER_DAYS       how many days back to (re)read, default 2 (today + yesterday)
    CALLYZER_BASE       default https://api1.callyzer.co/api/v2.2

Logs only counts — the repository is public.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
from typing import Callable, Iterable

import requests

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
BASE = os.environ.get("CALLYZER_BASE", "https://api1.callyzer.co/api/v2.2").rstrip("/")
MIN_GAP = 2.1  # Callyzer allows one request every 2 seconds


def to_seconds(v) -> int:
    """Durations arrive as seconds (int) or 'HH:mm:ss' strings."""
    if v is None or v == "":
        return 0
    if isinstance(v, (int, float)):
        return int(v)
    t = str(v).strip()
    m = re.match(r"^(\d+):(\d{1,2})(?::(\d{1,2}))?$", t)
    if m:
        h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
        return h * 3600 + mi * 60 + s
    m = re.match(r"^(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:(\d+)s)?$", t)
    if m and any(m.groups()):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)
    try:
        return int(float(t))
    except ValueError:
        return 0


def person_key(name: str, aliases: dict) -> str:
    """'Sourav Kumar ' -> 'Sourav' (first name, the way the HR sheets name people)."""
    raw = re.sub(r"\s+", " ", str(name or "").strip())
    if raw.lower() in aliases:
        return aliases[raw.lower()]
    first = re.sub(r"[^A-Za-z]", "", raw.split(" ")[0] if raw else "")
    return first[:1].upper() + first[1:].lower() if first else ""


def day_bounds(d: dt.date) -> tuple[int, int]:
    start = dt.datetime(d.year, d.month, d.day, tzinfo=IST)
    return int(start.timestamp()), int((start + dt.timedelta(days=1)).timestamp()) - 1


class Callyzer:
    def __init__(self, token: str, post: Callable | None = None, sleep: Callable = time.sleep):
        self.token, self._post, self._sleep, self._last = token, post or requests.post, sleep, 0.0

    def _call(self, path: str, body: dict) -> dict:
        for attempt in range(5):
            wait = self._last + MIN_GAP - time.monotonic()
            if wait > 0:
                self._sleep(wait)
            self._last = time.monotonic()
            r = self._post(f"{BASE}{path}", json=body, timeout=60,
                           headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
            if r.status_code == 429:
                self._sleep(int(r.headers.get("retry-after", "5") or 5))
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"Callyzer {path} → HTTP {r.status_code}")
            return r.json()
        raise RuntimeError(f"Callyzer {path} kept rate-limiting")

    def employee_summary(self, day: dt.date, method: str, mode: str = "Voice") -> list[dict]:
        frm, to = day_bounds(day)
        out, page = [], 1
        while True:
            j = self._call("/call-log/employee-summary", {
                "call_from": frm, "call_to": to, "call_method": method, "call_mode": mode,
                "page_no": page, "page_size": 100})
            res = j.get("result", j.get("data", []))
            rows = res.get("employees", res.get("records", [])) if isinstance(res, dict) else (res or [])
            out.extend(rows)
            if len(rows) < 100:
                return out
            page += 1


def summarise(day: dt.date, phone_rows: Iterable[dict], wa_rows: Iterable[dict], aliases: dict) -> tuple[list[dict], list[dict]]:
    """Add every number of a person together, like ticking all of Shivam's numbers in Callyzer."""
    people: dict[str, dict] = {}

    def slot(e):
        k = person_key(e.get("emp_name"), aliases)
        if not k:
            return None, None
        num = "".join(filter(None, [str(e.get("emp_country_code") or "").lstrip("+"), str(e.get("emp_number") or "")]))
        p = people.setdefault(k, {"date": day.strftime("%d/%m/%Y"), "name": k, "numbers": [], "calls": 0, "connected": 0,
                                  "talkSec": 0, "workSec": 0, "waCalls": 0, "waTalkSec": 0})
        if num and "+" + num not in p["numbers"]:
            p["numbers"].append("+" + num)
        return k, p

    for e in phone_rows:
        _, p = slot(e)
        if not p:
            continue
        p["calls"] += int(e.get("total_calls") or 0)
        p["connected"] += int(e.get("total_connected_calls") or 0)
        p["talkSec"] += to_seconds(e.get("total_duration"))
        p["workSec"] += to_seconds(e.get("total_working_hours"))
    for e in wa_rows:
        _, p = slot(e)
        if not p:
            continue
        p["waCalls"] += int(e.get("total_connected_calls") or 0)
        p["waTalkSec"] += to_seconds(e.get("total_duration"))

    rows = []
    for p in people.values():
        p["idleSec"] = max(0, p["workSec"] - p["talkSec"])
        if p["calls"] or p["waCalls"] or p["talkSec"] or p["waTalkSec"]:
            rows.append(p)
    contacts = [{"name": p["name"], "numbers": p["numbers"]} for p in people.values()]
    return rows, contacts


def push(endpoint: str, token: str, rows: list[dict], contacts: list[dict], post: Callable = requests.post) -> dict:
    r = post(endpoint, data=json.dumps({"action": "callyzer", "token": token, "rows": rows, "contacts": contacts}),
             headers={"Content-Type": "text/plain"}, timeout=120)
    j = r.json()
    if not j.get("ok"):
        raise RuntimeError(f"HR desk refused the Callyzer rows: {j.get('error')}")
    return j


def main() -> int:
    need = ["CALLYZER_API_TOKEN", "AGENT_TOKEN", "HR_ENDPOINT"]
    missing = [k for k in need if not os.environ.get(k)]
    if missing:
        print("Missing settings: " + ", ".join(missing))
        return 1
    aliases = {k.lower(): v for k, v in json.loads(os.environ.get("NAME_ALIASES") or "{}").items()}
    days = max(1, int(os.environ.get("CALLYZER_DAYS", "2")))
    cz = Callyzer(os.environ["CALLYZER_API_TOKEN"])
    today = dt.datetime.now(IST).date()
    total_rows, all_contacts = 0, {}
    for back in range(days):
        day = today - dt.timedelta(days=back)
        phone = cz.employee_summary(day, "PhoneCall")
        wa = cz.employee_summary(day, "WhatsAppCall", "Voice")
        rows, contacts = summarise(day, phone, wa, aliases)
        for c in contacts:
            all_contacts.setdefault(c["name"], set()).update(c["numbers"])
        if rows:
            push(os.environ["HR_ENDPOINT"], os.environ["AGENT_TOKEN"], rows, [])
        total_rows += len(rows)
        print(f"{day:%d/%m}: {len(phone)} Callyzer numbers → {len(rows)} people with calls")
    push(os.environ["HR_ENDPOINT"], os.environ["AGENT_TOKEN"], [],
         [{"name": k, "numbers": sorted(v)} for k, v in all_contacts.items()])
    print(f"Done: {total_rows} person-days saved, {len(all_contacts)} people in Team contacts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
