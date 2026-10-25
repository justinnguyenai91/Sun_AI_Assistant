// B109: tieu de cot bang lay tu backend TRUOC (planner_result.column_labels = columns.nhan cua Backend/app/columns.py,
// theo ngon ngu cua luot). Bang nhan FE (columnI18n: KEY_TO_TERM + terms.*.json) chi la duong lui cho khoa backend
// khong gui nhan. Module thuan (khong import JSON) de chay duoc bang `node --test` (columnTitle.test.mjs).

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
