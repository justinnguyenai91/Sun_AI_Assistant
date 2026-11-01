# -*- coding: utf-8 -*-
"""B59 — nut 👍/👎 tren FE chat rieng cua Sun (Frontend/src, cong 18081) goi POST /feedback co san.

1. Logic thuan (src/utils/feedback.js) qua `node --test src/utils/feedback.test.mjs`: danh tinh mac dinh "chu-sp"
   + ghi de SUN_USER_ID, gan request_id vao tin AI CUOI cua luot, body (👍 khong ly_do, 👎 strip/500/501/emoji),
   ket qua 200/404/5xx/mang/qua gio, khong tu gui lai, cap nhat theo requestId. Khong co node -> SAI.
2. Kiem tinh ma nguon: App gui context.userId cung ham voi /feedback (khong thi /feedback luon 404), khong hoi
   nguoi dung (H14), gioi han FE khop backend (history.py), khoa i18n vi/en du, khong them goi npm.
KHONG chay npm, khong goi mang. Chay: python tests/test_fe_feedback.py (tu thu muc Backend).
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
FE = os.path.join(ROOT, "Frontend")
SRC = os.path.join(FE, "src")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def doc(*p):
    with open(os.path.join(*p), encoding="utf-8") as f:
        return f.read()


# ============================================================================ 1. node --test
node = shutil.which("node")
check("co node trong PATH (can cho node --test)", bool(node))
if node:
    try:
        r = subprocess.run([node, "--test", os.path.join("src", "utils", "feedback.test.mjs")], cwd=FE,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        r, out = None, "qua 120 s"
    so = {k: int(v) for k, v in re.findall(r"^# (pass|fail|tests) (\d+)$", out, re.M)}
    if r is None or r.returncode != 0 or so.get("fail", 1):
        print(out[-3000:])
    check("node --test ma thoat 0 (%s)" % (r.returncode if r else "qua gio"), r is not None and r.returncode == 0)
    check("node --test 0 ca hong (%s)" % so, so.get("fail") == 0)
    check("node --test chay du 9 nhom (%s)" % so, so.get("pass", 0) >= 9 and so.get("tests") == so.get("pass"))

# ============================================================================ 2. kiem tinh
FB = doc(SRC, "utils", "feedback.js")
APP = doc(SRC, "App.jsx")
CW = doc(SRC, "components", "ChatWindow.jsx")
MB = doc(SRC, "components", "MessageBubble.jsx")
HIS = doc(BACKEND, "app", "history.py")

# feedback.js thuan: khong import (JSON/i18n can bundler), khong import.meta -> node --test chay duoc
check("feedback.js khong import gi", not re.search(r"^\s*import\s", FB, re.M))
check("feedback.js khong dung import.meta", "import.meta" not in FB)

# Danh tinh H14: mot cho duy nhat, khong hoi
check("DEFAULT_USER_ID = \"chu-sp\" trong feedback.js",
      re.search(r'export const DEFAULT_USER_ID = "chu-sp";', FB) is not None)
_cho = []
for goc, _dirs, files in os.walk(SRC):
    for fn in files:
        if fn.endswith((".js", ".jsx")) and not fn.endswith(".test.mjs"):
            if re.search(r"""["']chu-sp["']""", doc(goc, fn)):
                _cho.append(fn)
check("chuoi \"chu-sp\" chi o mot cho (%s)" % _cho, _cho == ["feedback.js"])
check("khoa ghi de la SUN_USER_ID", 'export const USER_ID_KEY = "SUN_USER_ID";' in FB)
check("khong con getOrAskUserId/AskUserId (H14: khong hoi)",
      not any("AskUserId" in s for s in (FB, APP, MB, CW, doc(SRC, "i18n", "ui.vi.json"), doc(SRC, "i18n", "ui.en.json"))))
check("App khong prompt nguoi dung cho userId", len(re.findall(r"window\.prompt\(", APP)) == 1)  # chi prompt API key cu

# App: /analyze gui userId CUNG ham voi /feedback; request_id gan vao tin AI cuoi
check("App import feedback.js", re.search(r'from "\./utils/feedback\.js"', APP) is not None)
check("ctx.userId = getUserId(localStorage) trong sendToBackend",
      re.search(r"ctx\.userId = getUserId\(localStorage\);", APP) is not None)
_sb = APP[APP.find("const sendToBackend"):APP.find("body: JSON.stringify({ input: text, context: ctx })")]
check("ctx.userId dat TRUOC khi gui /analyze", "ctx.userId" in _sb)
check("assistantMsgs gan request_id qua attachRequestId(..., data?.request_id)",
      re.search(r"attachRequestId\(normalizeAnalyzeResponseToMessages\(text, data, nextLocale\), data\?\.request_id\)",
                APP) is not None)
check("onFeedback gui userId = getUserId(localStorage)",
      re.search(r"sendFeedback\(fetch, BASE_URL, apiKey, \{ userId: getUserId\(localStorage\)", APP) is not None)
check("onFeedback cap nhat theo requestId (patchByRequestId), khong theo chi so",
      APP.count("patchByRequestId(prev, requestId") == 2)
check("ChatWindow nhan va truyen onFeedback",
      "onFeedback }" in CW and re.search(r"onFeedback=\{typeof onFeedback === \"function\"", CW) is not None)
check("App truyen onFeedback cho ChatWindow", "onFeedback={onFeedback}" in APP)
check("MessageBubble chi hien nut khi !isUser && canShowFeedback",
      re.search(r"!isUser && typeof onFeedback === \"function\" && canShowFeedback\(message\)", MB) is not None)
check("MessageBubble khoa nut khi dang gui (disabled={busy})", MB.count("disabled={busy}") >= 4)
check("MessageBubble dem x/500 bang countChars + LY_DO_MAX", "{countChars(draft)}/{LY_DO_MAX}" in MB)
check("MessageBubble khong tu gui lai (khong setTimeout/setInterval/vong lap gui)",
      not re.search(r"setTimeout|setInterval|while\s*\(", MB[MB.find("function FeedbackBar"):MB.find("export default")]))

# Gioi han FE khop backend
_m = re.search(r"^_LY_DO_MAX = (\d+)$", HIS, re.M)
check("backend _LY_DO_MAX = LY_DO_MAX cua FE (500)", _m is not None and _m.group(1) == "500"
      and "export const LY_DO_MAX = 500;" in FB)
_u = re.search(r'_chuoi\(payload, "user_id", (\d+), True\)', HIS)
check("backend user_id max = USER_ID_MAX FE (100)", _u is not None and "export const USER_ID_MAX = %s;" % _u.group(1) in FB)
_r = re.search(r'_chuoi\(payload, "request_id", (\d+), True\)', HIS)
check("backend request_id max = REQUEST_ID_MAX FE (40)",
      _r is not None and "export const REQUEST_ID_MAX = %s;" % _r.group(1) in FB)
check("backend con route POST /feedback", '@router.post("/feedback")' in HIS)
check("FE goi duong dan /feedback (tuong doi khi baseUrl rong)", "`${baseUrl || \"\"}/feedback`" in FB)

# i18n: vi/en du khoa, khong rong; ko dung en (utils/i18n.js)
KHOA = ("feedbackUp", "feedbackDown", "feedbackReasonPlaceholder", "feedbackSend", "feedbackCancel",
        "feedbackSaved", "feedbackError")
# B109C: ui.ko.json now exists (D3), so ko feedback keys are checked too.
for lg in ("vi", "en", "ko"):
    d = json.loads(doc(SRC, "i18n", "ui.%s.json" % lg))
    thieu = [k for k in KHOA if not isinstance(d.get(k), str) or not d[k].strip()]
    check("ui.%s.json du khoa feedback (thieu: %s)" % (lg, thieu), not thieu)
check("placeholder vi dung chu ke hoach", json.loads(doc(SRC, "i18n", "ui.vi.json")).get("feedbackReasonPlaceholder")
      == "Sai ở đâu? (không bắt buộc)")
_khoa_mb = set(re.findall(r't\("ui\.(feedback\w+)"', MB))
check("MessageBubble chi dung khoa da khai bao (%s)" % sorted(_khoa_mb - set(KHOA)), _khoa_mb and _khoa_mb <= set(KHOA))
# B109C: ko no longer falls back to en as a whole locale (ui.ko.json added
# for D3). normalizeLocale returns "ko" for ko, and t() falls back to en
# only per missing key (dict?.[k] ?? fallbackDict?.[k] ?? k).
check("i18n.js: ko uses ko bundle", re.search(r'if \(lc\.startsWith\("ko"\)\) return "ko";',
                                              doc(SRC, "utils", "i18n.js")) is not None)
check("i18n.js: missing ko key falls back to en", re.search(r"dict\?\.\[k\] \?\? fallbackDict\?\.\[k\]",
                                                             doc(SRC, "utils", "i18n.js")) is not None)

# Khong them goi npm
PKG = json.loads(doc(FE, "package.json"))
check("package.json dependencies khong doi (%s)" % sorted(PKG.get("dependencies", {})),
      sorted(PKG.get("dependencies", {})) == ["chart.js", "react", "react-chartjs-2", "react-dom", "react-markdown",
                                               "remark-gfm"])
check("package.json devDependencies khong them goi test",
      not any(k in PKG.get("devDependencies", {}) for k in ("vitest", "jest", "mocha", "@testing-library/react")))

# Byte dieu khien la trong file da sua (heredoc lam hong regex)
for p in (("utils", "feedback.js"), ("utils", "feedback.test.mjs"), ("App.jsx",), ("components", "MessageBubble.jsx"),
          ("components", "ChatWindow.jsx"), ("App.css",)):
    with open(os.path.join(SRC, *p), "rb") as f:
        raw = f.read()
    bad = [b for b in raw if b < 32 and b not in (9, 10, 13)]
    check("%s khong co byte dieu khien (%s)" % ("/".join(p), bad[:5]), not bad)

print("%d/%d ca dung" % (n - fails, n))
print("%s — %d loi" % ("DAT" if fails == 0 else "HONG", fails))
sys.exit(1 if fails else 0)
