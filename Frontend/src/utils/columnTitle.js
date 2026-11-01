// B109: tieu de cot bang lay tu backend TRUOC (planner_result.column_labels = columns.nhan cua Backend/app/columns.py,
// theo ngon ngu cua luot). Bang nhan FE (columnI18n: KEY_TO_TERM + terms.*.json) chi la duong lui cho khoa backend
// khong gui nhan. Module thuan (khong import JSON) de chay duoc bang `node --test` (columnTitle.test.mjs).

import { DIM_KEYS } from "./aggregateRows.js";

function nhanCua(labels, key) {
  if (!labels || typeof labels !== "object" || Array.isArray(labels)) return null;
  if (!Object.prototype.hasOwnProperty.call(labels, key)) return null;
  const lb = labels[key];
  return typeof lb === "string" && lb.trim() ? lb : null;
}

/** Tieu de cot: nhan backend neu co, nguoc lai fallback(key). */
export function chooseColumnTitle(key, labels, fallback) {
  const k = String(key ?? "");
  const lb = nhanCua(labels, k);
  if (lb !== null) return lb;
  return typeof fallback === "function" ? fallback(k) : k;
}

function chuan(s) {
  return String(s ?? "").normalize("NFC").trim().replace(/\s+/g, " ").toLocaleLowerCase();
}

/** Nguoc cua nhan (nhu columns.khoa_theo_nhan): cum tu nguoi dung go == nhan cua cot (so khop sau chuan hoa)
 *  -> cac khoa mang nhan do. Khong khop -> []. */
export function keysForLabel(phrase, labels) {
  const p = chuan(phrase);
  if (!p || !labels || typeof labels !== "object" || Array.isArray(labels)) return [];
  return Object.keys(labels).filter((k) => {
    const lb = nhanCua(labels, k);
    return lb !== null && chuan(lb) === p;
  });
}

// Lowercase dimension names used by callers (App/MessageBubble) -> DIM_KEYS key.
const DIM_ALIAS = { prodstatus: "status", process: "processType", processtype: "processType" };

function dimKeyOf(dim) {
  const d = String(dim ?? "").trim();
  if (Object.prototype.hasOwnProperty.call(DIM_KEYS, d)) return d;
  const lc = d.toLowerCase();
  if (Object.prototype.hasOwnProperty.call(DIM_ALIAS, lc)) return DIM_ALIAS[lc];
  return Object.keys(DIM_KEYS).find((k) => k.toLowerCase() === lc) || null;
}

/** B109C: display name of a GROUPING dimension = backend label of the first
 *  labelled key among [dimension, ...DIM_KEYS[dimension]] (same source as
 *  column titles). No labelled key -> fallback(dim). */
export function dimTitle(dim, labels, fallback) {
  const d = String(dim ?? "").trim();
  const c = dimKeyOf(d);
  const candidates = c ? [c, ...DIM_KEYS[c]] : [d];
  for (const k of candidates) {
    const lb = nhanCua(labels, k);
    if (lb !== null) return lb;
  }
  return typeof fallback === "function" ? fallback(d) : d;
}

/** B109C: merge backend label sets, `base` (column_labels) winning over
 *  `extra` (derived_column_labels) on shared keys. Non-string/empty
 *  labels are dropped so the frontend fallback still applies to them. */
export function mergeColumnLabels(base, extra) {
  const out = {};
  for (const src of [extra, base]) {
    if (!src || typeof src !== "object" || Array.isArray(src)) continue;
    for (const [k, v] of Object.entries(src)) {
      if (typeof v === "string" && v.trim()) out[k] = v;
    }
  }
  return out;
}
