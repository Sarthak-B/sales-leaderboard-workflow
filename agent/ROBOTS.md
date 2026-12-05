# Callyzer + WhatsApp robots — setup

Both robots run in GitHub Actions and talk to the HR desk Apps Script.

## 1. Robot token (Apps Script → GitHub)
1. Open the HR Reporting Desk Sheet → Extensions → Apps Script.
2. Pick `makeAgentToken` in the function list → Run. Copy the value printed after `AGENT_TOKEN:` in the log.
3. GitHub → repo → Settings → Secrets and variables → Actions → **New repository secret** → `AGENT_TOKEN` = that value.

## 2. Callyzer (Phone check)
1. Callyzer → Connectors → API & Webhook → API Config → **Generate API Access Key** (admin login).
2. Secret `CALLYZER_API_TOKEN` = the key.
3. Variables tab → **New repository variable** → `HR_ENDPOINT` = the Apps Script `/exec` URL.
4. Optional secret `NAME_ALIASES`, e.g. `{"sourav kumar": "Sourav"}` when Callyzer names differ from the HR sheets.
5. Actions → "Callyzer → HR desk" → Run workflow. The **Callyzer** and **Team contacts** tabs appear in the HR sheet.

What it reads per person per day (all their numbers added, like ticking them all in Callyzer): calls, connected calls,
**talk time** (what Phone claims are checked against), working hours and idle (shown for context), WhatsApp calls/talk.

## 3. WhatsApp send-back (HR number)
1. Secret `WA_PROFILE_KEY` = any long random password (it encrypts the saved WhatsApp login). Keep it; changing it means scanning again.
2. Actions → "WhatsApp send-back" → Run workflow (link minutes 8).
3. Open the HR desk (unlocked). A QR code appears above the reports. On the **HR phone**: WhatsApp → Settings → Linked devices → Link a device → scan.
4. The panel turns green: "WhatsApp robot linked". From then on, **Send back** messages go out every 10 minutes (8:30 am–10:30 pm, Mon–Sat).

Check each person's number in the **Team contacts** tab (filled from Callyzer; HR can edit it there or in the Send back box).

Notes
- WhatsApp may log the robot out now and then (phone offline for 14+ days, or WhatsApp security checks). The HR desk then shows the QR again.
- The robot sends at most 25 messages per run, at a human pace. Automated sending is against WhatsApp's terms for personal accounts; keep volume low.
