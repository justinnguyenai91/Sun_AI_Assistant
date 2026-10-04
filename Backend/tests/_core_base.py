# -*- coding: utf-8 -*-
"""Nen chung cua test_build_core.py va test_build_core_khoa.py (B20d): container tam, du lieu gia hai nha may
(`seed`), chen dong co chuoi canh gac trong cot cam (`insert`), anh chup mes_core (`snapshot`).

Tach ra vi test_build_core.py mot file mat 1.139-1.159 s (~77% tran 25 phut) khi tang 1 chay song song, vuot quy
tac 15 phut (xem _fact_base.py). Ma thuan: import khong chay gi, khong doi bien moi truong, khong tao container.
Moi bo tu goi start_container() trong khoi try/finally cua minh va tu `docker rm -f -v` dung ten container do.
`check` cua bo truyen vao (moi bo tu dem ca / loi cua minh).
"""
import os
import secrets

from app.dw import build_core as bc
from app.dw import load_raw as lr

import _fact_base as fb
from _fact_base import IMAGE, sh  # noqa: F401  (bo goi dung lai IMAGE/sh tu day)

FIXTURE = fb.FIXTURE


def start_container(cname, check):
    r = sh(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
            "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE])
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return False
    # B03f2c: initdb khoi dong lai server -> cho N lan SELECT 1 lien tiep, khong tin mot lan pg_isready
    if not fb.wait_container(cname):
        check("postgres trong %s khong san sang" % cname, False)
        return False
    os.environ.update({"DW_PG_EXEC": "docker exec -i " + cname, "DW_PG_USER": "sun_dw"})
    return True


SENT = "CANHGAC_" + secrets.token_hex(4)
_COLS = {}


def insert(db, table, factory, **vals):
    """Chen mot dong: cot khong truyen -> NOT NULL thi gia tri gia, cot cam thi chuoi canh gac."""
    # Moi DB deu nap cung fixture -> doc cot mot lan (moi lenh docker exec ~1 giay)
    if table not in _COLS:
        _COLS[table] = lr.psql("SELECT column_name || '|' || data_type || '|' || is_nullable FROM "
                               "information_schema.columns WHERE table_schema='public' AND table_name=%s "
                               "ORDER BY ordinal_position" % lr._lit(table), db)
    names, values = [], []
    for row in _COLS[table]:
        c, typ, nullable = row.split("|")
        if c in vals:
            v = vals[c]
            v = "NULL" if v is None else (lr._lit(v) if isinstance(v, str) else str(v))
        elif c == "i_factory_code" or c.endswith("factory_code"):
            v = lr._lit(factory)
        elif c in bc.FORBIDDEN_COLUMNS and typ in ("character varying", "text"):
            v = lr._lit("%s_%s_%s" % (SENT, table, c))
        elif nullable == "YES":
            continue
        elif typ in ("character varying", "text"):
            v = "'x'"
        elif typ.startswith("timestamp"):
            v = "now()"
        elif typ == "boolean":
            v = "false"
        else:
            v = "0"
        names.append(c)
        values.append(v)
    lr.psql("INSERT INTO public.%s (%s) VALUES (%s)" % (lr._q(table), ", ".join(names), ", ".join(values)), db)


def load_fixture(cname, db, check):
    with open(FIXTURE, "r", encoding="utf-8") as f:
        schema = f.read()
    r = sh(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1",
            "-f", "-"], input=schema, stdin=None)
    check("nap fixture %s: %s" % (db, r.stderr.strip()[-300:]), r.returncode == 0)


def seed(db, fac):
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731
    ins("t_md_factory", factory_id=1, i_name="Nha may", i_state="RUNNING")
    ins("t_md_plant", plant_id=1, factory_id=1, i_code="PL1", i_name="p", i_state="RUNNING")
    ins("t_md_team", team_id=1, plant_id=1, i_code="TM1", i_name="t", i_state="RUNNING")
    ins("t_md_group", group_id=1, team_id=1, i_code="GRP_ORG", i_name="g", i_state="RUNNING")
    ins("t_md_part", part_id=1, group_id=1, i_code="PA1", i_name="pa", i_state="RUNNING")
    # ma line trung (L01 x2) nhu du lieu that; L03 khong co process
    ins("t_md_line", line_id=1, part_id=1, i_code="L01", i_name="Line 1", i_state="RUNNING")
    ins("t_md_line", line_id=2, part_id=1, i_code="L01", i_name="Line 1b", i_state="HIDDEN")
    ins("t_md_line", line_id=3, part_id=1, i_code="L03", i_name="Line 3", i_state="DELETED")
    # B03v: line co lich phai co dung mot process cuoi (final_yn = 'Y') — nhu raw that 20/09
    ins("t_md_process", process_id=10, line_id=1, i_code="P1", name="Proc 1", final_yn="Y", i_state="RUNNING")
    ins("t_md_process", process_id=11, line_id=1, i_code="P2", name="Proc 2", final_yn="N", i_state="RUNNING")
    ins("t_md_process", process_id=12, line_id=2, i_code="P1", name="Proc 1 line 2", final_yn="Y", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=100, process_id=10, i_code="W1", i_name="ws1", i_state="RUNNING")
    ins("t_md_work_station", workstation_id=101, process_id=10, i_code="W2", i_name="ws2", i_state="DELETED")
    ins("t_md_work_station", workstation_id=102, process_id=12, i_code="W1", i_name="ws3", i_state="RUNNING")
    # nhom thiet bi id 1 trung id nhom to chuc: noi nham equipment_id.i_equipment_group_id se ra EG_SAI
    ins("t_md_equipment_group", i_equipment_group_id=1, i_code="EG_SAI", i_name="sai", i_state="RUNNING")
    ins("t_md_equipment_group", i_equipment_group_id=5, i_code="EG5", i_name="Nhom 5", i_state="RUNNING")
    ins("t_md_equipment_code", i_equipment_code_id=20, i_equipment_group_id=5, i_code="EC20", i_name="ec",
        i_equipment_type="T", i_state="RUNNING")
    # may 30 gan vao line 1 / process 10 / tram 100: fact_loss_time lay line cua MAY (dim_equipment
    # chua co line_code nen core_40 tu noi danh muc)
    ins("t_md_equipment_id", i_equipment_id_id=30, i_equipment_code_id=20, i_equipment_group_id=1,
        i_code="EQ30", i_name="may 30", i_state="RUNNING", i_equipment_line_id=1, i_equipment_process_id=10,
        i_equipment_workstation_id=100)
    ins("t_md_equipment_id", i_equipment_id_id=31, i_equipment_code_id=20, i_equipment_group_id=1,
        i_code="EQ31", i_name="may 31", i_state="DELETED")
    ins("t_md_material_group", i_material_group_id=1, i_code="MG1", i_name="mg", i_state="RUNNING")
    # B09c2b2: i_material_id = khoa ma bang ton chot ghi o material_id (ton kho / bao tri lay ma danh muc qua no)
    ins("t_md_material_master", i_material_master_id=40, i_material_group_id=1, i_code="M1", i_name="m1",
        i_state="RUNNING", i_material_id="40")
    ins("t_md_material_master", i_material_master_id=41, i_material_group_id=1, i_code="M1", i_name="m1b",
        i_state="RUNNING", i_material_id="41")
    ins("t_md_material_master", i_material_master_id=42, i_code="M2", i_name="m2", i_state="HIDDEN", i_material_id="42")
    # B03y: M5 co don vi danh muc (i_main_unit -> t_md_uom 'Kg ') -> dong ton line rong 7106 lay KG
    ins("t_md_material_master", i_material_master_id=43, i_code="M5", i_name="m5", i_state="RUNNING", i_main_unit=1,
        i_material_id="43")
    ins("t_md_uom", i_uom_id=1, i_code="Kg ", i_name="kilogram", i_state="RUNNING")
    ins("t_md_flatting_bom", i_bom_id=50, material_top_model_code_id=40, material_parent_code_id=40,
        material_child_code_id=42, level=1, total_qty=2.5, i_state="RUNNING")
    ins("t_md_flatting_bom", i_bom_id=51, material_top_model_code_id=40, material_parent_code_id=42,
        material_child_code_id=41, level=2, total_qty=5, i_state="RUNNING")
    ins("t_md_bom", i_bom_id=1)
    ins("t_partner_code", i_partner_code_id=60, i_code="PT60", i_national_name="Cong ty A",
        i_english_name="A Co", i_type="D028001", i_trade_type="D029001", i_state="RUNNING")
    ins("t_partner_code", i_partner_code_id=61, i_code="PT61", i_national_name="Cong ty B",
        i_english_name="B Co", i_type="D028002", i_trade_type="D029002", i_state="DELETED")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=70, i_code="S1", name="xuoc", symptom_class_id=7,
        i_state="RUNNING")
    ins("t_md_defect_symptom_detail", i_symptom_detail_id=71, i_code="S2", name="mop", i_state="HIDDEN")
    ins("t_md_loss_master", loss_master_id=80, loss_item="Hong may", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=90, loss_master_id=80, loss_cause="Dut day", i_state="RUNNING")
    ins("t_loss_cause", loss_cause_id=91, loss_cause="Khac", i_state="RUNNING")
    # Bay noi thang: PO.model_id=42 la id dong t_md_bom (vat tu cha 40 = M1); material 42 lai la M2
    ins("t_md_bom", i_bom_id=42, material_parent_code_id=40)
    # Hai PO trung so lenh (nhu raw that) -> giu ca hai, khoa la po_id. 501 HIDDEN: lenh cu da chay
    # that, chi bi an di de khong ai chon nua -> VAN vao kho. 502 DELETED -> KHONG vao kho.
    # B31b: i_defect_qty 9 (so MES) co y khac so loi MANUAL that cua 500 (1, loi 2000) -> kho defect_qty 1,
    # mes_defect_qty 9
    ins("t_md_production_order", i_prod_order_id=500, i_prod_order_no="PO1", line_id=1, model_id=42,
        i_plan_date="2026-09-17", i_prod_status="D019003", i_po_type="D020001", i_plan_qty=100,
        i_target_qty=90, i_actual_qty=52, i_defect_qty=9, i_state="RUNNING")
    ins("t_md_production_order", i_prod_order_id=501, i_prod_order_no="PO1", line_id=2, model_id=42,
        i_plan_date="2026-09-18", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=10,
        i_actual_qty=0, i_state="HIDDEN")
    ins("t_md_production_order", i_prod_order_id=502, i_prod_order_no="PO2", line_id=1, model_id=42,
        i_plan_date="2026-09-17", i_prod_status="D019001", i_po_type="D020001", i_plan_qty=7,
        i_actual_qty=0, i_state="DELETED")
    scan = lambda sid, **kw: ins("t_production_scan", i_scan_id=sid,  # noqa: E731
                                 **dict(dict(i_prod_order_id=500, workstation_id=100, final_yn="Y",
                                             i_state="RUNNING", i_scan_date="2026-09-17",
                                             i_scan_time="2026-09-17 10:00", scan_type="SERIAL",
                                             i_serial_qty=1, i_shift="D001002"), **kw))
    # ca dem: quet luc 01:30 ngay 18 nhung ngay san xuat la 17
    scan(1000, i_scan_time="2026-09-18 01:30", i_shift="D001001")
    scan(1001, scan_type="MANUAL", i_serial_qty=50, i_shift=None)
    scan(1002, workstation_id=102)  # quet o line 2 (ma L01 trung)
    scan(1003, final_yn="N")
    scan(1004, i_state="DELETED")
    scan(1005, i_cancel_time="2026-09-17 11:00")
    # 1006: quet cua lenh da bi xoa (mat po_no) VA ghi ma ca khong co trong danh muc (nhu D001008 cua
    # TMS that, 1.444 luot) -> phai gom ve ca 1 giong het khi khong ghi ca
    scan(1006, i_prod_order_id=502, i_shift="D001099")
    # Ca lam viec: ma nho nhat (D001001) la ca mac dinh. Ma ca lap nhieu dong nhu raw that (moi kieu
    # lich lam viec mot dong): phep tra ma ca KHONG duoc nhan doi luot quet.
    ins("t_md_shift_info", i_shift_info_id=1, i_code="D001001", i_state="RUNNING")
    ins("t_md_shift_info", i_shift_info_id=2, i_code="D001002", i_state="RUNNING")
    ins("t_md_shift_info", i_shift_info_id=3, i_code="D001002", i_state="HIDDEN")
    # Loi muc san pham (ban thanh pham/thanh pham). So luong nam o hai bang con:
    #  2000 co nhan serial -> serial, qty = so nhan; 2001 co dong model 273 -> model, khong PO,
    #  khong defect_date (lay ngay tu defect_time), ghi o tram cua line 2;
    #  2003 khong co dong con nao -> none, qty 1; 2004 co HAI dong model -> cong lai, khong nhan dong
    #  input_type (B04): 2000 MANUAL, 2001 AUTO, 2003/2004 de NULL (kho giu nguyen, khong doan)
    ins("t_process_defect", process_defect_id=2000, workstation_id=100, symptom_detail_id=70,
        symptom_detail_code=fac, i_prod_order_plan_id=500, defect_date="2026-09-17",
        defect_time="2026-09-17 09:00", shift="D001002", reason="xuoc vo", register_type="D062001",
        input_type="MANUAL", i_state="RUNNING")
    ins("t_serial_process_defect", process_defect_id=2000, label_id=7)
    ins("t_process_defect", process_defect_id=2001, workstation_id=102, symptom_detail_id=70,
        symptom_detail_code=fac, i_prod_order_plan_id=None, defect_date=None,
        defect_time="2026-09-18 01:00", shift=None, register_type="D062002", input_type="AUTO",
        i_state="RUNNING")
    ins("t_model_process_defect", process_defect_id=2001, defect_qty=273)
    ins("t_process_defect", process_defect_id=2002, workstation_id=100, defect_date="2026-09-17",
        i_state="DELETED")
    # 2003 tro lenh HIDDEN (van noi duoc), 2004 tro lenh DELETED (mat po_no, dem vao defect_po_orphan)
    ins("t_process_defect", process_defect_id=2003, workstation_id=100, i_prod_order_plan_id=501,
        defect_date="2026-09-17", shift="D001001", register_type="D062002", i_state="RUNNING")
    ins("t_process_defect", process_defect_id=2004, workstation_id=100, i_prod_order_plan_id=502,
        defect_date="2026-09-17", shift="D001001", register_type="D062002", i_state="RUNNING")
    ins("t_model_process_defect", process_defect_id=2004, defect_qty=10)
    ins("t_model_process_defect", process_defect_id=2004, defect_qty=5)
    # Loi muc vat tu: so luong co the la phan so; 3001 thieu line/ca nhu raw that
    ins("t_part_defect", part_defect_id=3000, line_id=1, process_id=10, workstation_id=100, material_id=40,
        prod_order_id=500, defect_qty=2.5, i_scrap_qty=1, defect_date="2026-09-17",
        defect_time="2026-09-17 09:30", shift="D001002", defect_reason="R1", defect_detail="vo nhua",
        action="A1", fourmfactor="MAN", i_state="RUNNING")
    ins("t_part_defect", part_defect_id=3001, line_id=None, material_id=40, prod_order_id=None,
        defect_qty=1, defect_date="2026-09-18", shift=None, defect_reason="R2", defect_detail="cong",
        action="A2", fourmfactor="MACHINE", i_state="RUNNING")
    ins("t_part_defect", part_defect_id=3002, line_id=1, defect_qty=99, defect_date="2026-09-17",
        defect_reason="R3", action="A3", i_state="DELETED")
    # Ban bung theo BOM cua chinh 3000: co trong raw nhung KHONG duoc vao kho (se dem lap)
    ins("t_part_defect_by_bom", part_defect_by_bom_id=3500, extract_from_part_defect_id=3000, line_id=1,
        material_id=40, defect_qty=7, defect_date="2026-09-17", defect_reason="R1", action="A1",
        i_state="RUNNING")
    # Dung may / mat thoi gian. loss_time la GIAY. Ba canh cua scope + mot dong DELETED:
    #  4000 dung MAY (co nguyen nhan, co vat tu dang chay), ly do tu go co email + so may -> phai bi che;
    #  4001 dung SAN XUAT (co lenh + tram, khong may), ca dem: bat dau 01:00 ngay 18 ma loss_date la 17;
    #  4002 khong co bang con nao -> scope 'none', thoi luong 0 (raw that co 941 dong nhu vay);
    #  4003 DELETED -> khong vao kho.
    loss = lambda lid, **kw: ins("t_loss_time", loss_time_id=lid,  # noqa: E731
                                 **dict(dict(loss_date="2026-09-17", loss_start_time="2026-09-17 08:00",
                                             loss_end_time="2026-09-17 08:30", loss_time=1800,
                                             loss_type="D031001", shift="D001002", input_type="MANUAL",
                                             reason="may dung", i_state="RUNNING"), **kw))
    loss(4000, loss_cause_id=90, reason="lien he a@b.com hoac 0912345678 gap ca truong")
    ins("t_machine_loss", loss_time_id=4000, i_equipment_id=30, material_id=40)
    loss(4001, loss_start_time="2026-09-18 01:00", loss_end_time="2026-09-18 01:15", loss_time=900,
         input_type="AUTO", loss_cause_id=None, reason=None)
    ins("t_production_loss", loss_time_id=4001, i_prod_order_id=500, workstation_id=100)
    # 4002 ghi ma ca khong co trong danh muc (nhu D001007 cua TMS that) -> gom ve ca 1
    loss(4002, loss_time=0, loss_end_time="2026-09-17 08:00", shift="D001007")
    loss(4003, i_state="DELETED")
    ins("t_machine_loss", loss_time_id=4003, i_equipment_id=30)
    # Lich lam viec (B03f1). work_time/rest_time GIAY. Ca bien:
    #  5000 + 5001 HAI doan cung process/ngay/ca/loai (ca chia quanh gio nghi) -> ca hai phai o lai;
    #  5002 DELETED -> khong vao; 5003 am, 5005 86401 -> is_valid false; 5004 dung 86400 -> VAN hop le;
    #  5006 process khong co trong danh muc -> line NULL (mo coi, chi dem);
    #  5007 HIDDEN (van tinh), i_type NULL nhu lich cu TMS, process 12 -> line 2, ngay 18.
    cal = lambda cid, **kw: ins("t_md_work_calendar_summary", i_work_calendar_summary_id=cid,  # noqa: E731
                                **dict(dict(process_id=10, work_date="2026-09-17", i_shift_code="D001001",
                                            i_type="D045001", work_time=12600, rest_time=1800, over_time=0,
                                            start_time="03:30", end_time="07:30",
                                            i_start_date_time="2026-09-17 03:30", i_end_date_time="2026-09-17 07:30",
                                            over_type_type="N", i_state="RUNNING"), **kw))
    cal(5000)
    cal(5001, work_time=14400, rest_time=0, start_time="07:30", end_time="11:30",
        i_start_date_time="2026-09-17 07:30", i_end_date_time="2026-09-17 11:30")
    cal(5002, i_state="DELETED", work_time=99)
    cal(5003, work_time=-600)
    cal(5004, work_time=86400)
    cal(5005, work_time=86401)
    cal(5006, process_id=999)
    cal(5007, process_id=12, work_date="2026-09-18", i_type=None, i_state="HIDDEN", i_start_date_time=None,
        i_end_date_time=None)
    # Kiem tra nhap kho: 6000 remark co so may -> bi che; 6001 DELETED; 6002 HIDDEN, ng_qty > qty (chi log);
    # 6003 khong co gi ngoai khoa (raw TMS that co 1 dong nhu vay) -> date NULL, van vao kho
    insp = lambda iid, **kw: ins("t_inspection_gr_result", inspection_id=iid,  # noqa: E731
                                 **dict(dict(inspection_time="2026-09-17 09:15", qty=100, sample_qty=10, ng_qty=2,
                                             qc_result="D024002", remark="goi 0912345678", user_id=77,
                                             i_state="RUNNING"), **kw))
    insp(6000)
    insp(6001, i_state="DELETED", qty=999)
    insp(6002, i_state="HIDDEN", qty=3, ng_qty=5, qc_result="D024003", remark=None)
    insp(6003, inspection_time=None, qty=None, sample_qty=None, ng_qty=None, qc_result=None, remark=None)
    #  6004 (B03f2b-2) kiem theo NHAN, cha 6000: nhan 6950 -> chi tiet 6951 -> vat tu 41 (ma M1 TRUNG ma vat tu 40, ten
    #  m1b -> noi theo id, khong theo ma) + NCC 61 cua chi tiet nhan
    insp(6004, qty=5, sample_qty=5, ng_qty=0, qc_result="D024001", remark=None)
    # Ton cuoi ky (B03e1). Kho:
    #  7000 + 7001 CUNG NHAN LB1 cung thang (so luong khac nhau) -> chi giu 7000 (id nho nhat), dem la nhan
    #  trung khac noi dung; 6999 DELETED cung nhan LB1, id nho hon -> bi loc TRUOC, khong gianh cho 7000;
    #  7006 cung nhan LB1 nhung thang khac -> giu, is_latest false; 7003 cung vat tu, don vi NULL -> dong rieng
    #  unit ''; 7004 'Pcs' nhan rong + 7005 ' PCS ' nhan NULL -> khong khu, mot dong PCS src_rows 2;
    #  7007 HIDDEN o kho khac -> van tinh; 7008 thang 2026-05 -> TMS giu, DJVN (moc go-live 2026-06) bo.
    def stk(tbl, sid, **kw):
        # khoa cua ca bon bang = ten bang bo 't_' + '_id'; current_qty 777 de bat nham cot
        base = {tbl[2:] + "_id": sid, "month": "2026-08", "material_id": "40", "material_code": "M1",
                "material_desc": "Vat tu 1", "unit_id": "EA", "closing_qty": 1, "current_qty": 777,
                "lot_no": "LOT1", "i_state": "RUNNING"}
        base.update(kw)
        ins(tbl, **base)
    wh, ln, sp, mt = (bc.STOCK_SOURCE[s] for s in ("warehouse", "line", "supplier", "maintenance"))
    stk(wh, 6999, stock="WH1", closing_qty=999, label_no="LB1", i_state="DELETED")
    stk(wh, 7000, stock="WH1", closing_qty=10, label_no="LB1", bin="B1", zone="Z1")
    stk(wh, 7001, stock="WH1", closing_qty=5, label_no="LB1", material_desc=None)
    # 7009 'LB1 ' (khoang trang thua) la CUNG nhan LB1 -> cung bi bo
    stk(wh, 7009, stock="WH1", closing_qty=50, label_no="LB1 ")
    stk(wh, 7003, stock="WH1", closing_qty=3, unit_id=None)
    stk(wh, 7004, stock="WH1", material_code="M2", material_id="42", material_desc="Vat tu 2", unit_id="Pcs",
        closing_qty=2, label_no="")
    stk(wh, 7005, stock="WH1", material_code="M2", material_id="42", material_desc="Vat tu 2", unit_id=" PCS ",
        closing_qty=4, label_no=None)
    stk(wh, 7006, stock="WH1", month="2026-07", closing_qty=7, label_no="LB1")
    stk(wh, 7007, stock="WH2", closing_qty=1, i_state="HIDDEN")
    stk(wh, 7008, stock="WH1", month="2026-05", closing_qty=100)
    # Line: 7100 + 7101 trung Y HET (raw DJVN that co 28 nhom) -> cong ca hai, dem vao stock_dup;
    # 7102 don vi rong, M1 tren line chi co EA -> lay EA, unit_filled; ton am -> chi log;
    # M4 co EA (08) va KG (07), khong co don vi danh muc -> 7105 rong KHONG doan, giu '';
    # M5 chi co dong rong nhung danh muc ghi 'Kg ' (B03y) -> 7106 lay KG tu danh muc;
    # 7107 don vi la 'BA' -> giu nguyen, chi dem
    stk(ln, 7100, line="L01", production_line="PL1", closing_qty=20)
    stk(ln, 7101, line="L01", production_line="PL1", closing_qty=20)
    stk(ln, 7102, line="L02", unit_id="", closing_qty=-2)
    stk(ln, 7103, line="L01", material_code="M4", unit_id="EA", closing_qty=1)
    stk(ln, 7104, line="L01", material_code="M4", unit_id="kg", month="2026-07", closing_qty=2)
    stk(ln, 7105, line="L01", material_code="M4", unit_id=" ", closing_qty=3)
    stk(ln, 7106, line="L03", material_code="M5", unit_id=None, closing_qty=4)
    stk(ln, 7107, line="L01", material_code="M6", unit_id="Ba", closing_qty=5)
    # Gia cong: moi (thang, vat tu, NCC, NCC san xuat, lo, don vi) chi giu dong ghi SAU CUNG.
    #  7200 (1.5, ghi 31/08) va 7198 (9, ghi 01/09, id NHO hon) cung khoa -> giu 7198 (theo gio ghi, khong theo id);
    #  7201 khac lo, 'kg ' -> giu, cung nhom KG voi 7198; 7203 cung khoa voi 7200 nhung thang 07 -> giu
    stk(sp, 7200, supplier="PT60", unit_id="KG", lot_no="LOTA", closing_qty=1.5, i_dte_log_i="2026-08-31 10:00")
    stk(sp, 7198, supplier="PT60", unit_id=" KG", lot_no="LOTA ", closing_qty=9, i_dte_log_i="2026-09-01 08:00")
    stk(sp, 7201, supplier="PT60", unit_id="kg ", lot_no="LOTB", closing_qty=2.25)
    stk(sp, 7203, supplier="PT60", unit_id="KG", lot_no="LOTA", month="2026-07", closing_qty=4,
        i_dte_log_i="2026-08-31 10:00")
    # Bao tri chot toi 2026-07 (cu hon kho) -> is_latest cua bao tri van la 2026-07. B09c2b2: material_id 99 khong co
    # trong danh muc -> ma 'id:99' (khong lay chuoi 'M3' cua bang chot)
    stk(mt, 7300, stock="MT1", month="2026-07", material_code="M3", material_id="99", closing_qty=4)
    stk(mt, 7301, stock="MT1", month="2026-06", material_code="M3", material_id="99", closing_qty=0)
    # Ton theo nhan (B03e3). Ke hoach nhap 800 -> M5 (don vi danh muc 'Kg ' -> KG), ke hoach xuat 810 -> M1.
    # Dong nhap/xuat o day cung vao fact_stock_move (co bang con -> move_type) nen --check van sach.
    ins("t_md_bin", i_bin_id=1, i_code="B1", i_name="Bin 1", i_state="RUNNING")
    ins("t_md_good_receipt_plan", i_gr_plan_id=800, gr_no="GR800", plan_date="2026-09-01", plan_qty=20,
        gr_type="D020001", material_id=43, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=800, pur_order_no="PUR800")
    ins("t_md_good_issue_plan", i_gi_plan_id=810, gi_no="GI810", plan_date="2026-09-01", plan_qty=5,
        gi_type="D020005", material_id=40, i_state="RUNNING")
    ins("t_md_production_gi_plan", i_gi_plan_id=810, line_id=1, i_prod_order_id=500)
    ins("t_good_receipt_result", gr_result_id=8000, i_gr_plan_id=800, label_id=9001, label_no="LB9001", bin_id=1,
        i_good_receipt_qty=10, i_good_receipt_date="2026-09-01", i_state="RUNNING")
    # nhan 9003 khong co ke hoach nhap: vat tu lay tu lan xuat DAU TIEN (8100); 8101 xuat sau, van M1
    ins("t_good_issue_result", gi_result_id=8100, i_gi_plan_id=810, label_id=9003, label_no="LBX3", bin_id=1,
        gi_qty=2, i_good_issue_date="2026-09-10", i_state="RUNNING")
    ins("t_good_issue_result", gi_result_id=8101, i_gi_plan_id=810, label_id=9003, label_no="LBX3b", bin_id=1,
        gi_qty=1, i_good_issue_date="2026-09-11", i_state="RUNNING")

    def smv(sid, **kw):
        base = dict(stock_movement_id=sid, label_id=sid, i_gr_plan_id=800, bin_id=1, stock_status="D025001",
                    operation_type="D026001", gr_date="2026-09-01 08:00", gr_qty=10, total_gi_qty=0, stock_qty=10,
                    gr_pic="%s_gr_pic" % SENT, last_gi_pic="%s_last_gi_pic" % SENT, i_state="RUNNING")
        base.update(kw)
        ins("t_stock_movement", **base)
    #  9000 DELETED cung nhan 9001, id nho hon -> bi loc TRUOC, khong gianh cho 9001
    smv(9000, label_id=9001, stock_qty=999, gr_qty=999, i_state="DELETED")
    #  9001: ke hoach nhap -> M5/KG, label_no tu dong nhap, bin B1
    smv(9001)
    #  9006 cung nhan 9001, id LON hon, song -> bi khu (moi nhan mot dong ton)
    smv(9006, label_id=9001, stock_qty=50)
    #  9002 HIDDEN (van tinh), ADJUST: gr - gi = 4 nhung ton 7 -> giu 7 (so MES), chi log
    smv(9002, operation_type="D026006", gr_qty=5, total_gi_qty=1, stock_qty=7.5, i_state="HIDDEN")
    #  9003 khong ke hoach nhap, BLOCKED: vat tu M1 qua lan xuat dau tien, label_no tu dong xuat
    smv(9003, i_gr_plan_id=None, stock_status="D025002", operation_type="D026005", gr_qty=6, total_gi_qty=3,
        stock_qty=3, last_gi_date="2026-09-11 09:00")
    #  9004 khong ke hoach nhap, khong xuat -> khong ra vat tu; nhap truoc moc go-live DJVN -> co before_go_live
    smv(9004, i_gr_plan_id=None, gr_qty=4, stock_qty=4, gr_date="2026-05-15 10:00")
    #  9005 chi co dong DELETED -> khong vao kho
    smv(9005, i_state="DELETED")
    #  9007 (B03e3c): nhan tro chi tiet cua NHA MAY KHAC -> khong di duoc duong nhan, du phong ke hoach nhap 800 (M5)
    smv(9007, stock_qty=2, gr_qty=2)

    # Vat tu theo nhan (B03e3c): label_id -> t_label -> t_label_detail -> danh muc, uu tien hon ke hoach.
    def lab(lid, did, **kw):
        base = dict(label_id=lid, label_detail_id=did, label_no="TL%d" % lid, i_state="RUNNING",
                    re_print_reason="%s_re_print_reason" % SENT)
        base.update(kw)
        ins("t_label", **base)

    def det(did, mid, **kw):
        base = dict(label_detail_id=did, i_material_id=mid, i_state="RUNNING", remark="%s_remark" % SENT,
                    reason="%s_reason" % SENT)
        base.update(kw)
        ins("t_label_detail", **base)
    #  9001 -> M5 (trung ke hoach, don vi KG qua danh muc cua nhan)
    lab(9001, 9101)
    det(9101, 43)
    #  9002: nhan HIDDEN, chi tiet HIDDEN van ra vat tu; nhan noi M1 KHAC ke hoach 800 (M5) -> lay theo nhan. Truoc
    #  B09c2b6 nhan la DELETED; tu luat 04/10 nhan DELETED bi bo han dong ton (test_build_core_label_deleted_b09c2b6)
    lab(9002, 9102, i_state="HIDDEN")
    det(9102, 40, i_state="HIDDEN")
    #  9003 khong ke hoach nhap: nhan -> M2 (danh muc HIDDEN van dung). Xuat 8100/8101 theo ke hoach 810 la M1 ->
    #  fact_stock_move giu M1, --check chi dem 2 dong GI khac vat tu theo nhan
    lab(9003, 9103)
    det(9103, 42)
    #  9004: nhan khong tro chi tiet -> van thieu vat tu (khong ke hoach nhap)
    lab(9004, None)
    #  9007: nhan tro chi tiet 9107 cua FAC02 (load_raw da loc bo) — chi tiet 9107 cung id o nha may song (M1) KHONG
    #  duoc lay: noi thieu cot nha may se ra M1
    lab(9007, 9107, label_detail_factory_code="FAC02")
    det(9107, 40)
    # Nhat ky thao tac (B03f2a). start_time la UTC, i_action_date la ngay VN do MES ghi. URL / request id mang chuoi
    # canh gac (tham so / thong tin them / dia chi may tu nhan canh gac vi nam trong FORBIDDEN_COLUMNS):
    #  11000 request 23:30 UTC ngay 16 = 06:30 ngay 17 o VN -> date 2026-09-17 (start_time::date se ra 16);
    #  11001 khong gan trang, ms MES 500 nhung end - start 120 ms -> giu 500, chi dem;
    #  11002 ngay 2026-05-31 -> TMS giu, DJVN bo (moc go-live);
    #  11003 18:00 UTC ngay 31/05 = 01:00 ngay 01/06 o VN -> DJVN GIU (cat theo start_time::date se mat);
    #  11004 MES ghi ngay 18 nhung start_time + 7 gio la ngay 17 (TMS that 25 dong) -> giu ngay MES, chi dem.
    ua = lambda uid, **kw: ins("t_user_action_log", i_user_action_log_id="00000000-0000-0000-0000-%012d" % uid,  # noqa: E731
                               **dict(dict(i_action_date="2026-09-17", i_start_time_request="2026-09-17 02:00",
                                           i_end_time_request="2026-09-17 02:00:00.120", i_time_request=120,
                                           i_user_id="nv1@dongjin.test", i_page_id="PG1", i_group_page_id="GP1",
                                           i_widget_id="WG1", i_method="GET", i_action_type="SEARCH",
                                           i_url="%s_i_url" % SENT, i_request_id="%s_i_request_id" % SENT,
                                           i_popup_id="PP1", i_table_id="TB1"), **kw))
    ua(11000, i_start_time_request="2026-09-16 23:30", i_end_time_request="2026-09-16 23:30:00.120")
    ua(11001, i_page_id=None, i_time_request=500, i_method="POST", i_action_type="CREATE")
    ua(11002, i_action_date="2026-05-31", i_start_time_request="2026-05-31 03:00",
       i_end_time_request="2026-05-31 03:00:00.120")
    ua(11003, i_action_date="2026-06-01", i_start_time_request="2026-05-31 18:00",
       i_end_time_request="2026-05-31 18:00:00.120")
    ua(11004, i_action_date="2026-09-18", i_user_id="nv2@dongjin.test")
    # Bao tri dinh ky (B03f2b). BAY NOI THANG: bang noi 30 tro MAY 31, bang noi 31 tro MAY 30 — id bang noi trung so id
    # may (nhu raw that: noi maintenance_equipment_id = i_equipment_id_id ra 100 dong deu sai may).
    #  lich 50 RUNNING (noi dung co SDT/email -> bi che), lich 51 DELETED van dung (khong loc trang thai);
    #  bang noi 31 DELETED van dung (TMS that 242 phieu tro bang noi DELETED); bang noi 33 tro may 999 khong co.
    ins("t_pm_schedule", pm_schedule_id=50, plan_id="PLAN50", pm_type="D037001", pm_cycle="D038004",
        pm_content="goi 0912345678 hoac a@b.com", notice_pic="%s_notice_pic" % SENT, i_state="RUNNING")
    ins("t_pm_schedule", pm_schedule_id=51, plan_id="PLAN51", pm_type="D037003", pm_content=None, i_state="DELETED")
    ins("t_maintenance_equipment", maintenance_equipment_id=30, equipment_id=31, pm_schedule_id=50, i_state="RUNNING")
    ins("t_maintenance_equipment", maintenance_equipment_id=31, equipment_id=30, pm_schedule_id=51, i_state="DELETED")
    ins("t_maintenance_equipment", maintenance_equipment_id=33, equipment_id=999, pm_schedule_id=50, i_state="RUNNING")
    pm = lambda pid, **kw: ins("t_pm_result", pm_result_id=pid,  # noqa: E731
                               **dict(dict(pm_no="PM%d" % pid, maintenance_equipment_id=30, actual_pm_date="2026-09-10",
                                           pm_plan_date="2026-09-10", app_status="D018001", i_state="RUNNING",
                                           attached_file_pks="%s_attached_file_pks" % SENT,
                                           attached_file_pks_after="%s_attached_file_pks_after" % SENT,
                                           attached_document_pks="%s_attached_document_pks" % SENT), **kw))
    #  12000 lam xong (i_pm_result true, APPROVED) -> may 31 qua bang noi (noi thang se ra may 30)
    pm(12000, pm_no="PM0001", i_pm_result=True, app_status="D018003", i_maintenance_request_id=7)
    #  12001 chua lam (actual NULL), plan 'Invalid Date' (TMS that id 520/525) -> plan_date NULL, khong ROLLBACK
    pm(12001, maintenance_equipment_id=31, actual_pm_date=None, pm_plan_date="Invalid Date")
    #  12002 + 12008 giong het, ngay 2028 (sau anh chup) -> is_future, pm_no trung giong het (TMS that 25 nhom)
    pm(12002, pm_no="PM0002", actual_pm_date="2028-01-05", pm_plan_date="2028-01-05")
    pm(12008, pm_no="PM0002", actual_pm_date="2028-01-05", pm_plan_date="2028-01-05")
    #  12003 truoc moc go-live DJVN -> TMS giu, DJVN bo
    pm(12003, actual_pm_date="2026-05-20", pm_plan_date="2026-05-20")
    #  12004 DELETED
    pm(12004, i_state="DELETED")
    #  12005 tro bang noi cua nha may khac (DJVN that: id 390 tro FAC01) -> mo coi, equipment NULL, van o lai
    pm(12005, maintenance_equipment_id=178, equipment_factory_code="FAC02", actual_pm_date="2026-09-12",
       pm_plan_date="2026-09-12")
    #  12006 bang noi tro may khong co trong danh muc; actual chuoi rong -> date NULL
    pm(12006, maintenance_equipment_id=33, actual_pm_date="", pm_plan_date="2026-09-13")
    #  12007 HIDDEN (van tinh), trung pm_no voi 12000 nhung khac noi dung
    pm(12007, pm_no="PM0001", actual_pm_date="2026-09-11", pm_plan_date="2026-09-11", i_state="HIDDEN")
    #  12009 plan dung dang nhung ngay khong ton tai -> plan_date NULL, lan dung KHONG ROLLBACK (reviewer B03f2b-1)
    pm(12009, actual_pm_date="2026-09-14", pm_plan_date="2026-02-30")
    # Vat tu / NCC cua lan kiem (B03f2b-2). Ke hoach 6900 nhap MUA (vat tu 40, NCC 60), 6901 nhap SAN XUAT (vat tu 43,
    # don vi KG qua danh muc, khong NCC). 6000 + 6003 + 6001 (DELETED) theo 6900, 6002 theo 6901. 6000 CO THEM dong
    # nhan (nhan 9003 -> M2): co ke hoach thi vat tu theo ke hoach.
    ins("t_md_good_receipt_plan", i_gr_plan_id=6900, gr_no="GR6900", gr_type="D020001", material_id=40,
        remark="%s_gr_remark" % SENT, teco_remark="%s_teco_remark" % SENT, i_state="RUNNING")
    ins("t_md_purchase_gr_plan", i_gr_plan_id=6900, supplier_id=60, pur_order_no="PUR6900")
    ins("t_md_good_receipt_plan", i_gr_plan_id=6901, gr_no="GR6901", gr_type="D020003", material_id=43, i_state="RUNNING")
    ins("t_md_production_gr_plan", i_gr_plan_id=6901, line_id=1)
    for iid, gid in ((6000, 6900), (6001, 6900), (6002, 6901), (6003, 6900)):
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid,
            attached_file_pks="%s_attached_file_pks" % SENT)
    ins("t_inspection_gr_label_result", inspection_id=6000, gr_plan_inspection_id=6000, label_id=9003)
    ins("t_inspection_gr_label_result", inspection_id=6004, gr_plan_inspection_id=6000, label_id=6950)
    lab(6950, 6951)
    det(6951, 41, i_supplier_id=61)
    # BAY t_md_gr_planning (khong dung): id trung so ke hoach 6900 / 6901, tro vat tu 42 (M2) va NCC 61
    ins("t_md_gr_planning", i_gr_planning_id=6900, i_gr_plan_id=6901, material_id=42, supplier_id=61, i_state="RUNNING")
    ins("t_md_gr_planning", i_gr_planning_id=6901, i_gr_plan_id=6900, material_id=42, supplier_id=61, i_state="RUNNING")
    # Nguoi truc (B27c). i_line_code la MA NHA MAY (nhu raw that). Ma nguoi / cong viec mang chuoi canh gac.
    #  13000 + 13001: nguoi 501 hai ca 12h cung line 1 ngay 17 -> dem 1 nguoi, 2 dong; 13002 nguoi 502 -> line 1 ngay 17
    #  co 2 nguoi / 3 dong; 13003 nguoi 501 CUNG NGAY o line 3 -> line 3 cung dem nguoi do; 13004 DELETED; 13005 truoc
    #  moc go-live -> TMS giu, DJVN bo; 13006 line 3 ngay 18. Line 2 (co luot quet 1002) khong co nguoi truc.
    wf = lambda wid, **kw: ins("t_md_daily_workforce_info", i_daily_workforce_info_id=wid,  # noqa: E731
                               **dict(dict(i_work_date="2026-09-17", i_line_id=1, i_line_code=fac, i_shift="D001004",
                                           i_hr_employee_id=501, i_employee_info_code="%s_ma_nguoi" % SENT,
                                           i_job="%s_i_job" % SENT, process_id=10, i_state="RUNNING"), **kw))
    wf(13000)
    wf(13001, i_shift="D001005")
    wf(13002, i_hr_employee_id=502)
    wf(13003, i_line_id=3)
    wf(13004, i_hr_employee_id=503, i_state="DELETED")
    wf(13005, i_hr_employee_id=503, i_work_date="2026-05-31")
    wf(13006, i_hr_employee_id=504, i_line_id=3, i_work_date="2026-09-18", i_state="HIDDEN")
    # Khieu nai (B03o). Cot cam (tep dinh kem, nguoi lap, nguoi ghi) mang chuoi canh gac. 14000 iqc song, 14001 iqc
    # DELETED, 14002 pqc (ngay sau moc), 14003 market ngay khieu nai truoc moc -> DJVN van GIU (co true), TMS co false
    ins("t_common_code", i_code="D065006", i_group_id="D065000", i_group_name="g", i_code_name="C2", i_state="RUNNING")
    cl = {"attached_file_pks": "%s_attached_file_pks" % SENT, "i_usr_log_i": "%s_i_usr_log_i" % SENT,
          "i_usr_log_u": "%s_i_usr_log_u" % SENT, "user_factory_code": "%s_user_factory_code" % SENT,
          "user_id": 777, "is_send_email": True, "i_state": "RUNNING"}
    ins("t_iqc_defect_report", iqc_defect_report_id=14000, open_claim_date="2026-09-10", ng_qty=2, material_id=40,
        iqc_defect_ng_attached_file_pks="%s_iqc_ng" % SENT, iqc_defect_ok_attached_file_pks="%s_iqc_ok" % SENT, **cl)
    ins("t_iqc_defect_report", iqc_defect_report_id=14001, open_claim_date="2026-09-10",
        **dict(cl, i_state="DELETED"))
    ins("t_pqc_defect", i_pqc_defect_id=14002, i_defect_date="2026-09-11", i_defect_qty=3,
        attached_file_ok_pks="%s_ok" % SENT, attached_file_not_good_pks="%s_ng" % SENT, **cl)
    ins("t_market_defect", market_defect_id=14003, open_claim_date="2026-03-15", ng_qty=1, category="D065006",
        root_cause="goi 0912345678", **cl)


def seed_b40g(db, fac):
    """B40g: lan kiem dau NG va ket qua cuoi. Goi SAU seed() (can vat tu 40, NCC 60, bin 1). Tach khoi seed() vi ~20
    bo dung chung seed() dem dung so lan kiem / canh ncc_kiem_nhap — them dong vao do la doi so cua ca 20 bo.
    MES sua de len dung mot dong: inspection_time / qc_result la trang thai cuoi, i_dte_log_i la luc tao (lan dau).
    Moi lan kiem mot ke hoach nhap mua rieng (vat tu 40, NCC 60):
      6100 SORTING duyet, PASS, 100 -> sorted 70; tao 16/09 20:00 UTC (17/09 VN), kiem cuoi 18/09 -> ngay khac nhau;
           GR 70 + GR 30 DELETED -> khong vuot
      6101 SPECIAL duyet, PASS dac cach (khong sorted)   6102 RETURN duyet, FAIL
      6103 SORTING dang duyet (IN-APPROVAL), PLANNED     6106 SORTING duyet, FAIL chua nhap sorted -> cho
      6104 SORTING duyet, PASS 119 -> sorted 118, GR 100 + 19 = 119 > 118 -> WARNING (nhu TMS 348)
      6105 SORTING bi tu choi (REJECTED) ma van PASS, sorted 120 > qty 100 -> hao hut am; B40g3 (luat 30/09) xep
           pass_sau_sorting, khong con tu_choi_duyet
    DJVN them (moc go-live 01/06): 6107 kiem cuoi 02/06 nhung tao 30/05 -> giu, first_date truoc moc; 6108 kiem 20/05
    (cat) nhung i_dte_log_i 05/06 -> bi cat du first_date sau moc. Hai dong chi de dem, khong doi moc."""
    ins = lambda t, **kw: insert(db, t, fac, **kw)  # noqa: E731

    def lot(iid, gid, action, app, qc, sorted_qty=None, qty=100, ts="2026-09-17 03:00", first="2026-09-17 01:00"):
        ins("t_md_good_receipt_plan", i_gr_plan_id=gid, gr_no="GR%d" % gid, gr_type="D020001", material_id=40,
            i_state="RUNNING")
        ins("t_md_purchase_gr_plan", i_gr_plan_id=gid, supplier_id=60, pur_order_no="PUR%d" % gid)
        ins("t_inspection_gr_result", inspection_id=iid, inspection_time=ts, i_dte_log_i=first, qty=qty, sample_qty=5,
            ng_qty=1, qc_result=qc, i_state="RUNNING")
        ins("t_inspection_gr_plan_result", inspection_id=iid, i_gr_plan_id=gid, action=action, app_status=app,
            sorted_qty=sorted_qty)

    def gr(rid, gid, q, **kw):
        ins("t_good_receipt_result", **dict(dict(gr_result_id=rid, i_gr_plan_id=gid, label_id=rid, label_no="LB%d" % rid,
                                                 bin_id=1, i_good_receipt_qty=q, i_good_receipt_date="2026-09-18",
                                                 i_state="RUNNING"), **kw))
    lot(6100, 6910, "D047001", "D018003", "D024002", 70, ts="2026-09-18 02:00", first="2026-09-16 20:00")
    gr(8100, 6910, 70)
    gr(8101, 6910, 30, i_state="DELETED")
    lot(6101, 6912, "D047003", "D018003", "D024002")
    lot(6102, 6913, "D047002", "D018003", "D024003")
    lot(6103, 6914, "D047001", "D018002", "D024001")
    lot(6104, 6911, "D047001", "D018003", "D024002", 118, qty=119)
    gr(8102, 6911, 100)
    gr(8103, 6911, 19)
    lot(6105, 6915, "D047001", "D018004", "D024002", 120)
    lot(6106, 6916, "D047001", "D018003", "D024003")
    if fac == "DJVN1":
        lot(6107, 6917, None, None, "D024002", ts="2026-06-02 03:00", first="2026-05-30 03:00")
        lot(6108, 6918, None, None, "D024002", ts="2026-05-20 03:00", first="2026-06-05 03:00")


def snapshot(db):
    out = {}
    for t in bc.ALL_TABLES:
        out[t] = lr.psql("SELECT md5(coalesce(string_agg(row_to_json(t)::text, '|' ORDER BY row_to_json(t)::text), ''))"
                         " FROM mes_core.%s t" % t, db)[0]
    return out


def schemas(db):
    return set(lr.psql("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'mes_core%'", db))


def server_secs(q, expr):
    """([ket qua expr], giay do TREN MAY CHU Postgres). B20c: do tu phia test (time.time quanh q) gom ca khoi dong
    `docker exec psql` — khi tang 1 chay ~25 bo song song phan nay moi len vai giay, khong lien quan backtracking.
    CTE MATERIALIZED tinh xong expr truoc khi clock_timestamp() cua dong ngoai duoc doc."""
    rows = q("WITH r AS MATERIALIZED (SELECT (%s) AS v) SELECT v || '|' || extract(epoch FROM clock_timestamp() "
             "- statement_timestamp())::text FROM r" % expr)
    v, secs = rows[0].rsplit("|", 1)
    return [v], float(secs)


# B20c: cac ca khoa/het gio duoi day tung phu thuoc thoi gian tuyet doi (phien doc giu khoa 6-12 s, --check phai
# xong < 15 s, ...). Khi tang 1 chay song song tren 113 (bo nay 950-1.200 s thay vi ~5 phut) lan dung truoc
# buoc swap co the mat hon 10 s -> phien doc da nha khoa, swap thanh cong -> SAI hang loat. Nay phien giu khoa
# giu HOLD_SECS (dai hon moi nguong) va duoc giet chu dong ngay sau phep do; nguong "khong treo" = NO_HANG_SECS:
# du rong cho may ban, van nho hon ro thoi gian ma lan dung/--check se phai cho neu khong co lock_timeout /
# DW_BUILD_TIMEOUT (HOLD_SECS, lock_timeout 600 s, CHECK_STATEMENT_TIMEOUT 120 s).
HOLD_SECS = 300
NO_HANG_SECS = 90
