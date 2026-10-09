# -*- coding: utf-8 -*-
"""B43 — trang xem graph (app.dw.xem_graph), Python thuan: du lieu gia, khong DB / MES / node.js.

  X1 SQL hang: chi cot cho phep, khong cot FORBIDDEN_COLUMNS, khong lenh ghi, ten chi cho LOAI_CO_TEN; doc_db di
     qua tien to chi doc.
  X2 du lieu ca nhan: loai khong trong LOAI_CO_TEN (nhan vien / nguoi truc / loai la) -> khong xuat ten, chi ma / id.
  X3 dung_du_lieu: id trung hai nha may tach rieng, nha may la -> loi, canh khu trung, nut chi co trong canh.
  X4 lan() (ban tham chieu cua JS): chuoi, vong, hub (hien nhung khong lan, nut dau luon lan), nut khong canh,
     so buoc 0 / 5 / am / chuoi / bool -> ValueError, ket qua mau.
  X5 HTML: ten tiem (</script>, <!--, <img onerror>, tab, xuong dong, nhay kep, emoji, NUL, surrogate le, http://)
     -> JSON doc lai dung nguyen van, khong tham chieu ngoai, JS khong innerHTML / eval.
  X6 chat luong B42: jsonl thieu / hong / sai dang / NaN -> "khong co so do"; lay ban moi nhat theo run.
  X7 main: --buoc-toi-da chan, graph rong, loi DB -> ma 1 va file cu giu nguyen, khong de tep tam.
Thu muc tam bang tempfile.mkdtemp, xoa qua chinh bien do. Chay: python tests/test_xem_graph.py (tu Backend).
"""
import contextlib
import io
import json
import logging
import os
import re
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import hoi_sau  # noqa: E402
from app.dw import xem_graph as xg  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    print(("DAT  " if cond else "SAI  ") + name)
    if not cond:
        fails += 1


def raises(fn, exc):
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def json_nhung(page):
    m = re.search(r'<script type="application/json" id="du-lieu">(.*?)</script>', page, re.S)
    return json.loads(m.group(1)) if m else None


# ----------------------------------------------------------------------------- X1 SQL
for nm_, s in (("sql_nut", xg.sql_nut()), ("sql_canh", xg.sql_canh())):
    low = s.lower()
    check("X1 %s khong co cot cam" % nm_, not any(re.search(r"\b%s\b" % re.escape(c), low) for c in bc.FORBIDDEN_COLUMNS))
    check("X1 %s khong co lenh ghi / ;" % nm_,
          not re.search(r"\b(insert|update|delete|drop|create|alter|truncate|grant|copy)\b", low) and ";" not in s)
idents = set(re.findall(r"\b[a-z_]+\b", xg.sql_nut().split(" FROM ")[0].replace("json_build_array", "")))
check("X1 sql_nut chi doc cot kg_node cho phep",
      idents <= {"select", "coalesce", "json_agg", "factory", "node_type", "node_id", "code", "case", "when", "in",
                 "then", "name", "end", "order", "by"} | set(xg.LOAI_CO_TEN))
cot_canh = {"factory", "src_type", "src_id", "rel", "dst_type", "dst_id", "n_rows", "first_date", "last_date"}
inner = xg.sql_canh().split("(SELECT ", 1)[1].split(" FROM ")[0]
check("X1 sql_canh chi doc cot kg_edge cho phep",
      set(re.findall(r"\b[a-z_]+\b", inner)) <= cot_canh | {"sum", "min", "max", "as", "n", "f", "l"})
ten_sql = re.search(r"node_type IN \(([^)]*)\)", xg.sql_nut()).group(1)
check("X1 sql_nut chi lay ten cho LOAI_CO_TEN", sorted(re.findall(r"'([^']*)'", ten_sql)) == sorted(xg.LOAI_CO_TEN))
check("X1 READ_ONLY dat ca default_transaction_read_only lan transaction_read_only",
      "default_transaction_read_only = on" in xg.READ_ONLY and "SET transaction_read_only = on" in xg.READ_ONLY)
goi = []
_old = bc._psql
try:
    bc._psql = lambda s, db: goi.append((s, db)) or ["[]"]
    xg.doc_db()
finally:
    bc._psql = _old
check("X1 doc_db goi sun_core voi tien to chi doc",
      len(goi) == 2 and all(s.startswith(xg.READ_ONLY) and db == bc.SUN_CORE_DB for s, db in goi))

# ----------------------------------------------------------------------------- X2 du lieu ca nhan
check("X2 LOAI_CO_TEN nam trong KG_NODE_TYPES", set(xg.LOAI_CO_TEN) <= set(bc.KG_NODE_TYPES))
check("X2 LOAI_CO_TEN khong co loai nguoi",
      not any(re.search(r"nguoi|nhan_vien|worker|employee|user|operator|staff|person", t) for t in xg.LOAI_CO_TEN))
d = xg.dung_du_lieu([["FAC01", "nhan_vien", 7, "NV007", "Nguyen Van A"],
                     ["FAC01", "nguoi_truc", 8, "NT8", "Tran Thi B"],
                     ["FAC01", "worker", 9, None, "Le C"],
                     ["FAC01", "line", 1, "MO01", "Line MO01"]], [])
ns = {(d["loai"][x[0]], x[1]): x for x in d["nm"]["FAC01"]["n"]}
check("X2 loai nguoi khong xuat ten, giu ma / id",
      ns[("nhan_vien", 7)][2:] == ["NV007", None] and ns[("nguoi_truc", 8)][3] is None and ns[("worker", 9)][3] is None)
check("X2 loai co ten van giu ten", ns[("line", 1)][3] == "Line MO01")
page = xg.dung_html(d, None)
check("X2 HTML khong chua ten nguoi", all(x not in page for x in ("Nguyen Van A", "Tran Thi B", "Le C")))

# ----------------------------------------------------------------------------- X3 dung_du_lieu
nut = [["FAC01", "line", 1, "MO01", "L1"], ["DJVN1", "line", 1, "PR01", "L1 DJ"],
       ["FAC01", "process", 10, "P10", "proc"], ["DJVN1", "process", 10, "Q10", "proc dj"],
       ["FAC01", "line", 1, "ZZ", "trung"]]
canh = [["FAC01", "line", 1, "chua", "process", 10, 3, "2026-01-02", "2026-02-01"],
        ["FAC01", "line", 1, "chua", "process", 10, 2, None, "2026-03-01"],
        ["DJVN1", "line", 1, "chua", "process", 10, 5, None, None],
        ["DJVN1", "process", 10, "may_dung", "equipment", 99, 1, "2026-01-01", None]]
d = xg.dung_du_lieu(nut, canh)
f, j = d["nm"]["FAC01"], d["nm"]["DJVN1"]
check("X3 id trung hai nha may tach rieng", len(f["n"]) == 2 and len(j["n"]) == 3)
check("X3 nut trung (loai, id) giu ban dau", f["n"][0][2] == "MO01")
check("X3 canh khu trung: cong n, min dau, max cuoi",
      len(f["e"]) == 1 and f["e"][0][3:] == [5, "2026-01-02", "2026-03-01"])
check("X3 canh DJVN1 khong nhay sang FAC01", len(j["e"]) == 2 and j["n"][j["e"][0][2]][2] == "Q10")
check("X3 nut chi co trong canh them voi ma / ten rong",
      [d["loai"][j["n"][2][0]], j["n"][2][1], j["n"][2][2], j["n"][2][3]] == ["equipment", 99, None, None])
check("X3 nha may la -> loi", raises(lambda: xg.dung_du_lieu([["FAC02", "line", 1, "a", "b"]], []), xg.XemGraphError))
check("X3 nha may la o canh -> loi",
      raises(lambda: xg.dung_du_lieu([], [["fac01", "line", 1, "chua", "process", 2, 1, None, None]]),
             xg.XemGraphError))
check("X3 nha may None -> loi", raises(lambda: xg.dung_du_lieu([[None, "line", 1, "a", "b"]], []), xg.XemGraphError))
check("X3 dong hong / id NULL bo qua",
      xg.dung_du_lieu([["FAC01", "line", None, "a", "b"], "rac", ["FAC01"]], [["FAC01", "line", None]])["nm"] == {})
e0 = xg.dung_du_lieu([], [])
check("X3 graph rong", e0["nm"] == {} and "Graph rỗng" in xg.dung_html(e0, None))
check("X3 graph rong: JSON nhung doc duoc", json_nhung(xg.dung_html(e0, None))["nm"] == {})

# ----------------------------------------------------------------------------- X4 lan()
# 0 process(dau) - 1 line(hub) - 2 process - 3 work_station ; 0 - 4 symptom - 5 equipment - 0 (vong) ; 6 le loi
N = [["process", 0], ["line", 1], ["process", 2], ["work_station", 3], ["symptom", 4], ["equipment", 5],
     ["po", 6]]
E = [[0, "chua", 1], [1, "chua", 2], [2, "chua", 3], [0, "x", 4], [4, "x", 5], [5, "x", 0]]
STOP = set(hoi_sau.STOP_TYPES_MAC_DINH)
check("X4 hub hien nhung khong lan", xg.lan(N, E, 0, 4, STOP) == {0: 0, 1: 1, 4: 1, 5: 1})
check("X4 khong chan hub thi di qua line", xg.lan(N, E, 0, 4, set()) == {0: 0, 1: 1, 4: 1, 5: 1, 2: 2, 3: 3})
check("X4 nut dau la hub van lan", xg.lan(N, E, 1, 1, STOP) == {1: 0, 0: 1, 2: 1})
check("X4 hai chieu (canh vao)", xg.lan(N, E, 3, 1, STOP) == {3: 0, 2: 1})
check("X4 nut khong canh", xg.lan(N, E, 6, 4, STOP) == {6: 0})
check("X4 vong khong lap vo han / buoc ngan nhat", xg.lan(N, E, 4, 2, STOP) == {4: 0, 0: 1, 5: 1, 1: 2})
for bad in (0, 5, -1, "2", True, 2.0, None):
    check("X4 so buoc %r -> ValueError" % (bad,), raises(lambda: xg.lan(N, E, 0, bad, STOP), ValueError))
check("X4 nut dau ngoai pham vi -> ValueError", raises(lambda: xg.lan(N, E, 7, 1, STOP), ValueError))
check("X4 STOP trong HTML = STOP_TYPES_MAC_DINH",
      json_nhung(xg.dung_html(d, None))["stop"] == list(hoi_sau.STOP_TYPES_MAC_DINH))
check("X4 JS cung luat chan hub (nut dau luon lan)", "if (u !== start && STOP.has(D.loai[d.n[u][0]])) continue;" in xg.JS)
# Mau tren du lieu that da dung: lan tren cau truc dung_du_lieu (loai la so -> stop doi sang chi so loai)
dd = xg.dung_du_lieu(nut, canh)["nm"]["DJVN1"]
loai = xg.dung_du_lieu(nut, canh)["loai"]
stop_i = {loai.index(t) for t in STOP if t in loai}
check("X4 mau: tu process DJVN1 1 buoc", xg.lan(dd["n"], dd["e"], 1, 1, stop_i) == {1: 0, 0: 1, 2: 1})

# ----------------------------------------------------------------------------- X5 HTML / tiem
ac = [
    "</script><script>alert(1)</script>", "<!-- x", "<img src=x onerror=alert(1)>", "a\tb", "dong1\ndong2",
    'nhay "kep"', "emoji \U0001F600 Hàn 한국", "nul\x00x", "le \ud800", "http://evil.example/x.js", "", None,
    "\xa0 NBSP ​", "</SCRIPT >", "]]>&amp;",
]
nut_ac = [["FAC01", "material", i + 1, ("M%d" % i) if i % 2 else s, s] for i, s in enumerate(ac)]
q_ac = {"nut": {"FAC01": {"material": 3}}, "trung_tam": [["FAC01", "material", 1, 9, "<img src=x onerror=1>"]]}
dl = xg.dung_du_lieu(nut_ac, [["FAC01", "material", 1, "bom_con", "material", 2, 1, None, None]])
page = xg.dung_html(dl, ("2026-10-08T18:30:01", q_ac), 4, "luc </script>")
back = json_nhung(page)
check("X5 JSON nhung doc lai dung nguyen van", back is not None and back["nm"] == json.loads(json.dumps(dl["nm"])))
check("X5 ten tiem con nguyen sau doc lai", [x[3] for x in back["nm"]["FAC01"]["n"]] == ac)
check("X5 chi 2 the </script> (dung hai the cua trang)", page.lower().count("</script") == 2)
check("X5 chi 2 the <script", page.lower().count("<script") == 2)
check("X5 khong co <!--", "<!--" not in page)
check("X5 khong co <img nao (trung_tam / sinh_luc da escape)", "<img" not in page.lower())
check("X5 khong tham chieu ngoai",
      not re.search(r"https?://|<link|@import|url\(|\bsrc\s*=\s*[\"']|\bhref\s*=", page, re.I))
check("X5 file khong co byte NUL / surrogate", "\x00" not in page and "\ud800" not in page)
page.encode("utf-8")
check("X5 ma hoa UTF-8 duoc", True)
js_sach = all(x not in page for x in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                                       "new Function", "setTimeout(\"", "setInterval("))
check("X5 JS khong innerHTML / eval", js_sach and "textContent" in xg.JS and "createElement" in xg.JS)
check("X5 esc: ky tu dieu khien / surrogate thanh U+FFFD, giu tab / xuong dong",
      xg.esc("a\x00b\ud800\tc\n") == "a�b�\tc\n")
nan_d = xg.dung_du_lieu([], [["FAC01", "line", 1, "chua", "process", 2, float("nan"), None, None]])
check("X5 n_rows NaN -> loi ro, khong ghi NaN vao JSON", raises(lambda: xg.dung_html(nan_d, None), ValueError))
for bad in (0, 5, -1, "4", True):
    check("X5 dung_html buoc_toi_da %r -> loi" % (bad,), raises(lambda: xg.dung_html(dl, None, bad), xg.XemGraphError))
check("X5 buoc_toi_da nhung vao JSON", json_nhung(xg.dung_html(dl, None, 3))["buoc_toi_da"] == 3)
check("X5 JS chan so buoc khong phai so nguyen 1..max", "/^[0-9]+$/" in xg.JS and "n > D.buoc_toi_da" in xg.JS)

# ----------------------------------------------------------------------------- X6 chat luong B42
t = tempfile.mkdtemp(prefix="test_xem_graph_")
try:
    check("X6 thu muc khong co -> None", xg.doc_chat_luong(os.path.join(t, "khong_co")) is None)
    check("X6 thu muc rong -> None", xg.doc_chat_luong(t) is None)
    check("X6 None -> 'Không có số đo'", "Không có số đo" in xg.html_chat_luong(None))
    q1 = {"nut": {"FAC01": {"line": 1}}, "canh": {"FAC01": {"chua": [2, 1]}}}
    q2 = {"nut": {"FAC01": {"line": 2}}, "bom": {"FAC01": [4, 1]}}
    with open(os.path.join(t, "2026-10-09.jsonl"), "w", encoding="utf-8") as fh:
        fh.write("hong {\n")
        fh.write(json.dumps({"run": "2026-10-07T18:30", "kg_quality": q1}) + "\n")
        fh.write(json.dumps({"run": "2026-10-09T18:30", "kg_quality": {"nut": [1]}}) + "\n")  # sai dang
        fh.write('{"run": "2026-10-09T19:00", "kg_quality": {"nut": {"FAC01": {"line": NaN}}}}\n')
        fh.write(json.dumps({"run": "2026-10-09T20:00", "kg_quality": "rac"}) + "\n")
    with open(os.path.join(t, "2026-10-01.jsonl"), "w", encoding="utf-8") as fh:
        # ten file cu hon nhung run moi hon -> van la ban moi nhat (chon theo run, khong theo ten file)
        fh.write(json.dumps({"run": "2026-10-08T18:30", "kg_quality": q2}) + "\n")
    os.mkdir(os.path.join(t, "thu_muc.jsonl"))
    cl = xg.doc_chat_luong(t)
    check("X6 moi nhat theo run, bo dong hong / sai dang / NaN", cl == ("2026-10-08T18:30", q2))
    hc = xg.html_chat_luong(cl)
    check("X6 bang chat luong co so do", "2026-10-08T18:30" in hc and "25.0%" in hc)
    t2 = os.path.join(t, "chi_hong")
    os.mkdir(t2)
    with open(os.path.join(t2, "2026-10-09.jsonl"), "w", encoding="utf-8") as fh:
        fh.write("{khong phai json\n" + json.dumps({"run": "x", "kg_quality": {"canh": {"FAC01": {"a": [1]}}}}) + "\n")
    check("X6 jsonl chi co dong hong / sai dang -> None", xg.doc_chat_luong(t2) is None)

    # ------------------------------------------------------------------------- X7 main
    ra = os.path.join(t, "ra", "xem.html")
    rows = {"n": ['[["FAC01", "line", 1, "MO01", "a\\nb"],', ' ["DJVN1", "line", 1, "PR01", null]]'],
            "e": ['[["FAC01", "line", 1, "chua", "process", 2, 3, "2026-01-01", null]]']}

    def run_ok(sql):
        return rows["n"] if "kg_node" in sql else rows["e"]

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = xg.main(["--ra", ra, "--log-dir", t], run=run_ok)
    check("X7 main ghi file, ma 0", rc == 0 and os.path.isfile(ra) and "KET QUA: ghi" in buf.getvalue())
    with open(ra, encoding="utf-8") as fh:
        p1 = fh.read()
    back = json_nhung(p1)
    check("X7 json_agg nhieu dong doc lai dung, xuong dong trong ten giu nguyen",
          back["nm"]["FAC01"]["n"][0][3] == "a\nb" and len(back["nm"]["FAC01"]["n"]) == 2)
    check("X7 co so do B42 tu --log-dir", "2026-10-08T18:30" in p1)

    def run_hong(sql):
        raise bc.CoreError("view core.kg_node khong ton tai")

    with contextlib.redirect_stdout(io.StringIO()) as b2:
        rc = xg.main(["--ra", ra, "--log-dir", t], run=run_hong)
    with open(ra, encoding="utf-8") as fh:
        check("X7 loi DB -> ma 1, file cu giu nguyen", rc == 1 and fh.read() == p1 and "HONG" in b2.getvalue())
    with contextlib.redirect_stdout(io.StringIO()):
        rc = xg.main(["--ra", ra, "--log-dir", t], run=lambda s: ['{"khong": "mang"}'])
    check("X7 SQL tra khong phai mang -> ma 1", rc == 1)
    with contextlib.redirect_stdout(io.StringIO()):
        rc = xg.main(["--ra", ra, "--log-dir", t], run=lambda s: ["[1, 2"])
    check("X7 JSON hong -> ma 1", rc == 1)
    with contextlib.redirect_stdout(io.StringIO()):
        rc = xg.main(["--ra", ra, "--log-dir", os.path.join(t, "khong_co")], run=lambda s: [])
    with open(ra, encoding="utf-8") as fh:
        p3 = fh.read()
    check("X7 graph rong + khong log -> van ghi, 'Không có số đo'", rc == 0 and "Graph rỗng" in p3
          and "Không có số đo" in p3)
    check("X7 khong de tep tam", not [x for x in os.listdir(os.path.dirname(ra)) if x.endswith(".tmp")])
    for bad in ("0", "5", "-1", "abc", "2.5", ""):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                xg.main(["--ra", ra, "--buoc-toi-da", bad], run=run_ok)
                ok = False
            except SystemExit as ex:
                ok = ex.code == 2
        check("X7 --buoc-toi-da %r -> argparse tu choi" % bad, ok)
finally:
    shutil.rmtree(t)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
