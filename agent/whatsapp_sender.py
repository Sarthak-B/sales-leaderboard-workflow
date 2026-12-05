"""WhatsApp send-back robot.

When HR presses "Send back" in the dashboard, HR picks which HR number sends it and the
personalised message lands in the "WhatsApp Outbox" tab. There are up to 3 numbers: each
one is its own robot run (WA_SLOT=1/2/3) with its own WhatsApp Web login, and sends only
the messages HR assigned to that number.

First run (or if WhatsApp logs it out): the robot shows a QR code inside the HR desk.
HR scans it from the HR phone (WhatsApp → Settings → Linked devices → Link a device).
The login is kept between runs in an encrypted file (see the workflow).

Environment
    WA_SLOT          which HR number this run is: 1, 2 or 3 (default 1)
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


def api(method: str, body: dict | None = None, params: dict | None = None) -> dict:
    url = os.environ["HR_ENDPOINT"]
    if method == "GET":
        r = requests.get(url, params=params, timeout=60)
    else:
        r = requests.post(url, data=json.dumps(body), headers={"Content-Type": "text/plain"}, timeout=60)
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


def wait_ready(page, link_minutes: float) -> bool:
    """True once the chat list shows. While WhatsApp shows a QR code, keep posting it to the HR desk."""
    deadline = time.time() + 60 + link_minutes * 60
    last_qr = ""
    while time.time() < deadline:
        if page.locator(CHATS).count():
            return True
        qr = page.locator(QR).first
        if qr.count():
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


def send_one(page, item: dict) -> tuple[str, str]:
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


def main() -> int:
    for k in ("AGENT_TOKEN", "HR_ENDPOINT"):
        if not os.environ.get(k):
            print(f"Missing setting: {k}")
            return 1
    queue = api("GET", params={"action": "outbox", "token": os.environ["AGENT_TOKEN"], "slot": slot()})
    if not queue.get("ok"):
        print("HR desk refused the robot token")
        return 1
    items = queue.get("items", [])
    link_only = os.environ.get("LINK_ONLY") == "true"
    if not items and not link_only:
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
        if not wait_ready(page, float(os.environ.get("LINK_MINUTES", "4"))):
            state("down", note="Not linked: nobody scanned the code in time")
            print(f"Not linked; {len(items)} message(s) stay queued")
            ctx.close()
            return 0
        page.wait_for_timeout(20000 if link_only else 5000)  # let the new login and chats finish syncing
        state("ready", number=own_number(page))
        sent = failed = 0
        for item in items[: int(os.environ.get("MAX_MESSAGES", "25"))]:
            try:
                status, err = send_one(page, item)
            except Exception as e:  # never leave the queue stuck on one bad message
                status, err = "failed", type(e).__name__
            mark(item["id"], status, err)
            sent += status == "sent"
            failed += status == "failed"
            page.wait_for_timeout(random.randint(6000, 15000))  # human pace
        state("ready", number=own_number(page))
        ctx.close()
    print(f"Number {slot()}: sent {sent}, failed {failed}, still queued {max(0, len(items) - sent - failed)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
