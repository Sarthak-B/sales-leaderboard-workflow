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
 *  - shot     : (HR PIN) one screenshot as a data URL.
 *
 * Set the PIN once: Project Settings → Script properties → HR_PIN.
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

const COLS = ['ID', 'Submitted at', 'Source', 'Name', 'Designation', 'Date', 'Reported (min)', 'Phone (min)', 'Meeting (min)',
  'Zoom (min)', 'Personal (min)', 'WhatsApp (min)', 'Note', 'Zoom links', 'Screenshot IDs', 'Original message',
  'Status', 'WA verified (min)', 'Accepted lines', 'Accepted (min)', 'Accepted (h:mm)', 'Reviewed at', 'Synced'];

/* ---------------- HTTP ---------------- */
function doGet(e) {
  const p = e.parameter || {};
  try {
    if (p.action === 'ping') return out({ ok: true });
    if (!pinOk(p.pin)) return out({ ok: false, error: 'pin' });
    if (p.action === 'list') return out({ ok: true, reports: listReports(), data: sheetData() });
    if (p.action === 'shot') {
      const f = DriveApp.getFileById(p.id);
      const b = f.getBlob();
      return out({ ok: true, data: 'data:' + b.getContentType() + ';base64,' + Utilities.base64Encode(b.getBytes()) });
    }
    return out({ ok: false, error: 'unknown action' });
  } catch (err) { return out({ ok: false, error: String(err) }); }
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const b = JSON.parse(e.postData.contents || '{}');
    if (b.action === 'submit') return out(submit(b.report || {}, b.shots || []));
    if (!pinOk(b.pin)) return out({ ok: false, error: 'pin' });
    if (b.action === 'update') return out(update(b.id, b.patch || {}));
    if (b.action === 'addShots') return out(addShots(b.id, b.shots || []));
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
    sh = ss.insertSheet(CFG.REPORTS_TAB);
    sh.getRange(1, 1, 1, COLS.length).setValues([COLS]).setFontWeight('bold').setBackground('#0C0E13').setFontColor('#30CB4B');
    sh.setFrozenRows(1);
  } else if (sh.getLastColumn() < COLS.length) {
    // Older sheet: add any new columns (e.g. "Synced", written by the GitHub sync agent)
    sh.getRange(1, 1, 1, COLS.length).setValues([COLS]).setFontWeight('bold').setBackground('#0C0E13').setFontColor('#30CB4B');
  }
  return sh;
}
const n = v => Math.max(0, Math.round(Number(v) || 0));
const hm = m => Math.floor(m / 60) + ':' + ('0' + (m % 60)).slice(-2);

function submit(r, shots) {
  if (!r.name) return { ok: false, error: 'name missing' };
  const id = String(r.id || ('r' + Date.now()));
  const shotIds = saveShots(id, shots);
  reportsSheet().appendRow([id, "'" + (r.submittedAt || new Date().toISOString()), r.source || 'Report form', r.name, r.designation || '', "'" + (r.date || ''),
    n(r.claimed), n(r.phone), n(r.meeting), n(r.zoom), n(r.personal), n(r.whatsapp), r.note || '', r.zoomLinks || '',
    shotIds.join(','), r.raw || '', 'pending', '', '', '', '', '', '']);
  return { ok: true, id: id };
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
  if ('waVerified' in patch) f.sh.getRange(f.row, c('WA verified (min)')).setValue(patch.waVerified == null ? '' : n(patch.waVerified));
  if ('acc' in patch) f.sh.getRange(f.row, c('Accepted lines')).setValue(JSON.stringify(patch.acc || {}));
  if ('accepted' in patch) {
    const a = patch.accepted == null ? '' : n(patch.accepted);
    f.sh.getRange(f.row, c('Accepted (min)')).setValue(a);
    f.sh.getRange(f.row, c('Accepted (h:mm)')).setValue(a === '' ? '' : "'" + hm(a));
  }
  if (patch.status === 'pending') f.sh.getRange(f.row, c('Synced')).setValue('');
  if ('at' in patch) f.sh.getRange(f.row, c('Reviewed at')).setValue(patch.at ? "'" + patch.at : '');
  return { ok: true };
}

function addShots(id, shots) {
  const f = findRow(id); if (!f) return { ok: false, error: 'not found' };
  const col = COLS.indexOf('Screenshot IDs') + 1;
  const cur = String(f.sh.getRange(f.row, col).getValue() || '').split(',').filter(String);
  const all = cur.concat(saveShots(id, shots));
  f.sh.getRange(f.row, col).setValue(all.join(','));
  return { ok: true, shotIds: all };
}

function saveShots(id, shots) {
  if (!shots || !shots.length) return [];
  const it = DriveApp.getFoldersByName(CFG.SHOTS_FOLDER);
  const folder = it.hasNext() ? it.next() : DriveApp.createFolder(CFG.SHOTS_FOLDER);
  return shots.slice(0, 12).map(function (d, i) {
    const m = String(d).match(/^data:(image\/[\w+.-]+);base64,(.+)$/);
    if (!m) return null;
    const blob = Utilities.newBlob(Utilities.base64Decode(m[2]), m[1], id + '-' + (i + 1) + '.jpg');
    return folder.createFile(blob).getId();
  }).filter(String);
}

function listReports() {
  const sh = reportsSheet();
  if (sh.getLastRow() < 2) return [];
  const rows = sh.getRange(2, 1, sh.getLastRow() - 1, COLS.length).getDisplayValues();
  const since = Date.now() - CFG.LOOKBACK_DAYS * 864e5;
  const num = v => (v === '' ? null : Number(v));
  return rows.filter(r => r[0]).map(r => ({
    id: r[0], submittedAt: r[1], source: r[2], name: r[3], designation: r[4], date: r[5],
    claimed: num(r[6]) || 0, phone: num(r[7]) || 0, meeting: num(r[8]) || 0, zoom: num(r[9]) || 0, personal: num(r[10]) || 0, whatsapp: num(r[11]) || 0,
    note: r[12], zoomLinks: r[13], shotIds: r[14] ? r[14].split(',').filter(String) : [], raw: r[15],
    state: { status: r[16] || 'pending', waVerified: num(r[17]), acc: r[18] ? JSON.parse(r[18]) : undefined, accepted: num(r[19]), at: r[21] || null }
  })).filter(r => !r.submittedAt || new Date(r.submittedAt).getTime() >= since);
}

/* ---------------- Cross-check data from HR's sheets ---------------- */
function sheetData() {
  const cache = CacheService.getScriptCache();
  const hit = cache.get('sheetData');
  if (hit) return JSON.parse(hit);
  const since = new Date(Date.now() - CFG.LOOKBACK_DAYS * 864e5);
  const key = s => String(s || '').trim().toLowerCase().split(/\s+/)[0];
  const toMin = s => { const m = String(s || '').match(/^(\d+):(\d{1,2})/); return m ? (+m[1]) * 60 + (+m[2]) : null; };
  const dmy = s => { const m = String(s || '').match(/(\d{1,2})\/(\d{1,2})\/(\d{4})/); return m ? ('0' + m[1]).slice(-2) + '/' + ('0' + m[2]).slice(-2) + '/' + m[3] : null; };
  const asDate = s => { const p = s.split('/'); return new Date(+p[2], +p[1] - 1, +p[0]); };

  // Discipline sheet: every "FLEXI DISCIPLINE <dates>" tab with date columns in the look-back window
  const discipline = {}; let rosterTab = null, rosterLatest = 0;
  SpreadsheetApp.openById(CFG.DISCIPLINE_ID).getSheets().forEach(function (sh) {
    if (!/^\s*FLEXI DISCIPLINE\s+\d/i.test(sh.getName())) return;
    const v = sh.getDataRange().getDisplayValues(); if (!v.length) return;
    const head = v[0], cols = [];
    head.forEach((h, i) => { const d = dmy(h); if (d && asDate(d) >= since) cols.push([i, d]); });
    if (!cols.length) return;
    const latest = Math.max.apply(null, cols.map(c => asDate(c[1]).getTime()));
    if (latest > rosterLatest) { rosterLatest = latest; rosterTab = v; }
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
    discipline: discipline, zoomReport: zoomReport, zoomSince: Utilities.formatDate(since, 'Asia/Kolkata', 'dd/MM/yyyy'), personal: personal, seedReports: [] };
  try { cache.put('sheetData', JSON.stringify(data), 600); } catch (e) { /* too big to cache — fine */ }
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

/** Run once from the editor to create the sheet tab and grant permissions. */
function setup() {
  reportsSheet();
  sheetData();
  if (!PropertiesService.getScriptProperties().getProperty('HR_PIN')) {
    PropertiesService.getScriptProperties().setProperty('HR_PIN', String(Math.floor(1000 + Math.random() * 9000)));
  }
  Logger.log('HR PIN: ' + PropertiesService.getScriptProperties().getProperty('HR_PIN'));
}
