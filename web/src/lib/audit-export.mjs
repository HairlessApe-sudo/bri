// Platform audit history as CSV. Built only from events the BRI API returned to a platform administrator;
// the API never returns credentials, tokens, setup links or message contents, and neither does this file.

export const EXPORT_LIMIT = 10_000;

export const COLUMNS = [
  'Date and time (Amsterdam)', 'Date and time (UTC)', 'Customer', 'Event', 'Administrator', 'Administrator email', 'Performed by', 'Outcome',
];

const amsterdam = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Amsterdam', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });

/** "2026-12-16 15:03:05 +01:00": one fixed, sortable format with its UTC offset, for every row. */
export function amsterdamTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const p = Object.fromEntries(amsterdam.formatToParts(date).map((part) => [part.type, part.value]));
  const wall = Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute, +p.second);
  const minutes = Math.round((wall - Math.floor(date.getTime() / 1000) * 1000) / 60000);
  const sign = minutes < 0 ? '-' : '+';
  const offset = `${sign}${String(Math.floor(Math.abs(minutes) / 60)).padStart(2, '0')}:${String(Math.abs(minutes) % 60).padStart(2, '0')}`;
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second} ${offset}`;
}

export function utcTime(iso) {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '' : date.toISOString().replace(/\.\d{3}Z$/, 'Z');
}

/**
 * One CSV field. Spreadsheet formula injection: a value starting with = + - @, a tab or a carriage return is
 * prefixed with an apostrophe so spreadsheets show it as text. Every field is quoted; quotes are doubled.
 */
export function csvField(value) {
  let text = value === null || value === undefined ? '' : String(value);
  text = text.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '');
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function auditRow(event, outcomeLabel) {
  return [
    amsterdamTime(event.at), utcTime(event.at), event.customer?.name ?? '', event.label ?? '',
    event.administrator ? (event.administrator.name ?? '') : '', event.administrator ? (event.administrator.email ?? '') : '',
    event.actorRole === 'platform administrator' ? 'Platform administrator' : 'Customer administrator',
    outcomeLabel(event.outcome, event.type),
  ];
}

/** UTF-8 with a byte-order mark (so spreadsheet programs read accents correctly) and CRLF line ends. */
export function auditCsv(events, outcomeLabel) {
  const lines = [COLUMNS, ...events.map((event) => auditRow(event, outcomeLabel))].map((row) => row.map(csvField).join(','));
  return '﻿' + lines.join('\r\n') + '\r\n';
}

export function exportFileName(now = new Date(), scope = 'filtered') {
  const stamp = amsterdamTime(now.toISOString()).slice(0, 16).replace(/[-: ]/g, '');  // YYYYMMDDHHMM
  return `bri-audit-${scope === 'range' ? 'period' : 'filtered'}-${stamp.slice(0, 8)}-${stamp.slice(8)}.csv`;
}
