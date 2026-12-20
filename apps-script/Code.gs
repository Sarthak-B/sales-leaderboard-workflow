/**
 * HR · FlexiFunnels Reporting Desk — backend
 * ------------------------------------------------------------
 * Bind this script to a Google Sheet owned by the HR account
 * (Extensions → Apps Script). Deploy as a Web app:
 *   Execute as: Me (HR account) · Who has access: Anyone
 * Paste the /exec URL into embed.html (HR_ENDPOINT).
 *
 * What it does
 *  - submit   : sales/HR add a report → new row in "Daily Reports",
 *               WhatsApp screenshots saved to a Drive folder.
 *  - list     : (HR PIN) all recent reports + the data the dashboard
 *               uses to cross-check them (roster, discipline hours,
 *               Zoom-Report and Personal Zoom/Call entries).
 *  - update   : (HR PIN) accept/reject lines, WhatsApp verified time,
 *               approve / send back.
 *  - addShots : (HR PIN) extra screenshots for a report.
 *  - removeShot: (HR PIN) take one screenshot off a report (the file goes to Drive's bin).
 *  - myReports: (name, no PIN) one sales person's own reports and only their cross-check data, read-only.
 *  - waLink  : (HR PIN) start the WhatsApp robot for one sender number so HR can scan its QR code.
 *  - waLabel : (HR PIN) name a sender number (e.g. "HR desk phone").
 *  - shot     : (HR PIN) one screenshot as a data URL.
 *  - roster   : team names for the report form's name picker (no PIN, names only).
 *  - czCheck  : (HR PIN) start the Callyzer Playwright robot in GitHub Actions for some dates.
 *  - czJob    : (HR PIN) how that robot run is going.
 *  - auth     : (HR PIN) quick PIN check, no data.
 *  - delete   : (HR PIN) remove one report row; its screenshots go to Drive's bin.
 *  - reset    : (HR PIN, confirm: "RESET") remove every report row and bin all screenshots.
 *  - reports  : (HR PIN) just the reports (fast; the dashboard polls it).
 *  - refresh  : (HR PIN) re-read HR's sheets now instead of waiting for the 10-minute refresh.
 *  - lbTodo   : (HR PIN) approved hours HR still has to type into the leaderboard (discipline sheet),
 *               with the exact tab, cell and value. Nothing is ever written to that sheet by this script.
 *  - lbDone   : (HR PIN, POST) HR marks one of those as added.
 *
 * Speed: a time trigger (installed by setup) re-reads HR's sheets every
 * 10 minutes and keeps the result cached, so the dashboard never waits on it.
 *
 * HR PIN: Project Settings → Script properties → HR_PIN. setup() creates it if missing and prints it.
 * The sales team needs no PIN: they pick their name and see only their own reports, read-only.
 */

const CFG = {
  DISCIPLINE_ID: '1Re5czWs_A_T-nx1YSyb4lm7YWNFkVbMe14BVixNlYzA', // Working Hours Discipline Leaderboard - Sales
  ZOOM_ID: '1NbkTGS3LECqbTPtXcoh9F_TkiTwBX-9MNdstlOuR0as',       // Mentoring Calls & Zoom Reporting
  ZOOM_TAB: 'Zoom-Report',
  PERSONAL_TAB: 'Personal Zoom/Call Report',
  REPORTS_TAB: 'Daily Reports',
  SHOTS_FOLDER: 'HR Reporting Desk – WhatsApp screenshots',
  LOOKBACK_DAYS: 75,
  DESIGNATION: 'BDA',
  // Full names people write in reports → the short name used in the discipline sheet.
  // Add your team here after pasting (keep real names out of the public GitHub copy), e.g. { 'asha verma': 'asha' }
  ALIASES: {}
};

const COLS = ['ID', 'Submitted at', 'Source', 'Name', 'Designation', 'Date', 'Reported', 'Phone', 'Meeting',
  'Zoom', 'Personal', 'WhatsApp', 'Note', 'Zoom links', 'Screenshot IDs', 'Original message',
  'Status', 'WA verified', 'Accepted lines', 'Accepted', 'Reviewed at', 'Leaderboard'];
// Time columns are real Sheets durations shown as "6h 04m" (value = minutes / 1440).
const DUR_COLS = ['Reported', 'Phone', 'Meeting', 'Zoom', 'Personal', 'WhatsApp', 'WA verified', 'Accepted'];
const DUR_FMT = '[h]"h "mm"m"';
const OLD_NAMES = { 'Reported': 'Reported (min)', 'Phone': 'Phone (min)', 'Meeting': 'Meeting (min)', 'Zoom': 'Zoom (min)', 'Personal': 'Personal (min)',
  'WhatsApp': 'WhatsApp (min)', 'WA verified': 'WA verified (min)', 'Accepted': 'Accepted (min)' };
const toDur = m => (m === '' || m == null ? '' : Math.max(0, Math.round(Number(m) || 0)) / 1440);
/** "6h 04m" (or a plain minute number) → minutes */
function readMin(v) {
  const t = String(v == null ? '' : v).trim(); if (!t) return null;
  const a = t.match(/^(\d+)h\s*(\d+)m$/); if (a) return (+a[1]) * 60 + (+a[2]);
  const b = t.match(/^(\d+):(\d{2})(?::\d{2})?$/); if (b) return (+b[1]) * 60 + (+b[2]);
  return /^\d+(\.\d+)?$/.test(t) ? Math.round(+t) : null;
}

/* ---------------- HTTP ---------------- */
function doGet(e) {
  const p = e.parameter || {};
  try {
    if (p.action === 'ping') return out({ ok: true });
    // Team names for the report form's name picker (names only, no hours) — open to the sales team.
    if (p.action === 'roster') return out({ ok: true, roster: (sheetData().roster || []).map(x => ({ name: x.name, designation: x.designation })) });
    if (p.action === 'outbox') return out(agentOk(p.token) ? { ok: true, items: outboxQueued(p.slot), gap: waGap() } : { ok: false, error: 'token' });
    if (p.action === 'myReports') return out(myReports(p.name));
    if (!pinOk(p.pin)) return out({ ok: false, error: 'pin' });
    if (p.action === 'waState') return out({ ok: true, wa: waState() });
    if (p.action === 'czJob') return out({ ok: true, job: czJob() });
    if (p.action === 'auth') return out({ ok: true });
    if (p.action === 'list') return out({ ok: true, reports: listReports(), data: sheetData() });
    if (p.action === 'reports') return out({ ok: true, reports: listReports() });
    if (p.action === 'refresh') return out({ ok: true, reports: listReports(), data: sheetData(true) });
    if (p.action === 'lbTodo') return out({ ok: true, items: leaderboardTodo() });
    if (p.action === 'shot') {
      const f = DriveApp.getFileById(p.id);
      const b = f.getBlob();
      return out({ ok: true, data: 'data:' + b.getContentType() + ';base64,' + Utilities.base64Encode(b.getBytes()) });
    }
    return out({ ok: false, error: 'unknown action' });
  } catch (err) { return out({ ok: false, error: String(err) }); }
}

function doPost(e) {
  const b = JSON.parse((e.postData && e.postData.contents) || '{}');
  // Screenshots go to Drive before taking the lock, so one slow upload never makes others wait.
  if (b.action === 'submit') {
    try {
      const r = b.report || {};
      if (!r.name) return out({ ok: false, error: 'name missing' });
      r.id = String(r.id || ('r' + Date.now()));
      const shotIds = saveShots(r.id, b.shots || []);
      const lock = LockService.getScriptLock(); lock.waitLock(20000);
      try { return out(submit(r, shotIds)); } finally { lock.releaseLock(); }
    } catch (err) { return out({ ok: false, error: String(err) }); }
  }
  // Robots (GitHub Actions) authenticate with the AGENT_TOKEN script property instead of the HR PIN.
  if (/^(callyzer|outboxMark|waState|czJob|waGroups)$/.test(b.action || '')) {
    if (!agentOk(b.token)) return out({ ok: false, error: 'token' });
    const lk = LockService.getScriptLock(); lk.waitLock(20000);
    try {
      if (b.action === 'callyzer') return out(saveCallyzer(b.rows || [], b.contacts || []));
      if (b.action === 'outboxMark') return out(outboxMark(b.id, b.status, b.error));
      if (b.action === 'waState') { setWaState(b); return out({ ok: true }); }
      if (b.action === 'czJob') { setCzJob(b); return out({ ok: true }); }
      if (b.action === 'waGroups') return out(setWaGroups(b));
    } catch (err) { return out({ ok: false, error: String(err) }); } finally { lk.releaseLock(); }
  }
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    if (!pinOk(b.pin)) return out({ ok: false, error: 'pin' });
    if (b.action === 'update') return out(update(b.id, b.patch || {}));
    if (b.action === 'sendBack') return out(sendBack(b));
    if (b.action === 'czCheck') return out(triggerCallyzer(b.dates || []));
    if (b.action === 'addShots') return out(addShots(b.id, b.shots || []));
    if (b.action === 'removeShot') return out(removeShot(b.id, b.shotId));
    if (b.action === 'waLink') return out(waLink(b.slot));
    if (b.action === 'waLabel') return out(waLabel(b.slot, b.label));
    if (b.action === 'waGap') return out(setWaGap(b.seconds));
    if (b.action === 'waGroupsRefresh') return out(waRun(b.slot, 'groups', 3, 'Reading the group list…'));
    if (b.action === 'delete') return out(deleteReport(b.id));
    if (b.action === 'lbDone') return out(leaderboardDone(b.id, b.undo));
    if (b.action === 'reset') return out(b.confirm === 'RESET' ? resetReports() : { ok: false, error: 'confirm' });
    return out({ ok: false, error: 'unknown action' });
  } catch (err) { return out({ ok: false, error: String(err) }); }
  finally { lock.releaseLock(); }
}

function out(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function pinOk(pin) {
  const want = PropertiesService.getScriptProperties().getProperty('HR_PIN');
  return !!want && String(pin || '') === String(want);
}

/* ---------------- Daily Reports sheet ---------------- */
function reportsSheet() {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(CFG.REPORTS_TAB);
  if (!sh) {
    sh = ss.insertSheet(CFG.REPORTS_TAB, 0);
    sh.getRange(1, 1, 1, COLS.length).setValues([COLS]);
    formatReportsSheet(sh);
  } else {
    const head = sh.getRange(1, 1, 1, Math.max(sh.getLastColumn(), 1)).getDisplayValues()[0];
    if (head.indexOf('Reported (min)') >= 0) migrateToHours(sh, head);
    else if (head.indexOf('Synced') >= 0) { sh.getRange(1, COLS.indexOf('Leaderboard') + 1).setValue('Leaderboard'); formatReportsSheet(sh); }
    else if (head.indexOf('Leaderboard') < 0) { sh.getRange(1, 1, 1, COLS.length).setValues([COLS]); formatReportsSheet(sh); }
  }
  return sh;
}

/** One-off: the old layout stored plain minutes ("Reported (min)" …). Rewrite it as h/m durations. */
function migrateToHours(sh, oldHead) {
  const last = sh.getLastRow();
  const data = last > 1 ? sh.getRange(2, 1, last - 1, oldHead.length).getDisplayValues() : [];
  const rows = data.filter(r => r[0]).map(r => COLS.map(name => {
    const i = oldHead.indexOf(OLD_NAMES[name] || name); const v = i >= 0 ? r[i] : '';
    if (DUR_COLS.indexOf(name) >= 0) { const m = readMin(v); return m == null ? '' : m / 1440; }
    return v;
  }));
  const f = sh.getFilter(); if (f) f.remove();
  sh.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(p => p.remove());
  sh.clear(); sh.clearConditionalFormatRules();
  sh.getRange(1, 1, sh.getMaxRows(), sh.getMaxColumns()).clearDataValidations().clearNote();
  sh.getRange(1, 1, 1, COLS.length).setValues([COLS]);
  formatReportsSheet(sh);   // sets text / duration formats first, so values keep their type
  if (rows.length) sh.getRange(2, 1, rows.length, COLS.length).setValues(rows);
}

/* ---------------- Sheet layout (run by setup) ---------------- */
// Column groups, by header name, so the layout follows COLS if columns are added later.
const COL_INFO = {
  'ID': [150, 'Unique report ID. Written by the dashboard; used to update the row. Do not edit.'],
  'Submitted at': [165, 'When the report was sent (ISO time, IST offset).'],
  'Source': [130, 'Report form, or WhatsApp message pasted by HR.'],
  'Name': [150, 'As typed by the sales person. Matched to the discipline sheet by first name or NAME_ALIASES.'],
  'Designation': [100, ''],
  'Date': [100, 'The working day the report is for (dd/mm/yyyy, stored as text).'],
  'Reported': [100, 'Total working time the sales person claimed (hours and minutes).'],
  'Phone': [90, ''], 'Meeting': [90, ''], 'Zoom': [90, ''], 'Personal': [90, ''], 'WhatsApp': [95, ''],
  'Note': [180, 'Leave / half day / event note.'],
  'Zoom links': [220, 'Recording links, one per line.'],
  'Screenshot IDs': [160, 'Drive file IDs of the WhatsApp screenshots (folder: HR Reporting Desk – WhatsApp screenshots).'],
  'Original message': [260, 'The WhatsApp "Performer Details" text, when HR pasted one.'],
  'Status': [105, 'pending → approved or returned. Set by HR in the dashboard.'],
  'WA verified': [105, 'WhatsApp call time HR confirmed on the wheels.'],
  'Accepted lines': [170, 'Which lines HR accepted (JSON).'],
  'Accepted': [100, 'Time HR approved. HR types this into the leaderboard (discipline sheet) by hand.'],
  'Reviewed at': [165, 'When HR approved or sent it back.'],
  'Leaderboard': [230, '"to add" = HR still has to type the Accepted hours into the leaderboard (see the Leaderboard to-do tab). "check: …" = that cell already has a different value. "added …" = done. Clear it to put the row back on the to-do list.']
};

function formatReportsSheet(sh) {
  const ss = sh.getParent(), lastCol = COLS.length, maxRows = Math.max(sh.getMaxRows(), 1000);
  if (sh.getMaxRows() < 1000) sh.insertRowsAfter(sh.getMaxRows(), 1000 - sh.getMaxRows());
  const col = name => COLS.indexOf(name) + 1;
  const body = (c, n) => sh.getRange(2, c, maxRows - 1, n || 1);

  // Header
  const head = sh.getRange(1, 1, 1, lastCol);
  head.setFontFamily('Arial').setFontWeight('bold').setFontSize(10).setFontColor('#FFFFFF')
      .setBackground('#0B1A12').setVerticalAlignment('middle').setWrap(true);
  sh.setRowHeight(1, 40);
  sh.setFrozenRows(1);
  sh.setFrozenColumns(col('Name'));
  COLS.forEach((name, i) => {
    const info = COL_INFO[name] || [120, ''];
    sh.setColumnWidth(i + 1, info[0]);
    head.getCell(1, i + 1).setNote(info[1] ? info[1] + '\n\nThe dashboard reads this column by its header name: keep the name.' : 'Keep this header name: the dashboard reads it.');
  });
  // Group colours on the header: claim (green), HR review (indigo), sync (amber)
  sh.getRange(1, col('Reported'), 1, 6).setBackground('#1A9E38');
  sh.getRange(1, col('Status'), 1, 6).setBackground('#3F46A8');
  sh.getRange(1, col('Leaderboard')).setBackground('#9A5B00');

  // Body formats
  sh.getRange(2, 1, maxRows - 1, lastCol).setFontFamily('Arial').setFontSize(10).setVerticalAlignment('top');
  body(col('Date')).setNumberFormat('@');
  body(col('Submitted at')).setNumberFormat('@');
  body(col('Reviewed at')).setNumberFormat('@');
  DUR_COLS.forEach(name => body(col(name)).setNumberFormat(DUR_FMT).setHorizontalAlignment('right'));
  [col('Zoom links'), col('Original message'), col('Note')].forEach(c => body(c).setWrap(false));

  // Status dropdown (the dashboard writes these exact values)
  body(col('Status')).setDataValidation(SpreadsheetApp.newDataValidation()
    .requireValueInList(['pending', 'approved', 'returned'], true).setAllowInvalid(false)
    .setHelpText('Set by HR in the dashboard: pending, approved or returned.').build());

  // Colour rules
  const st = body(col('Status')), sy = body(col('Leaderboard'));
  const rules = sh.getConditionalFormatRules().filter(r => false); // replace any older rules
  const rule = (range, text, bg, fg, exact) => (exact
    ? SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo(text)
    : SpreadsheetApp.newConditionalFormatRule().whenTextStartsWith(text))
    .setBackground(bg).setFontColor(fg).setRanges([range]).build();
  rules.push(rule(st, 'approved', '#E8F8EC', '#0E7A25', true));
  rules.push(rule(st, 'returned', '#FFF4DE', '#9A5B00', true));
  rules.push(rule(st, 'pending', '#EEF0FF', '#4547B8', true));
  rules.push(rule(sy, 'added', '#E8F8EC', '#0E7A25'));
  rules.push(rule(sy, 'to add', '#FFF4DE', '#9A5B00'));
  rules.push(rule(sy, 'check', '#FDECEC', '#C2343A'));
  // Reported total that doesn't equal the sum of its lines
  const c = l => sh.getRange(2, col(l)).getA1Notation().replace(/\d+$/, '');
  rules.push(SpreadsheetApp.newConditionalFormatRule()
    .whenFormulaSatisfied('=AND($' + c('Reported') + '2<>"",ROUND($' + c('Reported') + '2*1440)<>ROUND(SUM($' + c('Phone') + '2:$' + c('WhatsApp') + '2)*1440))')
    .setFontColor('#C2343A').setBold(true).setRanges([body(col('Reported'))]).build());
  sh.setConditionalFormatRules(rules);

  // Filter on the header so HR can sort and filter without breaking anything
  if (!sh.getFilter()) sh.getRange(1, 1, maxRows, lastCol).createFilter();

  // Warn (not block) before anyone edits the header row
  sh.getProtections(SpreadsheetApp.ProtectionType.RANGE).forEach(p => { if (p.getDescription() === 'Header row') p.remove(); });
  head.protect().setDescription('Header row').setWarningOnly(true);

  sh.setTabColor('#1A9E38');
  howItWorksSheet(ss);
  // Remove the empty default tab, if it's still there
  const def = ss.getSheetByName('Sheet1');
  if (def && def.getLastRow() === 0 && ss.getSheets().length > 1) ss.deleteSheet(def);
}

function howItWorksSheet(ss) {
  let sh = ss.getSheetByName('How this sheet works');
  if (!sh) sh = ss.insertSheet('How this sheet works');
  sh.clear();
  const rows = [
    ['HR Reporting Desk: Daily Reports', ''],
    ['', ''],
    ['Who writes what', ''],
    ['Daily report form / HR paste', 'Adds one row per report (ID to Original message). Status starts as pending.'],
    ['HR in the dashboard', 'Sets Status (approved / returned), WA verified, Accepted lines, Accepted and Reviewed at.'],
    ['Leaderboard (by hand)', 'Nothing writes to the leaderboard automatically. Each approved report goes on the "Leaderboard to-do" tab with the exact tab, cell and hours. HR types it in, then presses "Mark added" in the dashboard (or it is spotted automatically once the cell has that value).'],
    ['', ''],
    ['Rules', ''],
    ['Tab and header names', 'Keep "Daily Reports" and every header exactly as they are. The dashboard and agent find columns by name.'],
    ['Editing rows', 'Fine to sort or filter. Do not change ID. To put a row back on the leaderboard to-do list, clear its Leaderboard cell.'],
    ['Time columns', 'Hours and minutes, e.g. 5h 27m. To type one by hand, enter 5:27 and it shows as 5h 27m.'],
    ['Leaderboard = check', 'The leaderboard cell for that person and day already has a different value. HR decides which is right and fixes it by hand.'],
    ['Screenshots', 'Saved to the Drive folder "HR Reporting Desk – WhatsApp screenshots", named by report ID.'],
    ['HR PIN', 'Apps Script → Project Settings → Script properties → HR_PIN.']
  ];
  sh.getRange(1, 1, rows.length, 2).setValues(rows).setFontFamily('Arial').setFontSize(10).setVerticalAlignment('top').setWrap(true);
  sh.getRange('A1').setFontSize(14).setFontWeight('bold');
  sh.getRange('A3').setFontWeight('bold').setFontColor('#1A9E38');
  sh.getRange('A8').setFontWeight('bold').setFontColor('#1A9E38');
  sh.getRange('A4:A6').setFontWeight('bold'); sh.getRange('A9:A14').setFontWeight('bold');
  sh.setColumnWidth(1, 260); sh.setColumnWidth(2, 620);
  sh.setTabColor('#9AA3A0');
}

const n = v => Math.max(0, Math.round(Number(v) || 0));
const hm = m => Math.floor(m / 60) + ':' + ('0' + (m % 60)).slice(-2);

function submit(r, shotIds) {
  const id = r.id;
  reportsSheet().appendRow([id, "'" + (r.submittedAt || new Date().toISOString()), r.source || 'Report form', r.name, r.designation || '', "'" + (r.date || ''),
    toDur(r.claimed), toDur(r.phone), toDur(r.meeting), toDur(r.zoom), toDur(r.personal), toDur(r.whatsapp), r.note || '', r.zoomLinks || '',
    shotIds.join(',') || (r.waNA ? 'N/A' : ''), r.raw || '', 'pending', '', '', '', '', '']);
  // Start the Callyzer check for that day straight away, so HR finds it already checked.
  let cz = null;
  try { if (/^\d{2}\/\d{2}\/\d{4}$/.test(r.date || '')) cz = triggerCallyzer([r.date]); } catch (e) { cz = { ok: false, error: String(e) }; }
  return { ok: true, id: id, shotIds: shotIds, cz: cz && cz.ok ? (cz.job || true) : null };
}

function findRow(id) {
  const sh = reportsSheet();
  const ids = sh.getRange(2, 1, Math.max(0, sh.getLastRow() - 1), 1).getValues();
  for (let i = 0; i < ids.length; i++) if (String(ids[i][0]) === String(id)) return { sh: sh, row: i + 2 };
  return null;
}

function update(id, patch) {
  const f = findRow(id); if (!f) return { ok: false, error: 'not found' };
  const c = name => COLS.indexOf(name) + 1;
  if ('status' in patch) f.sh.getRange(f.row, c('Status')).setValue(patch.status || 'pending');
  if ('waVerified' in patch) f.sh.getRange(f.row, c('WA verified')).setValue(patch.waVerified == null ? '' : toDur(patch.waVerified));
  if ('acc' in patch) f.sh.getRange(f.row, c('Accepted lines')).setValue(JSON.stringify(patch.acc || {}));
  if ('accepted' in patch) {
    const a = patch.accepted == null ? '' : n(patch.accepted);
    f.sh.getRange(f.row, c('Accepted')).setValue(toDur(a));
  }
  if (patch.fields) {   // the desk re-read the original message (a label typo was missed before)
    const map = { claimed: 'Reported', phone: 'Phone', meeting: 'Meeting', zoom: 'Zoom', personal: 'Personal', whatsapp: 'WhatsApp' };
    Object.keys(map).forEach(k => { if (k in patch.fields) f.sh.getRange(f.row, c(map[k])).setValue(toDur(n(patch.fields[k]))); });
  }
  if ('status' in patch) f.sh.getRange(f.row, c('Leaderboard')).setValue(patch.status === 'approved' ? 'to add' : '');
  if ('at' in patch) f.sh.getRange(f.row, c('Reviewed at')).setValue(patch.at ? "'" + patch.at : '');
  return { ok: true };
}

function trashShots(ids) {
  ids.forEach(function (fid) { if (fid && fid !== 'N/A') { try { DriveApp.getFileById(fid).setTrashed(true); } catch (e) { /* already gone */ } } });
}

function deleteReport(id) {
  const f = findRow(id); if (!f) return { ok: true };   // already gone
  trashShots(String(f.sh.getRange(f.row, COLS.indexOf('Screenshot IDs') + 1).getValue() || '').split(','));
  f.sh.deleteRow(f.row);
  return { ok: true };
}

function resetReports() {
  const sh = reportsSheet(), last = sh.getLastRow();
  if (last < 2) return { ok: true, deleted: 0 };
  const ids = sh.getRange(2, COLS.indexOf('Screenshot IDs') + 1, last - 1, 1).getValues()
    .map(r => String(r[0] || '')).join(',').split(',');
  trashShots(ids);
  sh.getRange(2, 1, last - 1, sh.getMaxColumns()).clearContent();
  return { ok: true, deleted: last - 1 };
}

function addShots(id, shots) {
  const f = findRow(id); if (!f) return { ok: false, error: 'not found' };
  const col = COLS.indexOf('Screenshot IDs') + 1;
  const cur = String(f.sh.getRange(f.row, col).getValue() || '').split(',').filter(x => x && x !== 'N/A');
  const all = cur.concat(saveShots(id, shots));
  f.sh.getRange(f.row, col).setValue(all.join(','));
  return { ok: true, shotIds: all };
}

/** HR removes one screenshot from a report: it leaves the report and goes to Drive's bin. */
function removeShot(id, shotId) {
  const f = findRow(id); if (!f) return { ok: false, error: 'not found' };
  const col = COLS.indexOf('Screenshot IDs') + 1;
  const cur = String(f.sh.getRange(f.row, col).getValue() || '').split(',').filter(x => x && x !== 'N/A');
  if (cur.indexOf(String(shotId)) < 0) return { ok: false, error: 'not on this report' };
  const rest = cur.filter(x => x !== String(shotId));
  f.sh.getRange(f.row, col).setValue(rest.join(','));
  trashShots([shotId]);
  return { ok: true, shotIds: rest };
}

function saveShots(id, shots) {
  if (!shots || !shots.length) return [];
  const folder = shotsFolder();
  return shots.slice(0, 12).map(function (d, i) {
    const m = String(d).match(/^data:(image\/[\w+.-]+);base64,(.+)$/);
    if (!m) return null;
    const blob = Utilities.newBlob(Utilities.base64Decode(m[2]), m[1], id + '-' + (i + 1) + '.jpg');
    return folder.createFile(blob).getId();
  }).filter(String);
}

function shotsFolder() {
  const props = PropertiesService.getScriptProperties(), fid = props.getProperty('SHOTS_FOLDER_ID');
  if (fid) { try { return DriveApp.getFolderById(fid); } catch (e) { /* deleted — find or make it again */ } }
  const it = DriveApp.getFoldersByName(CFG.SHOTS_FOLDER);
  const folder = it.hasNext() ? it.next() : DriveApp.createFolder(CFG.SHOTS_FOLDER);
  props.setProperty('SHOTS_FOLDER_ID', folder.getId());
  return folder;
}

function listReports() {
  const sh = reportsSheet();
  if (sh.getLastRow() < 2) return [];
  const rows = sh.getRange(2, 1, sh.getLastRow() - 1, COLS.length).getDisplayValues();
  const since = Date.now() - CFG.LOOKBACK_DAYS * 864e5;
  const num = readMin;
  const msgs = outboxByReport();
  return rows.filter(r => r[0]).map(r => ({
    id: r[0], submittedAt: r[1], source: r[2], name: r[3], designation: r[4], date: r[5],
    claimed: num(r[6]) || 0, phone: num(r[7]) || 0, meeting: num(r[8]) || 0, zoom: num(r[9]) || 0, personal: num(r[10]) || 0, whatsapp: num(r[11]) || 0,
    note: r[12], zoomLinks: r[13], shotIds: r[14] && r[14] !== 'N/A' ? r[14].split(',').filter(String) : [], waNA: r[14] === 'N/A', raw: r[15],
    state: { status: r[16] || 'pending', waVerified: num(r[17]), acc: r[18] ? JSON.parse(r[18]) : undefined, accepted: num(r[19]), at: r[20] || null },
    msg: msgs[r[0]] || null, lb: r[21] || ''
  })).filter(r => !r.submittedAt || new Date(r.submittedAt).getTime() >= since);
}

/* ---------------- Cross-check data from HR's sheets ---------------- */
/* Google's cache holds at most 100 KB per entry, and the cross-check data is bigger than that after a
   week or two. So it is stored in pieces and put back together. */
function cacheGetBig(key) {
  const cache = CacheService.getScriptCache(), n = +cache.get(key + '#n');
  if (!n) return null;
  const keys = []; for (let i = 0; i < n; i++) keys.push(key + '#' + i);
  const parts = cache.getAll(keys), out = [];
  for (let i = 0; i < n; i++) { const v = parts[key + '#' + i]; if (v == null) return null; out.push(v); }
  return out.join('');
}
function cachePutBig(key, str, secs) {
  const cache = CacheService.getScriptCache(), size = 40000, parts = {};
  let n = 0; for (let i = 0; i < str.length; i += size) parts[key + '#' + (n++)] = str.slice(i, i + size);
  try { cache.putAll(parts, secs); cache.put(key + '#n', String(n), secs); return true; } catch (e) { return false; }
}
function sheetData(force) {
  if (!force) { const hit = cacheGetBig('sheetData'); if (hit) { try { return JSON.parse(hit); } catch (e) { /* rebuild */ } } }
  const since = new Date(Date.now() - CFG.LOOKBACK_DAYS * 864e5);
  const key = s => String(s || '').trim().toLowerCase().split(/\s+/)[0];
  const toMin = s => { const m = String(s || '').match(/^(\d+):(\d{1,2})/); return m ? (+m[1]) * 60 + (+m[2]) : null; };
  const dmy = s => { const m = String(s || '').match(/(\d{1,2})\/(\d{1,2})\/(\d{4})/); return m ? ('0' + m[1]).slice(-2) + '/' + ('0' + m[2]).slice(-2) + '/' + m[3] : null; };
  const asDate = s => { const p = s.split('/'); return new Date(+p[2], +p[1] - 1, +p[0]); };

  // Discipline sheet: every "FLEXI DISCIPLINE <dates>" tab with date columns in the look-back window
  const discipline = {}, lbMap = {}; let rosterTab = null, rosterLatest = 0;
  SpreadsheetApp.openById(CFG.DISCIPLINE_ID).getSheets().forEach(function (sh) {
    if (!/^\s*FLEXI DISCIPLINE\s+\d/i.test(sh.getName())) return;
    const v = sh.getDataRange().getDisplayValues(); if (!v.length) return;
    const head = v[0], cols = [];
    head.forEach((h, i) => { const d = dmy(h); if (d && asDate(d) >= since) cols.push([i, d]); });
    if (!cols.length) return;
    const latest = Math.max.apply(null, cols.map(c => asDate(c[1]).getTime()));
    if (latest > rosterLatest) { rosterLatest = latest; rosterTab = v; }
    const rowsOf = {};
    v.slice(1).forEach(function (r, i) { const k = key(r[0]); if (k && !(k in rowsOf)) rowsOf[k] = i + 2; });
    cols.forEach(function (c) { if (!lbMap[c[1]]) lbMap[c[1]] = { tab: sh.getName(), gid: sh.getSheetId(), col: c[0] + 1, rows: rowsOf }; });
    v.slice(1).forEach(function (r) {
      const k = key(r[0]); if (!k) return;
      cols.forEach(function (c) { const m = toMin(r[c[0]]); if (m != null) discipline[k + '|' + c[1]] = m; });
    });
  });
  const roster = [];
  if (rosterTab) rosterTab.slice(1).forEach(function (r) {
    const name = String(r[0] || '').trim();
    if (!name || /resigned/i.test(r.join(' '))) return;
    if (!roster.some(x => x.key === key(name))) roster.push({ key: key(name), name: name, designation: CFG.DESIGNATION });
  });

  // Zoom-Report: Name, Phone, Date, Time, Show Up, Rescheduled, Zoom Account, Recording Link, Lead by-
  const zoomReport = {}, personal = [];
  const z = SpreadsheetApp.openById(CFG.ZOOM_ID);
  const zt = z.getSheetByName(CFG.ZOOM_TAB);
  if (zt) zt.getDataRange().getDisplayValues().slice(1).forEach(function (r) {
    const d = dmy(r[2]); if (!d || asDate(d) < since) return;
    const k = key(r[8]) + '|' + d, o = zoomReport[k] || (zoomReport[k] = { calls: 0, showed: 0, recorded: 0 });
    o.calls++; if (/yes/i.test(r[4])) o.showed++; if (/\/rec\//.test(r[7])) o.recorded++;
  });
  // Personal Zoom/Call Report: Date, Time, Lead by-, Attendee, Phone, Call Duration, Personal Zoom or Personal Call, Account, Recording
  const pt = z.getSheetByName(CFG.PERSONAL_TAB);
  if (pt) pt.getDataRange().getDisplayValues().slice(1).forEach(function (r) {
    const d = dmy(r[0]); if (!d || asDate(d) < since) return;
    const min = durMin(r[5]); if (!min) return;
    String(r[2] || '').split(/&|,| and /i).map(s => key(s)).filter(String).forEach(function (k) {
      personal.push({ date: d, key: k, min: min, rec: !!r[8], type: r[6] || '', raw: r[5] });
    });
  });

  const data = { snapshot: Utilities.formatDate(new Date(), 'Asia/Kolkata', 'd MMM yyyy, h:mm a'), roster: roster, aliases: CFG.ALIASES,
    discipline: discipline, zoomReport: zoomReport, zoomSince: Utilities.formatDate(since, 'Asia/Kolkata', 'dd/MM/yyyy'), personal: personal, seedReports: [],
    callyzer: readCallyzer(), contacts: readContacts(), lbMap: lbMap };
  cachePutBig('sheetData', JSON.stringify(data), 21600);
  return data;
}

function durMin(s) {
  s = String(s || '').toLowerCase();
  let h = 0, m = 0, hit = false;
  const a = s.match(/(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)\b/); if (a) { h = parseFloat(a[1]); hit = true; }
  const b = s.match(/(\d+)\s*(m|min|mins|minute|minutes)\b/); if (b) { m = +b[1]; hit = true; }
  if (!hit) { const c = s.match(/^(\d+)$/); if (c) m = +c[1]; }
  return Math.round(h * 60 + m);
}

/** Time trigger: re-read HR's sheets so the dashboard always gets a warm cache. */
function refreshSheetData() { sheetData(true); try { leaderboardTodo(); } catch (e) { /* next run */ } }

/** Installs the 10-minute refresh (safe to run again). */
function installTriggers() {
  ScriptApp.getProjectTriggers().forEach(function (t) { if (t.getHandlerFunction() === 'refreshSheetData') ScriptApp.deleteTrigger(t); });
  ScriptApp.newTrigger('refreshSheetData').timeBased().everyMinutes(10).create();
  refreshSheetData();
  shotsFolder();
}

/** Run once from the editor to create the sheet tab and grant permissions. */
function setup() {
  formatReportsSheet(reportsSheet());
  installTriggers();
  if (!PropertiesService.getScriptProperties().getProperty('HR_PIN')) {
    PropertiesService.getScriptProperties().setProperty('HR_PIN', String(Math.floor(1000 + Math.random() * 9000)));
  }
  Logger.log('HR PIN: ' + PropertiesService.getScriptProperties().getProperty('HR_PIN'));
}


/* =====================================================================
 * Robots: Callyzer sync + WhatsApp send-back
 * ===================================================================== */
function agentOk(t) {
  const k = PropertiesService.getScriptProperties().getProperty('AGENT_TOKEN');
  return !!k && !!t && String(t) === k;
}
/** Run once from the editor: creates the robot token (copy it into GitHub → Secrets → AGENT_TOKEN). */
function makeAgentToken() {
  const props = PropertiesService.getScriptProperties();
  let t = props.getProperty('AGENT_TOKEN');
  if (!t) { t = Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, ''); props.setProperty('AGENT_TOKEN', t); }
  Logger.log('AGENT_TOKEN: ' + t);
}
function tabOf(name, cols, color) {
  const ss = SpreadsheetApp.getActive();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.getRange(1, 1, 1, cols.length).setValues([cols]).setFontWeight('bold').setBackground('#0B1410').setFontColor('#FFFFFF');
    sh.setFrozenRows(1); sh.setTabColor(color);
    sh.getRange(1, 1, sh.getMaxRows(), cols.length).setNumberFormat('@');
  }
  return sh;
}
const minOf = s => { const t = String(s || ''); const a = t.match(/^(\d+)h\s*(\d+)m/); if (a) return (+a[1]) * 60 + (+a[2]); const b = t.match(/^(\d+):(\d{2})/); return b ? (+b[1]) * 60 + (+b[2]) : null; };
const fmtHM = sec => { const m = Math.round((Number(sec) || 0) / 60); return Math.floor(m / 60) + 'h ' + ('0' + (m % 60)).slice(-2) + 'm'; };

/* ---- Callyzer tab: one row per person per day (all their numbers added together) ---- */
const CZ_COLS = ['Key', 'Date', 'Name', 'Numbers', 'Calls', 'Connected calls', 'Talk time', 'Working hours', 'Idle', 'WhatsApp calls', 'WhatsApp talk', 'Updated at',
  'Focus hours (9:45 AM-2 PM)', 'Focus 2h 30m', 'Calls over 15s', 'Recordings missing', 'Missing recordings (first 3)'];
function callyzerSheet() {
  const sh = tabOf('Callyzer', CZ_COLS, '#F5A623');
  if (sh.getMaxColumns() < CZ_COLS.length) sh.insertColumnsAfter(sh.getMaxColumns(), CZ_COLS.length - sh.getMaxColumns());
  if (sh.getLastColumn() < CZ_COLS.length) {   // older tab: add the newer columns (focus hours, recordings)
    sh.getRange(1, 1, 1, CZ_COLS.length).setValues([CZ_COLS]).setFontWeight('bold').setBackground('#0B1410').setFontColor('#FFFFFF');
    sh.getRange(1, 1, sh.getMaxRows(), CZ_COLS.length).setNumberFormat('@');
  }
  const fc = CZ_COLS.indexOf('Focus 2h 30m') + 1;
  const rules = sh.getConditionalFormatRules().filter(r => !r.getRanges().some(g => g.getColumn() === fc || g.getColumn() === CZ_COLS.length));
  const col = sh.getRange(2, fc, sh.getMaxRows() - 1, 1);
  rules.push(SpreadsheetApp.newConditionalFormatRule().whenTextStartsWith('Short').setBackground('#FDECEC').setFontColor('#C2343A').setRanges([col]).build());
  rules.push(SpreadsheetApp.newConditionalFormatRule().whenTextEqualTo('Met').setBackground('#E8F8EC').setFontColor('#0E7A25').setRanges([col]).build());
  sh.setConditionalFormatRules(rules);
  return sh;
}
function saveCallyzer(rows, contacts) {
  const sh = callyzerSheet(), last = sh.getLastRow();
  const vals = last > 1 ? sh.getRange(2, 1, last - 1, CZ_COLS.length).getValues() : [];
  const at = Utilities.formatDate(new Date(), 'Asia/Kolkata', 'dd/MM/yyyy HH:mm');
  const idx = {}; vals.forEach((r, i) => { idx[r[0]] = i; });
  rows.forEach(function (r) {
    const key = String(r.name || '').toLowerCase() + '|' + r.date;
    const row = [key, r.date, r.name, (r.numbers || []).join(', '), String(r.calls || 0), String(r.connected || 0),
      fmtHM(r.talkSec), fmtHM(r.workSec), fmtHM(r.idleSec), String(r.waCalls || 0), fmtHM(r.waTalkSec), at,
      r.focusSec == null ? '' : fmtHM(r.focusSec),
      r.focusSec == null ? '' : (r.focusSec >= 9000 ? 'Met' : 'Short by ' + fmtHM(9000 - r.focusSec).replace(/^0h /, '')),
      r.recCalls == null ? '' : String(r.recCalls), r.recMissing == null ? '' : String(r.recMissing), (r.recList || []).join('; ')];
    if (key in idx) vals[idx[key]] = row; else { idx[key] = vals.length; vals.push(row); }
  });
  if (vals.length) sh.getRange(2, 1, vals.length, CZ_COLS.length).setValues(vals);
  saveContactsFromCallyzer(contacts);
  // Keep the dashboard's cached copy fresh without re-reading every HR sheet
  const hit = cacheGetBig('sheetData');
  if (hit) { try { const d = JSON.parse(hit); d.callyzer = readCallyzer(); d.contacts = readContacts(); cachePutBig('sheetData', JSON.stringify(d), 21600); } catch (e) { } }
  return { ok: true, saved: rows.length };
}
function readCallyzer() {
  const sh = SpreadsheetApp.getActive().getSheetByName('Callyzer'); const o = {};
  if (!sh || sh.getLastRow() < 2) return o;
  sh.getRange(2, 1, sh.getLastRow() - 1, CZ_COLS.length).getDisplayValues().forEach(function (r) {
    if (!r[0]) return;
    o[r[0]] = { numbers: r[3], calls: +r[4] || 0, connected: +r[5] || 0, talk: minOf(r[6]), work: minOf(r[7]), idle: minOf(r[8]), waCalls: +r[9] || 0, waTalk: minOf(r[10]), at: r[11],
      focus: minOf(r[12]), focusMet: r[13] === 'Met' ? true : r[13] ? false : null,
      recCalls: r[14] === '' ? null : +r[14] || 0, recMissing: r[15] === '' ? null : +r[15] || 0, recList: r[16] || '' };
  });
  return o;
}

/* ---- Team contacts: the WhatsApp number each person gets send-back messages on ---- */
const CT_COLS = ['Name', 'WhatsApp number', 'Other numbers (from Callyzer)'];
function contactsSheet() { return tabOf('Team contacts', CT_COLS, '#25D366'); }
function readContacts() {
  const sh = SpreadsheetApp.getActive().getSheetByName('Team contacts'); const o = {};
  if (!sh || sh.getLastRow() < 2) return o;
  sh.getRange(2, 1, sh.getLastRow() - 1, 2).getDisplayValues().forEach(r => { if (r[0] && r[1]) o[r[0].trim().toLowerCase()] = r[1].trim(); });
  return o;
}
function saveContactsFromCallyzer(list) {
  if (!list || !list.length) return;
  const sh = contactsSheet(), last = sh.getLastRow();
  const vals = last > 1 ? sh.getRange(2, 1, last - 1, 3).getValues() : [];
  const idx = {}; vals.forEach((r, i) => { idx[String(r[0]).trim().toLowerCase()] = i; });
  list.forEach(function (c) {
    const k = String(c.name || '').trim().toLowerCase(); if (!k) return;
    const nums = (c.numbers || []).filter(String);
    if (k in idx) { const r = vals[idx[k]]; if (!r[1] && nums[0]) r[1] = nums[0]; r[2] = nums.join(', '); }
    else { idx[k] = vals.length; vals.push([c.name, nums[0] || '', nums.join(', ')]); }
  });
  if (vals.length) sh.getRange(2, 1, vals.length, 3).setValues(vals);
}
function setContact(name, number) {
  if (!name || !number) return;
  const sh = contactsSheet(), last = sh.getLastRow(), k = String(name).trim().toLowerCase();
  const vals = last > 1 ? sh.getRange(2, 1, last - 1, 2).getValues() : [];
  for (let i = 0; i < vals.length; i++) if (String(vals[i][0]).trim().toLowerCase() === k) { sh.getRange(i + 2, 2).setValue(number); return; }
  sh.appendRow([name, number, '']);
}

/* ---- WhatsApp Outbox: send-back messages waiting for the robot ---- */
const OB_COLS = ['ID', 'Created', 'Report ID', 'Name', 'To', 'Message', 'Status', 'Sent at', 'Error', 'From', 'Group', 'Tag'];
function outboxSheet() {
  const sh = tabOf('WhatsApp Outbox', OB_COLS, '#128C7E');
  if (sh.getLastColumn() < OB_COLS.length) sh.getRange(1, 1, 1, OB_COLS.length).setValues([OB_COLS]).setFontWeight('bold').setBackground('#0B1410').setFontColor('#FFFFFF');
  return sh;
}
const digits = s => String(s || '').replace(/\D/g, '').replace(/^0+/, '');
function normPhone(s) { let d = digits(s); if (d.length === 10) d = '91' + d; return d; }
/** Send back: the message goes to one or more WhatsApp groups HR picks (the person is @-tagged in each),
 *  or, for older callers, to the person's own number. One Outbox row per group; the robot posts them
 *  one after another with a pause between (Admin settings). The robot is started straight away. */
function sendBack(b) {
  const msg = String(b.message || '').trim();
  const groups = (Array.isArray(b.groups) ? b.groups : [b.group]).map(g => String(g || '').trim().slice(0, 120))
    .filter((g, i, a) => g && a.indexOf(g) === i).slice(0, 20);
  if (!b.id) return { ok: false, error: 'report missing' };
  if (!msg) return { ok: false, error: 'message' };
  const to = groups.length ? '' : normPhone(b.to);
  if (!groups.length && (to.length < 11 || to.length > 15)) return { ok: false, error: 'group' };
  const from = slotOf(b.from), props = PropertiesService.getScriptProperties();
  update(b.id, { status: 'returned', at: new Date().toISOString() });
  if (groups.length) {   // remember which groups this person is usually told in
    const m = JSON.parse(props.getProperty('WA_PERSON_GROUP') || '{}');
    m[String(b.name || '').trim().toLowerCase()] = { slot: from, group: groups[0], groups: groups };
    try { props.setProperty('WA_PERSON_GROUP', JSON.stringify(m)); } catch (e) { /* too big: skip */ }
  } else setContact(b.name, '+' + to);
  const now = Date.now(), created = new Date().toISOString(), tagName = b.tag ? String(b.name || '') : '';
  const rows = (groups.length ? groups : ['']).map((g, i) => ['m' + now + (i ? '-' + i : ''), created, b.id, b.name || '', to, msg, 'queued', '', '', String(from), g, tagName]);
  const sh = outboxSheet();
  sh.getRange(sh.getLastRow() + 1, 1, rows.length, OB_COLS.length).setValues(rows);
  let run = null;
  const what = groups.length > 1 ? groups.length + ' groups' : groups.length ? groups[0] : '';
  try { run = waRun(from, 'send', 5, 'Starting the robot to send ' + (what ? 'to ' + what : 'the message')); } catch (e) { run = { ok: false, error: String(e) }; }
  return { ok: true, msgId: rows[0][0], msgIds: rows.map(r => r[0]), groups: groups, from: from, gap: waGap(), started: !!(run && run.ok), startError: run && !run.ok ? run.error : '' };
}
/** Seconds the robot waits between two group messages (Admin settings). */
const WA_GAP_DEFAULT = 10;
function waGap() { const v = parseInt(PropertiesService.getScriptProperties().getProperty('WA_GAP'), 10); return isNaN(v) ? WA_GAP_DEFAULT : v; }
function setWaGap(sec) {
  const v = Math.min(120, Math.max(3, parseInt(sec, 10) || WA_GAP_DEFAULT));
  PropertiesService.getScriptProperties().setProperty('WA_GAP', String(v));
  return { ok: true, gap: v };
}
function outboxRows() {
  const sh = SpreadsheetApp.getActive().getSheetByName('WhatsApp Outbox');
  if (!sh || sh.getLastRow() < 2) return { sh: sh, rows: [] };
  return { sh: sh, rows: sh.getRange(2, 1, sh.getLastRow() - 1, OB_COLS.length).getDisplayValues().map(r => { if (!r[9]) r[9] = '1'; return r; }) };
}
/** Queued messages; with a slot, only the ones that number should send. */
function outboxQueued(slot) {
  const want = slot ? String(slotOf(slot)) : '';
  return outboxRows().rows.filter(r => r[0] && r[6] === 'queued' && (!want || r[9] === want))
    .map(r => ({ id: r[0], reportId: r[2], name: r[3], to: r[4], message: r[5], from: +r[9], group: r[10] || '', tag: r[11] || '' }));
}
function outboxMark(id, status, error) {
  const o = outboxRows();
  for (let i = 0; i < o.rows.length; i++) if (o.rows[i][0] === id) {
    o.sh.getRange(i + 2, 7, 1, 3).setValues([[status || 'sent', status === 'sent' ? new Date().toISOString() : '', error || '']]);
    return { ok: true };
  }
  return { ok: false, error: 'not found' };
}
/** Latest send-back per report. One send to several groups (same Created time) is folded into one entry:
 *  queued while any is waiting, failed if any failed, else sent; group lists every group. */
function outboxByReport() {
  const m = {};
  outboxRows().rows.forEach(r => {
    if (!r[2]) return;
    const o = { status: r[6], at: r[7] || r[1], error: r[8], message: r[5], from: +r[9], group: r[10] || '', created: r[1] };
    const prev = m[r[2]];
    if (prev && prev.created === o.created && o.group) {   // same send, another group
      prev.groups.push(o.group); prev.group = prev.groups.join(', ');
      prev.status = prev.status === 'queued' || o.status === 'queued' ? 'queued' : prev.status === 'failed' || o.status === 'failed' ? 'failed' : 'sent';
      if (o.error) prev.error = (prev.error ? prev.error + '; ' : '') + o.group + ': ' + o.error;
      if (o.at > prev.at) prev.at = o.at;
      return;
    }
    o.groups = o.group ? [o.group] : []; m[r[2]] = o;
  });
  Object.keys(m).forEach(k => { delete m[k].created; });
  return m;
}

/* ---- WhatsApp senders: up to 3 numbers, each its own WhatsApp Web session (own QR, own login) ---- */
const WA_SLOTS = 3;
const slotOf = v => Math.min(WA_SLOTS, Math.max(1, parseInt(v, 10) || 1));
function setWaState(b) {
  const s = slotOf(b.slot), props = PropertiesService.getScriptProperties();
  if (b.number) props.setProperty('WA_NUM_' + s, String(b.number).replace(/[^\d]/g, ''));
  const o = { state: b.state || 'unknown', at: new Date().toISOString(), qr: b.qr || '', note: String(b.note || '').slice(0, 200) };
  CacheService.getScriptCache().put('waState' + s, JSON.stringify(o), 21600);
  // Linked / logged out is kept for good (the cache forgets after 6 hours); QR codes and "starting" are short-lived.
  if (o.state === 'ready' || o.state === 'down') props.setProperty('WA_STATE_' + s, JSON.stringify({ state: o.state, at: o.at, note: o.note }));
}
function waState() {
  const cache = CacheService.getScriptCache(), props = PropertiesService.getScriptProperties(), q = outboxQueued();
  const slots = [];
  for (let s = 1; s <= WA_SLOTS; s++) {
    const hit = cache.get('waState' + s), kept = props.getProperty('WA_STATE_' + s);
    let o = hit ? JSON.parse(hit) : (kept ? JSON.parse(kept) : { state: 'unknown' });
    // a QR / "starting" that never finished (robot stopped) falls back to the last known state
    if (hit && /^(qr|starting)$/.test(o.state) && Date.now() - new Date(o.at).getTime() > 15 * 60e3) o = kept ? JSON.parse(kept) : { state: 'unknown' };
    if (o.qr && Date.now() - new Date(o.at).getTime() > 5 * 60e3) o.qr = '';   // QR codes expire
    o.slot = s; o.number = props.getProperty('WA_NUM_' + s) || ''; o.label = props.getProperty('WA_LABEL_' + s) || ('HR number ' + s);
    o.queued = q.filter(m => m.from === s).length;
    const g = JSON.parse(props.getProperty('WA_GROUPS_' + s) || 'null');
    o.groups = g ? g.groups : []; o.groupsAt = g ? g.at : ''; o.onlyGroups = g ? g.onlyGroups !== false : true;
    slots.push(o);
  }
  return { slots: slots, queued: q.length, gap: waGap(), personGroup: JSON.parse(props.getProperty('WA_PERSON_GROUP') || '{}') };
}
function waLabel(slot, label) {
  const s = slotOf(slot), t = String(label || '').trim().slice(0, 40);
  if (t) PropertiesService.getScriptProperties().setProperty('WA_LABEL_' + s, t); else PropertiesService.getScriptProperties().deleteProperty('WA_LABEL_' + s);
  return { ok: true, wa: waState() };
}
/** The robot lists the groups of the number it runs for. Kept per number (a Script property holds ~9 KB). */
function setWaGroups(b) {
  const s = slotOf(b.slot);
  let groups = (b.groups || []).map(x => String(x).slice(0, 100)).filter((x, i, a) => x && a.indexOf(x) === i)
    .sort((x, y) => x.localeCompare(y, 'en', { sensitivity: 'base' }));
  let v = JSON.stringify({ at: new Date().toISOString(), groups: groups, onlyGroups: b.onlyGroups !== false });
  while (v.length > 8800 && groups.length) { groups = groups.slice(0, Math.floor(groups.length * 0.9)); v = JSON.stringify({ at: new Date().toISOString(), groups: groups, onlyGroups: b.onlyGroups !== false }); }
  PropertiesService.getScriptProperties().setProperty('WA_GROUPS_' + s, v);
  return { ok: true, n: groups.length };
}
/** Starts the WhatsApp robot for one number on GitHub Actions: mode link (QR), send (queued messages) or groups. */
function waRun(slot, mode, minutes, note) {
  const s = slotOf(slot), props = PropertiesService.getScriptProperties(), gh = props.getProperty('GH_TOKEN');
  if (!gh) return { ok: false, error: 'GH_TOKEN missing' };
  const repo = props.getProperty('GH_REPO') || 'Sarthak-B/sales-leaderboard-workflow';
  const r = UrlFetchApp.fetch('https://api.github.com/repos/' + repo + '/actions/workflows/whatsapp-sendback.yml/dispatches', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + gh, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' },
    payload: JSON.stringify({ ref: 'main', inputs: { slot: String(s), mode: mode, link_minutes: String(minutes) } })
  });
  if (r.getResponseCode() !== 204) return { ok: false, error: 'GitHub said ' + r.getResponseCode() };
  // keep the last known linked / logged-out state underneath; only show that the robot is starting
  const cache = CacheService.getScriptCache(), cur = JSON.parse(cache.get('waState' + s) || 'null');
  if (mode === 'link' || !cur || !/qr/.test(cur.state)) cache.put('waState' + s, JSON.stringify({ state: 'starting', at: new Date().toISOString(), qr: '', note: note || '' }), 21600);
  return { ok: true, wa: waState() };
}
function waLink(slot) { return waRun(slot, 'link', 8, 'Starting the WhatsApp robot. The code appears here in about a minute.'); }


/* ---- Callyzer robot runs (GitHub Actions, started from the HR desk) ---- */
// Needs Script property GH_TOKEN: a GitHub fine-grained token for this repo with "Actions: Read and write".
function triggerCallyzer(dates) {
  const props = PropertiesService.getScriptProperties(), gh = props.getProperty('GH_TOKEN');
  if (!gh) return { ok: false, error: 'GH_TOKEN missing' };
  dates = (dates || []).filter(d => /^\d{2}\/\d{2}\/\d{4}$/.test(d)).filter((d, i, a) => a.indexOf(d) === i).slice(0, 7);
  if (!dates.length) return { ok: false, error: 'no dates' };
  const cache = CacheService.getScriptCache(), cur = JSON.parse(cache.get('czJob') || 'null');
  const active = cur && /queued|running/.test(cur.state) && Date.now() - new Date(cur.at).getTime() < 10 * 60e3;
  // Dates asked for but not read yet. Every new run carries all of them, so if GitHub drops an older
  // waiting run (it keeps only the newest one waiting), no date is lost.
  const want = JSON.parse(cache.get('czWant') || '[]').concat(dates).filter((d, i, a) => a.indexOf(d) === i).slice(-7);
  cache.put('czWant', JSON.stringify(want), 21600);
  if (active && dates.every(d => (cur.dates || []).indexOf(d) >= 0)) return { ok: true, job: cur, already: true };
  if (active && cur.queuedNext && Date.now() - new Date(cur.queuedNext).getTime() < 10 * 60e3 &&
      dates.every(d => (cur.next || []).indexOf(d) >= 0)) return { ok: true, job: cur, already: true };
  dates = active ? want.filter(d => (cur.dates || []).indexOf(d) < 0) : want;   // the running job already covers its own dates
  const repo = props.getProperty('GH_REPO') || 'Sarthak-B/sales-leaderboard-workflow';
  const r = UrlFetchApp.fetch('https://api.github.com/repos/' + repo + '/actions/workflows/callyzer-verify.yml/dispatches', {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + gh, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' },
    payload: JSON.stringify({ ref: 'main', inputs: { dates: dates.join(',') } })
  });
  if (r.getResponseCode() !== 204) return { ok: false, error: 'GitHub said ' + r.getResponseCode() };
  let job;
  if (active) { job = Object.assign({}, cur, { next: dates, queuedNext: new Date().toISOString() }); }   // runs after the current one
  else job = { state: 'queued', dates: dates, at: new Date().toISOString(), note: 'Starting the Callyzer robot' };
  cache.put('czJob', JSON.stringify(job), 21600);
  return { ok: true, job: job, queuedAfter: !!active };
}
function setCzJob(b) {
  const cache = CacheService.getScriptCache(), prev = JSON.parse(cache.get('czJob') || 'null') || {};
  const job = { state: b.state || 'running', dates: b.dates || [], note: String(b.note || '').slice(0, 200), at: new Date().toISOString(), run: b.run || '' };
  // a run that is already waiting behind this one stays visible
  if (prev.next && !prev.next.every(d => job.dates.indexOf(d) >= 0)) { job.next = prev.next; job.queuedNext = prev.queuedNext; }
  if (job.state === 'done') {   // these dates are read: stop asking for them
    const want = JSON.parse(cache.get('czWant') || '[]').filter(d => job.dates.indexOf(d) < 0);
    cache.put('czWant', JSON.stringify(want), 21600);
    if (job.next && job.next.every(d => job.dates.indexOf(d) >= 0)) { delete job.next; delete job.queuedNext; }
  }
  cache.put('czJob', JSON.stringify(job), 21600);
}
function czJob() { return JSON.parse(CacheService.getScriptCache().get('czJob') || 'null'); }


/* =====================================================================
 * Leaderboard to-do — HR updates the leaderboard by hand.
 * This script only READS the discipline sheet; it never writes to it.
 * ===================================================================== */
const LB_COLS = ['Report ID', 'Name', 'Date', 'Hours to type', 'Leaderboard tab', 'Cell', 'Cell has now', 'What to do', 'Open the cell'];
const colA1 = i => { let s = ''; for (; i > 0; i = Math.floor((i - 1) / 26)) s = String.fromCharCode(65 + (i - 1) % 26) + s; return s; };
const hms = m => ('0' + Math.floor(m / 60)).slice(-2) + ':' + ('0' + (m % 60)).slice(-2) + ':00';
const stampNow = () => Utilities.formatDate(new Date(), 'Asia/Kolkata', 'd MMM, h:mm a');

/** Approved reports not yet on the leaderboard → [{id,name,date,minutes,value,tab,cell,url,current,state,todo}].
 *  Also refreshes the Leaderboard column and the "Leaderboard to-do" tab, and marks a row "added" once
 *  the leaderboard cell already holds the approved hours. */
function leaderboardTodo() {
  const sh = reportsSheet(), last = sh.getLastRow(), ci = x => COLS.indexOf(x);
  const items = [];
  if (last >= 2) {
    const rows = sh.getRange(2, 1, last - 1, COLS.length).getDisplayValues();
    const want = rows.map((r, i) => ({ r: r, row: i + 2 })).filter(w => w.r[0] && w.r[ci('Status')] === 'approved' && !/^added/i.test(w.r[ci('Leaderboard')]));
    if (want.length) {
      const data = sheetData(), map = data.lbMap || {}, aliases = CFG.ALIASES || {};
      const disc = SpreadsheetApp.openById(CFG.DISCIPLINE_ID);
      const key = s => { const t = String(s || '').trim().toLowerCase(); return String(aliases[t] || t).split(/\s+/)[0]; };
      want.forEach(function (w) {
        const r = w.r, date = String(r[ci('Date')]).replace(/^'/, ''), mins = readMin(r[ci('Accepted')]) || 0;
        const it = { id: r[0], name: r[ci('Name')], date: date, minutes: mins, value: hms(mins), row: w.row };
        const m = map[date];
        if (!m) { it.state = 'check'; it.todo = 'No leaderboard tab has a ' + date + ' column yet. Add the column, then this updates.'; }
        else {
          const prow = m.rows[key(it.name)];
          it.tab = m.tab;
          if (!prow) { it.state = 'check'; it.todo = '"' + it.name + '" is not a row in ' + m.tab + '. Add the person (or a name alias), then this updates.'; }
          else {
            it.cell = colA1(m.col) + prow;
            it.url = 'https://docs.google.com/spreadsheets/d/' + CFG.DISCIPLINE_ID + '/edit#gid=' + m.gid + '&range=' + it.cell;
            it.current = String(disc.getSheetByName(m.tab).getRange(prow, m.col).getDisplayValue() || '').trim();
            const have = readMin(it.current);
            if (it.current && have === mins) it.state = 'added';
            else if (it.current) { it.state = 'check'; it.todo = 'The cell already has ' + it.current + '. Replace it with ' + it.value + ' only if that is right.'; }
            else { it.state = 'to add'; it.todo = 'Type ' + it.value + ' in ' + it.cell + '.'; }
          }
        }
        const label = it.state === 'added' ? 'added (found in sheet ' + stampNow() + ')' : it.state === 'check' ? 'check: ' + it.todo : 'to add';
        if (r[ci('Leaderboard')] !== label) sh.getRange(w.row, ci('Leaderboard') + 1).setValue(label);
        if (it.state !== 'added') items.push(it);
      });
    }
  }
  writeTodoTab(items);
  return items;
}

function writeTodoTab(items) {
  const t = tabOf('Leaderboard to-do', LB_COLS, '#F4B400');
  if (t.getLastRow() > 1) t.getRange(2, 1, t.getLastRow() - 1, LB_COLS.length).clearContent();
  if (!items.length) { t.getRange(2, 1).setValue('Nothing to add. Every approved report is on the leaderboard.'); return; }
  const vals = items.map(it => [it.id, it.name, it.date, it.value, it.tab || '', it.cell || '', it.current || '', it.todo || '', '']);
  t.getRange(2, 1, vals.length, LB_COLS.length).setValues(vals);
  items.forEach(function (it, i) {
    if (it.url) t.getRange(i + 2, LB_COLS.length).setRichTextValue(SpreadsheetApp.newRichTextValue().setText('Open ' + it.cell).setLinkUrl(it.url).build());
  });
  t.setColumnWidth(5, 260); t.setColumnWidth(8, 420);
}

/** HR pressed "Mark added" (or Undo) in the dashboard. */
function leaderboardDone(id, undo) {
  const f = findRow(id); if (!f) return { ok: false, error: 'not found' };
  f.sh.getRange(f.row, COLS.indexOf('Leaderboard') + 1).setValue(undo ? 'to add' : 'added by HR ' + stampNow());
  return { ok: true, items: leaderboardTodo() };
}


/* =====================================================================
 * Sales team: read-only review of their own reports
 * ===================================================================== */
function personKey(s) { const t = String(s || '').trim().toLowerCase(); return String((CFG.ALIASES || {})[t] || t).split(/\s+/)[0]; }
function lev(a, b) {
  const d = []; for (let j = 0; j <= b.length; j++) d[j] = j;
  for (let i = 1; i <= a.length; i++) { let p = d[0]; d[0] = i; for (let j = 1; j <= b.length; j++) { const t = d[j]; d[j] = Math.min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] === b[j - 1] ? 0 : 1)); p = t; } }
  return d[b.length];
}
/** Only this person's reports and the cross-check rows about them: nobody else's hours leave the sheet. */
function myReports(name) {
  const k = personKey(name), data = sheetData(), team = (data.roster || []).map(x => x.key);
  if (!k || team.indexOf(k) < 0) return { ok: false, error: 'name' };
  const reports = listReports().filter(r => personKey(r.name) === k)
    .map(r => Object.assign({}, r, { msg: r.msg ? { status: r.msg.status, at: r.msg.at, message: r.msg.message } : null, lb: '' }));
  const pick = (obj, ok) => { const o = {}; Object.keys(obj || {}).forEach(x => { if (ok(x.split('|')[0])) o[x] = obj[x]; }); return o; };
  const czOk = n => n === k || (team.indexOf(n) < 0 && n.length >= 4 && lev(n, k) <= 2);   // Callyzer spelling a letter or two off
  return { ok: true, reports: reports, data: {
    snapshot: data.snapshot, roster: (data.roster || []).filter(x => x.key === k), aliases: {},
    discipline: pick(data.discipline, n => n === k), zoomReport: pick(data.zoomReport, n => n === k), zoomSince: data.zoomSince,
    personal: (data.personal || []).filter(x => x.key === k), callyzer: pick(data.callyzer, czOk), contacts: {}, seedReports: [] } };
}
