# Connect the Reporting Desk to Google Sheets (about 10 minutes)

Do this once, signed in with the **HR Google account**: the one that can open both the discipline sheet and the Zoom sheet.

## 1. Create the Daily Reports sheet
1. Go to https://sheets.new and name it **HR Reporting Desk**.
2. Open **Extensions → Apps Script**.
3. Delete what's in `Code.gs`, paste the whole of [`Code.gs`](Code.gs) from this folder, and click **Save**.

## 2. Run setup once
1. In the function menu at the top, choose **setup** and click **Run**.
2. Google asks for permission: approve it. The script needs to read the two HR sheets, write this sheet, and save screenshots to Drive.
3. Open **Execution log**. It prints the **HR PIN**, for example `HR PIN: 4821`. To choose your own, go to **Project Settings → Script properties** and edit `HR_PIN`.

Setup builds and formats the sheet for you: a **Daily Reports** tab with every column the dashboard uses, with header notes, number formats, a Status dropdown, colour rules, a filter and a frozen header. It also adds a **How this sheet works** tab. Its last column, **Leaderboard**, shows what HR still has to type into the leaderboard by hand; the matching list is on the **Leaderboard to-do** tab. Running `setup` again is safe; it re-applies the layout without touching the rows.

## 3. Deploy as a web app
1. Click **Deploy → New deployment → Select type: Web app**.
2. Set **Execute as: Me** and **Who has access: Anyone**.
3. Click **Deploy** and copy the **Web app URL**. It ends in `/exec`.

"Anyone" is needed so sales people can submit without a Google login. Reading reports, approving them and viewing screenshots all need the HR PIN.

## 4. Put the URL in the FlexiFunnels embed
In the embed code on the FlexiFunnels page, paste the URL here:

```js
var HR_ENDPOINT = 'https://script.google.com/macros/s/XXXXXXXX/exec';
```

Save and publish the page. The sidebar now shows **Connected**.

## Links to share
- **Sales team:** `https://<your-flexifunnels-page>#report` opens straight to *Submit daily report*.
- **HR:** `https://<your-flexifunnels-page>` opens *Verify reports* and asks for the PIN once per browser.

## After changing `Code.gs`
Go to **Deploy → Manage deployments → Edit (pencil) → Version: New version → Deploy**. The URL stays the same.

## What gets stored
| Where | What |
|---|---|
| `Daily Reports` tab | One row per report: claimed time per line (shown as hours and minutes, e.g. 6h 04m), the original WhatsApp text, status, WhatsApp time verified by HR, which lines were accepted, and accepted minutes (also as h:mm) |
| Drive folder `HR Reporting Desk – WhatsApp screenshots` | The screenshots, named by report ID |

The cross-check data (roster, discipline hours, Zoom-Report, Personal Zoom/Call) is read live from the two HR sheets and cached for 10 minutes.
