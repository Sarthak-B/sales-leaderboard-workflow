"""WhatsApp send-back robot.

When HR presses "Send back" in the dashboard, HR picks which HR number sends it and which of
that number's WhatsApp groups it goes to (the person is @-tagged in the group, not messaged
directly). The message lands in the "WhatsApp Outbox" tab and the HR desk starts this robot
straight away. There are up to 3 numbers: each
one is its own robot run (WA_SLOT=1/2/3) with its own WhatsApp Web login, and sends only
the messages HR assigned to that number.

First run (or if WhatsApp logs it out): the robot shows a QR code inside the HR desk.
HR scans it from the HR phone (WhatsApp → Settings → Linked devices → Link a device).
The login is kept between runs in an encrypted file (see the workflow).

Environment
    WA_SLOT          which HR number this run is: 1, 2 or 3 (default 1)
    WA_MODE          send (default) | link (wait for a QR scan) | groups (re-read the group list) | check
    AGENT_TOKEN      robot token from the Apps Script (secret)
    HR_ENDPOINT      the Apps Script /exec URL (variable)
    WA_PROFILE_DIR   where WhatsApp Web keeps its login, default ./wa-profile
    LINK_MINUTES     how long to wait for a QR scan, default 4
    MAX_MESSAGES     per run, default 25 (keeps the number safe from spam limits)

Logs only counts — the repository is public.
"""
from __future__ import annotations

import base64
import json
import os
import random
import sys
import time
import urllib.parse

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CHATS = '#pane-side, [aria-label="Chat list"], [data-testid="chat-list"]'
QR = 'canvas[aria-label*="Scan"], div[data-ref] canvas, [data-testid="qrcode"] canvas'
COMPOSE = 'footer div[contenteditable="true"]'
INVALID = "text=/phone number shared via url is invalid|isn.t on WhatsApp|not on WhatsApp/i"
SEARCH = ('#side [contenteditable="true"], #side input[type="text"], [aria-label="Search input textbox"], '
          'input[aria-label*="Search" i], div[aria-label*="Search" i][contenteditable="true"]')
LINKED_MARK = "wa-linked"   # tells the workflow this run had a working login, so it is safe to save

# All visible chat titles in the side list. WhatsApp only draws the rows on screen, so the caller scrolls.
READ_TITLES = """() => {
  const pane = document.querySelector('#pane-side'); if (!pane) return [];
  const rows = pane.querySelectorAll('[role="listitem"], [role="row"]');
  const out = [];
  rows.forEach(r => { const t = r.querySelector('span[title]'); if (t && t.getAttribute('title')) out.push(t.getAttribute('title')); });
  return out;
}"""
# The @-mention suggestion list that opens above the message box (anything clickable outside the
# message history and the box itself that shows the typed name).
MENTION_PICK = r"""(first) => {
  const main = document.querySelector('#main'); if (!main) return null;
  const want = first.toLowerCase();
  const els = main.querySelectorAll('[role="option"], [role="listitem"], [role="button"], li');
  for (const el of els) {
    if (el.closest('[role="application"]') || el.closest('header') || el.closest('[contenteditable="true"]')) continue;
    const r = el.getBoundingClientRect(); if (r.width < 40 || r.height < 20 || r.height > 120) continue;
    const t = (el.innerText || '').trim().toLowerCase(); if (!t || t.length > 80) continue;
    if (t.split(/\s+/).some(w => w.startsWith(want))) return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
  }
  return null;
}"""


def api(method: str, body: dict | None = None, params: dict | None = None) -> dict:
    url = os.environ["HR_ENDPOINT"]
    for attempt in range(3):   # Google is sometimes slow to answer: try again instead of failing the run
        try:
            if method == "GET":
                r = requests.get(url, params=params, timeout=120)
            else:
                r = requests.post(url, data=json.dumps(body), headers={"Content-Type": "text/plain"}, timeout=120)
            break
        except requests.RequestException as e:
            if attempt == 2:
                return {"ok": False, "error": type(e).__name__}
            time.sleep(10 * (attempt + 1))
    try:
        return r.json()
    except ValueError:
        return {"ok": False, "error": f"HTTP {r.status_code}"}


def slot() -> int:
    try:
        return min(3, max(1, int(os.environ.get("WA_SLOT", "1"))))
    except ValueError:
        return 1


def state(s: str, qr: str = "", note: str = "", number: str = "") -> None:
    api("POST", {"action": "waState", "token": os.environ["AGENT_TOKEN"], "slot": slot(),
                 "state": s, "qr": qr, "note": note, "number": number})


def own_number(page) -> str:
    """The phone number this WhatsApp Web session is linked to (WhatsApp keeps it in localStorage)."""
    try:
        raw = page.evaluate("() => localStorage.getItem('last-wid-md') || localStorage.getItem('last-wid') || ''")
    except Exception:
        return ""
    return number_from_wid(raw)


def number_from_wid(raw: str) -> str:
    """'"919876543210:12@c.us"' -> '919876543210'."""
    s = str(raw or "").strip().strip('"')
    s = s.split("@")[0].split(":")[0]
    digits = "".join(ch for ch in s if ch.isdigit())
    return digits if 10 <= len(digits) <= 15 else ""


def mark(msg_id: str, status: str, error: str = "") -> None:
    api("POST", {"action": "outboxMark", "token": os.environ["AGENT_TOKEN"], "id": msg_id, "status": status, "error": error})


def wait_ready(page, link_minutes: float, post_qr: bool = True) -> bool:
    """True once the chat list shows. While WhatsApp shows a QR code, keep posting it to the HR desk
    (unless this is only the daily login check, when nobody is there to scan it).
    A saved login can take a couple of minutes to open on a fresh machine, so wait for it."""
    deadline = time.time() + 150 + link_minutes * 60
    last_qr = ""
    qr_since = None
    while time.time() < deadline:
        if page.locator(CHATS).count():
            return True
        qr = page.locator(QR).first
        if qr.count() and not post_qr:
            qr_since = qr_since or time.time()
            if time.time() - qr_since > 45:
                return False
        elif qr.count():
            try:
                png = qr.locator("xpath=..").screenshot(timeout=5000)
                data = "data:image/png;base64," + base64.b64encode(png).decode()
                if data != last_qr:
                    state("qr", data)
                    last_qr = data
            except Exception:
                pass
        page.wait_for_timeout(4000)
    return False


def clear_search(page) -> None:
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass


def click_filter(page, label: str) -> bool:
    """The chips above the chat list: All / Unread / Favourites / Groups."""
    for loc in (page.get_by_role("tab", name=label, exact=True), page.get_by_role("button", name=label, exact=True),
                page.locator(f'#side button:has-text("{label}")')):
        try:
            if loc.count():
                loc.first.click(timeout=4000)
                page.wait_for_timeout(1500)
                return True
        except Exception:
            continue
    return False


def read_groups(page) -> tuple[list[str], bool]:
    """Names of this number's WhatsApp groups (all chats if the Groups filter can't be found)."""
    only_groups = click_filter(page, "Groups")
    seen: list[str] = []
    try:
        page.evaluate("() => { const p = document.querySelector('#pane-side'); if (p) p.scrollTop = 0; }")
        still = 0
        for _ in range(120):
            before = len(seen)
            for t in page.evaluate(READ_TITLES):
                if t not in seen:
                    seen.append(t)
            at_end = page.evaluate("""() => { const p = document.querySelector('#pane-side'); if (!p) return true;
                const end = p.scrollTop + p.clientHeight >= p.scrollHeight - 4; p.scrollTop += p.clientHeight * 0.8; return end; }""")
            page.wait_for_timeout(450)
            still = still + 1 if len(seen) == before else 0
            if at_end and still >= 2:
                break
    finally:
        if only_groups:
            click_filter(page, "All")
    return seen[:400], only_groups


def post_groups(page) -> None:
    try:
        groups, only = read_groups(page)
    except Exception as e:
        print(f"Number {slot()}: could not read the group list ({type(e).__name__})")
        return
    api("POST", {"action": "waGroups", "token": os.environ["AGENT_TOKEN"], "slot": slot(), "groups": groups, "onlyGroups": only})
    print(f"Number {slot()}: {len(groups)} {'groups' if only else 'chats'} listed")


def open_chat(page, name: str) -> bool:
    """Opens a chat by its exact name using the search box."""
    box = page.locator(SEARCH).first
    if not box.count():
        return False
    box.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.keyboard.insert_text(name)
    deadline = time.time() + 15
    while time.time() < deadline:
        hit = page.locator("#pane-side").get_by_title(name, exact=True)
        if hit.count():
            hit.first.click()
            break
        page.wait_for_timeout(700)
    else:
        clear_search(page)
        return False
    for _ in range(20):
        head = page.locator("#main header")
        if head.count() and name in (head.first.inner_text() or ""):
            return True
        page.wait_for_timeout(500)
    return False


def type_lines(page, text: str) -> None:
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line:
            page.keyboard.insert_text(line)
        if i < len(lines) - 1:
            page.keyboard.press("Shift+Enter")


def tag(page, name: str) -> bool:
    """Types @Name and picks the person from WhatsApp's mention list, so they get notified."""
    first = (name or "").split()[0] if name else ""
    if not first:
        return False
    page.keyboard.type("@" + first[:6], delay=60)
    for _ in range(8):
        page.wait_for_timeout(500)
        pt = page.evaluate(MENTION_PICK, first[:6])
        if pt:
            page.mouse.click(pt["x"], pt["y"])
            page.wait_for_timeout(400)
            return True
    page.keyboard.insert_text(first[6:] + " ")   # no match: leave it as plain text "@Name"
    return False


def send_group(page, item: dict) -> tuple[str, str]:
    group = str(item.get("group") or "").strip()
    if not open_chat(page, group):
        return "failed", "group not found in this number's chats"
    box = page.locator(COMPOSE).first
    if not box.count():
        return "failed", "can't write in this group (only admins can send?)"
    box.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    msg, who, note = str(item.get("message") or ""), str(item.get("tag") or "").strip(), ""
    if who and msg.startswith("@" + who.split()[0]):
        tagged = tag(page, who)
        msg = msg[len("@" + who.split()[0]):].lstrip(" ")
        note = "" if tagged else "sent; @tag couldn't be matched to a group member"
    type_lines(page, msg)
    page.wait_for_timeout(400)
    outs = page.locator("#main .message-out").count()
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    for _ in range(30):
        if page.locator("#main .message-out").count() > outs and not page.locator('#main [data-icon="msg-time"]').count():
            clear_search(page)
            return "sent", note
        page.wait_for_timeout(1000)
    clear_search(page)
    return "sent", note or "sent, delivery not confirmed yet"


def send_one(page, item: dict) -> tuple[str, str]:
    if item.get("group"):
        return send_group(page, item)
    to = "".join(ch for ch in str(item.get("to", "")) if ch.isdigit())
    if len(to) < 11:
        return "failed", "number looks wrong"
    page.goto(f"https://web.whatsapp.com/send?phone={to}&text={urllib.parse.quote(item['message'])}",
              wait_until="domcontentloaded")
    deadline = time.time() + 45
    while time.time() < deadline:
        if page.locator(INVALID).count():
            return "failed", "this number is not on WhatsApp"
        box = page.locator(COMPOSE)
        if box.count() and box.first.inner_text().strip():
            break
        page.wait_for_timeout(1000)
    else:
        return "failed", "chat did not open"
    send = page.locator('[data-icon="send"], button[aria-label="Send"]').first
    if send.count():
        send.click()
    else:
        page.locator(COMPOSE).first.press("Enter")
    # wait until the clock icon (pending) disappears from the last message
    page.wait_for_timeout(1500)
    for _ in range(30):
        if not page.locator('[data-icon="msg-time"]').count():
            return "sent", ""
        page.wait_for_timeout(1000)
    return "sent", "sent, delivery not confirmed yet"


def gap_seconds(queue: dict) -> float:
    """Seconds between two messages, set in the desk's Admin settings (default 10, 3 to 120)."""
    try:
        return min(120.0, max(3.0, float(queue.get("gap", 10))))
    except (TypeError, ValueError):
        return 10.0


def main() -> int:
    for k in ("AGENT_TOKEN", "HR_ENDPOINT"):
        if not os.environ.get(k):
            print(f"Missing setting: {k}")
            return 1
    queue = api("GET", params={"action": "outbox", "token": os.environ["AGENT_TOKEN"], "slot": slot()})
    if not queue.get("ok"):
        print("HR desk refused the robot token" if queue.get("error") == "token" else f"Could not reach the HR desk ({queue.get('error')})")
        return 1
    items = queue.get("items", [])
    gap = gap_seconds(queue)
    mode = os.environ.get("WA_MODE") or ("link" if os.environ.get("LINK_ONLY") == "true" else
                                         "check" if os.environ.get("CHECK_ONLY") == "true" else "send")
    link_only = mode in ("link", "groups")
    check_only = mode == "check" and not items
    if not items and not link_only and not check_only:
        print(f"Number {slot()}: nothing to send")
        return 0

    from playwright.sync_api import sync_playwright

    profile = os.environ.get("WA_PROFILE_DIR", "wa-profile")
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            profile, headless=True, user_agent=UA, viewport={"width": 1280, "height": 900}, locale="en-IN",
            args=["--disable-blink-features=AutomationControlled"])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://web.whatsapp.com/", wait_until="domcontentloaded")
        state("starting")
        if not wait_ready(page, 0 if check_only else float(os.environ.get("LINK_MINUTES", "4")), post_qr=not check_only):
            if check_only:
                state("down", note="WhatsApp logged this number out. Press Link this number and scan again")
                print(f"Number {slot()}: logged out")
                ctx.close()
                return 0
            state("down", note="Not linked: nobody scanned the code in time")
            print(f"Not linked; {len(items)} message(s) stay queued")
            ctx.close()
            return 0
        open(LINKED_MARK, "w").write("1")
        page.wait_for_timeout(15000 if link_only else 4000)  # let the new login and chats finish syncing
        if check_only:
            state("ready", number=own_number(page), note="Daily login check")
            post_groups(page)
            print(f"Number {slot()}: still linked")
            ctx.close()
            return 0
        state("ready", number=own_number(page), note=f"Sending {len(items)} message(s)" if items else "")
        if link_only or not items:
            post_groups(page)
        sent = failed = 0
        done: set[str] = set()
        limit = int(os.environ.get("MAX_MESSAGES", "25"))
        # stop starting new messages well before the job's time limit; the rest stay queued for the next run
        stop_at = time.time() + 60 * float(os.environ.get("SEND_MINUTES", "15"))
        while items and sent + failed < limit and time.time() < stop_at:
            for item in items:
                if item["id"] in done or sent + failed >= limit or time.time() >= stop_at:
                    continue
                done.add(item["id"])
                try:
                    status, err = send_one(page, item)
                except Exception as e:  # never leave the queue stuck on one bad message
                    status, err = "failed", type(e).__name__
                mark(item["id"], status, err)
                sent += status == "sent"
                failed += status == "failed"
                if any(i["id"] not in done for i in items):
                    # pause between messages (Admin settings), with a little jitter so it reads as a person
                    page.wait_for_timeout(int(gap * 1000 * random.uniform(0.85, 1.25)))
            # anything HR sent back while this run was busy goes out now too
            more = api("GET", params={"action": "outbox", "token": os.environ["AGENT_TOKEN"], "slot": slot()})
            items = [i for i in more.get("items", []) if i["id"] not in done] if more.get("ok") else []
            if more.get("ok"):
                gap = gap_seconds(more)
            if items and time.time() < stop_at:
                page.wait_for_timeout(int(gap * 1000))
        state("ready", number=own_number(page))
        ctx.close()
    print(f"Number {slot()}: sent {sent}, failed {failed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
