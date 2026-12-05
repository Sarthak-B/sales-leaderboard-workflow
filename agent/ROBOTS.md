# Robots — setup

Two GitHub Actions robots work for the HR desk:

| Robot | Starts | Does |
|---|---|---|
| **Callyzer check (Playwright)** | when HR unlocks the desk or presses **Check in Callyzer** (and every night for the day before) | signs in to web.callyzer.co, opens Reports → Periodic Reports, sets the date, Call Method = Phone Call → Apply, reads the Employee Summary; again for WhatsApp Call; adds up every number a person uses; saves talk time, working hours, idle, calls to the **Callyzer** tab |
| **WhatsApp send-back** | every 10 min (8:30 am–10:30 pm, Mon–Sat) when HR has sent something back | sends each personalised message from the HR number HR picked (up to 3 numbers, each its own WhatsApp Web login) |

## GitHub → Settings → Secrets and variables → Actions

Secrets
- `AGENT_TOKEN`: in the Apps Script run `makeAgentToken`, copy the value from the log
- `CALLYZER_EMAIL` / `CALLYZER_PASSWORD`: the Callyzer web login HR uses
- `ROBOT_KEY`: any long random password; it encrypts the saved Callyzer and WhatsApp logins
- `NAME_ALIASES` (optional): `{"sourav kumar": "Sourav"}` when Callyzer names differ from the HR sheets

Variable
- `HR_ENDPOINT`: the Apps Script `/exec` URL

## Apps Script → Project settings → Script properties
- `GH_TOKEN`: GitHub → Settings → Developer settings → Fine-grained tokens → New token →
  only this repository → Repository permissions → **Actions: Read and write**. Lets the HR desk start the Callyzer robot.

## WhatsApp numbers (link each once)
Up to 3 HR numbers can send "send back" messages. In the HR desk (unlocked), the **WhatsApp send-back numbers** panel lists them.
For each number: press **Link this number**, wait about a minute for the QR code, then on that phone:
WhatsApp → Settings → Linked devices → Link a device → scan. Click a number's name to rename it (e.g. "HR desk phone").
When HR presses **Send back**, they pick which number sends it. Each number sends only its own messages.
(Linking can also be started from Actions → "WhatsApp send-back" → Run workflow → slot 1, 2, 3 or all.)

## Notes
- Callyzer's login page uses Google reCAPTCHA. The robot keeps its login between runs (encrypted), so it signs in rarely.
  If Callyzer ever asks for a CAPTCHA, the check fails with that message: sign in to Callyzer once by hand, then try again.
- The robots log only counts (the repository is public).
- WhatsApp may log the robot out occasionally; the HR desk then shows the QR again.
  Automated sending from a personal WhatsApp account is against WhatsApp's terms; volume is capped at 25 per run.
