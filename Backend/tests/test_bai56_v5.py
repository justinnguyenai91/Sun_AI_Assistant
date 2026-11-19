# -*- coding: utf-8 -*-
"""BAI 56 v5 — khoa cot ky thuat + nhan vi/en/ko (columns.NHAN), chi_so tra MA ly do (khung_tra_loi dung cau).

Theo 8 diem dev lead (S3-10b):
  R. Ratchet LUC CHAY: moi view qua bang dieu phoi `execute` (views ke ca _reports / supply / oee, adapter gia) ->
     moi khoa hang la ASCII, co trong NHAN, du vi/en/ko; nhan en khong co dau Viet; nhan ko co chu Han.
  B. Bat bien so voi 3fa43aae (truoc doi khoa, git archive vao thu muc tam): moi view, khoa cu -> khoa moi duy nhat
     (columns.khoa_theo_nhan), hang bang nhau sau doi khoa, nhan_dinh (khong / co nguong) bang nhau tru truong ly do,
     co "bang san luong" (app.py: cot chi_so._SL) bang nhau; cach_gop cu == ktl.cach_gop vi; so cua chi_so.gop bang.
  K. Luat dat ten: khoa view / supply khong trung cot cong thuc chi_so (_SL/_KH/_LOI/phut OEE), khong trung khoa
     chieu cua nhan_dinh (model / thoi gian); khoa trung `cot` chi so chi o danh sach chu y; khong `machine_code`.
  G. config/danh_gia.yaml: moi `cot` la khoa NHAN, hoac ALIASES tro ve khoa cung danh sach.
  L. Moi ma ly do x vi/en/ko (>= 3 ca moi ma): cau dung ngon ngu, mang so dong / gia tri; ma la -> dung_ly_do_gop
     no, ly_do_gop -> cau chung DUNG ngon ngu (khong lui ve tieng Viet); du 8 phan "tong khong huu han".
  S. chi_so.gop: khong co chuoi tieng Viet (de quy); tham so THO (dong int, gia tri dung kieu nhu o, khong repr).
  Q. kiem_so: so trong cau ly do co nguon khi nhan_dinh mang ly_do_ma (khong -> so la).
  V. nhan_dinh.van_ban: bang khong gop duoc -> cau ktl.ly_do_gop, khong in ma tho; phep_tinh khong regex tren ly_do.
  N. NHAN / NHAN_THEO_BANG / HAU_TO du 3 ngu; chuoi Viet trong columns.py chi o vi tri cho phep (AST); khoa_theo_nhan.
  M. errors.mes_* (loc theo tien to) co cau vi/en/ko trong ktl.CAU_THEO_MA; synthesis._column_notes theo ngon ngu.
  E. Dau-cuoi /analyze vi/en/ko (0 Groq, 0 MES, DB tat): (1) hoi ve bang OEE thieu cot -> khoi phep tinh "khong gop
     duoc" dung ngon ngu; (2) bang lich PO (views) -> nhan cot = columns.nhan(k, lg), co gantt, URL CSV mang lang,
     tieu de khoi en/ko khong co dau Viet; (3) GET /export/last-result.csv?lang= -> dong tieu de theo ngon ngu.
Chay: python tests/test_bai56_v5.py (tu Backend). Khong ghi file nao ngoai thu muc tam tu tao (xoa o cuoi).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import ast
import asyncio
import copy
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
GOC = "3fa43aae"  # merge truoc khi doi khoa (BAI56 v5 buoc B)
PROBE = os.path.join(HERE, "_bai56v5_bat_bien.py")

# Khung /analyze gia (Groq / planner / Redis / MES) cua test_dinh_tuyen_chung
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:SRC.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Groq = NS["Groq"]
Ctx = NS["Ctx"]
FC = NS["FC"]
synthesis = NS["synthesis"]

import logging  # noqa: E402

from app import columns  # noqa: E402
from app import response_blocks as rb  # noqa: E402
from app.adapters import errors  # noqa: E402
from app.ai import khung_tra_loi as ktl  # noqa: E402
from app.ai import kiem_so  # noqa: E402
from app.ai import nhan_dinh as nd_mod  # noqa: E402
from app.planner import chi_so  # noqa: E402

sys.path.insert(0, HERE)
import _bai56v5_bat_bien as probe  # noqa: E402
import _ticket as tk  # noqa: E402  # KHOAN-E699-V2: E5 ticket frames below

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:400] if got is not None else "")


LG = ("vi", "en", "ko")
_DAU_VI = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
_HAN = re.compile("[가-힣]")
_LY_DO = ("ly_do", "cach_gop", "ly_do_ma", "cach_gop_ma")


def dung_ngon_ngu(s, lg):
    """vi: co dau Viet; en: khong dau Viet, khong chu Han; ko: co chu Han, khong dau Viet."""
    s = s if isinstance(s, str) else ""
    if lg == "vi":
        return bool(_DAU_VI.search(s))
    if lg == "en":
        return not _DAU_VI.search(s) and not _HAN.search(s)
    return bool(_HAN.search(s)) and not _DAU_VI.search(s)


def chay_probe(backend):
    # KHOAN-E705 (GS E705): run the probe from a temp copy whose fixture asks
    # for the movement report the way the adapter under test selects it.
    # Post-d6d1c4a5 execute reads fixed_params.view only, so the inout fixture
    # must use view=inout (template supply.stock_inout.default, 83d6a853);
    # pre-d6d1c4a5 execute only enters the stock branch on view=stock and
    # picks the movement report from _stock_inout(raw), so that backend keeps
    # view=stock. The probe file itself is never changed (test_b109_nhan_cot
    # shares it) and the comparison frame below stays unchanged.
    # Pre-d6d1c4a5 _view_stock_dw(dw_rows, factory, raw, scope=None) needs the
    # raw argument; post-d6d1c4a5 it is _view_stock_dw(dw_rows, factory,
    # scope=None). "" is a no-op for both (raw unused, scope "" = no scope),
    # so the same call works on both backends.
    try:
        _src = open(PROBE, encoding="utf-8").read()
    except OSError as _e:
        return None, str(_e)
    _cu_in = '"inout_api": ("stock",'
    _moi_in = '"inout_api": ("inout",'
    if _src.count(_cu_in) != 1:
        return None, "inout_api fixture not found in probe"
    _app = os.path.join(backend, "app", "adapters", "supply_service.py")
    try:
        _code = open(_app, encoding="utf-8").read()
    except OSError:
        _code = ""
    if "_stock_inout" not in _code:
        _src = _src.replace(_cu_in, _moi_in)
    _cu_dw = 'svc._view_stock_dw(copy.deepcopy(dw_ton), "TMS")'
    _moi_dw = 'svc._view_stock_dw(copy.deepcopy(dw_ton), "TMS", "")'
    if _src.count(_cu_dw) != 1:
        return None, "_view_stock_dw call not found in probe"
    _src = _src.replace(_cu_dw, _moi_dw)
    # The inout report is the same stock-movement report in both backends, so
    # it must be judged with the same entity: the probe picks entity from view
    # (stock -> "stock", anything else -> "material_coverage"), and the old
    # run asked for it with view=stock. Keep view=inout under "stock".
    _cu_en = '"material_coverage" if view != "stock" else "stock"'
    _moi_en = '"material_coverage" if view not in ("stock", "inout") else "stock"'
    if _src.count(_cu_en) != 1:
        return None, "entity rule not found in probe"
    _src = _src.replace(_cu_en, _moi_en)
    _tmp = tempfile.NamedTemporaryFile(prefix="bai56v5_probe_", suffix=".py",
                                      delete=False, mode="w", encoding="utf-8")
    try:
        _tmp.write(_src)
        _tmp.close()
        r = subprocess.run([sys.executable, _tmp.name, backend], capture_output=True, timeout=600, cwd=backend,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    finally:
        try:
            os.unlink(_tmp.name)
        except OSError:
            pass
    out = r.stdout.decode("utf-8", "replace")
    i = out.find("KQ=")
    if r.returncode != 0 or i < 0:
        return None, out[-2000:] + r.stderr.decode("utf-8", "replace")[-2000:]
    d = json.loads(out[i + 3:])
    return d["kq"], d["log"]


def bo_ly_do(x):
    if isinstance(x, dict):
        return {k: bo_ly_do(v) for k, v in x.items() if k not in _LY_DO}
    if isinstance(x, list):
        return [bo_ly_do(v) for v in x]
    return x


def chuoi_trong(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            yield from chuoi_trong(k)
            yield from chuoi_trong(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from chuoi_trong(v)


def khoa_view(b):
    ks = []
    for r in b["rows"]:
        for k in r:
            if k not in ks:
                ks.append(k)
    return ks


# ============================================================================ R. ratchet luc chay
kq, log_moi = chay_probe(BACKEND)
check("R0 probe chay duoc tren cay hien tai", kq is not None, log_moi)
kq = kq or {}
VIEWS = sorted(k for k in kq if not k.startswith("_"))
check("R1 du view: views x4 (ke ca _reports) + supply + kho + oee (%d)" % len(VIEWS),
      {"views.schedule", "views.inbound", "views.pm_schedule", "views.reports", "supply.inout_api", "supply.inout_dw",
       "supply.stock_dw", "supply.coverage"} <= set(VIEWS) and len(VIEWS) >= 16, VIEWS)
check("R2 khong view nao no", not [v for v in VIEWS if kq[v].get("loi")],
      {v: kq[v]["loi"] for v in VIEWS if kq[v].get("loi")})
check("R2b moi view co dong", all(kq[v]["rows"] for v in VIEWS), [v for v in VIEWS if not kq[v]["rows"]])
for v in VIEWS:
    ks = khoa_view(kq[v])
    la = [k for k in ks if not k.isascii()]
    check("R3 %s: moi khoa ASCII" % v, not la, la)
    thieu = [k for k in ks if k not in columns.NHAN]
    check("R4 %s: moi khoa co trong NHAN" % v, not thieu, thieu)
    hong = [(k, lg) for k in ks if k in columns.NHAN for lg in LG
            if not (isinstance(columns.NHAN[k].get(lg), str) and columns.NHAN[k][lg].strip())]
    check("R5 %s: moi khoa du nhan vi/en/ko khong rong" % v, not hong, hong)
    en_viet = [k for k in ks if k in columns.NHAN and _DAU_VI.search(columns.NHAN[k]["en"])]
    check("R6 %s: nhan en khong co dau Viet" % v, not en_viet, en_viet)
    ko_khong = [k for k in ks if k in columns.NHAN and _DAU_VI.search(columns.NHAN[k]["ko"])]
    check("R7 %s: nhan ko khong co dau Viet" % v, not ko_khong, ko_khong)
from app.dw.check_api import STOCK_PERIOD_COLS  # noqa: E402

_nxt = set(khoa_view(kq.get("supply.inout_api", {"rows": []}))) | set(khoa_view(kq.get("supply.inout_dw", {"rows": []})))
# currentQty khong hien (chi thay closingQty khi ky chua chot) — supply_service._inout_cols
check("R8 khoa dong _inout_cols = chinh khoa API (STOCK_PERIOD_COLS tru currentQty)",
      set(STOCK_PERIOD_COLS) - {"currentQty"} <= _nxt, sorted(set(STOCK_PERIOD_COLS) - {"currentQty"} - _nxt))
check("R9 du khoa sot (Model / NG / ETA / ETA theo PO / Sap ve / Ve sau ky)",
      {"po_model", "ng_qty", "eta", "po_eta", "incoming_qty", "after_period_qty"}
      <= {k for v in VIEWS for k in khoa_view(kq[v])})

# ============================================================================ K. luat dat ten
_CONG_THUC = set(chi_so._SL) | set(chi_so._KH) | set(chi_so._LOI) | {chi_so._WORK, chi_so._LOSS, chi_so._IDEAL,
                                                                     chi_so._OPER}
_KHOA_VS = {k for v in VIEWS if v.startswith(("views.", "supply.")) for k in khoa_view(kq[v])}
check("K1 khoa views/supply khong trung cot cong thuc chi_so (_SL/_KH/_LOI/phut OEE)",
      not (_KHOA_VS & _CONG_THUC), sorted(_KHOA_VS & _CONG_THUC))
check("K2 khoa views/supply khong trung khoa chieu nhan_dinh (model / thoi gian)",
      not (_KHOA_VS & (set(nd_mod._KHOA_MODEL) | set(nd_mod._KHOA_THOI_GIAN))),
      sorted(_KHOA_VS & (set(nd_mod._KHOA_MODEL) | set(nd_mod._KHOA_THOI_GIAN))))
# Khoa view trung `cot` cua chi so: CHI nhung khoa chu y mang dung chi so do (doi -> sua danh sach co ly do)
_CHU_Y = {"po_progress_percent": "tien_do_po", "delay_vs_po_days": "cham_po", "ng_percent": "ng_iqc",
          "stock_qty": "ton_kho", "line_stock_qty": "ton_kho", "supplier_stock_qty": "ton_kho",
          "factory_stock_qty": "ton_kho", "monthStartQty": "ton_kho", "closingQty": "ton_kho",
          "available_qty": "ton_kho", "shortage_qty": "thieu_vat_tu", "shortage_after_inbound_qty": "thieu_vat_tu"}
_trung = {k: chi_so.chi_so_cua_cot(k) for k in _KHOA_VS if chi_so.chi_so_cua_cot(k)}
check("K3 khoa trung cot chi so == danh sach chu y", _trung == _CHU_Y,
      ({k: v for k, v in _trung.items() if _CHU_Y.get(k) != v}, sorted(set(_CHU_Y) - set(_trung))))
check("K4 khong khoa machine_code (may dung equipment)", "machine_code" not in _KHOA_VS and "equipment" in _KHOA_VS)
check("K5 bang lich PO khong la 'bang san luong'", kq.get("views.schedule", {}).get("bang_sl") is False)

# ============================================================================ G. danh_gia.yaml
import yaml  # noqa: E402

_DG = yaml.safe_load(open(os.path.join(BACKEND, "app", "config", "danh_gia.yaml"), encoding="utf-8"))
_cot_hong = []
_so_cot = 0
for _ten, _m in ((_DG or {}).get("chi_so") or {}).items():
    if not isinstance(_m, dict) or not isinstance(_m.get("cot"), list):
        continue
    for _c in _m["cot"]:
        _so_cot += 1
        if _c in columns.NHAN:
            continue
        if _c in columns.ALIASES and columns.ALIASES[_c] in _m["cot"]:
            continue  # ten goi dau vao (bang cu / MES) -> khoa cung danh sach
        _cot_hong.append((_ten, _c))
check("G1 moi `cot` cua danh_gia la khoa NHAN (hoac ALIASES ve khoa cung danh sach) [%d cot]" % _so_cot,
      _so_cot >= 40 and not _cot_hong, _cot_hong)
check("G2 danh_gia khong con cot chu Viet",
      not [c for m in ((_DG or {}).get("chi_so") or {}).values() if isinstance(m, dict) for c in (m.get("cot") or [])
           if _DAU_VI.search(str(c))])

# ============================================================================ L. ly do x ngon ngu
_GOP = kq.get("_gop") or []
check("L0 ca gop du (%d == %d)" % (len(_GOP), len(probe.CA_GOP)), len(_GOP) == len(probe.CA_GOP))


def ma_trong(lst):
    for m in lst or []:
        if isinstance(m, dict):
            yield m.get("ma")
            if m.get("ma") == "thanh_phan":
                yield from ma_trong(m.get("ly_do_ma"))


def tham_so(lst):
    for m in lst or []:
        if isinstance(m, dict):
            if m.get("ma") == "thanh_phan":
                yield from tham_so(m.get("ly_do_ma"))
            else:
                yield m


_dem = {}
for _c in _GOP:
    ma, g = _c["ma_mong"], _c["g"]
    if ma == "gop":
        check("L1 %s gop duoc, ly_do_ma rong" % _c["chi_so"], g.get("gop") is True and g.get("ly_do_ma") == [], g)
        continue
    check("L2 %s: co ma %s" % (_c["chi_so"], ma), ma in set(ma_trong(g.get("ly_do_ma"))), g.get("ly_do_ma"))
    _dem[ma] = _dem.get(ma, 0) + 1
    for lg in LG:
        s = ktl.dung_ly_do_gop(g["ly_do_ma"], lg)
        check("L3 %s/%s %s: cau dung ngon ngu" % (ma, _c["chi_so"], lg), s and dung_ngon_ngu(s, lg), s)
        check("L4 %s/%s %s: ly_do_gop == dung_ly_do_gop (khong lui)" % (ma, _c["chi_so"], lg),
              ktl.ly_do_gop(g["ly_do_ma"], lg) == s)
        for m in tham_so(g["ly_do_ma"]):
            if "dong" in m:
                check("L5 %s %s: cau mang so dong %s" % (ma, lg, m["dong"]), str(m["dong"]) in s, s)
            if m.get("ma") == "am":
                check("L6 am %s: cau mang gia tri %s" % (lg, m["gia_tri"]), str(m["gia_tri"]) in s, s)
            if m.get("ma") == "khong_doc_so":
                check("L7 khong_doc_so %s: cau mang gia tri o" % lg, repr(m["gia_tri"]) in s, s)
            if "cot" in m:
                cots = m["cot"] if isinstance(m["cot"], list) else [m["cot"]]
                check("L8 %s %s: cau goi cot bang NHAN cua ngon ngu" % (ma, lg),
                      columns.nhan(cots[0], lg) in s and (lg == "vi" or not any(c in s for c in cots
                                                                              if c in columns.NHAN)), s)
    check("L9 %s: cach_gop dung ngon ngu" % ma, all(dung_ngon_ngu(ktl.cach_gop(g["cach_gop_ma"], lg), lg) or lg == "en"
                                                  for lg in LG))
_it = {m: n for m, n in _dem.items() if n < 3}
check("L10 >= 3 ca moi ma chi_so.gop phat ra", not _it and len(_dem) >= 9, _dem)
_phan = sorted({m["phan"] for c in _GOP for m in tham_so(c["g"].get("ly_do_ma")) if m.get("ma") == "tong_khong_huu_han"})
check("L11 'tong khong huu han' du 8 phan (%s)" % _phan, _phan == sorted(ktl.PHAN_GOP), _phan)
# Ma chi_so khong phat ra o CA_GOP (thieu_thanh_phan) + chi_co_pct dung mot minh: tu dung
for lg in LG:
    for lst in ([{"ma": "thieu_thanh_phan"}], [{"ma": "thieu_cot", "dong": 3, "cot": ["oee_pct"]}, {"ma": "chi_co_pct"}],
                [{"ma": "thanh_phan", "ky_hieu": "OA", "ly_do_ma": [{"ma": "thieu_thanh_phan"}]}]):
        s = ktl.dung_ly_do_gop(lst, lg)
        check("L12 %s %s dung ngon ngu" % (lst[0]["ma"], lg), s and dung_ngon_ngu(s, lg), s)
    # BAI 56 v5b: hau to thuoc danh sach ly_do_ma chua chi_co_pct -> ngay sau thanh phan sinh ra no (nhu 3fa43aae:
    # moi thanh phan "thieu cot" + bang co cot % mang hau to rieng), khong gom mot lan o cuoi ca cau
    _hau = ktl.cau("pt_gop_hau", lg)
    _tc = {"OA": {"ma": "thieu_cot", "dong": 1, "cot": ["work_minutes"]},
           "OP": {"ma": "thieu_cot", "dong": 1, "cot": ["ideal_minutes"]},
           "OQ": {"ma": "khong_doc_so", "dong": 1, "cot": "actual_qty", "gia_tri": "zz"}}
    for co_pct in (("OA", "OP"), ("OP",), ("OA",), ()):
        s = ktl.dung_ly_do_gop([{"ma": "thanh_phan", "ky_hieu": k,
                                 "ly_do_ma": [_tc[k]] + ([{"ma": "chi_co_pct"}] if k in co_pct else [])}
                                for k in ("OA", "OP", "OQ")], lg)
        phan = re.split(r"; (?=O[APQ]: )", s)
        check("L13 chi_co_pct %s (%s): hau to ngay sau dung thanh phan do, moi thanh phan mot lan" % (co_pct, lg),
              len(phan) == 3 and all(p.endswith(_hau) == (k in co_pct) and p.count(_hau) == (k in co_pct)
                                     for k, p in zip(("OA", "OP", "OQ"), phan)), s)
    # duong that: chi_so.gop bang OEE co cot % (OA/OQ o hong, OP thieu ideal) -> hau to chi sau OP
    _g = chi_so.gop([{"lineCode": "A", "oee_pct": 90.0, "work_minutes": 100, "loss_minutes": "abc",
                      "actual_qty": "zz"}], "oee")
    phan = re.split(r"; (?=O[APQ]: )", ktl.ly_do_gop(_g["ly_do_ma"], lg))
    check("L13b chi_so.gop OEE tron loi (%s): hau to chi o OP" % lg,
          [p.startswith("OP:") for p in phan if _hau in p] == [True] and phan[1].endswith(_hau), phan)
    for phan in ktl.PHAN_GOP:
        s = ktl.dung_ly_do_gop([{"ma": "tong_khong_huu_han", "phan": phan}], lg)
        check("L14 phan %s %s: cau dung ngon ngu, khong in ma tho" % (phan, lg),
              dung_ngon_ngu(s, lg) and not re.search(r"\b%s\b" % phan, s), s)
    # Ma la / thieu tham so / khong phai list -> dung_ly_do_gop NO; ly_do_gop -> cau chung DUNG ngon ngu
    for rac in ([{"ma": "ma_la"}], [{"ma": "am", "dong": 1}], {"ma": "am"}, "thieu_cot", [{"ma": "tong_khong_huu_han",
                                                                                          "phan": "xyz"}], [{}]):
        try:
            ktl.dung_ly_do_gop(rac, lg)
            no = False
        except (KeyError, TypeError, ValueError):
            no = True
        check("L15 dung_ly_do_gop no voi rac %r (%s)" % (rac, lg), no)
        logging.disable(logging.CRITICAL)
        s = ktl.ly_do_gop(rac, lg)
        check("L16 ly_do_gop rac %r (%s) -> cau chung pt_gop_khong_ro" % (rac, lg),
              s == ktl.cau("pt_gop_khong_ro", lg) and dung_ngon_ngu(s, lg), s)
    check("L17 ly_do_gop rong -> ''", ktl.ly_do_gop([], lg) == "" and ktl.ly_do_gop(None, lg) == "")
check("L18 khong cach_gop_ma la ngoai CACH_GOP_MA", all(c["g"]["cach_gop_ma"]["ma"] in ktl.CACH_GOP_MA for c in _GOP))
check("L19 LY_DO_GOP_MA phu moi ma chi_so phat ra",
      {m for c in _GOP for m in ma_trong(c["g"].get("ly_do_ma"))} <= set(ktl.LY_DO_GOP_MA))

# ============================================================================ S. chi_so.gop: ma + tham so THO
_KIEU = {"dong": int, "cot": (list, str), "phan": str, "mau": (int, float), "ky": list, "ky_hieu": str}
for ma, ten, rows in probe.CA_GOP:
    g = chi_so.gop(copy.deepcopy(rows), ten)
    viet = [s for s in chuoi_trong(g) if _DAU_VI.search(s)]
    check("S1 %s/%s: chi_so.gop khong co chuoi tieng Viet" % (ma, ten), not viet, viet)
    check("S2 %s/%s: khong con truong ly_do / cach_gop (cau)" % (ma, ten), "ly_do" not in g and "cach_gop" not in g,
          sorted(g))
    for m in tham_so(g["ly_do_ma"]):
        for k, kieu in _KIEU.items():
            if k in m:
                check("S3 %s.%s dung kieu tho %s" % (m["ma"], k, kieu), isinstance(m[k], kieu)
                      and not isinstance(m[k], bool), m)
        if m["ma"] == "khong_doc_so":
            o = rows[m["dong"] - 1][m["cot"]]
            check("S4 khong_doc_so: gia_tri == o nguyen ban, cung kieu (khong repr) %r" % (o,), m["gia_tri"] == o
                  and type(m["gia_tri"]) is type(o), m)
        if m["ma"] == "am":
            o = rows[m["dong"] - 1][m["cot"]]
            check("S4 am: gia_tri la SO da doc (chi_so.so) cua o %r, khong phai chuoi" % (o,),
                  isinstance(m["gia_tri"], float) and m["gia_tri"] == chi_so.so(o), m)
        if m["ma"] == "tong_khong_huu_han":
            check("S5 phan thuoc PHAN_GOP", m["phan"] in ktl.PHAN_GOP, m)
        if "cot" in m:
            cots = m["cot"] if isinstance(m["cot"], list) else [m["cot"]]
            check("S6 %s: cot la khoa ky thuat (ASCII)" % m["ma"], all(isinstance(c, str) and c.isascii() for c in cots),
                  m)
    try:
        json.dumps(g, allow_nan=False)
        _jd = True
    except (TypeError, ValueError):
        _jd = False
    check("S7 %s/%s: chi_so.gop JSON duoc (allow_nan=False)" % (ma, ten), _jd, g)

# O khong JSON duoc (NaN / inf tu kho, Decimal NaN, ngay): tham so giu repr() + co gia_tri_repr; gop JSON duoc,
# cau vi/en/ko mang dung repr cua o (nhu truoc v5), khong repr hai lan
import datetime as _dt  # noqa: E402
import decimal as _dec  # noqa: E402

for o in (float("nan"), float("inf"), float("-inf"), _dec.Decimal("NaN"), _dt.date(2026, 9, 1), {1, 2}):
    g = chi_so.gop([{"totalActualQty": 5, "totalPlanQty": 10}, {"totalActualQty": o, "totalPlanQty": 10}],
                   "plan_attainment")
    m = (g.get("ly_do_ma") or [{}])[0]
    try:
        json.dumps(g, allow_nan=False)
        _jd = True
    except (TypeError, ValueError):
        _jd = False
    check("S8 o %r: gop JSON duoc, khong_doc_so dong 2 gia_tri_repr" % (o,), _jd and m.get("ma") == "khong_doc_so"
          and m.get("dong") == 2 and m.get("gia_tri") == repr(o) and m.get("gia_tri_repr") is True, g)
    for lg in LG:
        s = ktl.dung_ly_do_gop(g["ly_do_ma"], lg)
        check("S9 o %r %s: cau mang repr(o) mot lan" % (o, lg), repr(o) in s and repr(repr(o)) not in s, s)
for o in ("abc", [1, 2], {"a": 1}, True):
    g = chi_so.gop([{"totalActualQty": o, "totalPlanQty": 10}], "plan_attainment")
    m = (g.get("ly_do_ma") or [{}])[0]
    check("S10 o JSON duoc %r: giu tho, khong co gia_tri_repr" % (o,),
          m.get("ma") != "khong_doc_so" or (m.get("gia_tri") == o and "gia_tri_repr" not in m), m)

# ============================================================================ Q. kiem_so lay so trong ly do
for ten, rows in (("op", [{"ideal_minutes": 10, "operating_minutes": -7.25}]),
                  ("plan_attainment", [{"totalActualQty": 1, "totalPlanQty": 2},
                                       {"totalActualQty": -1234.5, "totalPlanQty": 10}]),
                  ("yield", [{"totalActualQty": 10, "totalDefectQty": 1}] * 3
                   + [{"totalActualQty": 10, "totalDefectQty": -36.5}])):
    g = chi_so.gop(copy.deepcopy(rows), ten)
    for lg in LG:
        t = ktl.ly_do_gop(g["ly_do_ma"], lg)
        co = kiem_so.kiem(t, "?", {"nhan_dinh": [g]})
        khong = kiem_so.kiem(t, "?", None)
        check("Q1 %s %s: so trong cau ly do co nguon tu ly_do_ma (%r)" % (ten, lg, t), not co["so_la"], co["so_la"])
        check("Q2 %s %s: doi chung — khong nguon thi so am la so la" % (ten, lg),
              any(str(x.get("gia_tri")).startswith("-") for x in khong["so_la"]), khong["so_la"])

# ============================================================================ V. van_ban / phep_tinh
_OEE_THIEU = [{"lineCode": "L1", "oee_pct": 80.0, "work_minutes": 100, "ideal_minutes": 50, "operating_minutes": 90,
               "actual_qty": 10, "defect_qty": 1},
              {"lineCode": "L2", "oee_pct": 70.0, "work_minutes": 100, "ideal_minutes": 40, "operating_minutes": 80,
               "actual_qty": 10, "defect_qty": 2}]
_g_oee = chi_so.gop(copy.deepcopy(_OEE_THIEU), "oee")
check("V0 bang OEE thieu loss_minutes -> khong gop", _g_oee["gop"] is False and _g_oee["ly_do_ma"], _g_oee)
_nd = nd_mod.nhan_dinh(copy.deepcopy(_OEE_THIEU), "oee", ky=probe.KY, nguong_gia_dinh={})
# Ban nhan dinh la PROMPT: vi cho vi, en cho moi ngon ngu khac (LLM viet tra loi ko) -> ly do theo ngon ngu cua ban
for lg, is_vi in (("vi", True), ("en", False), ("ko", False)):
    vb = nd_mod.van_ban(_nd, is_vi, lg)
    ly = ktl.ly_do_gop(_g_oee["ly_do_ma"], "vi" if is_vi else "en")
    check("V1 van_ban %s mang cau ktl.ly_do_gop" % lg, ly and ly in vb, (ly, vb[:600]))
    check("V2 van_ban %s khong in ma tho ('ma' / { / thieu_cot)" % lg,
          "'ma'" not in vb and "{" not in vb and "thieu_cot" not in vb and "ly_do_ma" not in vb, vb[:600])
_PT = open(os.path.join(BACKEND, "app", "ai", "phep_tinh.py"), encoding="utf-8").read()
_RE_HAM = ("search", "match", "fullmatch", "findall", "finditer", "sub", "subn", "split")
_re_ly_do = []
for _n in ast.walk(ast.parse(_PT)):
    if isinstance(_n, ast.Call) and isinstance(_n.func, ast.Attribute) and _n.func.attr in _RE_HAM:
        _ten = {x.id for a in _n.args for x in ast.walk(a) if isinstance(x, ast.Name)} | \
               {x.attr for a in _n.args for x in ast.walk(a) if isinstance(x, ast.Attribute)} | \
               {x.value for a in _n.args for x in ast.walk(a) if isinstance(x, ast.Constant) and isinstance(x.value, str)}
        if any("ly_do" in t for t in _ten):
            _re_ly_do.append(_n.lineno)
check("V3 phep_tinh khong giai nguoc ly do bang regex (AST)", not _re_ly_do, _re_ly_do)

# ============================================================================ N. bang nhan
for k, m in columns.NHAN.items():
    if not (k.isascii() and set(m) == set(LG) and all(isinstance(m[lg], str) and m[lg].strip() for lg in LG)):
        check("N1 NHAN[%s] du vi/en/ko" % k, False, m)
check("N1 NHAN co >= 150 khoa, deu ASCII, du 3 ngu", len(columns.NHAN) >= 150
      and all(k.isascii() and all((m.get(lg) or "").strip() for lg in LG) for k, m in columns.NHAN.items()))
check("N2 nhan en khong co dau Viet / chu Han",
      not [k for k, m in columns.NHAN.items() if not dung_ngon_ngu(m["en"], "en")],
      [k for k, m in columns.NHAN.items() if not dung_ngon_ngu(m["en"], "en")][:5])
check("N3 NHAN_THEO_BANG du 3 ngu", all(set(m) == set(LG) and all(m[lg].strip() for lg in LG)
                                         for b in columns.NHAN_THEO_BANG.values() for m in b.values()))
check("N4 HAU_TO du 3 ngu", all(isinstance(v, tuple) and len(v) == 3 and all(isinstance(x, str) for x in v)
                                for v in columns.HAU_TO.values()))
for lg in LG:
    check("N5 nhan khoa phai sinh %s" % lg, columns.nhan("ng_qty__tong", lg) == columns.NHAN["ng_qty"][lg]
          + columns.HAU_TO["tong"][LG.index(lg)])
check("N6 nhan khoa la -> giu khoa", columns.nhan("khoa_la_xyz", "ko") == "khoa_la_xyz")
check("N7 nhan locale la -> en", columns.nhan("po_model", "fr") == columns.NHAN["po_model"]["en"])
check("N8 nhan rieng bang truy_vet", columns.nhan("material_code", "vi", "truy_vet") == "Mã vật tư")

# Chuoi Viet trong columns.py chi o: docstring module, khoa ALIASES, phan tu 0 cua bo 3 chuoi, gia tri "vi" cua dict vi/en/ko
_COL = open(os.path.join(BACKEND, "app", "columns.py"), encoding="utf-8").read()
_cay = ast.parse(_COL)
_cho_phep = set()
if isinstance(_cay.body[0], ast.Expr):
    _cho_phep.add(id(_cay.body[0].value))
for _n in ast.walk(_cay):
    if isinstance(_n, ast.Tuple) and len(_n.elts) == 3 and all(isinstance(e, ast.Constant) and isinstance(e.value, str)
                                                               for e in _n.elts):
        _cho_phep.add(id(_n.elts[0]))
    if isinstance(_n, ast.Dict):
        _ks = [k.value for k in _n.keys if isinstance(k, ast.Constant)]
        if set(_ks) == set(LG):
            _cho_phep.update(id(v) for k, v in zip(_n.keys, _n.values) if k.value == "vi")
    if isinstance(_n, (ast.Assign, ast.AnnAssign)):
        _dich = _n.targets[0] if isinstance(_n, ast.Assign) else _n.target
        if isinstance(_dich, ast.Name) and _dich.id == "ALIASES" and isinstance(_n.value, ast.Dict):
            _cho_phep.update(id(k) for k in _n.value.keys)
_ngoai = [(n.lineno, n.value[:30]) for n in ast.walk(_cay) if isinstance(n, ast.Constant) and isinstance(n.value, str)
          and _DAU_VI.search(n.value) and id(n) not in _cho_phep and not isinstance(n, ast.JoinedStr)]
check("N9 columns.py: chuoi Viet chi o vi tri nhan vi / ALIASES / docstring (AST)", not _ngoai, _ngoai)

_KC = ["po_plan_qty", "po_actual_qty", "po_model", "lineCode", "material_code", "eta", "po_eta"]
for lg in LG:
    for k in ("po_plan_qty", "po_model", "po_eta"):
        check("N10 khoa_theo_nhan(nhan %s %s) -> %s" % (k, lg, k), columns.khoa_theo_nhan(columns.nhan(k, lg), _KC) == k)
check("N11 khoa_theo_nhan casefold + strip", columns.khoa_theo_nhan("  " + columns.nhan("po_eta", "en").upper() + " ",
                                                                    _KC) == "po_eta")
check("N12 khoa_theo_nhan rac / rong / None -> None", all(columns.khoa_theo_nhan(x, _KC) is None
                                                         for x in ("khong co", "", "   ", None, 5, ["eta"])))
check("N13 khoa_theo_nhan nhan rieng truy_vet", columns.khoa_theo_nhan("Material", ["material_code"]) == "material_code")
_mo = [k for k in columns.NHAN if k not in ("po_model",) and columns.NHAN[k]["vi"] == "Model"]
check("N14 khoa_theo_nhan nhan trung hai khoa -> None (khong doan)",
      not _mo or columns.khoa_theo_nhan("Model", ["po_model", _mo[0]]) is None, _mo)
check("N15 khoa_theo_nhan khoa_co rong / None -> None",
      columns.khoa_theo_nhan("Model", []) is None and columns.khoa_theo_nhan("Model", None) is None)

# NGHI _kiem_spec: spec goi cot bang nhan hien thi (vi/en/ko) -> khoa ky thuat; nhan trung hai khoa -> bao khong co
from app.ai import phep_tinh as _pt  # noqa: E402

_KC_PO = ["po_no", "po_plan_qty", "po_actual_qty", "po_progress_percent", "status"]
for lg in LG:
    for k in ("po_progress_percent", "po_plan_qty"):
        _o, _l = _pt._kiem_spec({"loai": "trung_binh", "cot": columns.nhan(k, lg)}, _KC_PO, lg)
        check("N16 _kiem_spec cot = nhan %s %s -> %s" % (k, lg, k), _o is not None and _o.get("cot") == k, (_o, _l))
_o, _l = _pt._kiem_spec({"loai": "trung_binh", "cot": "po_actual_qty"}, _KC_PO, "vi")
check("N17 _kiem_spec cot = khoa -> giu khoa", _o is not None and _o.get("cot") == "po_actual_qty", (_o, _l))
_o, _l = _pt._kiem_spec({"loai": "trung_binh", "cot": "khong co cot nay"}, _KC_PO, "vi")
check("N18 _kiem_spec cot la -> tu choi", _o is None and _l, (_o, _l))
if _mo:
    _o, _l = _pt._kiem_spec({"loai": "tong", "cot": "Model"}, ["po_model", _mo[0]], "vi")
    check("N19 _kiem_spec nhan trung hai khoa -> tu choi (khong doan)", _o is None and _l, (_o, _l))

# ============================================================================ M. ma loi mes_* + chu giai synthesis
_MES = sorted(v for k, v in vars(errors).items() if k.isupper() and isinstance(v, str) and v.startswith("mes_"))
check("M1 errors co ma mes_* (%d)" % len(_MES), len(_MES) >= 5 and errors.MES_MISSING_ACCESS_TOKEN in _MES, _MES)
for c in _MES:
    m = ktl.CAU_THEO_MA.get(c) or {}
    check("M2 CAU_THEO_MA[%s] du vi/en/ko dung ngon ngu" % c,
          all(dung_ngon_ngu(m.get(lg), lg) for lg in LG), m)
_GIA_TRI_TT = set(rb._views_status_map())  # gia tri trang thai cua views (chu Viet MES) — U2


def bo_gia_tri_o(s, rows):
    """Gia tri o (trang thai 'Đã về'...) con la chu Viet — U2, ngoai vong nay: bo truoc khi kiem chu khung."""
    for o in sorted({v for r in rows for v in r.values() if isinstance(v, str) and v} | _GIA_TRI_TT, key=len,
                    reverse=True):
        s = s.replace(o, "")
    return s


for v in VIEWS:
    for lg in ("en", "ko"):
        notes = [bo_gia_tri_o(n, kq[v]["rows"]) for n in synthesis._column_notes(kq[v]["rows"], False, lang=lg)]
        s = "\n".join(notes)
        check("M3 %s chu giai cot %s khong dau Viet, khong con «khoa»" % (v, lg),
              not _DAU_VI.search(s) and "«" not in s, [n for n in notes if _DAU_VI.search(n) or "«" in n][:2])
    s = "\n".join(synthesis._column_notes(kq[v]["rows"], True, lang="vi"))
    check("M4 %s chu giai vi khong con «khoa»" % v, "«" not in s)

# ============================================================================ B. bat bien so voi GOC


def giai_nen_goc():
    tmp = tempfile.mkdtemp(prefix="bai56v5_goc_")
    repo = os.path.abspath(os.path.join(BACKEND, ".."))
    try:
        ar = subprocess.run(["git", "-C", repo, "archive", GOC, "Backend"], capture_output=True, timeout=120)
        if ar.returncode != 0 or not ar.stdout:
            return tmp, False
        subprocess.run(["tar", "-x", "-C", tmp], input=ar.stdout, check=True, timeout=120)
        return tmp, True
    except Exception:  # noqa: BLE001
        return tmp, False


def doi_khoa_cu(rows, map_):
    return [{map_.get(k, k): v for k, v in r.items()} for r in rows]


tmp_goc, ok_goc = giai_nen_goc()
try:
    kq_cu = None
    if ok_goc:
        kq_cu, log_cu = chay_probe(os.path.join(tmp_goc, "Backend"))
        check("B0 probe chay tren ban %s" % GOC, kq_cu is not None, log_cu)
    if kq_cu:
        check("B1 cung tap view", sorted(k for k in kq_cu if not k.startswith("_")) == VIEWS)
        co_cham = []
        # B10 phan B V2 (DEM5-V2): hai view supply duoc bo sung cot line + NCC sau 3fa43aae (luat dat ten khoa
        # BAI 56 v5: tach ton kho / ton tren line / ton o NCC thanh khoa rieng); view stock them cot factory_stock_qty
        # (ton tai nha may, chi co khi khong hoi rieng line/NCC), view coverage them cot stock_qty (ton kho). Ban cu
        # khong co cac cot nay. Anh xa khoa cu tren TOAN BO khoa moi (ke ca cot moi) de nhan cu 'Tồn trên line' /
        # 'Tồn ở NCC' ra dung khoa moi; khoa moi nao khong co khoa cu doi ung phai nam trong danh sach cot moi nay.
        # Gia tri cac cot moi duoc kiem rieng o R/K va o test_dw_reader_pha2 (co y doi line+NCC); gia tri ton kho
        # cua coverage cung du lieu voi cot stock_qty cua view stock, so o B3 cua view do. Cac view khac van so
        # nghiem ngat y het.
        # KHOAN-E699 (a): supply.stock_dw gained the same split line/supplier columns as the two views above
        # (cc2c522, KHOAN-DEM5-B10B-V2, GS E113/E136); the old rows have no counterpart, so list them here.
        # KHOAN-E705 (b, GS E705): expected columns of supply.stock_dw are the real columns of
        # _view_stock_dw after d6d1c4a5, taken from its code (supply_service.py): the grouped-row literal
        # (material_code, material_name, unit, stock_qty, line_stock_qty, supplier_stock_qty) plus the
        # factoryCode added to every row; no factory_stock_qty. The pre-d6d1c4a5 probe run had no usable
        # rows for this view (nd null, bang_sl None on S2's d10m-6 measurement), so all seven count as new.
        _THEM_COT = {"supply.stock_line_ncc": ("line_stock_qty", "supplier_stock_qty", "factory_stock_qty"),
                      "supply.coverage_giao": ("line_stock_qty", "supplier_stock_qty", "stock_qty"),
                      "supply.stock_dw": ("material_code", "material_name", "unit", "stock_qty",
                                           "line_stock_qty", "supplier_stock_qty", "factoryCode")}
        for v in VIEWS:
            if v not in kq_cu:
                continue
            a, b = kq_cu[v], kq[v]
            k_moi = khoa_view(b)
            _them = _THEM_COT.get(v, ())
            if _them:
                check("B2b %s: cot moi co mat o hang moi" % v,
                      all(all(c in r for c in _them) for r in b["rows"]), k_moi)
            map_, hong = {}, []
            for k in khoa_view(a):
                m = k if k in k_moi else columns.khoa_theo_nhan(k, k_moi)
                if m is None:
                    hong.append(k)
                map_[k] = m
            check("B2 %s: moi khoa cu -> mot khoa moi duy nhat" % v,
                  not hong and len(set(map_.values())) == len(map_) and set(k_moi) - set(map_.values()) <= set(_them),
                  (hong, sorted(set(k_moi) - set(map_.values()) - set(_them))))
            check("B3 %s: hang bang nhau sau doi khoa" % v,
                  [{k: val for k, val in r.items() if k not in _them} for r in doi_khoa_cu(a["rows"], map_)] ==
                  [{k: val for k, val in r.items() if k not in _them} for r in b["rows"]])
            check("B4 %s: nhan_dinh (khong nguong) bang nhau tru truong ly do" % v, bo_ly_do(a["nd"]) == bo_ly_do(b["nd"]),
                  (json.dumps(bo_ly_do(a["nd"]), ensure_ascii=False)[:300],
                   json.dumps(bo_ly_do(b["nd"]), ensure_ascii=False)[:300]))
            check("B5 %s: nhan_dinh (co nguong gia dinh) bang nhau tru truong ly do" % v,
                  bo_ly_do(a["nd_nguong"]) == bo_ly_do(b["nd_nguong"]))
            check("B6 %s: co 'bang san luong' bang nhau" % v, a["bang_sl"] == b["bang_sl"], (a["bang_sl"], b["bang_sl"]))
            if json.dumps(b["nd_nguong"], ensure_ascii=False).count('"trang_thai"') and \
                    json.dumps(b["nd_nguong"]) != json.dumps(b["nd"]):
                co_cham.append(v)
        check("B7 bat bien co nghia: nguong gia dinh doi ket qua cham o lich PO / nhap / bien ban / do phu (%s)" % co_cham,
              {"views.schedule", "views.inbound", "views.reports", "supply.coverage"} <= set(co_cham), co_cham)
        g_cu, g_moi = kq_cu.get("_gop") or [], kq.get("_gop") or []
        check("B8 cung so ca gop", len(g_cu) == len(g_moi) == len(probe.CA_GOP))
        _vi_bang = {"mau_le_0", "khong_cach_gop", "khong_dong", "tich_khong_huu_han"}
        for c, m in zip(g_cu, g_moi):
            a, b = c["g"], m["g"]
            check("B9 %s/%s: so gop bang nhau (gop/tu/mau/gia_tri/so_dong)" % (m["ma_mong"], m["chi_so"]),
                  all(a.get(k) == b.get(k) for k in ("gop", "tu", "mau", "gia_tri", "so_dong")),
                  ({k: a.get(k) for k in ("gop", "tu", "mau", "gia_tri")}, {k: b.get(k) for k in ("gop", "tu", "mau",
                                                                                                 "gia_tri")}))
            check("B10 %s/%s: cach_gop cu == ktl.cach_gop vi" % (m["ma_mong"], m["chi_so"]),
                  a.get("cach_gop") == ktl.cach_gop(b["cach_gop_ma"], "vi"), (a.get("cach_gop"), b["cach_gop_ma"]))
            ma_moi = set(ma_trong(b.get("ly_do_ma")))
            if ma_moi and ma_moi <= _vi_bang:
                # ma khong mang ten cot / ten phan: cau vi giu y het chu cu
                check("B11 %s/%s: cau vi == ly_do cu" % (m["ma_mong"], m["chi_so"]),
                      a.get("ly_do") == ktl.ly_do_gop(b["ly_do_ma"], "vi"), (a.get("ly_do"), b["ly_do_ma"]))
            elif ma_moi:
                # v5 chu y: cau vi goi cot bang NHAN, phan tong bang chu (truoc in khoa / ma tho) -> so dong van giu
                s = ktl.ly_do_gop(b["ly_do_ma"], "vi")
                so_cu = sorted(re.findall(r"dòng (\d+)", a.get("ly_do") or ""))
                check("B12 %s/%s: cau vi moi giu so dong cua cau cu %s" % (m["ma_mong"], m["chi_so"], so_cu),
                      so_cu == sorted(re.findall(r"dòng (\d+)", s)) and bool(a.get("ly_do")), (a.get("ly_do"), s))
    elif not ok_goc:
        print("BO QUA B (khong giai nen duoc %s qua git archive)" % GOC)
finally:
    if tmp_goc.startswith(tempfile.gettempdir()) and os.path.basename(tmp_goc).startswith("bai56v5_goc_"):
        shutil.rmtree(tmp_goc, ignore_errors=True)  # chi thu muc tam do chinh test tao

# ============================================================================ E. dau-cuoi /analyze
logging.disable(logging.CRITICAL)
_SCHED = copy.deepcopy(kq.get("views.schedule", {}).get("rows") or [])[:6]
# Khong goi ten chi so trong cau: chinh_theo_bang_cu so ten chi so voi cot bang cu (OEE can du phut -> doi tuyen data)
_CAU_PT = {"vi": "trung bình của bảng vừa rồi là bao nhiêu", "en": "what is the average of the table above",
           "ko": "방금 표의 평균 oee는 얼마인가요"}
# en: du 2 tu chuc nang (locale_detect) -> luot en ca khi giao dien en
_CAU_LICH = {"vi": "lịch PO tháng 9 TMS", "en": "show me the PO schedule of TMS for this month", "ko": "TMS 9월 PO 일정"}


class PlannerLich(Planner):
    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "production_schedule", "action": "list", "group_by": None, "order_by": None, "limit": None,
               "metrics": None, "template_id": "views.schedule.default", "adapter": "views", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": probe.KY[0], "to": probe.KY[1]}}
        return {"data": copy.deepcopy(_SCHED), "count": len(_SCHED), "_execution_plan": dec, "_semantic_plan": None}


def hoi(client, text, plan, sid, lg, saved=None, bang=None):
    Groq.plan = plan
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    if bang is not None:
        FC.store["session:%s:last_result" % sid] = copy.deepcopy(bang)
        FC.store["session:%s:last_result_cat" % sid] = False
    Ctx.saved = dict(saved or {})
    Planner.requests = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"mesToken": "token-test-b111-gia", "locale": lg, "session_id": sid, "factoryCode": "TMS",
                                                                    "user_id": "nguoi-thu-b56v5"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


class _DbCtx:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *a):
        return False


install()
_goc = {"about": synthesis.answer_about_result, "planner": appmod.planner}
from app import history  # noqa: E402
from app.cache import redis_cache  # noqa: E402
from app.models import database  # noqa: E402

_goc_db = (database.get_db_session, history.owned_conversation, redis_cache.cache.get_last_result)


async def _about_none(*a, **k):
    return None


async def _so_huu(db, sid, uid):
    return None


try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    synthesis.answer_about_result = _about_none
    nc = {"factory_code": "TMS", "last_entity": "oee", "last_time_from": probe.KY[0], "last_time_to": probe.KY[1]}
    for lg in LG:
        code, b = hoi(client, _CAU_PT[lg], {"kind": "about_result", "phep_tinh": {"loai": "trung_binh", "cot": "oee_pct"}},
                      "b56v5-pt-" + lg, lg, saved=nc, bang=_OEE_THIEU)
        ct = str(b.get("chat_text") or "")
        ly = ktl.ly_do_gop(_g_oee["ly_do_ma"], lg)
        check("E1 %s /analyze hoi bang OEE thieu cot -> 200, cau 'khong gop duoc' cua ktl" % lg,
              code == 200 and ly in ct, (code, ct[:500]))
        check("E2 %s khoi phep tinh dung ngon ngu (tieu de ktl)" % lg,
              ktl.khoi_phep_tinh_nhan(lg)["tieu_de"].split("(")[0].strip() in ct, ct[:300])
        check("E3 %s khong lo khoa ky thuat / ma tho" % lg,
              "loss_minutes" not in ct and "thieu_cot" not in ct and "'ma'" not in ct, ct[:400])
        if lg != "vi":
            check("E4 %s chu khoi phep tinh khong co dau Viet" % lg,
                  not _DAU_VI.search(ct.split("\n\n")[0] if "\n\n" in ct else ct), ct[:400])
    synthesis.answer_about_result = _goc["about"]

    appmod.planner = PlannerLich
    # KHOAN-E699-V2 E5 (4d58046e, E312 no-read-time-from-text): the period comes only from the
    # ticket frame (ticket -> to_legacy_obj -> kiem_khung); a frameless fake plan asks the
    # period back. Each ticket carries the period in the question's own words, as in
    # test_b110_chap_nhan._ticket_for: named September -> 2026-09-01..30, this month ->
    # the running month. The expectation (a table) is unchanged.
    _TF_LICH = {"vi": tk.named_day("tháng 9", month="tháng 9"),
                "en": tk.calendar_period("this month", "thang", "nay"),
                "ko": tk.named_day("9\uc6d4", month="9\uc6d4")}
    for lg in LG:
        code, b = hoi(client, _CAU_LICH[lg], tk.ticket(tool="san_luong", factory="TMS", tf=_TF_LICH[lg]),
                      "b56v5-lich-" + lg, lg)
        bl = [x for x in (b.get("blocks") or []) if isinstance(x, dict)]
        bang = next((x for x in bl if x.get("type") == "table"), None)
        check("E5 %s /analyze lich PO -> 200, co bang" % lg, code == 200 and bang is not None, (code, str(b)[:400]))
        if not bang:
            continue
        sai = [(c["key"], c["label"]) for c in bang["columns"] if c["label"] != columns.nhan(c["key"], lg)]
        check("E6 %s nhan cot bang == columns.nhan(khoa, %s)" % (lg, lg), not sai, sai)
        check("E7 %s cot bang la khoa ky thuat ASCII" % lg, all(c["key"].isascii() for c in bang["columns"]))
        check("E8 %s co gantt, bar_detail la khoa co trong bang" % lg,
              any(x.get("type") == "gantt" for x in bl))
        f = next((x for x in bl if x.get("type") == "file"), None)
        check("E9 %s khoi file mang lang=%s, nhan theo ngon ngu" % (lg, lg),
              f is not None and ("lang=%s" % lg) in f.get("url", "") and f.get("label") == ktl.NHAN_TAI_BANG[lg],
              f)
        if lg != "vi":
            chu = [s for x in bl if x.get("type") != "text"
                   for s in chuoi_trong({k: v for k, v in x.items() if k not in ("rows", "content", "message",
                                                                                "status_map", "question")})
                   if _DAU_VI.search(bo_gia_tri_o(s, _SCHED))]
            check("E10 %s tieu de / nhan khoi khong co dau Viet" % lg, not chu, chu[:5])
    appmod.planner = _goc["planner"]

    # CSV: dong tieu de theo lang (U1 b)
    database.get_db_session = lambda: _DbCtx()
    history.owned_conversation = _so_huu

    async def _last(sid):
        return copy.deepcopy(_SCHED)

    redis_cache.cache.get_last_result = _last
    _keys = khoa_view({"rows": _SCHED})
    for lg in LG + ("fr", None):
        q = {"session_id": "b56v5-csv", "user_id": "nguoi-thu-b56v5"}
        if lg:
            q["lang"] = lg
        r = client.get("/export/last-result.csv", params=q, headers={"Authorization": "Bearer " + NS["API_KEY"]})
        dau = r.content.decode("utf-8-sig", "replace").splitlines()[0] if r.status_code == 200 else ""
        mong = ",".join(columns.nhan(k, lg or "vi") for k in _keys)
        check("E11 CSV lang=%s -> dong tieu de = nhan theo ngon ngu" % lg, r.status_code == 200 and dau == mong,
              (r.status_code, dau[:200], mong[:200]))
finally:
    database.get_db_session, history.owned_conversation, redis_cache.cache.get_last_result = _goc_db
    synthesis.answer_about_result = _goc["about"]
    appmod.planner = _goc["planner"]
    restore()

print("\n%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
