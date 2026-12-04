# Google service account for the sync agent

The GitHub agent signs in to Google as a **service account**, a robot account with its own email. It can open only the sheets that are shared with that email.

What the agent does with it:
- **Reads** the *Daily Reports* tab in the HR Reporting Desk sheet.
- **Writes** HR-approved hours into the FLEXI DISCIPLINE tab of *Working Hours Discipline Leaderboard - Sales*, so the leaderboard updates by itself.
- **Marks** each synced report in the *Synced* column.

## 1. Create the service account (Google Cloud, ~5 min)
1. Open https://console.cloud.google.com/projectcreate and create a project, e.g. **flexi-hr-desk** (no billing needed).
2. Enable the Sheets API: https://console.cloud.google.com/apis/library/sheets.googleapis.com → **Enable**.
3. Go to https://console.cloud.google.com/iam-admin/serviceaccounts → **Create service account**.
   - Name: `hr-sync-agent`
   - Skip the optional "grant access" steps → **Done**.
4. Copy its email. It looks like `hr-sync-agent@flexi-hr-desk.iam.gserviceaccount.com`.
5. Open the service account → **Keys** → **Add key → Create new key → JSON**. A `.json` file downloads.
   - This file is a password. Don't commit it, email it or paste it into chat.
   - If your organisation blocks key creation ("Disable service account key creation" policy), ask your Google Workspace admin to allow it for this project.

## 2. Share the sheets with the service-account email
| Sheet | Access | Who can share it |
|---|---|---|
| HR Reporting Desk (has *Daily Reports*) | **Editor** | You / HR, since you own it |
| Working Hours Discipline Leaderboard - Sales | **Editor** | The **owner** of that sheet (you only have view access) |

When sharing, untick "Notify people".

## 3. Add GitHub secrets
Go to the repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Value |
|---|---|
| `GOOGLE_SA_JSON` | The whole content of the downloaded `.json` file |
| `REPORTS_ID` | ID of the HR Reporting Desk sheet: the long part of its URL between `/d/` and `/edit` |
| `DISCIPLINE_ID` | `1Re5czWs_A_T-nx1YSyb4lm7YWNFkVbMe14BVixNlYzA` |
| `NAME_ALIASES` *(optional)* | JSON mapping full names people type to the names in the discipline sheet, e.g. `{"asha verma":"Asha"}` |

Then delete the downloaded `.json` file from your computer.

## 4. Test, then switch on writing
1. **Actions → Sync approved hours to discipline sheet → Run workflow** with *Write* unticked. That's a dry run: the log shows how many cells it *would* write.
2. Happy with it? Run it once with *Write* ticked, then check the discipline sheet.
3. To let the 30-minute schedule write on its own: **Settings → Secrets and variables → Actions → Variables → New variable** `SYNC_WRITE` = `true`.

## Safety built in
- **Never overwrites:** if a cell already holds a different value (e.g. HR typed it by hand), the report is marked `conflict: sheet already has …` and left alone.
- **No personal data in logs:** this repo is public, so Actions logs are public too. The agent logs only counts and row numbers, never names or hours.
- **Revoking access:** delete the key in Google Cloud, or remove the email from the sheet's sharing.
