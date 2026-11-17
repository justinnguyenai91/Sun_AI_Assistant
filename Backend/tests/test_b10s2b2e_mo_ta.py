# -*- coding: utf-8 -*-
"""B10s2b2e — tach mo ta san_luong / tra_kho trong app/config/tools.yaml de cau "luot quet" toi duoc tra_kho.

  (a) tools.yaml doc duoc; desc moi chi ASCII (prompt bo dinh tuyen viet khong dau).
  (b) Co TRA_KHO_CHAT tat (nhieu dang: "0", rong, khong dat, "false", rac) -> _tool_lines() khong co tra_kho,
      dong san_luong co "LUOT QUET" (doi desc san_luong anh huong prod ca khi tat).
  (c) Co bat ("1", "true", " TRUE ", "yes", "on") -> co ca san_luong lan tra_kho; an_tra_kho() van giau tra_kho.
  (d) 23 ten / entity cong cu khong doi (+danh_sach_man_hinh dot-10 merge) (thu tu giu nguyen; +danh_muc KHOAN-NHOM-0811, GS E69; +scan_count KHOAN-SCAN-COUNT-CONG-CU-LLM-V2).

Chay: python tests/test_b10s2b2e_mo_ta.py (tu thu muc Backend). 0 Groq / MES / DB.
"""
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

from app.planner import tool_selector as ts  # noqa: E402

TOOLS_PATH = os.path.join(BACKEND, "app", "config", "tools.yaml")
# Chot luc viet (fb5daf4): doi desc khong duoc keo theo doi ten/entity -> query_builder/run_eval van khop
TEN_ENTITY = [
    ("san_luong", "production"), ("lich_san_xuat", "production_schedule"), ("loi", "defect"), ("oee", "oee"),
    ("dung_may", "loss_time"), ("nhap_kho", "goods_receipt"), ("xuat_kho", "goods_issue"),
    ("ton_kho", "inventory"), ("can_doi_vat_tu", "material_coverage"), ("nhu_cau", "material_demand"),
    ("kiem_tra", "inspection"), ("bien_ban_kiem_tra", "inspection_report"), ("bao_tri", "maintenance"),
    ("lich_bao_tri", "maintenance_schedule"), ("hang_dang_ve", "inbound_delivery"), ("hoi_sau", "root_cause"),
    ("truy_vet", "trace"), ("danh_muc", "catalogue"),  # KHOAN-NHOM-0811 danh_muc, GS E69
    ("scan_count", "scan_count"), ("dem_serial", "serial_count"), ("tra_kho", "warehouse_query"),
    ("man_hinh", "mes_screen"),  # 411A MES screen tool, GS E395 (E300)
    ("danh_sach_man_hinh", "mes_screen"),  # viewable-screen list (MAN-HINH-DUOC-XEM, kept by dot-10 merge)
]
CO_TAT = ["0", "", None, "false", "off", "no", " 0 ", "bat"]
CO_BAT = ["1", "true", " TRUE ", "yes", "on"]

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def dat_co(v):
    # None = khong dat bien moi truong (khac voi chuoi rong)
    if v is None:
        os.environ.pop("TRA_KHO_CHAT", None)
    else:
        os.environ["TRA_KHO_CHAT"] = v


def dong(lines, ten):
    return [ln for ln in lines.splitlines() if ln.startswith("- %s:" % ten)]


def case_a():
    with open(TOOLS_PATH, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    check("(a) yaml co danh sach tools", isinstance(doc, dict) and isinstance(doc.get("tools"), list))
    by = {t.get("name"): t for t in doc.get("tools") or [] if isinstance(t, dict)}
    for ten in ("san_luong", "tra_kho"):
        d = str((by.get(ten) or {}).get("desc") or "")
        check("(a) desc %s khong rong" % ten, bool(d))
        check("(a) desc %s chi ASCII" % ten, all(ord(ch) < 128 for ch in d))
    sl = str((by.get("san_luong") or {}).get("desc") or "")
    tk = str((by.get("tra_kho") or {}).get("desc") or "")
    check("(a) san_luong noi ro la so SAN PHAM", "SAN PHAM" in sl)
    check("(a) san_luong khong dem LUOT QUET", "KHONG dem so LUOT QUET" in sl)
    check("(a) tra_kho nhan LUOT QUET", "LUOT QUET" in tk)
    check("(a) tra_kho van cam so hom nay / thang dang chay", "KHONG dung cho so hom nay / thang dang chay" in tk)
    check("(a) tra_kho van chi KY DA DONG", "KY DA DONG" in tk)
    return doc


def case_b_c():
    goc = os.environ.get("TRA_KHO_CHAT")
    try:
        for v in CO_TAT:
            dat_co(v)
            tl = ts._tool_lines()
            check("(b) co=%r: khong co dong tra_kho" % (v,), not dong(tl, "tra_kho"))
            check("(b) co=%r: chu tra_kho khong lot vao prompt" % (v,), "tra_kho" not in tl)
            sl = dong(tl, "san_luong")
            check("(b) co=%r: dung 1 dong san_luong" % (v,), len(sl) == 1)
            check("(b) co=%r: san_luong co LUOT QUET" % (v,), bool(sl) and "LUOT QUET" in sl[0])
            check("(b) co=%r: 20 cong cu (B10b-2c them truy_vet, B66 them dem_serial, KHOAN-NHOM-0811 them danh_muc, GS E69; KHOAN-SCAN-COUNT them scan_count)" % (v,), len(ts.tools()) == 20)
        for v in CO_BAT:
            dat_co(v)
            tl = ts._tool_lines()
            tk = dong(tl, "tra_kho")
            check("(c) co=%r: co dung 1 dong tra_kho" % (v,), len(tk) == 1)
            check("(c) co=%r: tra_kho co LUOT QUET" % (v,), bool(tk) and "LUOT QUET" in tk[0])
            check("(c) co=%r: co dong san_luong" % (v,), len(dong(tl, "san_luong")) == 1)
            check("(c) co=%r: 21 cong cu (20 + tra_kho; danh_muc per GS E69; scan_count per KHOAN-SCAN-COUNT)" % (v,), len(ts.tools()) == 21)
            tok = ts.an_tra_kho(True)
            try:
                check("(c) co=%r + an_tra_kho: khong co tra_kho" % (v,), not dong(ts._tool_lines(), "tra_kho"))
            finally:
                ts.bo_an_tra_kho(tok)
            check("(c) co=%r: sau bo_an_tra_kho tra_kho quay lai" % (v,), len(dong(ts._tool_lines(), "tra_kho")) == 1)
    finally:
        dat_co(goc)


def case_d(doc):
    thuc = [(t.get("name"), t.get("entity")) for t in doc.get("tools") or [] if isinstance(t, dict)]
    check("(d) %d ten/entity giu nguyen va dung thu tu" % len(TEN_ENTITY), thuc == TEN_ENTITY)
    if thuc != TEN_ENTITY:
        print("     thuc te:", thuc)


doc = case_a()
case_b_c()
case_d(doc)

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
