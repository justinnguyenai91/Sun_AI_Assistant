// Frontend/src/utils/feedback.js
// B59 — phieu danh gia 👍/👎 cho tung cau tra loi (POST /feedback co san, B56a).
// Logic thuan, khong import JSON/i18n/bien Vite -> chay duoc bang `node --test` khong can build.

// H14 (chu SP 06/10): chi chu SP test FE 18081 -> mac dinh la chu SP, khong hoi, khong sinh ma an danh.
// Day la CHO DUY NHAT dat gia tri mac dinh; nguoi test khac ghi de bang localStorage "SUN_USER_ID".
export const DEFAULT_USER_ID = "chu-sp";
export const USER_ID_KEY = "SUN_USER_ID";
// Khop gioi han backend (history.py: user_id 100, request_id 40, ly_do 500 ky tu sau strip)
export const USER_ID_MAX = 100;
export const REQUEST_ID_MAX = 40;
export const LY_DO_MAX = 500;
export const FEEDBACK_TIMEOUT_MS = 15000;

// Ky tu dieu khien (C0, DEL, C1): backend tu choi NUL, Postgres/khoa Redis khong dung chuoi la lam danh tinh
const _CTRL_RX = /[\u0000-\u001f\u007f-\u009f]/;

// Dem theo diem ma (code point) nhu len() cua Python: emoji = 1 ky tu, khong phai 2 don vi UTF-16
export function countChars(s) {
  return [...String(s ?? "")].length;
}

// Cat ban nhap ve toi da 500 ky tu khi go/dan; khong cat giua cap surrogate cua emoji
export function clampLyDo(s) {
  const arr = [...String(s ?? "")];
  return arr.length > LY_DO_MAX ? arr.slice(0, LY_DO_MAX).join("") : arr.join("");
}

// Ly do sau khi cat khoang trang; rong -> null (backend cung luu NULL)
export function normalizeLyDo(s) {
  if (s === null || s === undefined) return null;
  const v = String(s).trim();
  return v ? v : null;
}

/**
 * userId gui kem /analyze (context.userId) VA /feedback — phai trung nhau, khong thi /feedback luon 404.
 * localStorage hong / bi chan / gia tri rong / qua dai / co ky tu dieu khien -> mac dinh, khong nem loi.
 */
export function getUserId(storage) {
  let v = null;
  try {
    v = storage && typeof storage.getItem === "function" ? storage.getItem(USER_ID_KEY) : null;
  } catch {
    v = null; // Safari che do rieng tu / storage bi chan
  }
  if (typeof v !== "string") return DEFAULT_USER_ID;
  const s = v.trim();
  if (!s || s.length > USER_ID_MAX || _CTRL_RX.test(s)) return DEFAULT_USER_ID;
  return s;
}

// request_id hop le de gan nut: chuoi khong rong, khong qua 40 ky tu (qua dai backend 422 -> nut vo dung)
export function validRequestId(rid) {
  if (typeof rid !== "string") return null;
  const s = rid.trim();
  if (!s || s.length > REQUEST_ID_MAX || _CTRL_RX.test(s)) return null;
  return s;
}

/**
 * Body POST /feedback. 👍 KHONG gui ly_do: doi 👎 -> 👍 thi ly do cu bi xoa (upsert ghi NULL, tai lieu muc 6c).
 * Tra { ok: true, body } hoac { ok: false, reason } — loi dau vao thi khong goi mang.
 */
export function buildFeedbackBody({ userId, requestId, vote, lyDo } = {}) {
  const rid = validRequestId(requestId);
  if (!rid) return { ok: false, reason: "bad_request_id" };
  if (vote !== "up" && vote !== "down") return { ok: false, reason: "bad_vote" };
  const uid = typeof userId === "string" ? userId.trim() : "";
  if (!uid || uid.length > USER_ID_MAX) return { ok: false, reason: "bad_user_id" };
  const body = { user_id: uid, request_id: rid, vote };
  if (vote === "down") {
    const ld = normalizeLyDo(lyDo);
    if (ld !== null) {
      if (countChars(ld) > LY_DO_MAX) return { ok: false, reason: "too_long" };
      body.ly_do = ld;
    }
  }
  return { ok: true, body };
}

/**
 * Gui mot phieu. KHONG tu gui lai khi loi (khong chac phieu da ghi hay chua -> de nguoi dung bam lai).
 * Ket qua: { status: "ok" | "hidden" | "error", code, lyDo }
 *  - ok: 2xx; lyDo = ly do da gui (null neu khong co) de luu vao message.feedback
 *  - hidden: 404 — cau tra loi khong thuoc userId nay (phien cu chua gan userId) -> an nut tin do
 *  - error: 4xx khac / 5xx / mat mang / qua gio / dau vao sai
 */
export async function sendFeedback(fetchImpl, baseUrl, apiKey, args, opts = {}) {
  const built = buildFeedbackBody(args || {});
  if (!built.ok) return { status: "error", code: built.reason, lyDo: null };
  if (typeof fetchImpl !== "function") return { status: "error", code: "no_fetch", lyDo: null };
  const timeoutMs = Number.isFinite(opts.timeoutMs) && opts.timeoutMs > 0 ? opts.timeoutMs : FEEDBACK_TIMEOUT_MS;
  const ctrl = typeof AbortController === "function" ? new AbortController() : null;
  let timer = null;
  const headers = { "Content-Type": "application/json" };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  try {
    const call = fetchImpl(`${baseUrl || ""}/feedback`, {
      method: "POST",
      headers,
      body: JSON.stringify(built.body),
      signal: ctrl ? ctrl.signal : undefined,
    });
    // Het gio tu dong: fetch gia/that khong ton trong signal van khong treo nut mai mai
    const timeout = new Promise((resolve) => {
      timer = setTimeout(() => {
        try { ctrl?.abort(); } catch { /* bo qua */ }
        resolve("__timeout__");
      }, timeoutMs);
    });
    const resp = await Promise.race([call, timeout]);
    if (resp === "__timeout__") return { status: "error", code: "timeout", lyDo: null };
    const st = Number(resp?.status);
    if (resp?.ok === true || (st >= 200 && st < 300)) {
      return { status: "ok", code: st || 200, lyDo: built.body.ly_do ?? null };
    }
    if (st === 404) return { status: "hidden", code: 404, lyDo: null };
    return { status: "error", code: Number.isFinite(st) ? st : "bad_response", lyDo: null };
  } catch (err) {
    const name = err && err.name;
    return { status: "error", code: name === "AbortError" ? "timeout" : "network", lyDo: null };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

/**
 * Gan requestId vao tin AI CUOI cua mot luot (bang/bieu do neu co, khong thi tin chu) — mot luot = mot request_id,
 * nen chi mot nhom nut. request_id thieu/rong/la -> tra nguyen mang, khong nut nao.
 */
export function attachRequestId(msgs, requestId) {
  const list = Array.isArray(msgs) ? msgs : [];
  const rid = validRequestId(requestId);
  if (!rid) return list;
  let last = -1;
  list.forEach((m, i) => {
    const s = String(m?.sender || "").toLowerCase();
    if (m && s !== "user" && s !== "human" && s !== "me") last = i;
  });
  if (last < 0) return list;
  return list.map((m, i) => (i === last ? { ...m, requestId: rid } : m));
}

// Cap nhat theo requestId (khong theo chi so: xoa tin lam lech chi so trong luc dang gui)
export function patchByRequestId(msgs, requestId, patch) {
  const list = Array.isArray(msgs) ? msgs : [];
  if (!requestId) return list;
  return list.map((m) => (m && m.requestId === requestId ? { ...m, ...patch } : m));
}

// Tin co hien nut danh gia khong: tin AI, co requestId hop le, chua bi an vi 404
export function canShowFeedback(message) {
  if (!message || typeof message !== "object") return false;
  const s = String(message.sender || "ai").toLowerCase();
  if (s === "user" || s === "human" || s === "me") return false;
  if (message.feedbackHidden) return false;
  return !!validRequestId(message.requestId);
}
