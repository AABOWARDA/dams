/**
 * Review verdicts store for https://aabowarda.github.io/dams/review.html
 * Paste into Extensions > Apps Script of a Google Sheet, then Deploy > New deployment >
 * Web app, Execute as: Me, Who has access: Anyone. Put the web-app URL in data/endisi/config.json.
 *
 * POST (text/plain JSON): {site_id, run, lat, lon, verdict, note, reviewer}  -> appends one row
 * GET: returns every row as JSON, so the page can show the team's verdicts.
 */
const SHEET = 'verdicts';
const HEAD = ['time_utc', 'reviewer', 'site_id', 'run', 'lat', 'lon', 'verdict', 'note'];
const VERDICTS = ['gold', 'dam', 'road', 'urban', 'false', 'unclear', ''];

function sheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(SHEET);
  if (!sh) { sh = ss.insertSheet(SHEET); sh.appendRow(HEAD); sh.setFrozenRows(1); }
  return sh;
}

function clean_(v, n) { return String(v == null ? '' : v).replace(/[\r\n\t]+/g, ' ').slice(0, n); }

function doPost(e) {
  let d;
  try { d = JSON.parse(e.postData.contents); } catch (err) { return out_({ok: false, error: 'bad json'}); }
  if (!/^[A-Za-z0-9_\-]{3,80}$/.test(d.site_id || '')) return out_({ok: false, error: 'bad site_id'});
  if (VERDICTS.indexOf(d.verdict || '') < 0) return out_({ok: false, error: 'bad verdict'});
  const lock = LockService.getScriptLock(); lock.waitLock(10000);
  try {
    sheet_().appendRow([new Date().toISOString(), clean_(d.reviewer, 60), d.site_id, clean_(d.run, 80),
                        Number(d.lat) || '', Number(d.lon) || '', d.verdict || '', clean_(d.note, 1000)]);
  } finally { lock.releaseLock(); }
  return out_({ok: true});
}

function doGet() {
  const v = sheet_().getDataRange().getValues();
  const rows = v.slice(1).map(r => Object.fromEntries(HEAD.map((h, i) => [h, r[i] instanceof Date ? r[i].toISOString() : r[i]])));
  return out_({ok: true, rows: rows});
}

function out_(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
