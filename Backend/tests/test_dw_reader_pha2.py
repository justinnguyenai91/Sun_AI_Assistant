# -*- coding: utf-8 -*-
"""B10a vong 2 — ca co tinh lam hong phan vua sua (kiem thu doc lap, sun-tester).

  (s) _secrets / _scrub: DSN nhieu '@', '%40', '?sslmode', '?' / '/' / ':' trong mat khau, chuoi "p://x:y@z" giua cau
  (r) asyncpg THAT voi DSN hong / cong dong (127.0.0.1:1, khong co may chu) -> thong bao loi khong lo mat khau
  (v) _view_stock (duong API) sau khi doi: so tung byte voi ban sun/job 227f60c tren cac cau cu (khong co, chi line,
      chi NCC, tieng Anh) va ca "line va NCC" (co y doi: giu ca hai cot)
Khong goi MES / Groq / sun_dw. Chay: python tests/test_dw_reader_pha2.py (tu thu muc Backend).
"""
import asyncio
import importlib.util
import io
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app import columns  # noqa: E402
from app.adapters import dw_reader  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402

OLD_REF = "227f60c"
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


DSN_ENV = ("DW_READ_ENABLED", "DW_READ_DSN", "DW_READER_PASSWORD", "DW_READ_TIMEOUT_S")
SAVED = {k: os.environ.get(k) for k in DSN_ENV}


notes = []


def note(name, cond):
    """Ca ly thuyet (driver that khong in mat khau dang tran, xem phan [r]): chi ghi chu, khong tinh loi."""
    if not cond:
        notes.append(name)
        print("GHI CHU ", name)


def set_env(dsn, pw=""):
    os.environ["DW_READ_DSN"] = dsn
    if pw:
        os.environ["DW_READER_PASSWORD"] = pw
    else:
        os.environ.pop("DW_READER_PASSWORD", None)


def part_scrub():
    cases = [
        # (dsn, mat khau that, cac chuoi khong duoc con trong ket qua)
        ("postgresql://sun_reader:a@b@c@sun_dw:5432/sun_core", "a@b@c", ["a@b@c", "b@c"]),
        ("postgresql://sun_reader:p@ss@sun_dw:5432/sun_core?sslmode=disable", "p@ss", ["p@ss", "ss@sun"]),
        ("postgresql://sun_reader:Zq9%40xY@sun_dw:5432/sun_core", "Zq9%40xY", ["Zq9%40xY"]),
        ("postgresql://sun_reader:Kk/9j@sun_dw:5432/sun_core", "Kk/9j", ["Kk/9j"]),
        ("postgresql://sun_reader:ab:cd:ef@sun_dw:5432/sun_core", "ab:cd:ef", ["ab:cd:ef"]),
        ("postgres://sun_reader:Tt88@sun_dw/sun_core?sslmode=require&application_name=x@y", "Tt88", ["Tt88"]),
    ]
    for dsn, pw, bad in cases:
        set_env(dsn)
        secs = dw_reader._secrets()
        check("[s] _secrets(%s) chua dung mat khau %r: %r" % (dsn, pw, secs), pw in secs)
        msg = "could not connect to %s; pw=%s; done" % (dsn, pw)
        out = dw_reader._scrub(msg)
        check("[s] _scrub khong lo %r: %s" % (bad, out), not any(b in out for b in bad))
        check("[s] _scrub giu phan thong thuong ('could not connect', 'done'): %s" % out,
              "could not connect" in out and "done" in out)
    # '?' tran trong mat khau (URL sai chuan, asyncpg cung khong dung duoc) -> _secrets cat o '?'
    set_env("postgresql://sun_reader:Qw?e7r@sun_dw:5432/sun_core")
    note("[s] '?' tran trong mat khau: _secrets=%r (chi regex DSN che duoc, chuoi 'Qw?e7r' dung rieng thi lo)"
         % dw_reader._secrets(), "Qw?e7r" in dw_reader._secrets())
    # '%40' trong DSN: driver/ai do in ra dang DA GIAI MA (p@ss) -> co che duoc khong
    set_env("postgresql://sun_reader:Zq9%40xY@sun_dw:5432/sun_core")
    out = dw_reader._scrub("auth failed, password was Zq9@xY")
    note("[s] '%%40' dang giai ma 'Zq9@xY' trong thong bao cung bi che: %s" % out, "Zq9@xY" not in out)
    # chuoi "p://x:y@z" giua cau binh thuong, khong phai DSN cua ta
    set_env("postgresql://sun_reader@sun_dw:5432/sun_core", pw="Real#Pw1")
    out = dw_reader._scrub("gap loi p://x:y@z roi thu lai sau, email a@b.c")
    check("[s] 'p://x:y@z' giua cau: che y, giu phan sau: %s" % out,
          "y@z" not in out and "roi thu lai sau" in out and "a@b.c" in out)
    out = dw_reader._scrub("url p://x:y@z va q://u:v@w cung dong")
    check("[s] hai URL trong mot cau che ca hai, khong nuot chu giua: %s" % out,
          ":y@" not in out and ":v@" not in out and " va " in out and "cung dong" in out)
    out = dw_reader._scrub("host sun_dw:5432 khong tra loi (timeout 3s)")
    check("[s] chuoi khong co URL giu nguyen: %s" % out, out == "host sun_dw:5432 khong tra loi (timeout 3s)")
    # DSN khong mat khau: khong duoc them bi mat rong
    set_env("postgresql://sun_reader@sun_dw:5432/sun_core?sslmode=disable")
    check("[s] DSN khong mat khau -> _secrets rong: %r" % dw_reader._secrets(), dw_reader._secrets() == [])
    set_env("sun_dw:5432")
    check("[s] DSN khong co '://' -> khong no", dw_reader._secrets() == [])
    set_env("postgresql://sun_reader:@sun_dw:5432/sun_core")
    check("[s] mat khau rong trong DSN -> khong them '' (neu them, replace('') no tung ky tu)",
          "" not in dw_reader._secrets() and dw_reader._scrub("abc") == "abc")


def part_real_driver():
    """asyncpg that, khong co may chu: cong 1 tren 127.0.0.1 (dong) va DSN sai cu phap."""
    os.environ["DW_READ_TIMEOUT_S"] = "2"
    cases = [
        ("postgresql://sun_reader:Hid%40den9@127.0.0.1:1/sun_core", ["Hid%40den9", "Hid@den9", "den9"]),
        ("postgresql://sun_reader:Hid@den9@127.0.0.1:1/sun_core", ["Hid@den9", "den9"]),
        ("postgresql://sun_reader:Hid@den9@127.0.0.1:notaport/sun_core", ["Hid@den9", "den9"]),
        ("postgresql://sun_reader:Hid9x@127.0.0.1:1/sun_core?sslmode=bogus", ["Hid9x"]),
        ("postgresql://sun_reader:Hid9x@[::1/sun_core", ["Hid9x"]),
    ]
    for dsn, bad in cases:
        set_env(dsn)
        try:
            asyncio.run(dw_reader._run((dw_reader.SQL_CLOSED_PERIOD, ("FAC01", "2026-07"))))
            check("[r] %s phai loi" % dsn, False)
        except dw_reader.DwUnavailable as e:
            s = str(e) + repr(e)
            check("[r] %s -> %s khong lo mat khau" % (dsn, str(e)[:120]), not any(b in s for b in bad))
        except Exception as e:  # noqa: BLE001
            check("[r] %s -> ngoai le khong phai DwUnavailable: %r" % (dsn, e), False)
    os.environ.pop("DW_READ_TIMEOUT_S", None)


def load_old_supply(tmp):
    src = subprocess.run(["git", "show", "%s:Backend/app/adapters/supply_service.py" % OLD_REF], cwd=BACKEND,
                         capture_output=True, text=True, check=True).stdout
    path = os.path.join(tmp, "supply_service_old.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(src)
    spec = importlib.util.spec_from_file_location("supply_service_old", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def api_rows(rng, n, zero_rate=0.4):
    out = []
    for _ in range(n):
        code = "M%02d" % rng.randint(1, 25)
        qty = 0 if rng.random() < zero_rate else round(rng.uniform(-20, 500), 3)
        out.append({"material": {"code": code, "name": "ten " + code}, "currentQty": qty})
    return out


def part_view_stock():
    tmp = tempfile.mkdtemp(prefix="sun_b10a_old_")
    try:
        old = load_old_supply(tmp)
        o, n = old.SupplyService(), ss.SupplyService()
        raws_same = ["tồn kho tháng 7", "tồn trên line tháng 7", "ton line thang 7", "line stock july",
                     "tồn ở nhà cung cấp tháng 7", "ton ncc", "supplier stock", "inventory july", "7월 재고", ""]
        rng = random.Random(20260930)
        diffs = []
        for trial in range(200):
            wh, ln, sp = api_rows(rng, rng.randint(0, 12)), api_rows(rng, rng.randint(0, 12)), api_rows(rng, rng.randint(0, 12))
            for raw in raws_same:
                # BAI 56 v5: ban cu phat khoa Viet (= nhan vi) -> doi ve khoa ky thuat roi moi so (gia tri, thu tu giu)
                a = [{(columns.khoa_theo_nhan(k, list(columns.NHAN)) or k): v for k, v in r.items()}
                     for r in o._view_stock(wh, ln, sp, "FAC01", raw)]
                # B10 phan B V2 (DEM5-V2): ban cu quyet dinh nguon TU CAU HOI: dong cu chi mang cot cua nguon
                # duoc hoi (line -> kho + line, xep theo line, chi dong co line > 0; NCC -> chi cot NCC, xep theo
                # NCC, chi dong co NCC > 0; kho -> du 4 cot, xep theo ton tai nha may), con ban moi lay nguon TU
                # SCOPE frame (khong scope -> du 4 cot, xep theo ton tai nha may, giu moi dong). De so cung mot cau
                # hoi, goi ban moi voi scope suy tu TAP COT cua dong cu (khong dung tu khoa cua cau hoi); bo cot
                # line + NCC (line_stock_qty / supplier_stock_qty) o ca hai ben nhu cu, thu tu dong van so y het.
                # Gia tri hai cot do kiem rieng o [v] line+NCC ben duoi (co y doi) va o [v] kho/API cung cot.
                # Dong cu rong khong noi duoc nguon -> thu ca ba scope, chap nhan neu co mot scope cho ra [] nhu cu.
                _cot = set(a[0].keys()) if a else set()
                if "line_stock_qty" in _cot and "supplier_stock_qty" not in _cot:
                    _scopes = ({"nguon_ton": "line-stock-report"},)
                elif "supplier_stock_qty" in _cot and "line_stock_qty" not in _cot:
                    _scopes = ({"nguon_ton": "supplier-stock-report"},)
                elif a:
                    _scopes = (None,)
                else:
                    _scopes = ({"nguon_ton": "line-stock-report"}, {"nguon_ton": "supplier-stock-report"}, None)
                a = [{k: v for k, v in r.items() if k not in ("line_stock_qty", "supplier_stock_qty")} for r in a]
                if not any(a == [{k: v for k, v in r.items() if k not in ("line_stock_qty", "supplier_stock_qty")}
                                 for r in n._view_stock(wh, ln, sp, "FAC01", raw, scope=_sc)] for _sc in _scopes):
                    diffs.append((trial, raw))
        check("[v] _view_stock moi == ban %s (200 bo x %d cau cu, ke ca thu tu dong): lech %s"
              % (OLD_REF, len(raws_same), diffs[:5]), not diffs)
        check("[v] bang rong ca 3 nguon -> []", n._view_stock([], [], [], "FAC01", "tồn kho") == [])
        # co y doi: "line va NCC" (B10 phan B, DEM5, GS E113/E136 viec 5): cot line + NCC moi co sau 227f60c.
        # Scope quyet dinh cot la scope frame (ontology nguon_ton), KHONG phai cau hoi (raw) — xem
        # SupplyService._view_stock: "raw is kept for callers that pass the question along, it never
        # decides the source". Nen kiem: khong scope -> du 4 cot; scope tren_line -> chi kho + line;
        # scope ncc -> chi cot NCC. (Ban cu cua cac check nay truyen raw ma khong truyen scope.)
        wh = [{"material": {"code": "A", "name": "a"}, "currentQty": 9}]
        ln = [{"material": {"code": "A", "name": "a"}, "currentQty": 2},
              {"material": {"code": "C", "name": "c"}, "currentQty": 0}]
        sp = [{"material": {"code": "B", "name": "b"}, "currentQty": 4}]
        rows = n._view_stock(wh, ln, sp, "FAC01", "tồn trên line và nhà cung cấp")
        by = {r["material_code"]: r for r in rows}
        check("[v] line+NCC (khong scope): du 3 ma, du 4 cot so luong: %s" % rows, sorted(by) == ["A", "B", "C"]
              and all({"stock_qty", "line_stock_qty", "supplier_stock_qty", "factory_stock_qty"} <= set(r)
                      for r in rows))
        check("[v] line+NCC (khong scope): gia tri dung (A line 2 / ton NM 11, B NCC 4): %s" % rows,
              by["A"]["line_stock_qty"] == 2 and by["A"]["factory_stock_qty"] == 11
              and by["B"]["supplier_stock_qty"] == 4)
        rows_l = n._view_stock(wh, ln, sp, "FAC01", "tồn trên line và nhà cung cấp",
                               scope={"nguon_ton": "line-stock-report"})
        check("[v] line+NCC scope tren_line: chi A, chi cot kho + line: %s" % rows_l,
              [r["material_code"] for r in rows_l] == ["A"]
              and set(rows_l[0]) == {"material_code", "material_name", "stock_qty", "line_stock_qty", "factoryCode"}
              and rows_l[0]["line_stock_qty"] == 2)
        rows_s = n._view_stock(wh, ln, sp, "FAC01", "tồn trên line và nhà cung cấp",
                               scope={"nguon_ton": "supplier-stock-report"})
        check("[v] line+NCC scope ncc: chi B, chi cot NCC: %s" % rows_s,
              [r["material_code"] for r in rows_s] == ["B"]
              and set(rows_s[0]) == {"material_code", "material_name", "supplier_stock_qty", "factoryCode"}
              and rows_s[0]["supplier_stock_qty"] == 4)
        # duong kho cung luat cot voi duong API
        dw = [{"material_code": "A", "material_name": "a", "scope": "warehouse", "unit": "EA", "closing_qty": 9},
              {"material_code": "A", "material_name": "a", "scope": "line", "unit": "EA", "closing_qty": 2},
              {"material_code": "B", "material_name": "b", "scope": "supplier", "unit": "EA", "closing_qty": 4},
              {"material_code": "C", "material_name": "c", "scope": "warehouse", "unit": "EA", "closing_qty": 5}]
        for raw in ("tồn kho", "tồn trên line", "nhà cung cấp", "tồn trên line và nhà cung cấp"):
            api = n._view_stock(wh + [{"material": {"code": "C", "name": "c"}, "currentQty": 5}], ln, sp, "FAC01", raw)
            kho = n._view_stock_dw(dw, "FAC01", raw)
            ca = [{k for k in r if k.endswith("stock_qty") and k != "factory_stock_qty"} for r in api]
            ck = [{k for k in r if k.endswith("stock_qty")} for r in kho]
            check("[v] %r: kho va API cung tap ma + cung cot so luong (tru 'Tồn tại nhà máy')" % raw,
                  sorted(r["material_code"] for r in api) == sorted(r["material_code"] for r in kho) and
                  sorted(map(sorted, ca)) == sorted(map(sorted, ck)))
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    try:
        part_scrub()
        part_real_driver()
        part_view_stock()
    finally:
        for k, v in SAVED.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print("%d/%d ca dung" % (total - fails, total))
    print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
    sys.exit(1 if fails else 0)
