"""Callyzer robot (Playwright) — does what HR does by hand in Callyzer.

Started from the HR desk ("Check in Callyzer") through GitHub Actions. For each date:

  1. Open web.callyzer.co (saved login; signs in with email + password only when it has expired)
  2. Reports → Periodic Reports
  3. From / To date = that day, 12:00 AM – 11:59 PM
  4. Call Method = Phone Call → Apply → read the Employee Summary table
  5. Call Method = WhatsApp Call → Apply → read it again
  6. Focus hours: time 9:45 AM – 2:00 PM, all calls → Apply → Working Hours (target 2h 30m)
  7. Add up every number a person uses (e.g. both of Ravi's numbers)

…and saves per person per day: calls, connected calls, talk time (Conn. Calls Duration),
working hours, idle hours, WhatsApp calls / talk time → "Callyzer" tab of the HR sheet.

Environment
    CALLYZER_EMAIL, CALLYZER_PASSWORD   Callyzer web login (secrets)
    AGENT_TOKEN                         robot token from the Apps Script (secret)
    HR_ENDPOINT                         the Apps Script /exec URL (variable)
    DATES                               "03/12/2026,04/12/2026" (default: today)
    CZ_STATE                            where the saved login lives, default cz-state.json
    NAME_ALIASES                        optional JSON {"callyzer name": "HR sheet name"}

Logs only counts — the repository is public.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time

import requests

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
APP = "https://web.callyzer.co"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


# ---------------- pure helpers (unit-tested) ----------------
def secs(t: str) -> int:
    """'2h 12m 13s' / '0h 0m 1s' / '' -> seconds"""
    m = re.match(r"^\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?\s*$", str(t or ""))
    if not m or not any(m.groups()):
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def split_employee(cell: str) -> tuple[str, str]:
    """'Ravi Kumar (+91-9000000110)' -> ('Ravi Kumar', '+919000000110')"""
    m = re.match(r"^\s*(.*?)\s*\(\s*(\+?[\d\- ]+)\s*\)\s*$", str(cell or ""))
    if not m:
        return str(cell or "").strip(), ""
    return m.group(1).strip(), "+" + re.sub(r"\D", "", m.group(2))


def person_key(name: str, aliases: dict) -> str:
    raw = re.sub(r"\s+", " ", str(name or "").strip())
    if raw.lower() in aliases:
        return aliases[raw.lower()]
    first = re.sub(r"[^A-Za-z]", "", raw.split(" ")[0] if raw else "")
    return first[:1].upper() + first[1:].lower() if first else ""


def num(v) -> int:
    try:
        return int(re.sub(r"[^\d]", "", str(v)) or 0)
    except ValueError:
        return 0


FOCUS_FROM, FOCUS_TO, FOCUS_TARGET = (9, 45), (14, 0), 150 * 60   # 9:45 AM – 2:00 PM, needs 2h 30m


def summarise(date: str, phone: list[dict], wa: list[dict], aliases: dict, focus: list[dict] | None = None,
              history: list[dict] | None = None) -> tuple[list[dict], list[dict]]:
    people: dict[str, dict] = {}

    def slot(row):
        name, number = split_employee(row.get("Employee", ""))
        k = person_key(name, aliases)
        if not k:
            return None
        p = people.setdefault(k, {"date": date, "name": k, "numbers": [], "calls": 0, "connected": 0, "talkSec": 0,
                                  "workSec": 0, "idleSec": 0, "waCalls": 0, "waTalkSec": 0, "focusSec": 0,
                                  "recCalls": 0, "recMissing": 0, "recList": []})
        if number and number not in p["numbers"]:
            p["numbers"].append(number)
        return p

    for r in phone:
        p = slot(r)
        if p:
            p["calls"] += num(r.get("Total Calls"))
            p["connected"] += num(r.get("Connected Calls"))
            p["talkSec"] += secs(r.get("Conn. Calls Duration"))
            p["workSec"] += secs(r.get("Working Hours"))
            p["idleSec"] += secs(r.get("Idle Hours"))
    for r in wa:
        p = slot(r)
        if p:
            p["waCalls"] += num(r.get("Connected Calls"))
            p["waTalkSec"] += secs(r.get("Conn. Calls Duration"))
    for r in focus or []:
        p = slot(r)
        if p:
            p["focusSec"] += secs(r.get("Working Hours"))
    if history is not None:
        for c in history:
            p = slot({"Employee": split_employee(c.get("emp", ""))[0]})   # name only: numbers come from the summary
            if p:
                p["recCalls"] += 1
                if c.get("missing"):
                    p["recMissing"] += 1
                    if len(p["recList"]) < 3:
                        to = re.sub(r"^\s*Unknown\s*", "", str(c.get("to", ""))).strip(" ()")
                        when = re.sub(r"^.*?,\s*", "", str(c.get("at", "")))
                        p["recList"].append(f"{when} to {to}".strip())
    for p in people.values():
        p["focusMet"] = p["focusSec"] >= FOCUS_TARGET
        if history is None:
            p["recCalls"] = p["recMissing"] = None
    rows = [p for p in people.values() if p["calls"] or p["waCalls"] or p["focusSec"]]
    return rows, [{"name": p["name"], "numbers": p["numbers"]} for p in people.values()]


# ---------------- HR desk ----------------
def desk(body: dict) -> dict:
    body = {**body, "token": os.environ["AGENT_TOKEN"]}
    r = requests.post(os.environ["HR_ENDPOINT"], data=json.dumps(body), headers={"Content-Type": "text/plain"}, timeout=120)
    try:
        return r.json()
    except ValueError:
        return {"ok": False, "error": f"HTTP {r.status_code}"}


def job(state: str, note: str = "", dates: list[str] | None = None) -> None:
    desk({"action": "czJob", "state": state, "note": note, "dates": dates or [], "run": os.environ.get("GITHUB_RUN_ID", "")})


# ---------------- Callyzer screens ----------------
READ_TABLE = r"""() => {
  const head = [...document.querySelectorAll('thead.data-grid-header')]
    .find(h => /Conn\. Calls Duration/.test(h.textContent) && /Working Hours/.test(h.textContent));
  if (!head) return {error: 'Employee Summary table not found'};
  // leaf column names (group headers like "Incoming" span several columns on the 2nd header row)
  const rows = [...head.querySelectorAll('tr')], leaves = [];
  const second = rows[1] ? [...rows[1].querySelectorAll('th')].map(t => t.textContent.trim().replace(/\s+/g, ' ')) : [];
  let si = 0;
  [...rows[0].querySelectorAll('th')].forEach(th => {
    const name = th.textContent.trim().replace(/\s+/g, ' '), span = +th.getAttribute('colspan') || 1;
    if (span > 1) { for (let i = 0; i < span; i++) leaves.push(name + ' · ' + (second[si++] || i)); }
    else leaves.push(name);
  });
  const wrap = head.closest('.data-grid-wrapper') || head.closest('table').parentElement.parentElement;
  const body = wrap.querySelector('table.data-grid-table--body') || wrap.querySelector('tbody');
  const out = [...body.querySelectorAll('tbody tr, tr')].map(tr => {
    const tds = [...tr.querySelectorAll('td')].map(td => td.textContent.trim().replace(/\s+/g, ' '));
    const o = {}; leaves.forEach((n, i) => { if (!(n in o)) o[n] = tds[i] ?? ''; }); return o;
  }).filter(o => o.Employee);
  const pager = (wrap.parentElement.textContent.match(/(\d+)\s*-\s*(\d+)\s*of\s*(\d+)/) || []).slice(1).map(Number);
  return {leaves, rows: out, pager};
}"""


def signed_in(page) -> bool:
    return "manageReports" in page.url and page.locator("input.for-datePicker").count() > 0


def login(page) -> None:
    page.goto(f"{APP}/signin", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    if signed_in(page):
        return
    email = page.locator('input[formcontrolname="loginId"], input[name="loginId"], input[type="email"]').first
    pw = page.locator('input[formcontrolname="password"], input[type="password"]').first
    email.fill(os.environ["CALLYZER_EMAIL"])
    pw.fill(os.environ["CALLYZER_PASSWORD"])
    page.locator('button[type="submit"], button:has-text("Sign In")').first.click()
    for _ in range(40):
        page.wait_for_timeout(1000)
        if page.locator('iframe[src*="recaptcha"][title*="challenge" i]').count():
            raise RuntimeError("Callyzer asked for a CAPTCHA. Log in once by hand, then run again")
        if not re.search(r"/(signin|login)", page.url.lower()):
            return
        err = page.locator(".toast-message, .alert-danger, .invalid-feedback:visible, .error-message").first
        if err.count() and err.inner_text().strip():
            raise RuntimeError("Callyzer said: " + err.inner_text().strip()[:120])
    raise RuntimeError("Callyzer login did not go through (check CALLYZER_EMAIL / CALLYZER_PASSWORD)")


def open_reports(page) -> None:
    page.goto(f"{APP}/manageReports", wait_until="domcontentloaded")
    page.wait_for_timeout(4000)
    if not signed_in(page):
        login(page)
        page.goto(f"{APP}/manageReports", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
    if not signed_in(page):
        raise RuntimeError("Could not open Periodic Reports")
    dismiss_popups(page)


POPUP_BUTTONS = ["Skip tour", "Skip", "Got it", "Close", "No thanks", "Not now", "Later", "Maybe later", "Dismiss", "OK", "Okay"]


def dismiss_popups(page) -> None:
    """Close Callyzer's product tour, 'What's new' and other pop-ups that sit on top of the filters."""
    for _ in range(4):
        closed = False
        for label in POPUP_BUTTONS:
            b = page.locator(f"button:visible, a:visible, span:visible").filter(has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))
            if b.count():
                try:
                    b.first.click(timeout=2000)
                    closed = True
                    page.wait_for_timeout(500)
                except Exception:
                    pass
        x = page.locator("#closeQrCodemodal:visible, .modal button.close[data-dismiss='modal']:visible, .modal [aria-label='Close']:visible, "
                         ".modal .btn-close:visible, .introjs-skipbutton:visible, .shepherd-cancel-icon:visible, .driver-popover-close-btn:visible")
        if x.count():
            try:
                x.first.click(timeout=2000)
                closed = True
                page.wait_for_timeout(500)
            except Exception:
                pass
        page.keyboard.press("Escape")
        if not closed:
            break
    # Bootstrap modals that are faded out but still laid over the page (e.g. Callyzer's "connect device" box)
    page.evaluate("""() => {
      document.querySelectorAll('.modal').forEach(m => { const cs = getComputedStyle(m);
        if (cs.display !== 'none' && (!m.classList.contains('show') || +cs.opacity < 0.05)) m.style.display = 'none'; });
      if (!document.querySelector('.modal.show')) { document.querySelectorAll('.modal-backdrop').forEach(b => b.remove()); document.body.classList.remove('modal-open'); }
    }""")


def blocker(page, locator) -> str:
    """What is covering an element (tag + classes only, no text)."""
    try:
        return page.evaluate("""(el) => { const r = el.getBoundingClientRect(); const t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
          if (!t || t === el) return 'nothing'; const path = []; let c = t;
          for (let i = 0; i < 4 && c; i++) { path.push(c.tagName.toLowerCase() + (c.className && typeof c.className === 'string' ? '.' + c.className.trim().split(/\\s+/).slice(0, 3).join('.') : '')); c = c.parentElement; }
          return path.join(' < '); }""", locator.element_handle(timeout=3000))
    except Exception:
        return "unknown"


CLEAR_COVER = """(el) => {
  const r = el.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  if (!t || t === el || el.contains(t)) return null;
  const m = t.closest('.modal') || t;
  const title = ((m.querySelector('.modal-title, h1, h2, h3, h4') || {}).textContent || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
  const btn = m.querySelector('[data-dismiss="modal"], .close, [aria-label="Close"], .btn-close');
  if (btn) btn.click();
  setTimeout(() => {}, 0);
  return {id: m.id || '', title, closedWith: btn ? 'close button' : 'none'};
}"""
HIDE_COVER = """(el) => {
  const r = el.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
  if (!t || t === el || el.contains(t)) return false;
  const m = t.closest('.modal, .modal-backdrop, [class*="overlay"]') || t;
  m.remove();   // only in the robot's own browser tab
  document.querySelectorAll('.modal-backdrop').forEach(b => b.remove()); document.body.classList.remove('modal-open');
  return true;
}"""


def click(page, locator, what: str) -> None:
    try:
        locator.click(timeout=6000)
        return
    except Exception as e:
        print(f"  first click on {what} did not go through ({type(e).__name__}); covered by {blocker(page, locator)}")
    dismiss_popups(page)
    for _ in range(3):
        try:
            info = page.evaluate(CLEAR_COVER, locator.element_handle(timeout=3000))
        except Exception:
            info = None
        if info:
            print(f"Closed a Callyzer pop-up over {what}: '{info.get('title') or info.get('id')}' ({info.get('closedWith')})")
            page.wait_for_timeout(800)
            try:
                if page.evaluate(HIDE_COVER, locator.element_handle(timeout=3000)):
                    page.wait_for_timeout(300)
            except Exception:
                pass
        try:
            locator.click(timeout=6000)
            return
        except Exception:
            continue
    raise RuntimeError(f"Could not click {what}; covered by {blocker(page, locator)}")


def step(msg: str) -> None:
    print("·", msg, flush=True)


def pick_date(page, which: int, d: dt.date) -> None:
    step(f"{'From' if which == 0 else 'To'} date")
    dismiss_popups(page)
    click(page, page.locator("input.for-datePicker").nth(which), "the date box")
    page.wait_for_timeout(500)
    page.locator("select.monthselect:visible").first.select_option(str(d.month - 1))
    page.locator("select.yearselect:visible").first.select_option(str(d.year))
    page.wait_for_timeout(300)
    day = page.locator("td.available:not(.off):visible").filter(has_text=re.compile(rf"^\s*{d.day}\s*$")).first
    try:
        click(page, day, f"day {d.day} in the calendar")
    except RuntimeError:
        day.evaluate("el => el.click()")   # the calendar's own click handler
    page.wait_for_timeout(400)
    want = d.strftime("%d %b %Y")
    got = page.locator("input.for-datePicker").nth(which).input_value()
    if got != want:
        raise RuntimeError(f"Date picker shows {got}, expected {want}")


def set_time(page, which: int, hour24: int, minute: int) -> None:
    """Callyzer's From/To time box: type HH and MM, set AM/PM, press Set."""
    h12, ampm = (hour24 % 12 or 12), ("AM" if hour24 < 12 else "PM")
    want = f"{h12:02d}:{minute:02d} {ampm}"
    box = page.locator("#fromTimeId" if which == 0 else "#toTimeId")
    if box.input_value().strip() == want:
        return
    step(f"{'From' if which == 0 else 'To'} time {want}")
    for _ in range(3):
        click(page, box, "the time box")
        pop = page.locator(".popover-body:visible").last
        fields = pop.locator("input.bs-timepicker-field")
        fields.nth(0).fill(str(h12))
        fields.nth(1).fill(f"{minute:02d}")
        page.wait_for_timeout(200)
        mer = pop.locator("button").filter(has_text=re.compile(r"^\s*(AM|PM)\s*$")).first
        if mer.count() and mer.inner_text().strip() != ampm:
            mer.click()
        pop.locator("button").filter(has_text=re.compile(r"^\s*Set\s*$")).first.click()
        page.wait_for_timeout(400)
        if box.input_value().strip() == want:
            return
    raise RuntimeError(f"Time box shows {box.input_value()}, expected {want}")


def pick_method(page, method: str) -> None:
    step(f"Call Method = {method}")
    box = page.locator("div.form-group").filter(has=page.get_by_text(re.compile(r"Select\s+Call Method"))).first
    click(page, box.locator(".dropdown-btn"), "Call Method")
    page.wait_for_timeout(300)
    items = box.locator("li.multiselect-item-checkbox")
    for i in range(items.count()):
        it = items.nth(i)
        checked = it.locator("input[type=checkbox]").is_checked()
        if (method != "all" and it.inner_text().strip() == method) != checked:
            it.click()
            page.wait_for_timeout(200)
    page.locator("body").click(position={"x": 5, "y": 5})


MIN_CALL_SECS = 15   # HR's rule: only calls longer than 15 seconds count


def set_min_duration(page, seconds: int | None) -> None:
    """Select Duration = Greater than <seconds> (HR's Call History filter); None clears it."""
    step(f"Duration > {seconds}s" if seconds else "Duration filter off")
    box = page.locator("div.form-group").filter(has=page.get_by_text(re.compile(r"^\s*Select\s+Duration\s*$"))).first
    click(page, box.locator(".dropdown-btn"), "Select Duration")
    page.wait_for_timeout(300)
    items = box.locator("li.multiselect-item-checkbox")
    for i in range(items.count()):
        it = items.nth(i)
        want = bool(seconds) and it.inner_text().strip().lower() == "greater than"
        if it.locator("input[type=checkbox]").is_checked() != want:
            it.click()
            page.wait_for_timeout(200)
    page.locator("body").click(position={"x": 5, "y": 5})
    if not seconds:
        return
    inp = page.locator("#fromDuration")
    inp.wait_for(state="visible", timeout=10000)
    inp.fill(str(seconds))


def open_tab(page, name: str) -> None:
    tab = page.locator("a:visible, li:visible, span:visible, div:visible, button:visible").filter(has_text=re.compile(rf"^\s*{re.escape(name)}\s*$")).last
    click(page, tab, f"{name} tab")
    page.wait_for_timeout(2500)


READ_HISTORY = r"""() => {
  const vis = e => !!(e && e.offsetParent);
  const head = [...document.querySelectorAll('.data-grid-table--header')].filter(vis).pop();
  const body = [...document.querySelectorAll('.data-grid-table--body')].filter(vis).pop();
  if (!head || !body) return {error: 'Call History table not found'};
  const hcells = [...head.querySelectorAll('tr')].find(tr => /Employee/i.test(tr.innerText) && /Duration/i.test(tr.innerText));
  const labels = hcells ? [...hcells.children].map(c => c.innerText.replace(/\s+/g, ' ').trim()) : [];
  const col = re => labels.findIndex(l => re.test(l));
  const iE = col(/^Employee/i), iT = col(/^To Number/i), iW = col(/^Call Time/i), iD = col(/^Duration/i);
  if (iE < 0 || iD < 0) return {error: 'Call History columns changed: ' + labels.join(', ')};
  const rows = [...body.querySelectorAll('tr')].filter(r => r.children.length > Math.max(iE, iD)).map(r => {
    const c = [...r.children].map(x => x.innerText.replace(/\s+/g, ' ').trim());
    return {emp: c[iE] || '', to: iT >= 0 ? c[iT] : '', at: iW >= 0 ? c[iW] : '', dur: c[iD] || '', missing: /not\s*found/i.test(c[iD] || '')};
  });
  const info = [...document.querySelectorAll('.data-grid-pagination')].filter(vis).map(e => e.innerText).join(' ');
  const m = info.match(/(\d+)\s*-\s*(\d+)\s*of\s*(\d+)/);
  return {rows, pager: m ? [+m[1], +m[2], +m[3]] : null};
}"""


def read_history(page) -> list[dict]:
    """Call History with the current filters: every call, and whether its recording exists."""
    step("Read Call History (recordings)")
    open_tab(page, "Call History")
    sel = page.locator(".data-grid-pagination select:visible").last
    if sel.count():
        try:
            sel.select_option("100")
            page.wait_for_timeout(2500)
        except Exception:
            pass
    calls: list[dict] = []
    seen_first = None
    for _ in range(60):   # up to 6,000 calls a day
        t = page.evaluate(READ_HISTORY)
        if t.get("error"):
            raise RuntimeError(t["error"])
        first = (t["rows"][0]["emp"] + t["rows"][0]["at"]) if t["rows"] else ""
        if first and first == seen_first:   # page did not change
            break
        seen_first = first
        calls += t["rows"]
        pg = t.get("pager")
        if not pg or pg[1] >= pg[2]:
            break
        nxt = page.locator(".data-grid-pagination button:visible:has(i.la-angle-right)").last
        if not nxt.count() or nxt.is_disabled():
            break
        nxt.click()
        for _ in range(15):
            page.wait_for_timeout(600)
            t2 = page.evaluate(READ_HISTORY)
            if t2.get("rows") and (t2["rows"][0]["emp"] + t2["rows"][0]["at"]) != seen_first:
                break
    open_tab(page, "Summary")
    return calls


def read_summary(page) -> list[dict]:
    step("Apply and read Employee Summary")
    before = page.evaluate("() => (document.querySelector('.data-grid-table--body') || {}).innerText || ''")
    click(page, page.get_by_role("button", name="Apply").first, "Apply")
    try:  # Callyzer keeps a live connection open, so never wait for 'network idle' alone
        page.wait_for_load_state("networkidle", timeout=6000)
    except Exception:
        pass
    for _ in range(20):  # wait until the table has (re)drawn and any loader is gone
        page.wait_for_timeout(700)
        busy = page.locator(".spinner-border:visible, .loader:visible, ngx-spinner .overlay:visible, [class*='loading']:visible").count()
        now = page.evaluate("() => (document.querySelector('.data-grid-table--body') || {}).innerText || ''")
        if not busy and now != before:
            break
    page.wait_for_timeout(800)
    rows: list[dict] = []
    for _ in range(20):  # pages
        t = page.evaluate(READ_TABLE)
        if t.get("error"):
            raise RuntimeError(t["error"])
        need = {"Employee", "Total Calls", "Connected Calls", "Conn. Calls Duration", "Working Hours", "Idle Hours"}
        if not need.issubset(t["leaves"]):
            raise RuntimeError("Employee Summary columns changed: " + ", ".join(sorted(need - set(t["leaves"]))))
        rows += t["rows"]
        pager = t.get("pager") or []
        if len(pager) == 3 and pager[1] < pager[2]:
            nxt = page.locator('[aria-label*="next" i], button:has(i[class*="right"]), .pagination-next').last
            if not nxt.count():
                break
            nxt.click()
            page.wait_for_timeout(2000)
            continue
        break
    return rows


def main() -> int:
    for k in ("AGENT_TOKEN", "HR_ENDPOINT", "CALLYZER_EMAIL", "CALLYZER_PASSWORD"):
        if not os.environ.get(k):
            print(f"Missing setting: {k}")
            return 1
    aliases = {k.lower(): v for k, v in json.loads(os.environ.get("NAME_ALIASES") or "{}").items()}
    today = dt.datetime.now(IST).date()
    dates = []
    for s in (os.environ.get("DATES") or "").split(","):
        s = s.strip()
        if s:
            dd, mm, yy = s.split("/")
            dates.append(dt.date(int(yy), int(mm), int(dd)))
    dates = sorted(set(dates)) or [today]
    labels = [d.strftime("%d/%m/%Y") for d in dates]
    job("running", "Opening Callyzer", labels)

    from playwright.sync_api import sync_playwright

    state_file = os.environ.get("CZ_STATE", "cz-state.json")
    saved = 0
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-blink-features=AutomationControlled"])
            ctx = browser.new_context(user_agent=UA, viewport={"width": 1470, "height": 900}, locale="en-IN",
                                      timezone_id="Asia/Kolkata", permissions=["notifications"],
                                      storage_state=state_file if os.path.exists(state_file) else None)
            page = ctx.new_page()
            open_reports(page)
            ctx.storage_state(path=state_file)  # keep the login for next time
            contacts: dict[str, set] = {}
            for d in dates:
                job("running", f"Reading {d:%d %b}", labels)
                pick_date(page, 0, d)
                pick_date(page, 1, d)
                set_time(page, 0, 0, 0)
                set_time(page, 1, 23, 59)
                pick_method(page, "all")                 # Call Method left blank, exactly as HR reads it
                set_min_duration(page, None)
                phone = read_summary(page)               # Employee Summary: working hours of every number
                set_min_duration(page, MIN_CALL_SECS)    # Call History: calls longer than 15 seconds
                read_summary(page)                       # (Apply)
                history = read_history(page)             # recordings of those calls
                set_min_duration(page, None)
                pick_method(page, "WhatsApp Call")
                wa = read_summary(page)
                set_time(page, 0, *FOCUS_FROM)          # focus hours: 9:45 AM – 2:00 PM, all calls
                set_time(page, 1, *FOCUS_TO)
                pick_method(page, "all")
                focus = read_summary(page)
                rows, cts = summarise(d.strftime("%d/%m/%Y"), phone, wa, aliases, focus, history)
                for c in cts:
                    contacts.setdefault(c["name"], set()).update(c["numbers"])
                res = desk({"action": "callyzer", "rows": rows, "contacts": []})
                if not res.get("ok"):
                    raise RuntimeError("HR desk refused the rows: " + str(res.get("error")))
                saved += len(rows)
                print(f"{d:%d/%m}: {len(phone)} numbers read → {len(rows)} people with calls; "
                      f"{len(history)} calls over {MIN_CALL_SECS}s, {sum(1 for c in history if c['missing'])} without a recording")
            desk({"action": "callyzer", "rows": [], "contacts": [{"name": k, "numbers": sorted(v)} for k, v in contacts.items()]})
            ctx.storage_state(path=state_file)
            browser.close()
    except Exception as e:  # tell HR in the desk, then fail the run
        job("failed", str(e)[:200], labels)
        print("Failed:", type(e).__name__)
        return 1
    job("done", f"{saved} person-days updated", labels)
    print(f"Done: {saved} person-days")
    return 0


if __name__ == "__main__":
    sys.exit(main())
