# Sales Leaderboard Workflow · HR FlexiFunnels

The reporting and cross-verification desk for the FlexiFunnels sales team.

The leaderboard itself stays in the **Working Hours Discipline Leaderboard – Sales** Google Sheet. This dashboard only collects daily reports, checks every claimed line against the sheets HR already keeps, and passes HR-accepted hours on, so the sheet and its leaderboard update on their own.

## What's here

| File | What it is |
|---|---|
| `index.html` | The dashboard: one self-contained page (logo, styles and scripts included) |
| `embed.html` | Paste-once loader for a FlexiFunnels custom HTML element. It pulls the latest `index.html` from `main` on every page load. |
| `data.example.json` | The shape of the `data.json` the automation writes. Names in it are fictional. |

## Views

- **Verify reports (HR):** each report is checked line by line:
  - Name and designation against the roster
  - Date: valid, not a duplicate, not too late, and whether the discipline sheet already has that day
  - Working hours against the sum of the lines
  - Zoom calls against the Zoom-Report and Personal Zoom/Call tabs
  - Personal calls against the Personal Zoom/Call tab
  - Phone and meeting: HR confirms (until a dialer export is connected)
  - WhatsApp calls: HR checks the screenshots and sets the verified time on a clock dial that ticks and vibrates as it turns

  HR toggles which lines to accept, then approves or sends the report back. HR can also paste a WhatsApp "Performer Details" message, and it's read into a report.
- **Reports sheet:** one row per report, with claimed vs verified values. Filterable and exportable as CSV. Mirrors the Daily Reports Google Sheet.
- **Submit daily report (sales):** the Performer Details form. The total adds itself up, Zoom time needs recording links, and WhatsApp time needs screenshots.

## Data

The page loads `data.json` (same folder) at start. **`data.json` is git-ignored on purpose:** this repo is public, and it contains people's names and working hours. Serve it from private hosting or have the automation deliver it, never commit it.

Until the endpoint is set, reports are saved in the browser (demo mode). To go live, set `CONFIG.reportEndpoint` in `index.html` to the Apps Script web-app URL that appends rows to the Daily Reports sheet.

## Coming next

1. Apps Script bridge (runs under the HR account, which has view access): mirrors the discipline and Zoom sheets, and receives reports into the Daily Reports sheet.
2. GitHub Actions + Playwright agent: reads Zoom call durations, builds `data.json`, and writes accepted hours into the FLEXI DISCIPLINE tab (needs edit access to that sheet).
