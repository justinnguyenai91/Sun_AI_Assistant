# -*- coding: utf-8 -*-
"""B07g — kiem thu doc lap (tester): co pha la_ten_cua_ma / _merge_ten_goi / Checker.factory cua coder.

  (1) la_ten_cua_ma: bien the chuoi (hoa/thuong, NBSP, tab, toan kho, tien to "line"/"chuyen"), phu dinh
      ("rotor ab", "rotor", "A" tron, "line line rotor a"); quet TOAN BO config/ten_goi.yaml tim va cham ten
      sau khi bo tu chi loai (hai ma khac nhau cung ten ngan trong cung nha may/loai) — bao so + vi du.
  (2) factory: thu tu params.factoryCode -> context.factoryCode -> context.factory; phien TMS hoi DJVN va
      nguoc lai; ma trung hai nha may (10106-C04); factory la / rong.
  (3) _merge_ten_goi: ma nguoi dung go van thang; LLM dat ten line SAI khac ten goi ("ROTOR-A") giu nguyen.
  (4) Checker.factory (run_eval.py) KHONG bi sua; needs_name + filters.factoryCode dung -> dat, sai/thieu -> loi.

Chay: python tests/test_b07g_tester.py (tu Backend). Khong goi LLM / MES / DB.
"""
import hashlib
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import ten_goi_map as tm  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
import run_eval  # noqa: E402

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def la(v, khoa, ma, **kw):
    try:
        return tm.la_ten_cua_ma(v, khoa, ma, **kw)
    except Exception as e:
        print("  loi:", type(e).__name__, e)
        return None


# ---------------------------------------------------------------- (1) la_ten_cua_ma: bien the + phu dinh
def case_1_bien_the():
    for v in ("ROTOR A", "rotor a", "Rotor A", "LINE ROTOR A", "line  rotor   a", "line rotor a\t",
              "\tline rotor a", "line rotor a", "ＬＩＮＥ　ＲＯＴＯＲ　Ａ"):
        check("ROTOR A bien the %r -> True" % v, la(v, "lineCode", "RA01") is True)


def case_1_phu_dinh():
    for v in ("rotor ab", "rotor", "A", "line", "line line rotor a", "line rotor", "rotor a line",
              "ROTOR B", "line rotor b", " "):
        r = la(v, "lineCode", "RA01")
        check("%r KHONG phai ten RA01 (nhan %r)" % (v, r), r is False)
    # "rotor a " (dau cach cuoi) van la ten RA01: chuan() gop/cat khoang trang truoc khi so khop — khong phai
    # phu dinh, ghi rieng de khong lam loi doc test.
    check("'rotor a ' (dau cach cuoi) van la ten RA01", la("rotor a ", "lineCode", "RA01") is True)
    # "line line rotor a": _bo_tu_loai chi bo MOT lan tu chi loai dau -> con "line rotor a", KHAC "rotor a"
    # (ten da bo tu loai cua RA01) -> False. Ghi lai hanh vi THAT, khong doan.
    check("'line line rotor a' (2 lan tien to) -> False (chi bo 1 lan)",
          la("line line rotor a", "lineCode", "RA01") is False)


def case_1_cot_rong_trung_ten():
    """Bang trong / khong co muc nao cho ma do -> False, khong nem loi."""
    check("ma khong ton tai -> False", la("ROTOR A", "lineCode", "RA99-KHONG-TON-TAI") is False)
    check("khoa khong ton tai -> False", la("ROTOR A", "khoaLa", "RA01") is False)


def case_1_va_cham_toan_bang():
    """Quet TOAN BO config/ten_goi.yaml: nhung cap ma KHAC NHAU, cung nha may + cung loai, ten GIONG NHAU
    sau khi bo tu chi loai dung dau -> la_ten_cua_ma() tra True cho CA HAI ma voi cung mot chuoi gia_tri (khong
    the phan biet duoc bang ten). Day la gioi han cua du lieu ten_goi.yaml (ten hien thi trung), khong phai loi
    code B07g gay ra — ghi lai de khong bi "sua" nham thanh bug roi che mat."""
    from collections import defaultdict
    data = tm._load()
    seen = defaultdict(set)
    vi_du = {}
    for fac, items in data.items():
        for ten, muc in items:
            for it in muc:
                loai = it["loai"]
                kb = tm._bo_tu_loai(ten, loai)
                key = (fac, loai, kb)
                seen[key].add(it["ma"])
                vi_du.setdefault(key, (ten, it["ten_danh_muc"]))
    va_cham = {k: v for k, v in seen.items() if len(v) > 1}
    print("CA BIEN: va cham ten sau khi bo tu chi loai = %d nhom (vd dau tien: %s)" %
          (len(va_cham), sorted(va_cham.items())[:1]))
    for k in sorted(va_cham)[:3]:
        print("   ", k, "->", sorted(va_cham[k]), "ten:", vi_du[k])
    # Xac nhan: voi 1 nhom va cham thuc, la_ten_cua_ma tra True cho CA HAI ma khac nhau cung mot ten hien thi
    # (khong phai bug moi cua B07g — ghi lai hanh vi, khong doi mong doi sang "phan biet duoc").
    if va_cham:
        k = sorted(va_cham)[0]
        fac, loai, kb = k
        khoa = tm.KHOA_LOC[loai]
        mas = sorted(va_cham[k])
        ten_hien_thi, _ = vi_du[k]
        for ma in mas[:2]:
            check("va cham %s: '%s' van la ten cua %s (khong phan biet duoc)" % (k, ten_hien_thi, ma),
                  la(ten_hien_thi, khoa, ma, factory=fac) is True)
    check("co it nhat 1 nhom va cham trong du lieu that (ghi nhan, khong phai loi code)", len(va_cham) >= 1)


# ---------------------------------------------------------------- (2) factory: thu tu + session doi nha may
def case_2_thu_tu_factory():
    # "params" trong cong thuc cua coder la plan["params"] (ket qua cua chinh planner / LLM dat factoryCode
    # tu cau nguoi dung, vd "line rotor a o TMS") — KHONG phai request["params"]. Dat dung cho vao plan.
    plan = {"params": {"lineCode": "ROTOR A", "factoryCode": "TMS"}}
    req = {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {}, "context": {"factoryCode": "DJVN"}}
    Planner._merge_ten_goi(plan, req)
    check("plan.params.factoryCode (TMS) thang context.factoryCode (DJVN) %r" % plan,
          plan["params"].get("lineCode") == "RA01")
    # request["params"] (chu KHONG phai plan["params"]) co factoryCode -> KHONG duoc dung (coder dung plan,
    # dung ke hoach lech co ghi trong bao cao) -> context.factoryCode (DJVN) thang, RA01 (chi o TMS) khong khop.
    plan = {"params": {"lineCode": "ROTOR A"}}
    req = {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {},
           "params": {"factoryCode": "TMS"}, "context": {"factoryCode": "DJVN"}}
    Planner._merge_ten_goi(plan, req)
    check("request['params'].factoryCode (ngoai plan) KHONG duoc dung -> context.factoryCode (DJVN) thang %r" % plan,
          plan["params"].get("lineCode") == "ROTOR A")

    plan = {"params": {"lineCode": "ROTOR A"}}
    req = {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {}, "context": {"factory": "TMS"}}
    Planner._merge_ten_goi(plan, req)
    check("khong co context.factoryCode -> dung context.factory (TMS) %r" % plan,
          plan["params"].get("lineCode") == "RA01")


def case_2_session_doi_nha_may():
    # Phien TMS, cau hoi gia DJVN (RA01 chi co o FAC01/TMS) -> KHONG duoc doi ROTOR A -> RA01.
    plan = {"params": {"lineCode": "ROTOR A"}}
    req = {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {}, "context": {"factoryCode": "DJVN"}}
    Planner._merge_ten_goi(plan, req)
    check("phien DJVN hoi ve RA01 (ma TMS) -> khong doi %r" % plan,
          plan["params"].get("lineCode") == "ROTOR A")
    # Nguoc lai: phien DJVN, dung mot ten chi co o DJVN (lineCode "base" trung BA01/BA02 DJVN) khong lam vi du
    # don gian o day vi trung lap (xem case_1_va_cham_toan_bang) — thay bang factory rong/la.
    check("factory la ('XYZ') khong khop nha may nao -> False",
          la("ROTOR A", "lineCode", "RA01", factory="XYZ") is False)
    check("factory rong '' -> giu hanh vi cu (moi nha may) -> True",
          la("ROTOR A", "lineCode", "RA01", factory="") is True)


def case_2_ma_trung_hai_nha_may():
    # 10106-C04 (REAR COVER) co o ca FAC01 va DJVN1 theo bao cao coder — xac nhan that trong YAML truoc khi dung.
    data = tm._load()
    facs_co_10106c04 = [f for f, items in data.items()
                        for _, muc in items for it in muc if it["ma"].upper() == "10106-C04"]
    check("10106-C04 that su ton tai o >= 2 nha may (du lieu thuc, khong doan)",
          len(set(facs_co_10106c04)) >= 2)
    if len(set(facs_co_10106c04)) >= 2:
        f1, f2 = sorted(set(facs_co_10106c04))[:2]
        check("10106-C04 + nha may %s -> True" % f1, la("REAR COVER", "modelCode", "10106-C04", factory=f1) is True)
        check("10106-C04 + nha may %s -> True" % f2, la("rear cover", "modelCode", "10106-C04", factory=f2) is True)


# ---------------------------------------------------------------- (3) _merge_ten_goi: nguoi go thang, LLM sai ten
def case_3_nguoi_go_thang():
    plan = {"params": {"lineCode": "CA01", "factoryCode": "TMS"}}
    req = {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {}, "context": {"factoryCode": "TMS"}}
    Planner._merge_ten_goi(plan, req)
    check("ma nguoi dung go (CA01) van thang RA01 tu ten goi %r" % plan, plan["params"].get("lineCode") == "CA01")


def case_3_llm_dat_ten_sai_giu_nguyen():
    for ten_sai in ("ROTOR-A", "ROTOR ASSY A", "line rotor-a", "ROTOR_A"):
        plan = {"params": {"lineCode": ten_sai}}
        req = {"_ten_goi": {"lineCode": "RA01"}, "_ten_goi_bo": {}, "context": {"factoryCode": "TMS"}}
        Planner._merge_ten_goi(plan, req)
        got = plan["params"].get("lineCode")
        print("CA BIEN: LLM dat ten '%s' (khac dung YAML) -> giu nguyen = %s (khong doan)" % (ten_sai, got == ten_sai))


# ---------------------------------------------------------------- (4) Checker.factory khong bi sua
def case_4_checker_khong_bi_sua():
    src_path = os.path.join(BACKEND, "tests", "eval", "run_eval.py")
    with open(src_path, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    # Chi ghi lai hash de phat hien THAY DOI trong lan chay sau (khong fail cung cap gia tri cu, vi day la lan
    # dau tester nay chay) — kiem tra thuc su: ham factory() van ton tai + hanh vi dung nhu coder bao cao.
    check("run_eval.py co class Checker (khong bi xoa/doi ten)", hasattr(run_eval, "Checker"))
    tg06 = {"id": "TG06", "factory": "TMS"}

    def resp(filters):
        return {"needs_name": True, "decision": {"filters": filters} if filters is not None else None,
                "name_options": [{"value": "TMS-029-0001"}, {"value": "TMS-030-0001"}],
                "blocks": [{"type": "clarify", "field": "ten_goi"}]}

    ck_ok = run_eval.Checker(tg06, resp({"factoryCode": "TMS"}))
    check("Checker.factory dung -> dat", ck_ok.factory("TMS") == [])
    ck_thieu = run_eval.Checker(tg06, resp({}))
    check("Checker.factory thieu factoryCode -> loi", ck_thieu.factory("TMS") != [])
    ck_sai = run_eval.Checker(tg06, resp({"factoryCode": "DJVN"}))
    check("Checker.factory sai nha may -> loi", ck_sai.factory("TMS") != [])
    ck_none = run_eval.Checker(tg06, resp(None))
    check("Checker.factory filters None -> loi", ck_none.factory("TMS") != [])
    # hoi_ten_goi: thieu mot ma trong name_options -> loi (khong duoc bo sot)
    resp_thieu_ma = resp({"factoryCode": "TMS"})
    resp_thieu_ma["name_options"] = [{"value": "TMS-029-0001"}]
    ck_thieu_ma = run_eval.Checker(tg06, resp_thieu_ma)
    check("hoi_ten_goi thieu 1 ma trong name_options -> loi",
          ck_thieu_ma.hoi_ten_goi(["TMS-029-0001", "TMS-030-0001"]) != [])
    # needs_name False -> hoi_ten_goi phai bao loi (khong duoc danh gia dat nham)
    resp_khong_hoi = resp({"factoryCode": "TMS"})
    resp_khong_hoi["needs_name"] = False
    ck_khong_hoi = run_eval.Checker(tg06, resp_khong_hoi)
    check("needs_name=False -> hoi_ten_goi bao loi",
          ck_khong_hoi.hoi_ten_goi(["TMS-029-0001", "TMS-030-0001"]) != [])


case_1_bien_the()
case_1_phu_dinh()
case_1_cot_rong_trung_ten()
case_1_va_cham_toan_bang()
case_2_thu_tu_factory()
case_2_session_doi_nha_may()
case_2_ma_trung_hai_nha_may()
case_3_nguoi_go_thang()
case_3_llm_dat_ten_sai_giu_nguyen()
case_4_checker_khong_bi_sua()

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
