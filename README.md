# Sales Leaderboard Workflow · HR FlexiFunnels

The reporting and cross-verification desk for the FlexiFunnels sales team.

The leaderboard itself stays in the **Working Hours Discipline Leaderboard – Sales** Google Sheet. This desk collects the daily Performer Details reports, checks every claimed line against the sheets HR already keeps, and records what HR accepts.

## Files

| File | What it is |
|---|---|
| `index.html` | The dashboard: one self-contained page |
| `embed.html` | Paste-once loader for a FlexiFunnels custom HTML element. It pulls the latest `index.html` from `main` on every load, and holds the `HR_ENDPOINT` URL. |
| `apps-script/Code.gs` | Backend: stores reports in the Daily Reports sheet and screenshots in Drive, and serves the cross-check data |
| `apps-script/SETUP.md` | 10-minute setup for HR |
| `agent/callyzer_verify.py` | Playwright robot (GitHub Actions) that reads Callyzer for the dates HR checks |
| `agent/whatsapp_sender.py` | Playwright robot that sends "send back" messages from the HR WhatsApp |
| `data.example.json` | Shape of the cross-check data (fictional names) |

## Views

**Verify reports (HR, PIN-protected)**
- Each report is checked line by line:
  - Name and designation against the roster
  - Date: valid, duplicates, lateness, and the discipline sheet's value for that day
  - Working hours against the sum of the lines
  - Zoom calls against the Zoom-Report and Personal Zoom/Call tabs
  - Personal calls against the Personal Zoom/Call tab
  - Phone and meeting: HR confirms
- For WhatsApp calls, the screenshots are read automatically (OCR, i.e. text recognition, done in the browser with Tesseract.js). Durations like "Voice call 18 min" are listed and summed, and HR confirms the total on hour and minute dials.
- HR toggles which lines to accept, then approves or sends the report back.
- HR can paste a WhatsApp "Performer Details" message, and it's saved as a report.

**Leaderboard (updated by HR, by hand)**
- Nothing writes to the leaderboard automatically. The desk only reads the discipline sheet.
- Each approved report goes on the **Add to the leaderboard** list (and the "Leaderboard to-do" tab in the HR desk sheet) with the exact tab, cell and value to type, plus an Open cell link.
- HR types the value, then presses **Mark added**. If the cell already holds that value, it is ticked off on its own.

**My reviews (sales team, read-only)**
- In the PIN pop-up, a sales person picks **My reviews** and chooses their name. No PIN: only HR has a PIN.
- They see only their own reports: every check, what HR counted, and HR's message if it was sent back. No buttons that change anything.
- Only that person's reports and cross-check rows are sent to the browser.

**Submit daily report (sales)**
- Each type of time (phone, meeting, Zoom, personal, WhatsApp) has its own row with an hour dial and a minute dial. They tick as they turn and vibrate on phones (Android: vibration pulses; iPhone on iOS 18+: system haptic tap).
- The total adds itself up. Zoom time needs recording links, and WhatsApp time needs screenshots.

## Privacy

This repo is public, so it contains **no team data**. Reports and the cross-check data live in HR's Google Sheet and are only served with the HR PIN. The endpoint URL lives in the FlexiFunnels embed, not in this repo.

## Next

Playwright step for real Zoom call durations (needs the Zoom login).

## Admin settings

Type `admin` anywhere on the desk (or tap the logo 5 times on a phone) to open Admin settings. It needs the HR PIN and holds the WhatsApp send-back numbers (link, rename, status), the pause between group messages (5–60 seconds), "Lock the HR desk now" and "Start fresh".

## Send back to several groups

In the Send back window, tick one or more WhatsApp groups (search, then Enter ticks the first match). The message is queued once per group and the robot posts them one after another, waiting the pause set in Admin settings between each (with a little random variation). A long batch that would run past about 15 minutes carries on in the next robot run. Sending to several groups needs the updated `apps-script/Code.gs` pasted into Apps Script and deployed again; an older script sends only to the first group ticked.
