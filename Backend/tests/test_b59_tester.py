# -*- coding: utf-8 -*-
"""B59 — tester vong 1: ca co tinh lam hong them ngoai bo cua coder (tests/test_fe_feedback.py).

1. node --test tests/b59_tester_extra.test.mjs: unicode la (RTL override, zero-width, lone surrogate,
   Han/Trung/Anh), request_id trung cuc bo, gui 2 lan nhanh (2 tab/mang cham), phien cu bat thuong
   (requestId rong/null/so/mang, sender hoa/la), vote kieu la, bien gioi 500/501 voi ky tu ket hop.
2. Dot bien (B92 — tiet kiem token: dung ban chep tempfile.mkdtemp(), KHONG sua Frontend/src/utils/feedback.js
   that): chep feedback.js + feedback.test.mjs (cua coder) vao thu muc tam, sua nho logic, chay lai ca hai
   bo test (cua coder + cua tester nay) tren ban chep -> phai co it nhat 1 ca SAI (dot bien bi bat).
   Xoa thu muc tam khi xong (chi xoa duong dan do chinh test nay tao).

Chay: python tests/test_b59_tester.py (tu thu muc Backend). Khong goi mang, khong Groq/MES.
"""
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
FE = os.path.join(ROOT, "Frontend")
SRC = os.path.join(FE, "src")
FEEDBACK_JS = os.path.join(SRC, "utils", "feedback.js")
FEEDBACK_TEST_MJS = os.path.join(SRC, "utils", "feedback.test.mjs")
EXTRA_MJS = os.path.join(BACKEND, "tests", "b59_tester_extra.test.mjs")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _node_counts(path, env=None):
    """Chay `node --test <path>`, tra (returncode, {pass, fail, tests}, out)."""
    e = dict(os.environ)
    if env:
        e.update(env)
    try:
        r = subprocess.run(["node", "--test", path], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=120, env=e)
        out = r.stdout + r.stderr
        rc = r.returncode
    except subprocess.TimeoutExpired:
        out, rc = "qua 120 s", None
    so = {k: int(v) for k, v in re.findall(r"^# (pass|fail|tests) (\d+)$", out, re.M)}
    return rc, so, out


node = shutil.which("node")
check("co node trong PATH", bool(node))

# ============================================================ 1. ca co tinh lam hong (bo rieng)
if node:
    rc, so, out = _node_counts(EXTRA_MJS)
    if rc != 0 or so.get("fail", 1):
        print(out[-3000:])
    check("b59_tester_extra: ma thoat 0 (%s)" % rc, rc == 0)
    check("b59_tester_extra: 0 ca hong (%s)" % so, so.get("fail") == 0)
    check("b59_tester_extra: chay du 6 nhom (%s)" % so, so.get("tests") == 6 and so.get("pass") == 6)

# ============================================================ 2. dot bien tren ban chep mkdtemp
tmp = None
if node and os.path.isfile(FEEDBACK_JS) and os.path.isfile(FEEDBACK_TEST_MJS):
    tmp = tempfile.mkdtemp(prefix="b59_mutate_")
    try:
        goc = open(FEEDBACK_JS, encoding="utf-8").read()
        shutil.copy(FEEDBACK_TEST_MJS, os.path.join(tmp, "feedback.test.mjs"))
        # Frontend/package.json co "type": "module" -> .js duoc doc nhu ESM; ban chep dung mot minh
        # trong thu muc tam can khai lai, khong thi Node doc feedback.js nhu CommonJS va vo o "export"
        with open(os.path.join(tmp, "package.json"), "w", encoding="utf-8") as f:
            f.write('{"type": "module"}')
        tmp_fb = os.path.join(tmp, "feedback.js")
        tmp_test = os.path.join(tmp, "feedback.test.mjs")

        MUTATIONS = [
            ("404 -> 405 (an nut sai ma, hidden khong con khop)",
             'if (st === 404) return { status: "hidden", code: 404, lyDo: null };',
             'if (st === 405) return { status: "hidden", code: 404, lyDo: null };'),
            ("bo kiem qua 500 ky tu (chan ly_do qua dai)",
             "if (countChars(ld) > LY_DO_MAX) return { ok: false, reason: \"too_long\" };",
             "if (false) return { ok: false, reason: \"too_long\" };"),
            ("bo gioi han USER_ID_MAX trong getUserId",
             "if (!s || s.length > USER_ID_MAX || _CTRL_RX.test(s)) return DEFAULT_USER_ID;",
             "if (!s || _CTRL_RX.test(s)) return DEFAULT_USER_ID;"),
            ("dem ky tu theo UTF-16 .length thay vi diem ma (lech voi Python len())",
             "export function countChars(s) {\n  return [...String(s ?? \"\")].length;\n}",
             "export function countChars(s) {\n  return String(s ?? \"\").length;\n}"),
            ("khong lowercase sender -> \"AI\"/\"USER\" hoa bi coi la nguoi dung that",
             'const s = String(m?.sender || "").toLowerCase();\n    if (m && s !== "user" && s !== "human" && s !== "me") last = i;',
             'const s = String(m?.sender || "");\n    if (m && s !== "user" && s !== "human" && s !== "me") last = i;'),
        ]
        giet = 0
        for ten, cu, moi in MUTATIONS:
            if cu not in goc:
                check("dot bien [%s]: tim thay doan can sua trong feedback.js" % ten, False)
                continue
            mutated = goc.replace(cu, moi, 1)
            check("dot bien [%s]: thuc su doi noi dung" % ten, mutated != goc)
            with open(tmp_fb, "w", encoding="utf-8") as f:
                f.write(mutated)
            rc1, so1, _ = _node_counts(tmp_test)
            rc2, so2, _ = _node_counts(EXTRA_MJS, env={"B59_FEEDBACK_JS": tmp_fb})
            tong_loi = (so1.get("fail", 0) if rc1 is not None else 1) + (so2.get("fail", 0) if rc2 is not None else 1)
            bat_duoc = tong_loi > 0 or rc1 != 0 or rc2 != 0
            check("dot bien [%s]: bo test bat duoc (tong %d ca hong)" % (ten, tong_loi), bat_duoc)
            giet += 1 if bat_duoc else 0
        check("dot bien: tat ca %d dot bien bi bat (%d/%d)" % (len(MUTATIONS), giet, len(MUTATIONS)),
              giet == len(MUTATIONS))

        # Ban goc (chua sua) phai van DAT tren ca hai bo — xac nhan ham _node_counts tu no khong bao gio bao sai
        with open(tmp_fb, "w", encoding="utf-8") as f:
            f.write(goc)
        rc0a, so0a, _ = _node_counts(tmp_test)
        rc0b, so0b, _ = _node_counts(EXTRA_MJS, env={"B59_FEEDBACK_JS": tmp_fb})
        check("ban chep KHONG dot bien: ca hai bo van DAT (%s %s)" % (so0a, so0b),
              rc0a == 0 and so0a.get("fail") == 0 and rc0b == 0 and so0b.get("fail") == 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

print("%d/%d ca dung" % (n - fails, n))
print("%s — %d loi" % ("DAT" if fails == 0 else "HONG", fails))
sys.exit(1 if fails else 0)
