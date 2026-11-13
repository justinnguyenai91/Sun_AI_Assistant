# -*- coding: utf-8 -*-
"""B06 (G10.1) — graph danh muc kg_node / kg_edge: dung tren hai nha may, --check tinh lai doc lap, dot bien phai bi
bat, sun_core co view core.kg_* va di 4 buoc dung tap nut (khong nhay sang nha may kia).

Du lieu (tren nen _sun_core_base.start: line 1 / process 10 / tram 100 / vat tu 40 / PO 500 moi nha may):
  TMS: ma trung (line 1 + line 2 cung ma L01, vat tu 40 + 41 cung ma M1, doi tac 60 + 61 cung ma PT60); cay DELETED
  (plant 2 + team 2 DELETED van la nut + canh); process mo coi (12 tro line khong co, 13 tro line cua FAC02); may 31
  khong gan tram; cap BOM 40 -> 42 o HAI top model (40, 44) -> mot canh n_rows 2, bom_level nho nhat; nhap mua NCC 60 ->
  vat tu 41 hai lan (ncc_da_nhap n_rows 2, ngay dau/cuoi), nhap DELETED / nhap san xuat / NCC nha may khac -> khong canh.
  DJVN: cung id (line 1, PO 500, doi tac 60) nhung NCC 60 nhap vat tu 40 va them PO 501 tren line 1.
  B37 po_quet_tram: TMS PO 500 hai ca cung ngay cung tram, ma ca la (ca mac dinh), hai ngay, tram line khac; quet cuoi
  N / DELETED / PO DELETED khong canh. DJVN 4 luot PO 500 tram 100 (trung id) khong lan.
  B38 canh loi (po_co_loi / loi_hien_tuong / loi_linh_kien): xem seed_defects_tms; DJVN chi loi linh kien (tram 105).
  B39 canh dung may (may_dung / may_dung_vi / line_dung / line_dung_vi): xem seed_loss_tms; DJVN 1 lan dung may 32
  (trung id TMS), khong nguyen nhan. Dot bien: n_rows + 1, dong lap, ca NULL, level, xoa nut loss_cause, gop hai scope,
  KG_EDGE_SUM bo is_valid -> SAI.
  B40a canh xuat kho (po_nhan_vat_tu / line_nhan_vat_tu): xem seed_move_tms / seed_move_djvn (trung id ke hoach, dong
  xuat, PO, chuyen). Dot bien: n_rows + 1, dong lap, ca khac NULL, shift_defaulted true, first != last, xoa nut vat tu,
  KG_EDGE_SUM bo _KG_PO -> SAI.
  B40e walk_sql loc ngay / stop_types: mac dinh = chuoi vang (4 bo tham so); tren sun_core: on_date / khoang ngay bo
  canh ngoai khoang, canh moc NULL van di, nut loai bi chan co trong ket qua nhung khong lan; _check_walk WARNING.
  B40b canh NCC -> vat tu (ncc_giao_vat_tu / ncc_kiem_nhap): phan thuan kiem WHERE core_98_kg_n5 giong tung byte
  KG_EDGE_SUM, khai TIME / LEVEL / N_ROWS, level loi va level ma QC khong lan nghia; fixture nhap mua 8000 / 8001 ra
  canh giao (kiem va dot bien o test_build_core_kg_b40b_tester.py).
  Dot bien: doi level, level NULL, level o po_quet_tram, n_rows + 1, dong lap, cong lan product + part, xoa nut
  symptom, ca mac dinh o rel loi, po_quet_tram mat ca, first != last, WHERE KG_EDGE_SUM lech SQL -> SAI.

Container tam sun_test_<ngau nhien> (qua _fact_base.start_db), thu muc mkdtemp xoa qua dung bien do. Khong dung sun_dw.
Chay:  python tests/test_build_core_kg.py   (tu thu muc Backend). Khong goi Groq / MES.
"""
import io
import logging
import os
import secrets
import shutil
import sys
import tempfile

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from _fact_base import DB, IMAGE, docker_ok, restore_env, sh  # noqa: E402
from _sun_core_base import DJVN, SAVED_KEYS, Hoi, start  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# --------------------------------------------------------------------------- phan thuan
check("KG_TABLES nam cuoi ALL_TABLES", bc.KG_TABLES == ("kg_node", "kg_edge") and bc.ALL_TABLES[-2:] == bc.KG_TABLES)
# MHM-P2b1: detail_time KHONG la loai nut (chu SP chot Q3=b 24/10: gio nghi la thuoc tinh cua ca)
check("22 loai nut (B38 + symptom, B39 + loss_cause, MHM-P2b1 + cay Kho stock/zone/bin + cay Ca work_form/shift_info"
      " + Thiet bi/vat tu equipment_group/equipment_class/material_group sinh tu B)",
      bc.KG_NODE_TYPES == ("factory", "plant", "team", "group", "part", "line", "process", "work_station", "equipment",
                           "material", "partner", "po", "symptom", "loss_cause", "stock", "zone", "bin", "work_form",
                           "shift_info", "equipment_group", "equipment_class", "material_group"))
check("quan he: 8 tang cay + bom_con + 2 PO + ncc_da_nhap + po_quet_tram + 7 loi + 4 dung may + 2 xuat kho "
      "+ 2 NCC theo ngay + khieu nai + bao tri + dat mua B40d1 (khong con ncc_cap)",
      len(bc.KG_RELS) == 37 and {x for x in bc.KG_RELS if x[1] == "phan_loai"} == {  # MHM-P2b1: +3 canh phan_loai
          ("equipment_group", "phan_loai", "equipment_class"), ("equipment_class", "phan_loai", "equipment"),
          ("material_group", "phan_loai", "material")}
      and {x for x in bc.KG_RELS if x[1] == "chua"} >= {  # MHM-P2b1: +3 canh chua cay Kho/Ca (Q3=b: khong shift_info>detail_time)
          ("stock", "chua", "zone"), ("zone", "chua", "bin"), ("work_form", "chua", "shift_info")} and {x for x in bc.KG_RELS if x[1] in bc.KG_REL_PUR} == {
          ("partner", "ncc_dat_mua", "material")} and {x for x in bc.KG_RELS if x[1] in bc.KG_REL_CLAIM_MAINT} == {
          ("partner", "khieu_nai", "material"), ("line", "may_bao_tri", "equipment")} and {x for x in bc.KG_RELS if x[1] in bc.KG_REL_RECEIPT} == {
          ("partner", "ncc_giao_vat_tu", "material"), ("partner", "ncc_kiem_nhap", "material")} and {x for x in bc.KG_RELS if x[1] in bc.KG_REL_MOVE} == {
          ("po", "po_nhan_vat_tu", "material"), ("line", "line_nhan_vat_tu", "material")} and ("po", "po_quet_tram", "work_station") in bc.KG_RELS
      and {x for x in bc.KG_RELS if x[1] in ("po_co_loi", "loi_hien_tuong", "loi_linh_kien")} == {
          ("po", "po_co_loi", "work_station"), ("po", "po_co_loi", "process"), ("po", "po_co_loi", "line"),
          ("work_station", "loi_hien_tuong", "symptom"), ("work_station", "loi_linh_kien", "material"),
          ("process", "loi_linh_kien", "material"), ("line", "loi_linh_kien", "material")}
      and {x for x in bc.KG_RELS if x[1] in bc.KG_REL_LOSS} == {
          ("line", "may_dung", "equipment"), ("equipment", "may_dung_vi", "loss_cause"), ("po", "line_dung", "line"),
          ("line", "line_dung_vi", "loss_cause")}
      and ("partner", "ncc_da_nhap", "material") in bc.KG_RELS
      and not any(r == "ncc_cap" for _s, r, _d in bc.KG_RELS)
      and ("work_station", "chua", "equipment") in bc.KG_RELS and ("material", "bom_con", "material") in bc.KG_RELS)
# MHM-P2b1: SQL chay that (doan core_98_kg.sql cua load_sql(), manh cay KG sinh da ghep)
_sql98 = bc.load_sql().split("-- >>> core_98_kg.sql\n", 1)[1].split("\n-- >>> ", 1)[0]
_code98 = "\n".join(ln.split("--", 1)[0] for ln in _sql98.lower().splitlines())
check("core_98 khong jsonb / json", "json" not in _code98)
# B37: dieu kien "luot nao thanh canh" cua phep cong nguoc GIONG HET WHERE cua core_98_kg_n1
_n1 = " ".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, "core_98_kg_n1.sql"),
                                                   encoding="utf-8").read().splitlines())
_n1 = " ".join(_n1.split())
_sum = [x for x in bc.KG_EDGE_SUM if x[0] == "po_quet_tram"]
# B37b(4): + src_id (PO) trong khoa; B37b(2): + date IS NOT NULL o ca hai noi
check("KG_EDGE_SUM po_quet_tram: WHERE giong core_98_kg_n1, khoa (ngay, ca, PO, tram)",
      len(_sum) == 1 and "WHERE %s GROUP BY" % _sum[0][3].format(a="s", s="mes_core_new") in _n1
      and _sum[0][1] == "fact_production_scan" and "s.date IS NOT NULL" in _n1
      and _sum[0][2] == (("first_date", "date"), ("shift", "shift"), ("src_id", "po_id"), ("dst_id", "workstation_id"))
      and "GROUP BY s.po_id, s.workstation_id, s.date, s.shift, s.shift_defaulted" in _n1)
# B36: moi rel khai loai moc; su kien = 3 rel sinh tu fact, hieu luc = danh muc
check("KG_REL_TIME khai du moi rel cua KG_RELS, loai hop le",
      {r for _s, r, _d in bc.KG_RELS} == set(bc.KG_REL_TIME) and set(bc.KG_REL_TIME.values()) <= set(bc.KG_TIME_KINDS)
      and bc.KG_TIME_KINDS == ("su_kien", "hieu_luc"))
check("su_kien = po_tren_line, po_lam_model, ncc_da_nhap, po_quet_tram + 3 rel loi + 4 rel dung may + 2 xuat kho "
      "+ 2 NCC + dat mua",
      sorted(r for r, k in bc.KG_REL_TIME.items() if k == "su_kien") == [
          "khieu_nai", "line_dung", "line_dung_vi", "line_nhan_vat_tu", "loi_hien_tuong", "loi_linh_kien",
          "may_bao_tri", "may_dung", "may_dung_vi", "ncc_da_nhap", "ncc_dat_mua", "ncc_giao_vat_tu", "ncc_kiem_nhap",
          "po_co_loi",
          "po_lam_model", "po_nhan_vat_tu", "po_quet_tram", "po_tren_line"])
# B38: ba INSERT cua core_98_kg_n2 — WHERE giong het KG_EDGE_SUM, gop theo (hai dau, ngay, ca, level), n_rows = count(*)
_n2 = " ".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, "core_98_kg_n2.sql"),
                                                   encoding="utf-8").read().splitlines())
_n2 = " ".join(_n2.split())
_pt, _pi = bc.KG_DEFECT_PLACE_TYPE.format(a="d"), bc.KG_DEFECT_PLACE_ID.format(a="d")
_ins2 = _n2.split("INSERT INTO mes_core_new.kg_edge")[1:]
for _rel, _dst in (("po_co_loi", "d.po_id"), ("loi_hien_tuong", "d.symptom_id"), ("loi_linh_kien", "d.part_material_id")):
    _s = [x for x in bc.KG_EDGE_SUM if x[0] == _rel]
    _i = [x for x in _ins2 if "'%s'::text" % _rel in x]
    _grp = ("GROUP BY d.po_id, %s, %s, d.date, d.shift, d.level;" % (_pt, _pi) if _rel == "po_co_loi" else
            "GROUP BY %s, %s, %s, d.date, d.shift, d.level;" % (_pt, _pi, _dst))
    check("KG_EDGE_SUM %s: WHERE giong core_98_kg_n2, khoa (ngay, ca, level, hai dau), gop du level" % _rel,
          len(_s) == 1 and len(_i) == 1 and _s[0][1] == "fact_defect"
          and "WHERE %s GROUP BY" % _s[0][3].format(a="d", s="mes_core_new") in _i[0] and _grp in _i[0]
          and "count(*)::bigint" in _i[0] and "qty" not in _i[0] and "d.level::text" in _i[0]
          and "false, d.level::text" in _i[0]
          and [e for e, _f in _s[0][2]][:3] == ["first_date", "shift", "level"])
check("KG_EDGE_SUM loi: tham chieu noi ghi bang bieu thuc dung chung",
      all(dict(x[2]).get("dst_type" if x[0] == "po_co_loi" else "src_type") == bc.KG_DEFECT_PLACE_TYPE
          and dict(x[2]).get("dst_id" if x[0] == "po_co_loi" else "src_id") == bc.KG_DEFECT_PLACE_ID
          for x in bc.KG_EDGE_SUM if x[1] == "fact_defect"))
check("KG_REL_DAILY / SHIFT_OPTIONAL / LEVEL cua B38 + B39 (dung may: ca bat buoc, khong level)",
      bc.KG_REL_DAILY == ("po_quet_tram", "po_co_loi", "loi_hien_tuong", "loi_linh_kien", "may_dung", "may_dung_vi",
                          "line_dung", "line_dung_vi", "po_nhan_vat_tu", "line_nhan_vat_tu", "ncc_giao_vat_tu",
                          "ncc_kiem_nhap", "khieu_nai", "may_bao_tri", "ncc_dat_mua")
      and not set(bc.KG_REL_LOSS) & (set(bc.KG_REL_SHIFT_OPTIONAL) | set(bc.KG_REL_LEVEL))
      # B40a: xuat kho khong co ca nhung KHONG nam trong SHIFT_OPTIONAL (bat bien rieng: shift phai NULL)
      and bc.KG_REL_MOVE == ("po_nhan_vat_tu", "line_nhan_vat_tu")
      and not set(bc.KG_REL_MOVE) & (set(bc.KG_REL_SHIFT_OPTIONAL) | set(bc.KG_REL_LEVEL))
      # B40b: hai rel NCC cung khong ca (bat bien shift NULL), chi ncc_kiem_nhap mang level
      and bc.KG_REL_RECEIPT == ("ncc_giao_vat_tu", "ncc_kiem_nhap")
      and bc.KG_REL_NO_SHIFT == bc.KG_REL_MOVE + bc.KG_REL_RECEIPT + bc.KG_REL_CLAIM_MAINT + bc.KG_REL_PUR
      and not set(bc.KG_REL_RECEIPT) & set(bc.KG_REL_SHIFT_OPTIONAL)
      and bc.KG_REL_SHIFT_OPTIONAL == ("po_co_loi", "loi_hien_tuong", "loi_linh_kien")
      and bc.KG_REL_LEVEL == {"po_co_loi": ("product", "part"), "loi_hien_tuong": ("product",),
                              "loi_linh_kien": ("part",), "ncc_kiem_nhap": ("D024001", "D024002", "D024003"),
                              "khieu_nai": ("iqc", "pqc", "market"),
                              "may_bao_tri": ("D018001", "D018002", "D018003", "D018004")}
      and bc.EXPECTED_TYPES.get("kg_edge.level") == frozenset({"text"}))
# B40b: level mang HAI nghia tach bach — muc loi (product / part) chi o rel loi, ma QC (D024xxx) chi o ncc_kiem_nhap;
# hai tap khong giao nhau, khong rel nao tron ca hai (loc `level = 'product'` khong bao gio vo canh kiem nhap)
# B40c: khieu_nai (source) / may_bao_tri (app_status) la hai nghia thu ba / thu tu, kiem o test_build_core_kg_b40c.py
_lv_defect = {v for r, vs in bc.KG_REL_LEVEL.items() if r not in ("ncc_kiem_nhap",) + bc.KG_REL_CLAIM_MAINT
              for v in vs}
_lv_qc = set(bc.KG_REL_LEVEL["ncc_kiem_nhap"])
check("B40b: level loi {product, part} va level ma QC {D024001..3} khong giao nhau, moi rel chi mot nghia",
      _lv_defect == {"product", "part"} and _lv_qc == {"D024001", "D024002", "D024003"} and not _lv_defect & _lv_qc
      and all(set(vs) <= _lv_defect or set(vs) <= _lv_qc for r, vs in bc.KG_REL_LEVEL.items()
              if r not in bc.KG_REL_CLAIM_MAINT)
      and all(r in ("po_co_loi", "loi_hien_tuong", "loi_linh_kien") for r, vs in bc.KG_REL_LEVEL.items()
              if set(vs) & _lv_defect))
# B39b: MOT hang PO dung chung cho ca ba rel co PO (ban chep tay de lech nhau) + don vi n_rows khai du
_sum_w = {x[0]: x[3] for x in bc.KG_EDGE_SUM}
_PO_STR = "{a}.po_factory_code = {a}.factory AND {a}.po_id IN (SELECT o.po_id FROM {s}.fact_production_order o)"
check("B39b: _KG_PO dung chuoi PO, po_quet_tram / po_co_loi / line_dung ghep dung _KG_PO",
      bc._KG_PO == _PO_STR
      and _sum_w.get("po_quet_tram") == "{a}.workstation_id IS NOT NULL AND {a}.date IS NOT NULL AND " + bc._KG_PO
      and _sum_w.get("po_co_loi") == bc._KG_DEFECT_OK + " AND " + bc._KG_PO
      and _sum_w.get("line_dung") == bc._KG_LOSS_OK + "'production' AND " + bc._KG_LOSS_LINE + " AND " + bc._KG_PO)
_bc_src = open(bc.__file__, encoding="utf-8").read()
check("B39b: chuoi dieu kien PO chi xuat hien 1 lan trong build_core.py (%d)"
      % _bc_src.count("{a}.po_factory_code = {a}.factory"), _bc_src.count("{a}.po_factory_code = {a}.factory") == 1
      and _bc_src.count("fact_production_order o)") == 1)
check("B39b: moi rel cua KG_REL_DAILY co don vi n_rows trong KG_REL_N_ROWS %s"
      % sorted(set(bc.KG_REL_DAILY) - set(bc.KG_REL_N_ROWS)),
      set(bc.KG_REL_DAILY) <= set(bc.KG_REL_N_ROWS) and all(bc.KG_REL_N_ROWS[r] for r in bc.KG_REL_DAILY))
check("B39b: bon rel dung may: n_rows = so lan dung, phut lay sum(minutes) FILTER is_valid, khong lay n_rows",
      all(bc.KG_REL_N_ROWS.get(r, "").startswith("so lan dung") and "sum(minutes) FILTER (WHERE is_valid)"
          in bc.KG_REL_N_ROWS[r] and "KHONG lay n_rows" in bc.KG_REL_N_ROWS[r] for r in
          ("may_dung", "may_dung_vi", "line_dung", "line_dung_vi"))
      and bc.KG_REL_N_ROWS.get("po_quet_tram") == "so luot quet"
      and all(bc.KG_REL_N_ROWS.get(r) == "so dong loi" for r in ("po_co_loi", "loi_hien_tuong", "loi_linh_kien")))
check("core_98_kg: nut symptom tu dim_defect_symptom, kg_edge co cot level NULL",
      "select 'symptom', symptom_id::bigint" in _code98 and "from mes_core_new.dim_defect_symptom" in _code98
      and "null::text as level" in " ".join(_code98.split()))
# B39: bon INSERT cua core_98_kg_n3 — WHERE giong het KG_EDGE_SUM, gop theo (hai dau, ngay, ca, shift_defaulted),
# n_rows = count(*) (khong phut), level NULL, moi rel dung MOT scope
_n3 = " ".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, "core_98_kg_n3.sql"),
                                                   encoding="utf-8").read().splitlines())
_n3 = " ".join(_n3.split())
_ins3 = _n3.split("INSERT INTO mes_core_new.kg_edge")[1:]
check("core_98_kg_n3 dung 4 INSERT, khong nhac minutes / loss_time", len(_ins3) == 4 and "minutes" not in _n3
      and "loss_time " not in _n3.replace("fact_loss_time l", ""))
for _rel, _src, _dst, _scope in (("may_dung", "l.line_id", "l.equipment_id", "machine"),
                                 ("may_dung_vi", "l.equipment_id", "l.cause_id", "machine"),
                                 ("line_dung", "l.po_id", "l.line_id", "production"),
                                 ("line_dung_vi", "l.line_id", "l.cause_id", "production")):
    _s = [x for x in bc.KG_EDGE_SUM if x[0] == _rel]
    _i = [x for x in _ins3 if "'%s'::text" % _rel in x]
    check("KG_EDGE_SUM %s: WHERE giong core_98_kg_n3, khoa (ngay, ca, co mac dinh, hai dau), mot scope" % _rel,
          len(_s) == 1 and len(_i) == 1 and _s[0][1] == "fact_loss_time"
          and "WHERE %s GROUP BY" % _s[0][3].format(a="l", s="mes_core_new") in _i[0]
          and "GROUP BY %s, %s, l.date, l.shift, l.shift_defaulted;" % (_src, _dst) in _i[0]
          and "count(*)::bigint" in _i[0] and "l.shift::text, l.shift_defaulted, NULL::text FROM" in _i[0]
          and _s[0][3].startswith("{a}.is_valid AND {a}.scope = '%s' AND" % _scope) and _s[0][3].count("scope") == 1
          and bc.KG_LOSS_SCOPE[_rel] == _scope
          and _s[0][2] == (("first_date", "date"), ("shift", "shift"), ("shift_defaulted", "shift_defaulted"),
                           ("src_id", _src[2:]), ("dst_id", _dst[2:])))
# B40a: hai INSERT cua core_98_kg_n4 — WHERE giong het KG_EDGE_SUM (PO dung _KG_PO), gop theo (hai dau, ngay),
# n_rows = count(*) (khong qty), khong ca (NULL, false), level NULL; tinh lai doc lap khong doc cot moi cua core
_n4 = " ".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, "core_98_kg_n4.sql"),
                                                   encoding="utf-8").read().splitlines())
_n4 = " ".join(_n4.split())
_ins4 = _n4.split("INSERT INTO mes_core_new.kg_edge")[1:]
check("core_98_kg_n4 dung 2 INSERT, khong nhac qty", len(_ins4) == 2 and "qty" not in _n4)
for _rel, _src, _extra in (("po_nhan_vat_tu", "m.po_id", bc._KG_PO), ("line_nhan_vat_tu", "m.line_id", bc._KG_MOVE_LINE)):
    _s = [x for x in bc.KG_EDGE_SUM if x[0] == _rel]
    _i = [x for x in _ins4 if "'%s'::text" % _rel in x]
    check("KG_EDGE_SUM %s: WHERE giong core_98_kg_n4, khoa (ngay, hai dau), khong ca" % _rel,
          len(_s) == 1 and len(_i) == 1 and _s[0][1] == "fact_stock_move"
          and _s[0][3] == bc._KG_MOVE_OK + " AND " + _extra
          and "WHERE %s GROUP BY" % _s[0][3].format(a="m", s="mes_core_new") in _i[0]
          and "GROUP BY %s, m.material_id, m.date;" % _src in _i[0]
          and "count(*)::bigint, m.date, m.date, 'su_kien'::text, NULL::integer, NULL::text, false, NULL::text FROM"
          in _i[0]
          and _s[0][2] == (("first_date", "date"), ("src_id", _src[2:]), ("dst_id", "material_id"))
          and bc.KG_REL_N_ROWS.get(_rel, "").startswith("so dong xuat")
          and "sum(qty) cua fact_stock_move, KHONG lay n_rows" in bc.KG_REL_N_ROWS[_rel])
check("B40a: dong xuat thanh canh = GI + production + co ngay + vat tu noi duoc",
      bc._KG_MOVE_OK == "{a}.kind = 'GI' AND {a}.move_type = 'production' AND {a}.date IS NOT NULL AND "
                        "{a}.material_code IS NOT NULL")
_mv = bc._kg_edge_src_sql("FAC01", bc.KG_REL_MOVE)
check("B40a: tinh lai xuat kho doc public.t_good_issue_result qua move_filter('GI'), khong doc cot moi cua core",
      "public.t_good_issue_result g" in _mv and bc.move_filter("GI", "FAC01") in _mv
      and "public.t_md_production_gi_plan pg" in _mv and "t_md_shipping_gi_plan" in _mv
      and "fact_stock_move" not in _mv and "po_factory_code" not in _mv and ".po_id IS" not in _mv)
# B40b: hai INSERT cua core_98_kg_n5 — WHERE giong het KG_EDGE_SUM tung byte, gop theo (hai dau, ngay[, level]),
# n_rows = count(*) (khong qty), khong ca, level = qc_result tho; tinh lai doc public.* khong doc fact cua core
_n5 = " ".join(ln.split("--", 1)[0] for ln in open(os.path.join(bc.SQL_DIR, "core_98_kg_n5.sql"),
                                                   encoding="utf-8").read().splitlines())
_n5 = " ".join(_n5.split())
_ins5 = _n5.split("INSERT INTO mes_core_new.kg_edge")[1:]
check("core_98_kg_n5 dung 2 INSERT, khong nhac qty", len(_ins5) == 2 and "qty" not in _n5)
for _rel, _a, _fact, _grp, _lv, _keys in (
        ("ncc_giao_vat_tu", "m", "fact_stock_move", "GROUP BY m.partner_id, m.material_id, m.date;", "NULL::text",
         (("first_date", "date"), ("src_id", "partner_id"), ("dst_id", "material_id"))),
        ("ncc_kiem_nhap", "i", "fact_inspection", "GROUP BY i.partner_id, i.material_id, i.date, i.qc_result;",
         "i.qc_result::text", (("first_date", "date"), ("level", "qc_result"), ("src_id", "partner_id"),
                               ("dst_id", "material_id")))):
    _s = [x for x in bc.KG_EDGE_SUM if x[0] == _rel]
    _i = [x for x in _ins5 if "'%s'::text" % _rel in x]
    check("KG_EDGE_SUM %s: WHERE giong tung byte core_98_kg_n5, khoa %s, khong ca" % (_rel, [e for e, _f in _keys]),
          len(_s) == 1 and len(_i) == 1 and _s[0][1] == _fact
          and "FROM mes_core_new.%s %s WHERE %s GROUP BY" % (_fact, _a, _s[0][3].replace("{a}", _a)) in _i[0]
          and _i[0].split(" WHERE ", 1)[1].split(" GROUP BY", 1)[0] == _s[0][3].replace("{a}", _a)
          and _grp in _i[0]
          and ("count(*)::bigint, %s.date, %s.date, 'su_kien'::text, NULL::integer, NULL::text, false, %s FROM"
               % (_a, _a, _lv)) in _i[0]
          and "'partner'::text, %s.partner_id::bigint" % _a in _i[0]
          and _s[0][2] == _keys and bc.KG_REL_TIME.get(_rel) == "su_kien" and bc.KG_REL_N_ROWS.get(_rel)
          and "KHONG lay n_rows" in bc.KG_REL_N_ROWS[_rel])
check("B40b: nhap thanh canh NCC chi GR mua (khong RT), co ngay, vat tu + NCC noi duoc",
      bc._KG_RECEIPT_GR == "{a}.kind = 'GR' AND {a}.move_type = 'purchase' AND {a}.date IS NOT NULL AND "
                           "{a}.material_code IS NOT NULL AND {a}.partner_id IS NOT NULL" and "RT" not in bc._KG_RECEIPT_GR)
check("B40b: kiem thanh canh = theo ke hoach mua, qc_result IN dung ba ma KG_REL_LEVEL (sinh tu hang so)",
      bc._KG_RECEIPT_QC.endswith("{a}.qc_result IN (%s)" % bc._lits(bc.KG_REL_LEVEL["ncc_kiem_nhap"]))
      and bc._KG_RECEIPT_QC.startswith("{a}.inspect_kind = 'plan' AND {a}.move_type = 'purchase' AND ")
      and "{a}.partner_id IS NOT NULL" in bc._KG_RECEIPT_QC)
check("B40b: n_rows don vi rieng (dong nhap mua / lan kiem), khong phai so luong",
      bc.KG_REL_N_ROWS["ncc_giao_vat_tu"].startswith("so dong nhap mua")
      and bc.KG_REL_N_ROWS["ncc_kiem_nhap"].startswith("so lan kiem"))
for _fac in ("FAC01", "DJVN1"):
    _rc = bc._kg_edge_src_sql(_fac, bc.KG_REL_RECEIPT)
    check("B40b %s: tinh lai NCC doc public.t_good_receipt_result qua move_filter('GR') + t_inspection_gr_plan_result "
          "qua fact_filter, khong doc fact cua core / bang RT" % _fac,
          "public.\"t_good_receipt_result\" r" in _rc and bc.move_filter("GR", _fac) in _rc
          and "public.t_inspection_gr_result i JOIN public.t_inspection_gr_plan_result pr" in _rc
          and bc.fact_filter("fact_inspection", _fac) in _rc and "public.t_md_purchase_gr_plan pu" in _rc
          and "fact_stock_move" not in _rc and "fact_inspection" not in _rc and "move_type" not in _rc
          and "partner_id" not in _rc and "t_stock_movement_adjustment_history" not in _rc
          and "q.qc IN ('D024001', 'D024002', 'D024003')" in _rc)
check("B40b: kieu cot partner_id cua hai fact nguon",
      bc.EXPECTED_TYPES.get("fact_stock_move.partner_id") == frozenset({"bigint"})
      and bc.EXPECTED_TYPES.get("fact_inspection.partner_id") == frozenset({"bigint"}))
check("B40b: phep tinh lai fact_inspection so ca partner_id",
      # B40g: cot lan kiem dau noi sau partner_id trong CTE c
      "pur_order_no AS po, partner_id AS pid" in bc._insp_keys_sql("FAC01") and "pt.i_partner_code_id AS pid" in bc._insp_keys_sql("FAC01"))
check("B40a: kieu cot moi fact_stock_move",
      bc.EXPECTED_TYPES.get("fact_stock_move.line_id") == frozenset({"bigint"})
      and bc.EXPECTED_TYPES.get("fact_stock_move.po_id") == frozenset({"bigint"})
      and bc.EXPECTED_TYPES.get("fact_stock_move.po_factory_code") == frozenset({"character varying", "text"}))
check("core_98_kg: nut loss_cause tu dim_loss_cause, ma NULL",
      "select 'loss_cause', loss_cause_id::bigint, null::text, loss_cause::text" in " ".join(_code98.split())
      and "from mes_core_new.dim_loss_cause" in _code98
      and ("loss_cause", "public.t_loss_cause", "loss_cause_id", "NULL", "loss_cause", "i_state") in bc.KG_NODE_SOURCE)
check("kieu kg_edge.time_kind = text",bc.EXPECTED_TYPES.get("kg_edge.time_kind") == frozenset({"text"}))
check("core_98 bom_con doc i_valid_from cua flatting_bom, ep kieu an toan; khong doc t_md_bom.i_valid_from",
      "public.t_md_flatting_bom" in _code98 and "pg_input_is_valid(btrim(x.i_valid_from), 'date')" in _code98
      and "t_md_bom" not in _code98.replace("t_md_bom.i_valid_from", "").replace("t_md_flatting_bom", "")
      and "i_dte_log_i" not in _code98.split("dim_bom b", 1)[1].split("union all", 1)[0])
check("core_98 ghi ro ncc_da_nhap SUY tu nhap mua, cho ncc_bao_gia sau",
      "suy tu nhap mua" in _sql98.lower() and "ncc_bao_gia" in _sql98 and "'ncc_da_nhap'" in _sql98)
try:
    bsc.walk_sql("FAC02", "line", 1)
    check("walk_sql tu choi ma nha may la", False)
except bc.CoreError:
    check("walk_sql tu choi ma nha may la", True)
_w = bsc.walk_sql("FAC01", "line", 1)
check("walk_sql: WITH RECURSIVE, 4 buoc, factory o ca hai chieu",
      _w.startswith("WITH RECURSIVE") and "w.d < 4" in _w and _w.count("e.factory = 'FAC01'") == 2)
# B40e: khong truyen tham so moi -> SQL giong het tung byte ban truoc (chuoi vang chup tu sun/job 4990745)
_GOLD = ("WITH RECURSIVE w(t, i, d) AS (SELECT '{t}'::text, ({i})::bigint, 0 UNION SELECT n.t, n.i, w.d + 1 FROM w "
         "CROSS JOIN LATERAL (SELECT e.dst_type AS t, e.dst_id AS i FROM \"core\".kg_edge e WHERE e.factory = '{f}' AND "
         "e.src_type = w.t AND e.src_id = w.i UNION ALL SELECT e.src_type, e.src_id FROM \"core\".kg_edge e WHERE "
         "e.factory = '{f}' AND e.dst_type = w.t AND e.dst_id = w.i) n WHERE w.d < {s}) SELECT DISTINCT t || ':' || i "
         "FROM w")
# MHM-P2b1 (P8, Q8=a): walk bo rel di_walk: false cua B (phan_loai) o CA HAI nhanh; bo loc -> chuoi vang cu tung byte
_LOC = " AND e.rel NOT IN (%s)" % ", ".join("'%s'" % r for r in bc.KG_WALK_BO_REL)
check("MHM-P2b1 KG_WALK_BO_REL == ('phan_loai',) (sinh tu B)", bc.KG_WALK_BO_REL == ("phan_loai",))
_GOLD_CU = _GOLD
_GOLD = _GOLD_CU.replace("e.src_id = w.i UNION", "e.src_id = w.i%s UNION" % _LOC).replace(
    "e.dst_id = w.i) n", "e.dst_id = w.i%s) n" % _LOC)
check("MHM-P2b1 walk_sql: loc rel o dung 2 cho, bo loc == chuoi vang cu",
      bsc.walk_sql("FAC01", "line", 1).count(_LOC) == 2
      and bsc.walk_sql("FAC01", "line", 1).replace(_LOC, "") == _GOLD_CU.format(t="line", i=1, f="FAC01", s=4))
for _a, _k, _g in ((("FAC01", "line", 1), {}, dict(t="line", i=1, f="FAC01", s=4)),
                   (("DJVN1", "po", 500), dict(steps=1), dict(t="po", i=500, f="DJVN1", s=1)),
                   (("FAC01", "material", -9223372036854775808), dict(steps=0),
                    dict(t="material", i=-9223372036854775808, f="FAC01", s=0)),
                   (("DJVN1", "work_station", "42"), dict(steps=10), dict(t="work_station", i=42, f="DJVN1", s=10))):
    _k0 = dict(_k, on_date=None, date_from=None, date_to=None, stop_types=None)
    check("B40e walk_sql%r %r mac dinh = chuoi vang (ke ca truyen None tuong minh)" % (_a, _k),
          bsc.walk_sql(*_a, **_k) == _GOLD.format(**_g) == bsc.walk_sql(*_a, **_k0))
import datetime as _dt  # noqa: E402
_wd = bsc.walk_sql("FAC01", "line", 1, on_date=_dt.date(2026, 9, 18))
_EDGE_D = (" AND (e.first_date IS NULL OR e.first_date <= DATE '2026-09-18') AND (e.last_date IS NULL OR "
           "e.last_date >= DATE '2026-09-18')")
check("B40e on_date: dieu kien ngay o CA HAI nhanh UNION ALL, NULL di qua",
      _wd.count(_EDGE_D) == 2 and _wd.replace(_EDGE_D, "") == _GOLD.format(t="line", i=1, f="FAC01", s=4))
_wr = bsc.walk_sql("FAC01", "line", 1, date_from=_dt.date(2026, 7, 1), date_to=_dt.date(2026, 8, 29))
check("B40e date_from/date_to: first_date <= date_to, last_date >= date_from",
      _wr.count("e.first_date <= DATE '2026-08-29') AND (e.last_date IS NULL OR e.last_date >= DATE '2026-07-01')") == 2)
_ws = bsc.walk_sql("FAC01", "line", 1, stop_types=["material", "line", "material"])
check("B40e stop_types: nut dau luon lan, loai sap xep + bo trung, chi o phan de quy",
      _ws == _GOLD.format(t="line", i=1, f="FAC01", s=4).replace(
          "WHERE w.d < 4)", "WHERE w.d < 4 AND (w.d = 0 OR w.t NOT IN ('line', 'material')))")
      and bsc.walk_sql("FAC01", "line", 1, stop_types=("line", "material")) == _ws)
check("B40e KG_WALK_WARN_MS = 500 < KG_WALK_MAX_MS", bsc.KG_WALK_WARN_MS == 500 and bsc.KG_WALK_WARN_MS < bsc.KG_WALK_MAX_MS)


class _Grab(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.recs = []

    def emit(self, record):
        self.recs.append(record)


def _walk_with_ms(ms):
    """_check_walk voi _psql / _reader gia (khong Postgres): moi nha may do ra `ms` -> (errs, cac WARNING)."""
    p0, r0, lv0, pr0 = bsc._psql, bsc._reader, bsc.log.level, bsc.log.propagate
    g = _Grab()
    bsc.log.addHandler(g)
    bsc.log.setLevel(logging.DEBUG)
    # ban ghi da qua muc cua logger con van toi handler cua root bat ke muc root -> tat de khong in ra
    bsc.log.propagate = False
    try:
        # B40f(3): cau tim ngay cho walk loc on_date -> rong (khong do them, khong log WARNING)
        bsc._psql = lambda sql, *a, **k: [] if "max(first_date)" in sql else ["line|4"]
        bsc._reader = lambda sql, what: ("12" if sql.startswith("SELECT count(*)") else
                                         "Planning Time: 0.1 ms\nExecution Time: %.3f ms" % ms)
        errs = bsc._check_walk({})
    finally:
        bsc._psql, bsc._reader = p0, r0
        bsc.log.removeHandler(g)
        bsc.log.setLevel(lv0)
        bsc.log.propagate = pr0
    return errs, [r.getMessage() for r in g.recs if r.levelno == logging.WARNING]


for _ms, _nw, _ne in ((499.9, 0, 0), (500.0, 2, 0), (999.9, 2, 0), (1000.0, 0, 2)):
    _e, _wn = _walk_with_ms(_ms)
    check("B40e _check_walk %.1f ms -> %d WARNING, %d loi (%s | %s)" % (_ms, _nw, _ne, _wn, _e),
          len(_wn) == _nw and len(_e) == _ne and all("nguong canh bao" in x for x in _wn))

# B38: canh loi them hien tuong 70 / 71 (tram 100), vat tu 41 (cong doan 10) -> NCC 60 o buoc 4
TMS_WALK = {"line:1", "part:1", "process:10", "po:500", "group:1", "line:2", "work_station:100", "material:40", "team:1",
            "process:11", "equipment:30", "material:42", "plant:1", "work_station:101", "material:43", "symptom:70",
            "symptom:71", "material:41", "partner:60",
            # B39: may 32 (may_dung), nguyen nhan 90 / 91 (line_dung_vi)
            "equipment:32", "loss_cause:90", "loss_cause:91"}
DJVN_WALK = {"line:1", "process:10", "po:500", "po:501", "work_station:100", "material:40", "partner:60",
             "work_station:105", "equipment:32"}
TMS_NODES = {"factory": 1, "plant": 2, "team": 2, "group": 1, "part": 1, "line": 2, "process": 4, "work_station": 2,
             "equipment": 3, "material": 5, "partner": 2, "po": 2, "symptom": 3, "loss_cause": 2,
             # MHM-P2b1: fixture co 1 bin + 2 shift_info (ca cua luot quet) -> thanh nut cay Kho/Ca (khong cha -> khong canh)
             "bin": 1, "shift_info": 2}
TMS_EDGES = {"factory|chua|plant": 2, "plant|chua|team": 2, "team|chua|group": 1, "group|chua|part": 1,
             "part|chua|line": 2, "line|chua|process": 2, "process|chua|work_station": 2,
             "work_station|chua|equipment": 1, "material|bom_con|material": 2, "po|po_tren_line|line": 1,
             "po|po_lam_model|material": 1, "partner|ncc_da_nhap|material": 1, "po|po_quet_tram|work_station": 5,
             # B38
             "po|po_co_loi|work_station": 4, "po|po_co_loi|process": 1, "work_station|loi_hien_tuong|symptom": 2,
             "work_station|loi_linh_kien|material": 4, "process|loi_linh_kien|material": 1,
             "line|loi_linh_kien|material": 1,
             # B39
             "line|may_dung|equipment": 3, "equipment|may_dung_vi|loss_cause": 3, "po|line_dung|line": 2,
             "line|line_dung_vi|loss_cause": 4,
             # B40a
             "po|po_nhan_vat_tu|material": 2, "line|line_nhan_vat_tu|material": 3,
             # B40b: nhap mua 8000 (05/09) + 8001 (01/09) NCC 60 -> vat tu 41 -> hai ngay, hai canh; fixture khong kiem
             "partner|ncc_giao_vat_tu|material": 2}


# B36: [so canh, co first_date, co last_date] theo "nha may|rel"
TMS_TIME = {"FAC01|chua": [13, 13, 2], "FAC01|bom_con": [2, 1, 0], "FAC01|po_tren_line": [1, 1, 1],
            "FAC01|po_lam_model": [1, 1, 1], "FAC01|ncc_da_nhap": [1, 1, 1], "FAC01|po_quet_tram": [5, 5, 5],
            "FAC01|po_co_loi": [5, 5, 5], "FAC01|loi_hien_tuong": [2, 2, 2], "FAC01|loi_linh_kien": [6, 6, 6],
            "FAC01|may_dung": [3, 3, 3], "FAC01|may_dung_vi": [3, 3, 3], "FAC01|line_dung": [2, 2, 2],
            "FAC01|line_dung_vi": [4, 4, 4], "FAC01|po_nhan_vat_tu": [2, 2, 2],
            "FAC01|line_nhan_vat_tu": [3, 3, 3], "FAC01|ncc_giao_vat_tu": [2, 2, 2]}
DJVN_TIME = {"DJVN1|chua": [4, 4, 0], "DJVN1|po_tren_line": [2, 2, 2], "DJVN1|po_lam_model": [2, 2, 2],
             "DJVN1|ncc_da_nhap": [1, 1, 1], "DJVN1|po_quet_tram": [1, 1, 1], "DJVN1|po_co_loi": [1, 1, 1],
             "DJVN1|loi_linh_kien": [1, 1, 1], "DJVN1|may_dung": [1, 1, 1], "DJVN1|po_nhan_vat_tu": [1, 1, 1],
             "DJVN1|line_nhan_vat_tu": [1, 1, 1], "DJVN1|ncc_giao_vat_tu": [1, 1, 1]}
_TREE_TABLES = ("t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line", "t_md_process",
                "t_md_work_station", "t_md_equipment_id")


def fix_dates(qt, qd):
    """Moc co dinh (insert mac dinh now() cho cot timestamp NOT NULL -> ngay chay test, khong so duoc)."""
    for q in (qt, qd):
        q("; ".join("UPDATE public.%s SET i_dte_log_i = '2026-01-10 08:00', i_dte_log_u = '2026-01-10 08:00'" % t
                    for t in _TREE_TABLES))
    qt("UPDATE public.t_md_factory SET i_dte_log_i = '2025-12-01 10:00'; "
       "UPDATE public.t_md_plant SET i_dte_log_i = '2026-01-05 09:00' WHERE plant_id = 1; "
       "UPDATE public.t_md_plant SET i_dte_log_i = '2025-11-01 08:00', i_dte_log_u = '2026-03-15 23:30' "
       "WHERE plant_id = 2; "
       "UPDATE public.t_md_team SET i_dte_log_i = '2026-02-01 00:00', i_dte_log_u = '2026-02-01 00:00' WHERE team_id = 2; "
       "UPDATE public.t_md_line SET i_dte_log_u = '2026-06-01 10:00' WHERE line_id = 2; "
       # bay: ngay trai phang va valid_from cua dong model KHONG phai ngay hieu luc cap cha-con
       "UPDATE public.t_md_flatting_bom SET i_dte_log_i = '2020-01-01 00:00'; "
       "UPDATE public.t_md_bom SET i_valid_from = '2019-01-01'; "
       "UPDATE public.t_md_flatting_bom SET i_valid_from = CASE i_bom_id WHEN 60 THEN '2026-02-01' "
       "WHEN 61 THEN '2025-10-05' WHEN 62 THEN 'abc' WHEN 64 THEN '46083' WHEN 63 THEN '2026-02-30' END; "
       "UPDATE public.t_md_production_order SET i_actual_start_time = '2026-09-15 22:00', "
       "i_actual_end_time = '2026-09-20 06:00' WHERE i_prod_order_id = 500")
    qd("UPDATE public.t_md_production_order SET i_actual_start_time = '2026-09-18 07:00', i_actual_end_time = NULL "
       "WHERE i_prod_order_id = 500")


def seed_tms(T):
    ins = T.ins
    ins("t_md_factory", factory_id=1, i_name="TMS", i_state="RUNNING")
    ins("t_md_plant", plant_id=1, factory_id=1, i_code="PL1", i_name="plant 1", i_state="RUNNING")
    # cay DELETED: van la nut, van co canh (cau hoi tu loc state)
    ins("t_md_plant", plant_id=2, factory_id=1, i_code="PL2", i_name="plant 2", i_state="DELETED")
    ins("t_md_team", team_id=1, plant_id=1, i_code="TM1", i_name="team 1", i_state="RUNNING")
    ins("t_md_team", team_id=2, plant_id=2, i_code="TM2", i_name="team 2", i_state="DELETED")
    ins("t_md_group", group_id=1, team_id=1, i_code="GR1", i_name="group 1", i_state="RUNNING")
    ins("t_md_part", part_id=1, group_id=1, i_code="PA1", i_name="part 1", i_state="RUNNING")
    ins("t_md_line", line_id=2, part_id=1, i_code="L01", i_name="line 2 trung ma", i_state="HIDDEN")
    ins("t_md_process", process_id=11, line_id=2, i_code="P1", name="p11", final_yn="Y", i_state="RUNNING")
    ins("t_md_process", process_id=12, line_id=99, i_code="P9", name="mo coi", final_yn="N", i_state="RUNNING")
    ins("t_md_process", process_id=13, line_id=1, line_i_factory_code="FAC02", i_code="P13", name="line nha may khac",
        final_yn="N", i_state="DELETED")
    ins("t_md_work_station", workstation_id=101, process_id=11, i_code="W2", i_name="w101", i_state="RUNNING")
    ins("t_md_equipment_id", i_equipment_id_id=30, i_code="EQ30", i_name="may 30", i_state="RUNNING",
        i_equipment_workstation_id=100)
    ins("t_md_equipment_id", i_equipment_id_id=31, i_code="EQ31", i_name="may khong tram", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=41, i_code="M1", i_name="m1 trung ma", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=42, i_code="M2", i_name="m2", i_state="RUNNING")
    ins("t_md_material_master", i_material_master_id=43, i_code="M3", i_name="m3", i_state="HIDDEN")
    ins("t_md_material_master", i_material_master_id=44, i_code="M4", i_name="top 44", i_state="RUNNING")
    fb = lambda bid, top, par, chi, lv: ins("t_md_flatting_bom", i_bom_id=bid, material_top_model_code_id=top,  # noqa
                                            material_parent_code_id=par, material_child_code_id=chi, level=lv,
                                            total_qty=1, i_state="RUNNING")
    fb(60, 40, 40, 42, 1)
    fb(61, 44, 40, 42, 2)   # cung cap 40 -> 42 duoi top khac -> n_rows 2, bom_level 1
    fb(62, 40, 42, 43, 2)
    fb(64, 40, 42, 43, 3)   # cung top 40 lap lai -> n_rows van 1, bom_level 2
    fb(63, 40, 40, 999, 1)  # con khong co trong danh muc -> khong canh
    # PO 501: line / model khong noi duoc -> chi la nut; PO 502 DELETED -> khong nut
    ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO1", line_id=99, model_id=999,
        i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state="RUNNING")
    ins("t_md_production_order", i_prod_order_id=502, i_prod_order_no="PO2", line_id=1, model_id=42,
        i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state="DELETED")
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=61, i_code="PT60", i_national_name="Cong ty A trung ma", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    plan = lambda pid, mid: ins("t_md_good_receipt_plan", i_gr_plan_id=pid, gr_no="GR%d" % pid,  # noqa: E731
                                plan_date="2026-09-01", plan_qty=10, gr_type="D020001", material_id=mid,
                                i_state="RUNNING")
    res = lambda rid, pid, d, st="RUNNING": ins("t_good_receipt_result", gr_result_id=rid, i_gr_plan_id=pid,  # noqa
                                                label_id=rid, label_no="LB%d" % rid, bin_id=1, i_good_receipt_qty=5,
                                                i_good_receipt_date=d, i_state=st)
    plan(800, 41)
    ins("t_md_purchase_gr_plan", i_gr_plan_id=800, pur_order_no="PUR800", supplier_id=60)
    res(8000, 800, "2026-09-05")
    res(8001, 800, "2026-09-01")
    plan(801, 42)
    ins("t_md_purchase_gr_plan", i_gr_plan_id=801, pur_order_no="PUR801", supplier_id=61)
    res(8002, 801, "2026-09-02", "DELETED")
    plan(802, 43)
    ins("t_md_production_gr_plan", i_gr_plan_id=802, line_id=1, prod_order_id=500)
    res(8003, 802, "2026-09-02")
    plan(803, 43)
    ins("t_md_purchase_gr_plan", i_gr_plan_id=803, pur_order_no="PUR803", supplier_id=61,
        supplier_factory_code="FAC02")
    res(8004, 803, "2026-09-02")
    # B37 luot quet (nen: 1001..1003 PO 500 tram 100 ngay 17/09 ca D001001): ca thu hai cung ngay cung tram -> canh
    # rieng; ma ca la -> ca 1 + shift_defaulted, canh rieng; ngay 18/09 -> canh rieng; tram 101 thuoc line 2 (PO 500
    # tren line 1) van co canh; quet cuoi N / DELETED / PO DELETED (502, khong la nut) -> khong canh
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    T.scan(1010, i_shift="D001002", i_serial_qty=40, scan_type="MANUAL")
    T.scan(1011, i_shift="D009999")
    T.scan(1012, i_scan_date="2026-09-18", i_scan_time="2026-09-18 09:00")
    T.scan(1015, workstation_id=101)
    T.scan(1013, final_yn="N")
    T.scan(1014, i_state="DELETED")
    T.scan(1016, i_prod_order_id=502)
    # PO 500 nhung ma nha may cua PO tren luot la DJVN1: core_20 khong noi (po_no NULL) -> khong canh
    T.scan(1017, i_prod_order_factory_code="DJVN1")
    seed_defects_tms(T)
    seed_loss_tms(T)
    seed_move_tms(T)


def seed_loss_tms(T):
    """B39: dung may TMS (nen 17/09 ca D001001, 1800 giay). May 32 gan chuyen 1 (khong tram); may 30 khong chuyen.
    Machine: 4100 + 4101 chong lan cung may -> MOT canh n_rows 2; 4102 am, 4103 86401 -> khong canh; 4104 86400 va
    4105 0 giay (18/09) van canh, 4104 khong nguyen nhan, 4105 nguyen nhan tro DJVN1 -> khong _vi; 4106 ma ca la -> canh
    ca 1 mac dinh RIENG; 4107 may 30 khong chuyen -> chi may_dung_vi; 4108 may 999 mo coi, 4109 scope none -> khong
    canh; 4110 DELETED. Production: 4200 PO 500 tram 100 (chuyen 1) nguyen nhan 90 — cung nguyen nhan voi dung may ->
    rel khac; 4201 PO 502 DELETED, 4202 PO 500 nha may DJVN1 -> khong line_dung, van line_dung_vi; 4203 tram 999 ->
    khong canh; 4204 tram 101 (chuyen 2) ca 2."""
    ins = T.ins
    ins("t_md_equipment_id", i_equipment_id_id=32, i_code="EQ32", i_name="may 32", i_state="RUNNING",
        i_equipment_line_id=1)
    ins("t_loss_cause", loss_cause_id=90, loss_cause="Dut day", i_state="RUNNING")
    # ten nhu MES ghi, ke ca 'UNREGISTERED' / DELETED: giu nguyen du lieu
    ins("t_loss_cause", loss_cause_id=91, loss_cause="UNREGISTERED", i_state="DELETED")
    ml = lambda lid, eq, **kw: (T.lo(lid, **kw), ins("t_machine_loss", loss_time_id=lid, i_equipment_id=eq))  # noqa
    ml(4100, 32, loss_cause_id=90)
    ml(4101, 32, loss_cause_id=90, loss_start_time="2026-09-17 08:10", loss_end_time="2026-09-17 08:20",
       loss_time=600)
    ml(4102, 32, loss_cause_id=90, loss_time=-60)
    ml(4103, 32, loss_cause_id=90, loss_time=86401)
    ml(4104, 32, loss_time=86400, loss_date="2026-09-18")
    ml(4105, 32, loss_cause_id=90, loss_cause_factory_code="DJVN1", loss_time=0, loss_date="2026-09-18")
    ml(4106, 32, loss_cause_id=90, shift="D009999")
    ml(4107, 30, loss_cause_id=90)
    ml(4108, 999, loss_cause_id=90)
    T.lo(4109, loss_cause_id=90)
    ml(4110, 32, loss_cause_id=90, i_state="DELETED")
    pl = lambda lid, po, ws, **kw: (T.lo(lid, **kw), ins("t_production_loss", loss_time_id=lid, i_prod_order_id=po,  # noqa
                                                          workstation_id=ws))
    pl(4200, 500, 100, loss_cause_id=90)
    pl(4201, 502, 100, loss_cause_id=91)
    ins("t_production_loss", loss_time_id=4202, i_prod_order_id=500, workstation_id=100,
        prod_order_factory_code="DJVN1")
    T.lo(4202, loss_cause_id=91, loss_date="2026-09-18")
    pl(4203, 500, 999)
    pl(4204, 500, 101, loss_cause_id=91, shift="D001002")


def gi_plan(ins, pid, mat, line=None, po=None, po_fac=None, ship=False):
    """Ke hoach xuat: ship=True -> xuat ban (t_md_shipping_gi_plan), khong thi xuat cho SX (line, PO)."""
    ins("t_md_good_issue_plan", i_gi_plan_id=pid, gi_no="GI%d" % pid, plan_date="2026-09-01", plan_qty=10,
        gi_type="D020005", material_id=mat, i_state="RUNNING")
    if ship:
        ins("t_md_shipping_gi_plan", i_gi_plan_id=pid, so_no="SO%d" % pid)
    elif po_fac:
        ins("t_md_production_gi_plan", i_gi_plan_id=pid, line_id=line, i_prod_order_id=po, prod_order_factory_code=po_fac)
    else:
        ins("t_md_production_gi_plan", i_gi_plan_id=pid, line_id=line, i_prod_order_id=po)


def gi_res(ins, rid, pid, d, **kw):
    ins("t_good_issue_result", **dict(dict(gi_result_id=rid, i_gi_plan_id=pid, label_id=rid, label_no="LB%d" % rid,
                                          bin_id=1, gi_qty=2.5, i_good_issue_date=d, i_state="RUNNING"), **kw))


def seed_move_tms(T):
    """B40a: xuat kho TMS. Ke hoach 1200 (vat tu 41, chuyen 1, PO 500): 7000 + 7001 cung 17/09 -> MOT canh n_rows 2 (so
    luong 2,5 + 100 van la 2 dong) o ca hai rel; 7002 18/09 -> canh rieng; 7006 DELETED. 1201 (vat tu 42, chuyen 2, PO
    502 DELETED): 7003 -> chi line_nhan_vat_tu. 1202 (vat tu 43, chuyen 99 mo coi, PO 500 cua DJVN1 — trung id, TMS raw
    khong co dong do nen PO khong noi duoc): 7004 -> khong canh, chi dem. 1203 xuat ban (vat tu 40): 7005 -> khong canh."""
    ins = T.ins
    gi_plan(ins, 1200, 41, line=1, po=500)
    gi_plan(ins, 1201, 42, line=2, po=502)
    gi_plan(ins, 1202, 43, line=99, po=500, po_fac="DJVN1")
    gi_plan(ins, 1203, 40, ship=True)
    gi_res(ins, 7000, 1200, "2026-09-17")
    gi_res(ins, 7001, 1200, "2026-09-17", gi_qty=100)
    gi_res(ins, 7002, 1200, "2026-09-18")
    gi_res(ins, 7006, 1200, "2026-09-17", i_state="DELETED")
    gi_res(ins, 7003, 1201, "2026-09-17")
    gi_res(ins, 7004, 1202, "2026-09-17")
    gi_res(ins, 7005, 1203, "2026-09-17")


def seed_move_djvn(D):
    """B40a: DJVN cung id ke hoach 1200 / dong 7000 / PO 500 / chuyen 1 voi TMS nhung vat tu 40, 1 dong (TMS 2) ->
    khong lan; 7001 truoc go-live -> bi cat."""
    gi_plan(D.ins, 1200, 40, line=1, po=500)
    gi_res(D.ins, 7000, 1200, "2026-09-17")
    gi_res(D.ins, 7001, 1200, "2026-05-20")


def seed_defects_tms(T):
    """B38: loi TMS. Thanh pham (ghi tram 100): 2000 + 2001 cung (PO 500, 17/09, ca 1) -> MOT canh n_rows 2 (2001 so
    luong 50 van la 1 dong); 2002 AUTO, 2006 input_type NULL -> khong canh; 2003 hien tuong 71 DELETED ngay 18/09 ca 2;
    2004 khong ngay; 2005 DELETED. Linh kien: 3000 cung (PO 500, tram 100, 17/09, ca 1) voi 2000 -> canh part rieng;
    3001 khong tram -> cong doan 10, ca NULL; 3002 chi chuyen 2, khong PO; 3003 khong noi ghi; 3004 dong ghi chuyen 1
    nhung tram 101 thuoc chuyen 2 (B38c: fact_defect lay chuyen 2 theo tram -> khong lech); 3005 PO 500 nha may DJVN1 (trung id); 3006 PO 502 DELETED; 3007
    DELETED."""
    ins = T.ins
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", i_state="RUNNING")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=71, i_code="S2", name="mop", i_state="DELETED")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=72, i_code="S3", name="bavia", i_state="HIDDEN")
    pd = lambda pid, **kw: ins("t_process_defect", process_defect_id=pid, **dict(dict(  # noqa: E731
        workstation_id=100, symptom_detail_id=70, symptom_detail_code="FAC01", i_prod_order_plan_id=500, defect_date="2026-09-17",
        defect_time="2026-09-17 09:00", shift="D001001", input_type="MANUAL", i_state="RUNNING"), **kw))
    pd(2000)
    pd(2001)
    ins("t_model_process_defect", process_defect_id=2001, defect_qty=50)
    pd(2002, input_type="AUTO", i_prod_order_plan_id=None, shift=None)
    pd(2003, symptom_detail_id=71, defect_date="2026-09-18", defect_time="2026-09-18 08:00", shift="D001002")
    pd(2004, defect_date=None, defect_time=None)
    pd(2005, i_state="DELETED")
    pd(2006, input_type=None)
    pa = lambda pid, **kw: ins("t_part_defect", part_defect_id=pid, **dict(dict(  # noqa: E731
        line_id=1, process_id=10, workstation_id=100, material_id=40, prod_order_id=500, defect_qty=2.5,
        defect_date="2026-09-17", shift="D001001", defect_reason="R", action="A", i_state="RUNNING"), **kw))
    pa(3000)
    pa(3001, workstation_id=None, material_id=41, shift=None)
    pa(3002, line_id=2, process_id=None, workstation_id=None, prod_order_id=None)
    pa(3003, line_id=None, process_id=None, workstation_id=None)
    pa(3004, process_id=None, workstation_id=101, material_id=42)
    pa(3005, prod_order_factory_code="DJVN1", defect_date="2026-09-19")
    pa(3006, prod_order_id=502, defect_date="2026-09-20")
    pa(3007, i_state="DELETED")


def seed_djvn(D):
    ins = D.ins
    ins("t_md_factory", factory_id=1, i_name="DJVN", i_state="RUNNING")
    ins("t_md_plant", plant_id=1, factory_id=1, i_code="PLD", i_name="plant D", i_state="RUNNING")
    ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO501", line_id=1, model_id=42,
        i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=1, i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="NCC DJVN", i_state="RUNNING")
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    ins("t_md_good_receipt_plan", i_gr_plan_id=900, gr_no="GR900", plan_date="2026-07-01", plan_qty=10,
        gr_type="D020001", material_id=40, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=900, pur_order_no="PUR900", supplier_id=60)
    ins("t_good_receipt_result", gr_result_id=9500, i_gr_plan_id=900, label_id=9500, label_no="LB9500", bin_id=1,
        i_good_receipt_qty=3, i_good_receipt_date="2026-07-01", i_state="RUNNING")
    # B38: DJVN chi loi linh kien (nhu that). 3000 PO 500 (trung id TMS) o tram 105 chi DJVN co; 3001 truoc go-live
    ins("t_md_work_station", workstation_id=105, process_id=10, i_code="W5", i_name="w105", i_state="RUNNING")
    for pid, d in ((3000, "2026-09-17"), (3001, "2026-05-20")):
        ins("t_part_defect", part_defect_id=pid, line_id=1, process_id=10, workstation_id=105, material_id=40,
            prod_order_id=500, defect_qty=1, defect_date=d, shift="D001001", defect_reason="R", action="A",
            i_state="RUNNING")
    # B39: DJVN chi dung may, khong nguyen nhan (nhu that: 54 lan, 0 nguyen nhan, 0 dung chuyen). May 32 / chuyen 1
    # trung id TMS: 1 lan (TMS 2) -> khong lan
    ins("t_md_equipment_id", i_equipment_id_id=32, i_code="EQ32D", i_name="may 32 DJVN", i_state="RUNNING",
        i_equipment_line_id=1)
    D.lo(4100)
    ins("t_machine_loss", loss_time_id=4100, i_equipment_id=32)
    seed_move_djvn(D)


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    tmp = tempfile.mkdtemp(prefix="sun_test_kg_")
    saved = {k: os.environ.get(k) for k in SAVED_KEYS}
    try:
        got = start(cname, tmp, check)
        if got is None:
            return
        T, D = got
        seed_tms(T)
        seed_djvn(D)
        fix_dates(T.q, D.q)
        bc.build_db(DB, "FAC01")
        bc.build_db(DJVN, "DJVN1")
        q = T.q

        # ---- dung + --check sach, so dung tung loai / quan he
        st = {}
        e = bc.check_db(DB, "FAC01", st)
        check("TMS --check sach %s" % e, e == [])
        check("TMS nut theo loai %s" % st.get("kg_nodes"), st.get("kg_nodes") == TMS_NODES
              and st.get("kg_nodes_src") == TMS_NODES)
        check("TMS canh theo quan he %s" % st.get("kg_edges"), st.get("kg_edges") == TMS_EDGES
              and st.get("kg_edges_src") == TMS_EDGES)
        check("TMS lech 0/0, khong gay, khong trung, khong tro nut khong co",
              st.get("kg_node_diff") == (0, 0) and st.get("kg_edge_diff") == (0, 0) and st.get("kg_broken") == (0, 0)
              and st.get("kg_dup") == (0, 0) and st.get("kg_dangling") == 0)
        std = {}
        e = bc.check_db(DJVN, "DJVN1", std)
        check("DJVN --check sach %s" % e, e == [])
        check("DJVN canh %s" % std.get("kg_edges"),
              std.get("kg_edges") == {"factory|chua|plant": 1, "line|chua|process": 1, "process|chua|work_station": 2,
                                      "po|po_tren_line|line": 2, "po|po_lam_model|material": 2,
                                      "partner|ncc_da_nhap|material": 1, "po|po_quet_tram|work_station": 1,
                                      "po|po_co_loi|work_station": 1, "work_station|loi_linh_kien|material": 1,
                                      "line|may_dung|equipment": 1, "po|po_nhan_vat_tu|material": 1,
                                      "line|line_nhan_vat_tu|material": 1, "partner|ncc_giao_vat_tu|material": 1})
        check("main --check hai nguon -> 0", bc.main(["--check"]) == 0)
        # ---- B36: moc thoi gian
        check("TMS ty le co ngay theo rel %s" % st.get("kg_time"), st.get("kg_time") == TMS_TIME)
        check("DJVN ty le co ngay theo rel %s" % std.get("kg_time"), std.get("kg_time") == DJVN_TIME)
        _tk = q("SELECT string_agg(DISTINCT rel || ':' || time_kind, ',' ORDER BY rel || ':' || time_kind) "
                "FROM mes_core.kg_edge")
        check("time_kind theo rel %s" % _tk, _tk == ["bom_con:hieu_luc,chua:hieu_luc,line_dung:su_kien,"
                                                     "line_dung_vi:su_kien,line_nhan_vat_tu:su_kien,"
                                                     "loi_hien_tuong:su_kien,"
                                                     "loi_linh_kien:su_kien,may_dung:su_kien,may_dung_vi:su_kien,"
                                                     "ncc_da_nhap:su_kien,ncc_giao_vat_tu:su_kien,"
                                                     "po_co_loi:su_kien,"
                                                     "po_lam_model:su_kien,po_nhan_vat_tu:su_kien,"
                                                     "po_quet_tram:su_kien,po_tren_line:su_kien"])
        _tree = q("SELECT string_agg(concat_ws(':', src_type, src_id, dst_type, dst_id, first_date, "
                  "coalesce(last_date::text, '-')), ',' ORDER BY src_type, src_id, dst_type, dst_id) FROM mes_core.kg_edge "
                  "WHERE rel = 'chua' AND (src_type, dst_type) IN (('factory', 'plant'), ('plant', 'team'), "
                  "('part', 'line'))")
        # plant 1 tao sau factory -> ngay plant; plant 2 tao TRUOC factory -> ngay factory (greatest), DELETED sua
        # 23:30 -> last dung ngay do (khong +7 gio); team 2 DELETED nhung u = i -> khong co ngay xoa cua con, cha
        # plant 2 xoa 15/03 -> last 15/03 (B36d, H12=a: least(ngay xoa con, ngay xoa cha)); line 2 HIDDEN sua sau
        # -> last NULL (chi DELETED moi het hieu luc)
        check("canh cay: first = ngay tao muon hon, last = least(ngay xoa con, ngay xoa cha) %s" % _tree,
              _tree == ["factory:1:plant:1:2026-01-05:-,factory:1:plant:2:2025-12-01:2026-03-15,"
                        "part:1:line:1:2026-01-10:-,part:1:line:2:2026-01-10:-,plant:1:team:1:2026-01-10:-,"
                        "plant:2:team:2:2026-02-01:2026-03-15"])
        _bom = q("SELECT string_agg(concat_ws(':', src_id, dst_id, coalesce(first_date::text, '-'), "
                 "coalesce(last_date::text, '-')), ',' ORDER BY src_id) FROM mes_core.kg_edge WHERE rel = 'bom_con'")
        # 40->42: valid_from 2026-02-01 / 2025-10-05 -> min; 42->43: 'abc' + '46083' -> NULL (khong lay dte_log_i
        # 2020-01-01 cua flatting, khong lay valid_from 2019-01-01 cua t_md_bom)
        check("bom_con first = min(valid_from) an toan, rac -> NULL %s" % _bom, _bom == ["40:42:2025-10-05:-,42:43:-:-"])
        _po = q("SELECT string_agg(concat_ws(':', rel, src_id, first_date, last_date), ',' ORDER BY rel, src_id) "
                "FROM mes_core.kg_edge WHERE rel IN ('po_tren_line', 'po_lam_model')")
        check("TMS PO 500: bat dau that 15/09 truoc ke hoach 17/09, ket thuc 20/09 %s" % _po,
              _po == ["po_lam_model:500:2026-09-15:2026-09-20,po_tren_line:500:2026-09-15:2026-09-20"])
        _pod = D.q("SELECT string_agg(concat_ws(':', rel, src_id, first_date, last_date), ',' ORDER BY rel, src_id) "
                   "FROM mes_core.kg_edge WHERE rel IN ('po_tren_line', 'po_lam_model')")
        check("DJVN PO 500 ke hoach 17/09 bat dau 18/09 chua xong; PO 501 chua chay -> 17/09 ca hai %s" % _pod,
              _pod == ["po_lam_model:500:2026-09-17:2026-09-18,po_lam_model:501:2026-09-17:2026-09-17,"
                       "po_tren_line:500:2026-09-17:2026-09-18,po_tren_line:501:2026-09-17:2026-09-17"])
        row = lambda sql: q(sql)  # noqa: E731
        check("bom 40 -> 42: n_rows 2 top model, bom_level 1; 42 -> 43: n_rows 1, level 2 %s"
              % row("SELECT string_agg(concat_ws(':', src_id, dst_id, n_rows, bom_level), ',' ORDER BY src_id) "
                    "FROM mes_core.kg_edge WHERE rel = 'bom_con'"),
              row("SELECT string_agg(concat_ws(':', src_id, dst_id, n_rows, bom_level), ',' ORDER BY src_id) "
                  "FROM mes_core.kg_edge WHERE rel = 'bom_con'") == ["40:42:2:1,42:43:1:2"])
        _ncc = row("SELECT concat_ws(':', src_id, dst_id, n_rows, first_date, last_date) FROM mes_core.kg_edge "
                   "WHERE rel = 'ncc_da_nhap'")
        check("ncc_da_nhap chi 60 -> 41, 2 lan, 01/09 - 05/09 (DELETED / san xuat / NCC nha may khac khong canh) %s"
              % _ncc, _ncc == ["60:41:2:2026-09-01:2026-09-05"])
        check("fact_stock_move co partner_id theo id (hai doi tac trung ma PT60)",
              row("SELECT string_agg(src_id || ':' || coalesce(partner_id::text, '-') || ':' || coalesce(partner_code, '-'),"
                  " ',' ORDER BY src_id) FROM mes_core.fact_stock_move WHERE kind = 'GR'")
              == ["8000:60:PT60,8001:60:PT60,8003:-:-,8004:-:-"])
        # ---- B37: canh luot quet po_quet_tram
        _qt = "SELECT string_agg(concat_ws(':', src_id, dst_id, first_date, last_date, shift, shift_defaulted, n_rows), " \
              "',' ORDER BY src_id, dst_id, first_date, shift, shift_defaulted) FROM mes_core.kg_edge " \
              "WHERE rel = 'po_quet_tram'"
        _got = q(_qt)
        check("TMS po_quet_tram: 2 ca cung ngay -> 2 canh, ca la -> canh rieng ca 1 mac dinh, 2 ngay, tram line khac; "
              "n_rows = so luot (MANUAL 40 cai van 1) %s" % _got,
              _got == ["500:100:2026-09-17:2026-09-17:D001001:f:3,500:100:2026-09-17:2026-09-17:D001001:t:1,"
                       "500:100:2026-09-17:2026-09-17:D001002:f:1,500:100:2026-09-18:2026-09-18:D001001:f:1,"
                       "500:101:2026-09-17:2026-09-17:D001001:f:1"])
        check("DJVN po_quet_tram cung id PO 500 / tram 100 nhung 4 luot rieng %s" % D.q(_qt),
              D.q(_qt) == ["500:100:2026-09-17:2026-09-17:D001001:f:4"])
        check("kg_daily TMS (quet 5 canh, 7 luot, 2 ngay, 1 canh ca mac dinh; loi) %s" % st.get("kg_daily"),
              st.get("kg_daily") == {"FAC01|po_quet_tram": (5, 7, 2, 1), "FAC01|po_co_loi": (5, 6, 2, 0),
                                     "FAC01|loi_hien_tuong": (2, 3, 2, 0), "FAC01|loi_linh_kien": (6, 6, 3, 0),
                                     "FAC01|may_dung": (3, 5, 2, 1), "FAC01|may_dung_vi": (3, 4, 1, 1),
                                     "FAC01|line_dung": (2, 2, 1, 0), "FAC01|line_dung_vi": (4, 4, 2, 0),
                                     "FAC01|po_nhan_vat_tu": (2, 3, 2, 0), "FAC01|line_nhan_vat_tu": (3, 4, 2, 0),
                                     "FAC01|ncc_giao_vat_tu": (2, 2, 2, 0)})
        check("kg_daily DJVN %s" % std.get("kg_daily"),
              std.get("kg_daily") == {"DJVN1|po_quet_tram": (1, 4, 1, 0), "DJVN1|po_co_loi": (1, 1, 1, 0),
                                      "DJVN1|loi_linh_kien": (1, 1, 1, 0), "DJVN1|may_dung": (1, 1, 1, 0),
                                      "DJVN1|po_nhan_vat_tu": (1, 1, 1, 0), "DJVN1|line_nhan_vat_tu": (1, 1, 1, 0),
                                      "DJVN1|ncc_giao_vat_tu": (1, 1, 1, 0)})
        # luot PO 502 (DELETED) va luot PO nha may khac van trong fact_production_scan nhung khong thanh canh -> loai 2.
        # B38: fact_defect TMS 13 dong (6 thanh pham + 7 linh kien khong DELETED)
        check("cong nguoc TMS lech 0/0, 7 = 7 luot, loai ra 2 (PO 502, PO DJVN1); loi 6 / 3 / 6 %s" % st.get("kg_sum"),
              st.get("kg_sum") == {"po_quet_tram": (0, 0, 7, 7, 2), "po_co_loi": (0, 0, 6, 6, 7),
                                   "loi_hien_tuong": (0, 0, 3, 3, 10), "loi_linh_kien": (0, 0, 6, 6, 7),
                                   # B39: fact_loss_time TMS 15 dong (4110 DELETED ngoai)
                                   "may_dung": (0, 0, 5, 5, 10), "may_dung_vi": (0, 0, 4, 4, 11),
                                   "line_dung": (0, 0, 2, 2, 13), "line_dung_vi": (0, 0, 4, 4, 11),
                                   # B40a: fact_stock_move TMS 10 dong (4 nhap + 6 xuat, 7006 DELETED ngoai)
                                   "po_nhan_vat_tu": (0, 0, 3, 3, 7), "line_nhan_vat_tu": (0, 0, 4, 4, 6),
                                   # B40b: 2 nhap mua NCC 60 (8000, 8001) thanh canh; fixture khong co lan kiem
                                   "ncc_giao_vat_tu": (0, 0, 2, 2, 8), "ncc_kiem_nhap": (0, 0, 0, 0, 0),
                                   # B40c: fixture nay khong co phieu khieu nai / bao tri (ca rieng o _kg_b40c)
                                   "khieu_nai": (0, 0, 0, 0, 0), "may_bao_tri": (0, 0, 0, 0, 0)})
        check("cong nguoc DJVN (khong thanh pham: loi_hien_tuong 0 canh, khong SAI) %s" % std.get("kg_sum"),
              std.get("kg_sum") == {"po_quet_tram": (0, 0, 4, 4, 0), "po_co_loi": (0, 0, 1, 1, 0),
                                    "loi_hien_tuong": (0, 0, 0, 0, 1), "loi_linh_kien": (0, 0, 1, 1, 0),
                                    "may_dung": (0, 0, 1, 1, 0), "may_dung_vi": (0, 0, 0, 0, 1),
                                    "line_dung": (0, 0, 0, 0, 1), "line_dung_vi": (0, 0, 0, 0, 1),
                                    "po_nhan_vat_tu": (0, 0, 1, 1, 1), "line_nhan_vat_tu": (0, 0, 1, 1, 1),
                                    "ncc_giao_vat_tu": (0, 0, 1, 1, 1), "ncc_kiem_nhap": (0, 0, 0, 0, 0),
                                    "khieu_nai": (0, 0, 0, 0, 0), "may_bao_tri": (0, 0, 0, 0, 0)})
        check("rel khong theo ngay khong mang ca, rel khong phai loi khong mang level",
              q("SELECT count(*) FROM mes_core.kg_edge WHERE rel NOT IN ('po_quet_tram', 'po_co_loi', 'loi_hien_tuong', "
                "'loi_linh_kien', 'may_dung', 'may_dung_vi', 'line_dung', 'line_dung_vi', 'po_nhan_vat_tu', "
                "'line_nhan_vat_tu', 'ncc_giao_vat_tu', 'ncc_kiem_nhap', 'khieu_nai', 'may_bao_tri') AND (shift IS NOT "
                "NULL OR shift_defaulted "
                "IS NOT NULL)") == ["0"]
              and q("SELECT count(*) FROM mes_core.kg_edge WHERE rel NOT IN ('po_co_loi', 'loi_hien_tuong', "
                    "'loi_linh_kien', 'ncc_kiem_nhap', 'khieu_nai', 'may_bao_tri') AND level IS NOT NULL") == ["0"])
        check("kieu kg_edge.shift text / shift_defaulted boolean",
              bc.EXPECTED_TYPES.get("kg_edge.shift") == frozenset({"text"})
              and bc.EXPECTED_TYPES.get("kg_edge.shift_defaulted") == frozenset({"boolean"})
              and "po_quet_tram" in bc.KG_REL_DAILY and bc.KG_REL_TIME.get("po_quet_tram") == "su_kien")
        # ---- B38: canh loi
        _lq = ("SELECT string_agg(concat_ws(':', src_type, src_id, dst_type, dst_id, first_date, coalesce(shift, '-'), "
               "shift_defaulted, level, n_rows), ',' ORDER BY src_type, src_id, dst_type, dst_id, first_date, shift, "
               "level) FROM mes_core.kg_edge WHERE rel = '%s' AND first_date = last_date")
        _got = q(_lq % "po_co_loi")
        check("TMS po_co_loi: product + part cung (po, tram, ngay, ca) = 2 canh; 2000 + 2001 -> n_rows 2 (so dong, "
              "khong qty 50); part khong tram -> cong doan, ca NULL; tram 101 van co canh; AUTO / NULL input / khong "
              "ngay / PO DJVN1 / PO 502 khong canh %s" % _got,
              _got == ["po:500:process:10:2026-09-17:-:f:part:1,po:500:work_station:100:2026-09-17:D001001:f:part:1,"
                       "po:500:work_station:100:2026-09-17:D001001:f:product:2,"
                       "po:500:work_station:100:2026-09-18:D001002:f:product:1,"
                       "po:500:work_station:101:2026-09-17:D001001:f:part:1"])
        _got = q(_lq % "loi_hien_tuong")
        check("TMS loi_hien_tuong chi thanh pham, hien tuong 71 DELETED van canh %s" % _got,
              _got == ["work_station:100:symptom:70:2026-09-17:D001001:f:product:2,"
                       "work_station:100:symptom:71:2026-09-18:D001002:f:product:1"])
        _got = q(_lq % "loi_linh_kien")
        check("TMS loi_linh_kien chi linh kien; PO DJVN1 / PO 502 / khong PO van co; chuyen 2 khi chi co chuyen %s"
              % _got,
              _got == ["line:2:material:40:2026-09-17:D001001:f:part:1,process:10:material:41:2026-09-17:-:f:part:1,"
                       "work_station:100:material:40:2026-09-17:D001001:f:part:1,"
                       "work_station:100:material:40:2026-09-19:D001001:f:part:1,"
                       "work_station:100:material:40:2026-09-20:D001001:f:part:1,"
                       "work_station:101:material:42:2026-09-17:D001001:f:part:1"])
        check("DJVN po_co_loi / loi_linh_kien o tram 105, truoc go-live khong canh %s"
              % (D.q(_lq % "po_co_loi") + D.q(_lq % "loi_linh_kien")),
              D.q(_lq % "po_co_loi") == ["po:500:work_station:105:2026-09-17:D001001:f:part:1"]
              and D.q(_lq % "loi_linh_kien") == ["work_station:105:material:40:2026-09-17:D001001:f:part:1"])
        check("kg_level TMS %s" % st.get("kg_level"),
              st.get("kg_level") == {"FAC01|po_co_loi|part": (3, 3), "FAC01|po_co_loi|product": (2, 3),
                                     "FAC01|loi_hien_tuong|product": (2, 3), "FAC01|loi_linh_kien|part": (6, 6)})
        # B38c: 3004 (dong chuyen 1, tram 101 chuyen 2) nay theo tram trong fact_defect -> 0 lech (lech la SAI)
        check("kg_defect TMS: AUTO 1, input khac 1, khong ngay 1, khong noi ghi 1, khong PO 3, 9 dong vao graph, lech "
              "chuyen 0 (3004 theo tram), gop thang x chuyen lech 0/0 %s" % st.get("kg_defect"),
              st.get("kg_defect") == dict(auto=1, other=1, no_date=1, no_place=1, no_po=3, ok=9, line_mismatch=0,
                                          ml_diff=(0, 0)))
        check("kg_defect DJVN %s" % std.get("kg_defect"),
              std.get("kg_defect") == dict(auto=0, other=0, no_date=0, no_place=0, no_po=0, ok=1, line_mismatch=0,
                                           ml_diff=(0, 0)))
        # ---- B39: canh dung may
        _dq = ("SELECT coalesce(string_agg(concat_ws(':', src_id, dst_id, first_date, shift, shift_defaulted, n_rows, "
               "coalesce(level, '-'), coalesce(bom_level::text, '-')), ',' ORDER BY src_id, dst_id, first_date, shift, "
               "shift_defaulted), '-') FROM mes_core.kg_edge WHERE rel = '%s' AND first_date = last_date")
        _got = q(_dq % "may_dung")
        check("TMS may_dung: 4100 + 4101 chong lan -> n 2; am / >86400 khong; 86400 + 0 giay (18/09) n 2; ca la -> canh "
              "ca 1 mac dinh rieng; may 30 khong chuyen / may mo coi / scope none khong canh; level NULL %s" % _got,
              _got == ["1:32:2026-09-17:D001001:f:2:-:-,1:32:2026-09-17:D001001:t:1:-:-,1:32:2026-09-18:D001001:f:2:-:-"])
        _got = q(_dq % "may_dung_vi")
        check("TMS may_dung_vi: may 30 khong chuyen van co; nguyen nhan NULL / tro DJVN1 khong %s" % _got,
              _got == ["30:90:2026-09-17:D001001:f:1:-:-,32:90:2026-09-17:D001001:f:2:-:-,"
                       "32:90:2026-09-17:D001001:t:1:-:-"])
        _got = q(_dq % "line_dung")
        check("TMS line_dung: PO 502 DELETED / PO DJVN1 / tram mo coi khong canh; tram 101 -> chuyen 2 ca 2 %s" % _got,
              _got == ["500:1:2026-09-17:D001001:f:1:-:-,500:2:2026-09-17:D001002:f:1:-:-"])
        _got = q(_dq % "line_dung_vi")
        check("TMS line_dung_vi: PO DELETED / nha may khac van co; nguyen nhan 90 o ca hai scope = hai rel, dung may (4100/4101 chuyen 1 nguyen nhan 90) KHONG lot vao -> 1:90 n 1 %s" % _got,
              _got == ["1:90:2026-09-17:D001001:f:1:-:-,1:91:2026-09-17:D001001:f:1:-:-,"
                       "1:91:2026-09-18:D001001:f:1:-:-,2:91:2026-09-17:D001002:f:1:-:-"])
        check("DJVN may_dung may 32 / chuyen 1 trung id TMS: n 1, khong lan; khong canh _vi %s" % D.q(_dq % "may_dung"),
              D.q(_dq % "may_dung") == ["1:32:2026-09-17:D001001:f:1:-:-"]
              and D.q("SELECT count(*) FROM mes_core.kg_edge WHERE rel IN ('may_dung_vi', 'line_dung', 'line_dung_vi')")
              == ["0"])
        check("kg_loss TMS: loai ra theo ly do + do phu (chi log) %s" % st.get("kg_loss"),
              st.get("kg_loss") == dict(invalid={"minutes_am": 1, "qua_24_gio": 1}, none=1, machine=7, production=5,
                                        no_eq=1, no_line_m=1, no_cause_m=2, no_line_p=1, no_po=2, no_cause_p=0,
                                        cover={"may_dung": (5, 7), "may_dung_vi": (4, 7), "line_dung": (2, 5),
                                               "line_dung_vi": (4, 5)}))
        check("kg_loss DJVN: do phu thap chi WARNING, --check van sach %s" % std.get("kg_loss"),
              std.get("kg_loss") == dict(invalid={}, none=0, machine=1, production=0, no_eq=0, no_line_m=0,
                                         no_cause_m=1, no_line_p=0, no_po=0, no_cause_p=0,
                                         cover={"may_dung": (1, 1), "may_dung_vi": (0, 1), "line_dung": (0, 0),
                                                "line_dung_vi": (0, 0)}))
        # ---- B40a: canh xuat kho
        _mq = ("SELECT coalesce(string_agg(concat_ws(':', src_id, dst_id, first_date, last_date, coalesce(shift, '-'), "
               "shift_defaulted, n_rows, coalesce(level, '-'), coalesce(bom_level::text, '-')), ',' ORDER BY src_id, "
               "dst_id, first_date), '-') FROM mes_core.kg_edge WHERE rel = '%s'")
        _got = q(_mq % "po_nhan_vat_tu")
        check("TMS po_nhan_vat_tu: 7000 + 7001 cung (PO, vat tu, ngay) -> n_rows 2 (khong qty); 18/09 rieng; PO 502 "
              "DELETED / PO DJVN1 / xuat ban / DELETED khong canh; ca NULL, false %s" % _got,
              _got == ["500:41:2026-09-17:2026-09-17:-:f:2:-:-,500:41:2026-09-18:2026-09-18:-:f:1:-:-"])
        _got = q(_mq % "line_nhan_vat_tu")
        check("TMS line_nhan_vat_tu: PO DELETED van co canh chuyen 2; chuyen mo coi khong %s" % _got,
              _got == ["1:41:2026-09-17:2026-09-17:-:f:2:-:-,1:41:2026-09-18:2026-09-18:-:f:1:-:-,"
                       "2:42:2026-09-17:2026-09-17:-:f:1:-:-"])
        check("DJVN xuat kho cung id (PO 500, chuyen 1, dong 7000) nhung vat tu 40 n 1: khong lan; truoc go-live cat %s"
              % (D.q(_mq % "po_nhan_vat_tu") + D.q(_mq % "line_nhan_vat_tu")),
              D.q(_mq % "po_nhan_vat_tu") == ["500:40:2026-09-17:2026-09-17:-:f:1:-:-"]
              and D.q(_mq % "line_nhan_vat_tu") == ["1:40:2026-09-17:2026-09-17:-:f:1:-:-"])
        _cols = q("SELECT string_agg(concat_ws(':', src_id, coalesce(line_id::text, '-'), coalesce(po_id::text, '-'), "
                  "coalesce(po_factory_code, '-')), ',' ORDER BY src_id) FROM mes_core.fact_stock_move WHERE kind = 'GI'")
        check("fact_stock_move cot moi: line_id tran cua ke hoach, PO chi khi noi duoc raw (502 DELETED van co) %s" % _cols,
              _cols == ["7000:1:500:FAC01,7001:1:500:FAC01,7002:1:500:FAC01,7003:2:502:FAC01,7004:99:-:-,7005:-:-:-"])
        check("kg_move TMS: loai ra theo ly do + do phu (chi log) %s" % st.get("kg_move"),
              st.get("kg_move") == dict(gi_prod=5, gi_ship=1, no_date=0, no_material=0, no_po=1, po_other_factory=0,
                                        po_not_live=1, no_line=1,
                                        cover={"po_nhan_vat_tu": (3, 5), "line_nhan_vat_tu": (4, 5)}))
        check("kg_move DJVN %s" % std.get("kg_move"),
              std.get("kg_move") == dict(gi_prod=1, gi_ship=0, no_date=0, no_material=0, no_po=0, po_other_factory=0,
                                         po_not_live=0, no_line=0,
                                         cover={"po_nhan_vat_tu": (1, 1), "line_nhan_vat_tu": (1, 1)}))
        _lc = q("SELECT string_agg(concat_ws(':', node_id, coalesce(code, '-'), name, state), ',' ORDER BY node_id) "
                "FROM mes_core.kg_node WHERE node_type = 'loss_cause'")
        check("nut loss_cause ma NULL, ten / trang thai nhu MES (UNREGISTERED DELETED giu) %s" % _lc,
              _lc == ["90:-:Dut day:RUNNING,91:-:UNREGISTERED:DELETED"])
        check("nut symptom giu ca 3 trang thai %s" %q("SELECT string_agg(concat_ws(':', node_id, code, name, state), ',' "
                                                        "ORDER BY node_id) FROM mes_core.kg_node WHERE node_type = 'symptom'"),
              q("SELECT string_agg(concat_ws(':', node_id, code, name, state), ',' ORDER BY node_id) FROM mes_core.kg_node "
                "WHERE node_type = 'symptom'") == ["70:S1:xuoc:RUNNING,71:S2:mop:DELETED,72:S3:bavia:HIDDEN"])
        check("process mo coi 12, 13 va may 31 la nut khong canh",
              row("SELECT count(*) FROM mes_core.kg_node n WHERE (node_type, node_id) IN (('process', 12), "
                  "('process', 13), ('equipment', 31)) AND NOT EXISTS (SELECT 1 FROM mes_core.kg_edge e WHERE "
                  "(e.src_type, e.src_id) = (n.node_type, n.node_id) OR (e.dst_type, e.dst_id) = (n.node_type, "
                  "n.node_id))") == ["3"])
        check("cay DELETED giu nut + canh (plant 2 -> team 2, state DELETED)",
              row("SELECT string_agg(n.node_type || ':' || n.state, ',' ORDER BY n.node_type) FROM mes_core.kg_node n "
                  "WHERE (n.node_type, n.node_id) IN (('plant', 2), ('team', 2))") == ["plant:DELETED,team:DELETED"]
              and row("SELECT count(*) FROM mes_core.kg_edge WHERE src_type = 'plant' AND src_id = 2 "
                      "AND dst_type = 'team' AND dst_id = 2") == ["1"])
        check("nut factory ma = i_factory_code, PO khong ten, doi tac ten dang ky",
              row("SELECT string_agg(concat_ws(':', node_type, node_id, code, coalesce(name, '-')), ',' ORDER BY "
                  "node_type, node_id) FROM mes_core.kg_node WHERE node_type IN ('factory', 'po', 'partner')")
              == ["factory:1:FAC01:TMS,partner:60:PT60:Cong ty A,partner:61:PT60:Cong ty A trung ma,po:500:PO1:-,"
                  "po:501:PO1:-"])

        # ---- dot bien: sua tay mes_core -> --check SAI, tra lai -> sach
        def mut(name, bad, fix, wants, full=False):
            q(bad)
            s = {}
            e = bc.check_db(DB, "FAC01", s)
            check("%s -> --check SAI %s" % (name, e), all(any(w in x for x in e) for w in wants))
            if full:
                check("%s -> main --check 1" % name, bc.main(["--check", "--source", "TMS"]) == 1)
            q(fix)
            s = {}
            check("%s -> tra lai sach" % name, bc._check_kg(DB, s, "FAC01") == [] and s.get("kg_edges") == TMS_EDGES)

        mut("xoa canh bom 40 -> 42",
            "DELETE FROM mes_core.kg_edge WHERE rel = 'bom_con' AND src_id = 40",
            "INSERT INTO mes_core.kg_edge VALUES ('FAC01', 'danh_muc', 'material', 40, 'bom_con', 'material', 42, 2, "
            "'2025-10-05', NULL, 'hieu_luc', 1)",
            ["kg_edge material bom_con material 1 canh != 2", "kg_edge lech phep tinh lai doc lap"], full=True)
        mut("sua dst canh PO -> line 999",
            "UPDATE mes_core.kg_edge SET dst_id = 999 WHERE rel = 'po_tren_line'",
            "UPDATE mes_core.kg_edge SET dst_id = 1 WHERE rel = 'po_tren_line'",
            ["kg_edge 1 canh tro nut khong ton tai", "kg_edge lech phep tinh lai doc lap"])
        mut("them nut la line 777",
            "INSERT INTO mes_core.kg_node VALUES ('FAC01', 'danh_muc', 'line', 777, 'LX', 'la', 'RUNNING')",
            "DELETE FROM mes_core.kg_node WHERE node_id = 777",
            ["kg_node line 3 nut != bang nguon 2 dong", "kg_node lech phep tinh lai doc lap"])
        mut("sua ma nut vat tu 41",
            "UPDATE mes_core.kg_node SET code = 'MX' WHERE node_type = 'material' AND node_id = 41",
            "UPDATE mes_core.kg_node SET code = 'M1' WHERE node_type = 'material' AND node_id = 41",
            ["kg_node lech phep tinh lai doc lap (l:t:i:c:nm:st): 1 dong chi co o core"])
        mut("canh quan he la + canh gay",
            "INSERT INTO mes_core.kg_edge VALUES ('FAC01', 'danh_muc', 'line', 1, 'la', 'line', 2, 1, NULL, NULL, NULL, "
            "NULL), ('FAC01', 'danh_muc', 'line', 1, 'chua', 'process', NULL, 1, '2026-01-10', NULL, 'hieu_luc', NULL)",
            "DELETE FROM mes_core.kg_edge WHERE rel = 'la' OR dst_id IS NULL",
            ["kg_edge quan he la line la line", "kg_edge 1 canh gay"])
        mut("sua ngay nhap dau cua ncc_da_nhap",
            "UPDATE mes_core.kg_edge SET first_date = '2026-09-02' WHERE rel = 'ncc_da_nhap'",
            "UPDATE mes_core.kg_edge SET first_date = '2026-09-01' WHERE rel = 'ncc_da_nhap'",
            ["kg_edge lech phep tinh lai doc lap"])
        mut("PO mat first_date",
            "UPDATE mes_core.kg_edge SET first_date = NULL WHERE rel = 'po_tren_line'",
            "UPDATE mes_core.kg_edge SET first_date = '2026-09-15' WHERE rel = 'po_tren_line'",
            ["kg_edge FAC01 po_tren_line: 1/1 canh su kien thieu first_date/last_date",
             "kg_edge lech phep tinh lai doc lap"])
        # ---- B38: dot bien canh loi
        LECH = "kg_edge lech phep tinh lai doc lap"
        E = "UPDATE mes_core.kg_edge SET "
        HT = " WHERE rel = 'loi_hien_tuong'"
        mut("loi_hien_tuong doi level product -> part", E + "level = 'part'" + HT, E + "level = 'product'" + HT,
            ["kg_edge FAC01 loi_hien_tuong: 2/2 canh thieu level hoac level ngoai product", LECH,
             "kg_edge loi_hien_tuong cong nguoc sum(n_rows)"])
        PP = " WHERE rel = 'po_co_loi' AND dst_type = 'process'"
        mut("po_co_loi level NULL", E + "level = NULL" + PP, E + "level = 'part'" + PP,
            ["kg_edge FAC01 po_co_loi: 1/5 canh thieu level hoac level ngoai product/part", LECH])
        mut("level gan vao po_quet_tram", E + "level = 'product' WHERE rel = 'po_quet_tram'",
            E + "level = NULL WHERE rel = 'po_quet_tram'",
            ["kg_edge FAC01 po_quet_tram: 5 canh rel khong phai loi mang level", LECH])
        LK = " WHERE rel = 'loi_linh_kien' AND dst_id = 42"
        mut("loi_linh_kien n_rows + 1", E + "n_rows = n_rows + 1" + LK, E + "n_rows = n_rows - 1" + LK,
            [LECH, "kg_edge loi_linh_kien cong nguoc sum(n_rows) theo (first_date, shift, level, src_type, src_id, "
                   "dst_id) != count(*) fact_defect: 1 nhom chi o canh"])
        mut("po_co_loi dong lap", "INSERT INTO mes_core.kg_edge SELECT * FROM mes_core.kg_edge" + PP,
            "DELETE FROM mes_core.kg_edge WHERE ctid IN (SELECT max(ctid) FROM mes_core.kg_edge" + PP + ")",
            ["kg_edge trung (src_type, src_id, rel, dst_type, dst_id[, first_date muc ngay], shift, shift_defaulted, "
             "level): 1 dong thua", LECH, "kg_edge po_co_loi cong nguoc"])
        # gop product + part cung (po, tram, ngay, ca) vao mot level -> trung khoa + cong nguoc lech
        PA = (" WHERE rel = 'po_co_loi' AND dst_type = 'work_station' AND dst_id = 100 AND first_date = '2026-09-17' "
              "AND level = 'part'")
        mut("po_co_loi part doi thanh product (cong lan hai muc)", E + "level = 'product'" + PA,
            E + "level = 'part' WHERE rel = 'po_co_loi' AND dst_type = 'work_station' AND dst_id = 100 "
            "AND first_date = '2026-09-17' AND n_rows = 1",
            ["kg_edge trung", LECH, "kg_edge po_co_loi cong nguoc"])
        mut("xoa nut symptom 71", "DELETE FROM mes_core.kg_node WHERE node_type = 'symptom' AND node_id = 71",
            "INSERT INTO mes_core.kg_node VALUES ('FAC01', 'danh_muc', 'symptom', 71, 'S2', 'mop', 'DELETED')",
            ["kg_node symptom 2 nut != bang nguon 3 dong",
             "kg_edge 1 canh tro nut khong ton tai (work_station:100:loi_hien_tuong:symptom:71)"])
        mut("po_co_loi shift_defaulted true", E + "shift_defaulted = true" + PP, E + "shift_defaulted = false" + PP,
            ["kg_edge FAC01 po_co_loi: 1/5 canh muc ngay thieu shift/shift_defaulted", LECH])
        QT = " WHERE rel = 'po_quet_tram' AND dst_id = 101"
        mut("po_quet_tram van bat buoc co ca", E + "shift = NULL" + QT, E + "shift = 'D001001'" + QT,
            ["kg_edge FAC01 po_quet_tram: 1/5 canh muc ngay thieu shift/shift_defaulted", LECH])
        mut("loi_hien_tuong first != last", E + "last_date = last_date + 1" + HT, E + "last_date = first_date" + HT,
            ["kg_edge FAC01 loi_hien_tuong: 2/2 canh muc ngay first_date NULL hoac last_date khac first_date", LECH])
        # WHERE cua KG_EDGE_SUM lech SQL (bo dieu kien MANUAL) -> dong input_type NULL 2006 lot vao ve fact
        _sum0 = bc.KG_EDGE_SUM
        try:
            bc.KG_EDGE_SUM = tuple((r, f, k, w.replace("({a}.level = 'part' OR {a}.input_type = 'MANUAL') AND ", ""))
                                   if r == "po_co_loi" else (r, f, k, w) for r, f, k, w in _sum0)
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_EDGE_SUM po_co_loi lech WHERE cua SQL -> SAI %s" % e,
                  any("kg_edge po_co_loi cong nguoc sum(n_rows)" in x and "1 nhom chi o fact" in x for x in e))
        finally:
            bc.KG_EDGE_SUM = _sum0
        check("tra lai KG_EDGE_SUM -> sach", bc._check_kg(DB, {}, "FAC01") == [])
        # ---- B39: dot bien canh dung may
        MD = " WHERE rel = 'may_dung' AND first_date = '2026-09-18'"
        mut("may_dung n_rows + 1", E + "n_rows = n_rows + 1" + MD, E + "n_rows = n_rows - 1" + MD,
            [LECH, "kg_edge may_dung cong nguoc sum(n_rows) theo (first_date, shift, shift_defaulted, src_id, dst_id) "
                   "!= count(*) fact_loss_time: 1 nhom chi o canh"])
        LV = " WHERE rel = 'line_dung_vi' AND dst_id = 90"
        mut("line_dung_vi dong lap", "INSERT INTO mes_core.kg_edge SELECT * FROM mes_core.kg_edge" + LV,
            "DELETE FROM mes_core.kg_edge WHERE ctid IN (SELECT max(ctid) FROM mes_core.kg_edge" + LV + ")",
            ["kg_edge trung (src_type, src_id, rel, dst_type, dst_id[, first_date muc ngay], shift, shift_defaulted, "
             "level): 1 dong thua", LECH, "kg_edge line_dung_vi cong nguoc"])
        mut("may_dung shift NULL (ca bat buoc)", E + "shift = NULL" + MD, E + "shift = 'D001001'" + MD,
            ["kg_edge FAC01 may_dung: 1/3 canh muc ngay thieu shift/shift_defaulted", LECH])
        MV = " WHERE rel = 'may_dung_vi' AND src_id = 30"
        mut("may_dung_vi mang level", E + "level = 'part'" + MV, E + "level = NULL" + MV,
            ["kg_edge FAC01 may_dung_vi: 1 canh rel khong phai loi mang level", LECH])
        mut("xoa nut loss_cause 91", "DELETE FROM mes_core.kg_node WHERE node_type = 'loss_cause' AND node_id = 91",
            "INSERT INTO mes_core.kg_node VALUES ('FAC01', 'danh_muc', 'loss_cause', 91, NULL, 'UNREGISTERED', "
            "'DELETED')",
            ["kg_node loss_cause 1 nut != bang nguon 2 dong", "kg_edge 3 canh tro nut khong ton tai"])
        # gop hai scope: canh dung chuyen 1:90 doi sang rel dung may (cong lan) -> quan he la + cong nguoc lech
        mut("line_dung_vi doi thanh may_dung_vi (gop hai scope)", E + "rel = 'may_dung_vi'" + LV,
            E + "rel = 'line_dung_vi' WHERE rel = 'may_dung_vi' AND src_type = 'line'",
            ["kg_edge quan he la line may_dung_vi loss_cause", LECH, "kg_edge line_dung_vi cong nguoc",
             "kg_edge may_dung_vi cong nguoc"])
        # WHERE cua KG_EDGE_SUM lech SQL (bo is_valid) -> 4102 / 4103 lot vao ve fact
        try:
            bc.KG_EDGE_SUM = tuple((r, f, k, w.replace("{a}.is_valid AND ", "")) if r == "may_dung" else (r, f, k, w)
                                   for r, f, k, w in _sum0)
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_EDGE_SUM may_dung bo is_valid -> SAI %s" % e,
                  any("kg_edge may_dung cong nguoc sum(n_rows)" in x and "1 nhom chi o fact" in x for x in e))
        finally:
            bc.KG_EDGE_SUM = _sum0
        check("tra lai KG_EDGE_SUM (B39) -> sach", bc._check_kg(DB, {}, "FAC01") == [])
        # ---- B40a: dot bien canh xuat kho
        PN = " WHERE rel = 'po_nhan_vat_tu' AND first_date = '2026-09-18'"
        mut("po_nhan_vat_tu n_rows + 1", E + "n_rows = n_rows + 1" + PN, E + "n_rows = n_rows - 1" + PN,
            [LECH, "kg_edge po_nhan_vat_tu cong nguoc sum(n_rows) theo (first_date, src_id, dst_id) != count(*) "
                   "fact_stock_move: 1 nhom chi o canh"])
        LN = " WHERE rel = 'line_nhan_vat_tu' AND dst_id = 42"
        mut("line_nhan_vat_tu dong lap", "INSERT INTO mes_core.kg_edge SELECT * FROM mes_core.kg_edge" + LN,
            "DELETE FROM mes_core.kg_edge WHERE ctid IN (SELECT max(ctid) FROM mes_core.kg_edge" + LN + ")",
            ["kg_edge trung (src_type, src_id, rel, dst_type, dst_id[, first_date muc ngay], shift, shift_defaulted, "
             "level): 1 dong thua", LECH, "kg_edge line_nhan_vat_tu cong nguoc"])
        mut("po_nhan_vat_tu mang ca", E + "shift = 'D001001'" + PN, E + "shift = NULL" + PN,
            ["kg_edge FAC01 po_nhan_vat_tu: 1/2 canh rel xuat kho mang ca", LECH])
        mut("line_nhan_vat_tu shift_defaulted true", E + "shift_defaulted = true" + LN,
            E + "shift_defaulted = false" + LN, ["kg_edge FAC01 line_nhan_vat_tu: 1/3 canh rel xuat kho mang ca", LECH])
        mut("line_nhan_vat_tu first != last", E + "last_date = last_date + 1" + LN, E + "last_date = first_date" + LN,
            ["kg_edge FAC01 line_nhan_vat_tu: 1/3 canh muc ngay first_date NULL hoac last_date khac first_date", LECH])
        mut("xoa nut vat tu 41", "DELETE FROM mes_core.kg_node WHERE node_type = 'material' AND node_id = 41",
            "INSERT INTO mes_core.kg_node VALUES ('FAC01', 'danh_muc', 'material', 41, 'M1', 'm1 trung ma', 'RUNNING')",
            # B40b: + 2 canh ncc_giao_vat_tu toi vat tu 41 -> 8
            ["kg_node material 4 nut != bang nguon 5 dong", "kg_edge 8 canh tro nut khong ton tai",
             "line:1:line_nhan_vat_tu:material:41"])
        # WHERE cua KG_EDGE_SUM bo _KG_PO -> 7003 (PO 502 DELETED) va 7004 (PO khong noi duoc) lot vao ve fact
        try:
            bc.KG_EDGE_SUM = tuple((r, f, k, w.replace(" AND " + bc._KG_PO, "")) if r == "po_nhan_vat_tu"
                                   else (r, f, k, w) for r, f, k, w in _sum0)
            e = bc._check_kg(DB, {}, "FAC01")
            check("KG_EDGE_SUM po_nhan_vat_tu bo _KG_PO -> SAI %s" % e,
                  bc.KG_EDGE_SUM != _sum0
                  and any("kg_edge po_nhan_vat_tu cong nguoc sum(n_rows)" in x and "2 nhom chi o fact" in x for x in e))
        finally:
            bc.KG_EDGE_SUM = _sum0
        check("tra lai KG_EDGE_SUM (B40a) -> sach", bc._check_kg(DB, {}, "FAC01") == [])

        # ---- id trung trong bang goc: dung van xong (khong UNIQUE — mot dong danh muc khong duoc chan ca mes_core),
        # --check SAI trung khoa nut
        T.ins("t_md_process", process_id=11, line_id=2, i_code="P1", name="p11 lap", final_yn="N", i_state="RUNNING")
        try:
            bc.build_db(DB, "FAC01")
            built = True
        except bc.CoreError:
            built = False
        e = bc.check_db(DB, "FAC01") if built else []
        check("process 11 lap trong raw -> dung xong, --check SAI trung nut %s" % e,
              built and any("kg_node trung (node_type, node_id): 1 dong thua" in x for x in e))
        q("DELETE FROM public.t_md_process WHERE process_id = 11 AND name = 'p11 lap'")
        bc.build_db(DB, "FAC01")
        check("bo dong lap -> --check sach", bc.check_db(DB, "FAC01") == [])

        # ---- sun_core: 29 view (B08: + 6 facts_daily_*), --check (di 4 buoc < 1 s bang sun_reader), tap nut dung
        H = Hoi(cname, tmp)
        check("dung sun_core -> 0", H.run() == 0)
        sst = {}
        e = bsc.check_errs(sst)
        check("sun_core --check sach %s" % e, e == [])
        kw = sst.get("kg_walk") or {}
        check("do 4 buoc hai nha may < 1000 ms %s" % kw,
              set(kw) == {"FAC01", "DJVN1"} and all(v[2] < bsc.KG_WALK_MAX_MS and v[1] > 1 for v in kw.values()))
        # B10b-0c: + fact_serial_verification (bang moi, 31 -> 32); B10b-1a: + kg_tt_node, kg_tt_edge (-> 34)
        check("34 view core.* (B08 + 6 facts_daily_*, B09a + dim_period, B09c2a + fact_stock_period, B10b-0c + "
              "fact_serial_verification)", H.core("SELECT count(*) FROM pg_class WHERE relkind = 'v' AND relnamespace = "
                                       "'core'::regnamespace") == [str(len(bc.ALL_TABLES))] == ["38"])  # LEAD-44: + fact_scan_all_process (34 -> 35 view); KHOAN-412 / KHOAN-76: + fact_shift_workforce, fact_serial_lot, fact_serial_defect (-> 38)
        check("view core.kg_edge theo factory %s" % sst.get("kg_edge"),
              # B40b: + 2 / + 1 canh ncc_giao_vat_tu
              sst.get("kg_edge") == {"FAC01": 55, "DJVN1": 16})
        for fac, start_node, want in (("FAC01", ("line", 1), TMS_WALK), ("DJVN1", ("line", 1), DJVN_WALK)):
            rc, out, err = H.reader(bsc.walk_sql(fac, *start_node))
            got_set = set(out.splitlines()) if rc == 0 else set()
            check("%s sun_reader di 4 buoc tu line:1 dung tap nut: thieu %s, thua %s (%s)"
                  % (fac, sorted(want - got_set), sorted(got_set - want), err), rc == 0 and got_set == want)
        # B37: PO 500 trung id hai nha may — 1 buoc qua po_quet_tram chi thay tram cua dung nha may
        # B38: + po_co_loi — FAC01 thay cong doan 10 (loi 3001), DJVN1 thay tram 105; khong lan nha may
        # B39: + line_dung — FAC01 thay chuyen 2 (4204 dung o tram 101)
        # B40a: + po_nhan_vat_tu — FAC01 thay vat tu 41 (xuat 7000..7002), DJVN1 vat tu 40 (da co qua po_lam_model)
        for fac, want in (("FAC01", {"po:500", "line:1", "material:40", "work_station:100", "work_station:101",
                                     "process:10", "line:2", "material:41"}),
                          ("DJVN1", {"po:500", "line:1", "material:40", "work_station:100", "work_station:105"})):
            rc, out, err = H.reader(bsc.walk_sql(fac, "po", 500, steps=1))
            check("%s 1 buoc tu po:500 qua po_quet_tram / po_co_loi %s %s" % (fac, out.splitlines(), err),
                  rc == 0 and set(out.splitlines()) == want)
        # ---- B40e: loc ngay / chan loai nut (sun_reader tren view core.kg_edge)
        def walk(*a, **k):
            rc, out, err = H.reader(bsc.walk_sql(*a, **k))
            return set(out.splitlines()) if rc == 0 else {"LOI " + err}
        D17, D18 = _dt.date(2026, 9, 17), _dt.date(2026, 9, 18)
        # PO 500 TMS: tren line / lam model 15/09..20/09; quet tram 100 17 + 18/09, tram 101 17/09; loi cong doan 10
        # 17/09; line_dung chuyen 1 + 2 17/09; nhan vat tu 41 17 + 18/09
        _got = walk("FAC01", "po", 500, steps=1, on_date=D18)
        check("B40e FAC01 po:500 1 buoc on_date 18/09: bo canh chi co 17/09 (tram 101, cong doan 10, chuyen 2) %s"
              % sorted(_got), _got == {"po:500", "line:1", "material:40", "work_station:100", "material:41"})
        _got = walk("FAC01", "po", 500, steps=1, on_date=D17)
        check("B40e FAC01 po:500 on_date 17/09 = khong loc (moi canh cham 17/09) %s" % sorted(_got),
              _got == walk("FAC01", "po", 500, steps=1))
        _got = walk("FAC01", "po", 500, steps=1, date_from=_dt.date(2026, 9, 19), date_to=_dt.date(2026, 9, 30))
        check("B40e FAC01 po:500 19/09..30/09: chi canh PO keo toi 20/09 %s" % sorted(_got),
              _got == {"po:500", "line:1", "material:40"})
        _got = walk("FAC01", "po", 500, steps=1, on_date=_dt.date(2026, 9, 21))
        check("B40e FAC01 po:500 on_date 21/09: khong canh nao, chi nut dau %s" % sorted(_got), _got == {"po:500"})
        # bom_con 42 -> 43 first/last NULL van di; 40 -> 42 first 05/10/2025 thi khong (ngay 2020)
        _got = walk("FAC01", "material", 42, steps=1, on_date=_dt.date(2020, 1, 1))
        check("B40e FAC01 material:42 on_date 2020: canh first_date NULL van di, canh bat dau sau thi khong %s"
              % sorted(_got), _got == {"material:42", "material:43"})
        # canh cay 'chua' last_date NULL (con hieu luc) van di o ngay xa ve sau; canh su kien PO thi khong
        _got = walk("FAC01", "line", 1, steps=1, on_date=_dt.date(2030, 1, 1))
        check("B40e FAC01 line:1 on_date 2030: canh cay last NULL van di, canh su kien khong %s" % sorted(_got),
              "part:1" in _got and "process:10" in _got and "po:500" not in _got and "material:41" not in _got)
        _got = walk("DJVN1", "po", 500, steps=1, on_date=D17)
        check("B40e DJVN1 po:500 on_date 17/09: khong lan sang canh TMS %s" % sorted(_got),
              _got == {"po:500", "line:1", "material:40", "work_station:100", "work_station:105"})
        # stop_types material: nut vat tu van co trong ket qua nhung khong lan -> NCC 60 (chi noi qua vat tu 41) va
        # vat tu 43 (chi qua bom 42 -> 43) mat; nut dau la vat tu van lan
        _full = walk("FAC01", "line", 1)
        _got = walk("FAC01", "line", 1, stop_types=("material",))
        check("B40e FAC01 line:1 4 buoc stop material: con material:40/41/42, mat partner:60 + material:43, la tap con "
              "%s" % sorted(_full - _got),
              _full == TMS_WALK and _got < _full and {"material:40", "material:41", "material:42"} <= _got
              and not {"partner:60", "material:43"} & _got)
        _got = walk("FAC01", "material", 41, steps=1, stop_types=("material",))
        check("B40e nut dau thuoc loai bi chan van lan %s" % sorted(_got),
              _got == walk("FAC01", "material", 41, steps=1) and "partner:60" in _got and len(_got) > 1)
        # 2 buoc = nut dau + ke cua no + ke cua moi ke KHONG phai vat tu (vat tu toi o buoc 1 khong lan)
        _n1 = walk("FAC01", "material", 42, steps=1)
        _want = set(_n1)
        for x in _n1:
            if not x.startswith("material:"):
                _t, _i = x.split(":")
                _want |= walk("FAC01", _t, int(_i), steps=1)
        _got = walk("FAC01", "material", 42, steps=2, stop_types=("material",))
        check("B40e material:42 2 buoc stop material (bom 40, 43 khong lan) = ke + ke cua ke khong phai vat tu: "
              "thieu %s, thua %s" % (sorted(_want - _got), sorted(_got - _want)),
              _got == _want and _got < walk("FAC01", "material", 42, steps=2))
        rc, out, err = H.reader("SELECT string_agg(factory || ':' || count || ':' || s, ',' ORDER BY factory) FROM "
                                "(SELECT factory, count(*), sum(n_rows) AS s FROM core.kg_edge WHERE rel = 'po_quet_tram' "
                                "GROUP BY factory) x")
        check("view core.kg_edge po_quet_tram theo nha may %s %s" % (out, err), rc == 0 and out == "DJVN1:1:4,FAC01:5:7")
        rc, out, err = H.reader(bsc.walk_sql("FAC01", "line", 1, steps=5))
        check("5 buoc thi toi factory:1 (moc do sau dung) %s" % err, rc == 0 and "factory:1" in out.splitlines()
              and "factory:1" not in TMS_WALK)
        rc, out, err = H.reader("SELECT count(*) FROM core.kg_node")
        # MHM-P2b1: DJVN 11 -> 13 nut (+1 bin, +1 shift_info cua fixture thanh nut cay Kho / Ca)
        check("sun_reader doc core.kg_node %s %s" % (out, err), rc == 0 and int(out) == sum(TMS_NODES.values()) + 13)
        rc, out, err = H.reader("SELECT string_agg(factory || ':' || rel || ':' || level || ':' || count, ',' ORDER BY "
                                "factory, rel, level) FROM (SELECT factory, rel, level, count(*) FROM core.kg_edge "
                                "WHERE level IS NOT NULL GROUP BY 1, 2, 3) x")
        check("view core.kg_edge co cot level %s %s" % (out, err),
              rc == 0 and out == "DJVN1:loi_linh_kien:part:1,DJVN1:po_co_loi:part:1,FAC01:loi_hien_tuong:product:2,"
                                 "FAC01:loi_linh_kien:part:6,FAC01:po_co_loi:part:3,FAC01:po_co_loi:product:2")
    finally:
        restore_env(saved)
        sh(["docker", "rm", "-f", "-v", cname])
        shutil.rmtree(tmp, ignore_errors=True)


_ENV0 = {k: os.environ.get(k) for k in SAVED_KEYS}
if docker_ok():
    docker_part()
else:
    print("BO QUA — khong co docker (hoac khong co image %s)" % IMAGE)
restore_env(_ENV0)
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
