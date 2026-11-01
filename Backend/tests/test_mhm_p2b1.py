"""MHM-P2b1 — KG them cay ngoai to chuc (Kho stock->zone->bin, Ca work_form->shift_info [detail_time KHONG vao KG:
gio nghi la thuoc tinh cua ca, chu SP chot Q3=b 24/10], Thiet bi
equipment_group->equipment_code->may, material_group->vat tu) SINH tu A (luoc_do_mes.json) + B (mo_hinh_mien.yaml).

  1. ORACLE DOC LAP (P1): FK doc thang tu DDL hai backup 23/10 (`pg_restore -s`, khong qua A, khong qua build_core) +
     danh sach canh cay KG KY VONG ghi tay. Moi hang KG_TREE ngoai cay to chuc phai la mot FK that (bang con, (cot fk,
     cot nha may cha), bang cha, cot id cha) o CA HAI nha may; tap canh KG (cha, con) == KY_VONG.
  2. B khai lai canh / cot sai -> MoHinhMienLoi; A doi cot -> hang KG_TREE doi theo (khong co cot go tay).
  3. DU LIEU THAT: backup TMS + DJVN 23/10 (mot pg_restore -a nhieu -t) vao container sun_test_* tu don. build_db +
     check_db == [] tung nha may; dem nut theo trang thai va canh theo cap bang SQL doc lap tren raw; khong canh mo coi;
     moi canh cay moi la hai dong CUNG nha may cua DB; ca that (vd work_form DJVN1 nam trong DB TMS khong thanh nut);
     mot truy van kho truc tiep tren cay moi.
  4. Dot bien du lieu "nha may con": chep mot dong zone THAT, doi cot nha may sang nha may kia -> khong nut / canh moi.

Bo NANG (~4-6 phut): hai lan nap + build that. Thieu backup / pg_restore / docker -> BO QUA co in ly do (exit 0).
"""
import copy
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
REPO = os.path.dirname(BACKEND)
sys.path.insert(0, BACKEND)
sys.path.insert(0, HERE)
from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from app.dw import load_raw as lr  # noqa: E402
from app.dw import mo_hinh_mien as mhm  # noqa: E402
import _fact_base as fb  # noqa: E402

fails = 0
total = 0


def check(name, cond, chi_tiet=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, chi_tiet)


BACKUP = os.path.join(REPO, "_data", "backups", "%s_backup_2026-10-23_2200.sql")
if not os.path.isdir(os.path.join(REPO, "_data", "backups")):
    BACKUP = os.path.join("/home/sun_agent/sun/_data/backups", "%s_backup_2026-10-23_2200.sql")
NHA_MAY = {"TMS": "FAC01", "DJVN": "DJVN1"}
DB_NM = {"TMS": fb.DB, "DJVN": "raw_djvn_20261023"}

# ---------------------------------------------------------------------------------------------------- KY VONG GHI TAY
# Cay to chuc (8 canh, dong bang tu P1) + cay moi P2b1. Ten = ten bang A bo t_md_. Doi B ma khong doi dong nay -> do.
TO_CHUC = {("factory", "plant"), ("plant", "team"), ("team", "group"), ("group", "part"), ("part", "line"),
           ("line", "process"), ("process", "work_station"), ("work_station", "equipment_id")}
KHO = {("stock", "zone"), ("zone", "bin")}
CA = {("work_form", "shift_info")}   # chu SP chot Q3=b 24/10: detail_time khong la cap cua cay Ca
THIET_BI = {("equipment_group", "equipment_code"), ("equipment_code", "equipment_id"),
            ("material_group", "material_master")}
KY_VONG = TO_CHUC | KHO | CA | THIET_BI
MOI = KHO | CA | THIET_BI
REL = {**{e: "chua" for e in KHO | CA}, **{e: "phan_loai" for e in THIET_BI}}
# loai KG (ten trong kg_node) cua tung loai A co nut SINH o cay moi (dem nut theo raw)
LOAI_KG = {"stock": "stock", "zone": "zone", "bin": "bin", "work_form": "work_form", "shift_info": "shift_info",
           "equipment_group": "equipment_group", "equipment_code": "equipment_class",
           "material_group": "material_group"}
# + loai cu (nut khai tay, khong dem lai o day): may doc dim_equipment (P10), vat tu
TEN_KG = dict(LOAI_KG, equipment_id="equipment", material_master="material")

B = mhm.nap_b()


def _cap(e):
    return (e["cha"], e["con"])


# ====================================================================================================== 1. ORACLE FK
def fk_ddl(nm):
    """{(bang con, (cot fk, cot nha may), bang cha, (cot id cha, cot nha may cha))} doc tu DDL backup."""
    p = subprocess.run(["pg_restore", "-s", "-f", "-", BACKUP % nm], capture_output=True, text=True)
    if p.returncode:
        return None
    kq = set()
    for c, cols, p_, pc in re.findall(r"ALTER TABLE ONLY public\.(\w+)\s+ADD CONSTRAINT \S+ FOREIGN KEY \(([^)]*)\) "
                                      r"REFERENCES public\.(\w+)\(([^)]*)\)", p.stdout):
        kq.add((c, tuple(x.strip() for x in cols.split(",")), p_, tuple(x.strip() for x in pc.split(","))))
    return kq


co_backup = all(os.path.exists(BACKUP % nm) for nm in NHA_MAY) and shutil.which("pg_restore")
du_lieu_that_bo_qua = not co_backup
if not co_backup:
    print("BO QUA phan oracle/du lieu that: thieu backup 23/10 hoac pg_restore (%s)" % (BACKUP % "*"))
FK = {nm: fk_ddl(nm) for nm in NHA_MAY} if co_backup else {}

check("tap canh cay KG (canh_kg) == ky vong ghi tay", {_cap(e) for e in mhm.canh_kg(B)} == KY_VONG,
      ({_cap(e) for e in mhm.canh_kg(B)} ^ KY_VONG))
check("cay to chuc khong doi (8 canh, chua)", {_cap(e) for e in mhm.canh_to_chuc(B)} == TO_CHUC)
check("so hang KG_TREE == so canh ky vong", len(bc.KG_TREE) == len(KY_VONG), len(bc.KG_TREE))
_moi = [r for r in bc.KG_TREE if (r[5], r[0]) not in mhm.sinh_kg_to_chuc(B)]
check("hang cay moi == ky vong tru to chuc", len(_moi) == len(KY_VONG - TO_CHUC), len(_moi))
for nm, fk in FK.items():
    check("%s doc duoc FK tu DDL" % nm, fk and len(fk) > 50, len(fk or ()))
    for c_t, c_tab, c_id, c_fk, c_pfc, p_t, p_tab, p_id in _moi:
        k = (c_tab, (c_fk, c_pfc), p_tab, (p_id, "i_factory_code"))
        check("%s FK that %s.(%s,%s) -> %s.%s" % (nm, c_tab, c_fk, c_pfc, p_tab, p_id), k in (fk or ()))
        check("%s nut cay moi %s co cot nha may i_factory_code" % (nm, p_t), bc.KG_TREE_NHA_MAY[p_t] == "i_factory_code"
              and bc.KG_TREE_NHA_MAY[c_t] == "i_factory_code")
    # FK cay moi trong DDL ma KHONG o ky vong: chi in (vd line->stock, material_master->stock la tham chieu, Q4=a)
    _kv = {("t_md_" + p, "t_md_" + c) for p, c in KY_VONG}
    _bang = {"t_md_" + x for e in KY_VONG - TO_CHUC for x in e}
    for c, _cols, p, _pc in sorted(fk or ()):
        if (p in _bang or c in _bang) and (p, c) not in _kv and p != c and c.startswith("t_md_") and \
                p.startswith("t_md_") and p != "t_md_factory":
            print("INFO %s FK ngoai cay KG: %s -> %s" % (nm, c, p))

# rel cua canh cay moi = vai tro trong B
for (p, c), rel in bc.KG_TREE_RELS.items():
    k = {(TEN_KG[a], TEN_KG[b]): (a, b) for a, b in MOI}.get((p, c))
    if k:
        check("rel %s>%s == %s" % (p, c, REL[k]), rel == REL[k], rel)
check("rel cay moi du (%d)" % len(MOI), len({k for k in bc.KG_TREE_RELS} & {(TEN_KG[a], TEN_KG[b]) for a, b in MOI})
      == len(MOI))
# MHM-B1-LOC: moi canh cay (cay moi VA cay to chuc) deu loc nha may trong SQL canh cay KG.
check("moi canh cay deu loc nha may (cay moi va cay to chuc)",
      len([c for c in bc._kg_cay_canh_sql().split("    UNION ALL\n") if c.strip()]) == len(bc.KG_TREE) and
      all("WHERE c.%s = :'factory' AND p.%s = :'factory'" % (bc.KG_TREE_NHA_MAY[c_t], bc.KG_TREE_NHA_MAY[p_t]) in c
          for (c_t, _ct, _ci, _cp, _pf, p_t, _pt, _pi), c in
          zip(bc.KG_TREE, [c for c in bc._kg_cay_canh_sql().split("    UNION ALL\n") if c.strip()])))
check("walk bo dung rel phan_loai (sinh tu B di_walk false)", bc.KG_WALK_BO_REL == ("phan_loai",), bc.KG_WALK_BO_REL)

# ==================================================================================== 2. B khai lai / A doi cot
tmp = tempfile.mkdtemp(prefix="sun_test_mhm_p2b1_")
B0 = yaml.safe_load(open(mhm.DUONG_B, encoding="utf-8"))
A0 = json.load(open(mhm.DUONG_A, encoding="utf-8"))


def nap(sua_b=None, sua_a=None):
    b, a = copy.deepcopy(B0), copy.deepcopy(A0)
    if sua_b:
        sua_b(b)
    if sua_a:
        sua_a(a)
    jb, ja = os.path.join(tmp, "b.yaml"), os.path.join(tmp, "a.json")
    with open(jb, "w", encoding="utf-8") as f:
        yaml.safe_dump(b, f, allow_unicode=True)
    with open(ja, "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False)
    return mhm.nap_b(jb, ja)


def phai_loi(ten, sua_b=None, sua_a=None, tu_khoa=None):
    try:
        nap(sua_b, sua_a)
    except mhm.MoHinhMienLoi as e:
        check("%s: thong bao chua %r" % (ten, tu_khoa), tu_khoa is None or tu_khoa in str(e), str(e)[:300])
        return
    except Exception as e:  # noqa: BLE001
        check("%s: phai MoHinhMienLoi, gap %s" % (ten, type(e).__name__), False, str(e)[:200])
        return
    check("%s: phai MoHinhMienLoi, nap duoc" % ten, False)


check("B + A that nap duoc qua duong tam", bool(nap()))
phai_loi("B khai lai stock>zone o phan_loai (mot canh hai vai tro)",
         lambda b: b["vai_tro_canh"]["phan_loai"].append({"cha": "stock", "con": "zone"}))
phai_loi("B khai lai zone>bin o tham_chieu", lambda b: b["vai_tro_canh"]["tham_chieu"].append({"cha": "zone", "con": "bin"}))
phai_loi("B khai cot ten work_form khong co trong A",
         lambda b: b["kg"]["cot_nut"]["work_form"].update(ten="work_form_ten_khong_co"), tu_khoa="work_form_ten_khong_co")
phai_loi("B khai cot ma bin khong co trong A",
         lambda b: b["kg"]["cot_nut"].update(bin={"ma": "i_bin_code_khong_co"}), tu_khoa="i_bin_code_khong_co")
phai_loi("B khai canh chua khong co trong A (bin -> stock nguoc chieu)",
         lambda b: b["vai_tro_canh"]["chua"].append({"cha": "bin", "con": "stock"}))
phai_loi("B kg.cot_nut cho loai khong o cay KG", lambda b: b["kg"]["cot_nut"].update(process={"ten": "i_name"}))


def doi_cot_zone(a):
    for d in a["nha_may"].values():
        for e in d["canh"]:
            if e["cha"] == "t_md_stock" and e["con"] == "t_md_zone":
                e["cot"] = ["i_stock_id_moi"]
        d["loai_cap"]["t_md_zone"]["cot"].append("i_stock_id_moi")


b2 = nap(sua_a=doi_cot_zone)
_row = [r for r in mhm.sinh_kg_tree(b2, mhm.sinh_node_source(b2, bc.KG_NODE_KHAI)) if r[0] == "zone"]
check("A doi cot fk stock>zone -> hang KG_TREE zone doi theo (khong go tay)",
      len(_row) == 1 and _row[0][3] == "i_stock_id_moi", _row)
_row0 = [r for r in bc.KG_TREE if r[0] == "zone"]
check("ban goc: hang zone dung cot A that i_stock_id", len(_row0) == 1 and _row0[0][3] == "i_stock_id", _row0)

# ======================================================================================== 3. DU LIEU THAT (docker)
BANG = ["t_md_factory", "t_md_plant", "t_md_team", "t_md_group", "t_md_part", "t_md_line", "t_md_process",
        "t_md_work_station", "t_md_equipment_id", "t_md_stock", "t_md_zone", "t_md_bin", "t_md_work_form",
        "t_md_shift_info", "t_md_detail_time", "t_md_equipment_group", "t_md_equipment_code",
        "t_md_material_group", "t_md_material_master"]


def q(sql, db):
    return lr.psql(sql, db)


def q1(sql, db):
    r = q(sql, db)
    return r[0] if r else None


def kiem_nha_may(nm, db, fac, nhan=None):
    e = bc.check_db(db, fac)
    nhan = nhan or nm   # nm: khoa FK (TMS / DJVN); nhan: in ra
    check("%s check_db sach" % nhan, e == [], [x[:200] for x in e][:5])
    # nut cay moi theo trang thai: oracle = dem dong raw cua nha may DB (SQL doc lap, ten bang/cot ghi tay)
    for loai, t in LOAI_KG.items():
        raw = dict(x.split("|") for x in q("SELECT i_state, count(*) FROM public.t_md_%s WHERE i_factory_code = '%s' "
                                            "GROUP BY 1" % (loai, fac), db))
        kg = dict(x.split("|") for x in q("SELECT coalesce(state, '-'), count(*) FROM mes_core.kg_node WHERE "
                                           "node_type = '%s' GROUP BY 1" % t, db))
        check("%s nut %s theo trang thai == raw nha may %s" % (nhan, t, fac), raw == kg and raw, (raw, kg))
        khac = q1("SELECT count(*) FROM public.t_md_%s WHERE i_factory_code <> '%s'" % (loai, fac), db)
        if int(khac):
            print("INFO %s: %s dong %s cua nha may khac trong DB -> khong la nut" % (nhan, khac, loai))
    # canh cay moi theo cap: oracle = con co cha (id, nha may) ton tai, CA HAI dong cung nha may DB
    for p, c in sorted(MOI):
        fk = [x for x in FK[nm] if x[0] == "t_md_" + c and x[2] == "t_md_" + p][0]
        (cfk, cpf), (pid, ppf) = fk[1], fk[3]
        raw = int(q1("SELECT count(*) FROM public.t_md_%s x JOIN public.t_md_%s y ON y.%s = x.%s AND y.%s = x.%s "
                     "WHERE x.i_factory_code = '%s' AND y.%s = '%s'" % (c, p, pid, cfk, ppf, cpf, fac, ppf, fac), db))
        kg = int(q1("SELECT count(*) FROM mes_core.kg_edge WHERE src_type = '%s' AND rel = '%s' AND dst_type = '%s'"
                    % (TEN_KG[p], REL[(p, c)], TEN_KG[c]), db))
        check("%s canh %s>%s == raw cung nha may (%d)" % (nhan, p, c, raw), kg == raw and raw > 0, kg)
        lech = int(q1("SELECT count(*) FROM public.t_md_%s x JOIN public.t_md_%s y ON y.%s = x.%s AND y.%s = x.%s "
                      "WHERE x.i_factory_code <> y.%s" % (c, p, pid, cfk, ppf, cpf, ppf), db))
        if lech:
            print("INFO %s: %d dong %s tro cha %s khac nha may -> khong canh" % (nhan, lech, c, p))
    mo_coi = q1("SELECT count(*) FROM mes_core.kg_edge e WHERE NOT EXISTS (SELECT 1 FROM mes_core.kg_node n WHERE "
                "n.node_type = e.src_type AND n.node_id = e.src_id) OR NOT EXISTS (SELECT 1 FROM mes_core.kg_node n "
                "WHERE n.node_type = e.dst_type AND n.node_id = e.dst_id)", db)
    check("%s khong canh mo coi" % nhan, mo_coi == "0", mo_coi)
    # Q3=b (chu SP chot 24/10): detail_time co dong raw nhung KHONG la nut / canh KG
    n_dt = int(q1("SELECT count(*) FROM public.t_md_detail_time WHERE i_factory_code = '%s'" % fac, db))
    dt_kg = q1("SELECT (SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'detail_time') + (SELECT count(*) FROM "
               "mes_core.kg_edge WHERE 'detail_time' IN (src_type, dst_type))", db)
    check("%s detail_time: %d dong raw, 0 nut / canh KG (gio nghi la thuoc tinh ca)" % (nhan, n_dt), n_dt > 0 and dt_kg == "0",
          dt_kg)
    trung = q1("SELECT count(*) FROM (SELECT 1 FROM mes_core.kg_node GROUP BY node_type, node_id HAVING count(*) > 1) x",
               db)
    check("%s khong nut trung (loai, id)" % nhan, trung == "0", trung)
    to_chuc = q("SELECT src_type || '>' || dst_type || ':' || count(*) FROM mes_core.kg_edge WHERE rel = 'chua' AND "
                "src_type IN ('factory','plant','team','group','part','line','process','work_station') "
                "GROUP BY src_type, dst_type ORDER BY 1", db)
    print("INFO %s canh to chuc %s" % (nhan, to_chuc))
    # truy van kho truc tiep tren cay moi: so o (bin) duoi moi kho qua kg_edge == JOIN raw
    kg = q("SELECT s.src_id || ':' || count(*) FROM mes_core.kg_edge s JOIN mes_core.kg_edge z ON z.src_type = 'zone' "
           "AND z.src_id = s.dst_id AND z.dst_type = 'bin' WHERE s.src_type = 'stock' AND s.dst_type = 'zone' "
           "GROUP BY s.src_id ORDER BY s.src_id", db)
    raw = q("SELECT s.i_stock_id || ':' || count(*) FROM public.t_md_stock s JOIN public.t_md_zone z ON "
            "z.i_stock_id = s.i_stock_id AND z.stock_i_factory_code = s.i_factory_code JOIN public.t_md_bin b ON "
            "b.i_zone_id = z.i_zone_id AND b.zone_i_factory_code = z.i_factory_code WHERE s.i_factory_code = '%s' "
            "AND z.i_factory_code = '%s' AND b.i_factory_code = '%s' GROUP BY s.i_stock_id ORDER BY s.i_stock_id"
            % (fac, fac, fac), db)
    check("%s truy van kho: so bin duoi tung kho qua KG == raw (%d kho)" % (nhan, len(raw)), kg == raw and raw, (kg, raw))
    return e


def nap_backup(cname, nm, db):
    p = subprocess.run(["pg_restore", "-a"] + [x for t in BANG for x in ("-t", t)] + ["-f", "-", BACKUP % nm],
                       capture_output=True, text=True)
    r = subprocess.run(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", db, "-X", "-q", "-v",
                        "ON_ERROR_STOP=1", "-f", "-"], input=p.stdout, capture_output=True, text=True)
    check("%s nap backup (%s)" % (nm, r.stderr.strip()[-300:]), p.returncode == 0 and r.returncode == 0)


env0 = {k: os.environ.get(k) for k in fb.ENV_KEYS}
if co_backup and fb.docker_ok():
    cname = "sun_test_" + secrets.token_hex(5)
    try:
        if fb.start_db(cname, check):
            lr.psql("CREATE DATABASE %s TEMPLATE %s" % (DB_NM["DJVN"], fb.DB))
            for nm in ("TMS", "DJVN"):
                db, fac = DB_NM[nm], NHA_MAY[nm]
                nap_backup(cname, nm, db)
                bc.build_db(db, fac)
                kiem_nha_may(nm, db, fac)
            # ---- cay Thiet bi (phan_loai): walk bang chung KHONG di qua rel phan_loai (Q8=a, sinh tu B)
            for nm in ("TMS", "DJVN"):
                db, fac = DB_NM[nm], NHA_MAY[nm]
                ws = q1("SELECT w.src_id FROM mes_core.kg_edge w JOIN mes_core.kg_edge c ON c.dst_type = 'equipment' AND "
                        "c.dst_id = w.dst_id AND c.src_type = 'equipment_class' JOIN mes_core.kg_edge c2 ON c2.src_type "
                        "= 'equipment_class' AND c2.src_id = c.src_id AND c2.dst_type = 'equipment' AND c2.dst_id <> "
                        "w.dst_id WHERE w.src_type = 'work_station' AND w.dst_type = 'equipment' AND NOT EXISTS (SELECT 1 "
                        "FROM mes_core.kg_edge w2 WHERE w2.src_type = 'work_station' AND w2.src_id = w.src_id AND "
                        "w2.dst_type = 'equipment' AND w2.dst_id = c2.dst_id) ORDER BY 1 LIMIT 1", db)
                check("%s co tram co may cung loai voi may tram khac (de thu walk)" % nm, ws is not None)
                if ws is None:
                    continue
                sql = bsc.walk_sql(fac, "work_station", int(ws), 3).replace("%s.kg_edge" % bsc._q(bsc.VIEW),
                                                                             "mes_core.kg_edge")
                di = set(q(sql, db))
                lo = sorted(x for x in di if x.split(":")[0] in ("equipment_class", "equipment_group", "material_group"))
                check("%s walk 3 buoc tu tram %s khong cham nut phan loai (khong di phan_loai)" % (nm, ws), not lo, lo[:5])
                print("INFO %s walk tram %s 3 buoc: %d nut" % (nm, ws, len(di)))
                for t in ("equipment_group", "equipment_class", "material_group"):
                    print("INFO %s nut %s: %s; canh phan_loai tu %s: %s" % (
                        nm, t, q1("SELECT count(*) FROM mes_core.kg_node WHERE node_type = '%s'" % t, db), t,
                        q1("SELECT count(*) FROM mes_core.kg_edge WHERE src_type = '%s'" % t, db)))
                # dao material_group khong noi cay to chuc: khong canh 'chua' nao cham nut material / material_group
                r = q1("SELECT count(*) FROM mes_core.kg_edge WHERE rel = 'chua' AND (src_type IN ('material', "
                       "'material_group') OR dst_type IN ('material', 'material_group'))", db)
                check("%s material_group -> vat tu khong noi cay to chuc (0 canh chua cham vat tu)" % nm, r == "0", r)
            # may 282 DJVN (ca that ke hoach): co nut, khong canh tram, canh loai may == raw co i_equipment_code_id
            db = DB_NM["DJVN"]
            raw = q("SELECT coalesce(i_equipment_workstation_id::text, '-') || '|' || coalesce(i_equipment_code_id::text, "
                    "'-') FROM public.t_md_equipment_id WHERE i_equipment_id_id = 282 AND i_factory_code = 'DJVN1'", db)
            if raw:
                tram, loai = raw[0].split("|")
                vao = q("SELECT src_type || ':' || src_id || ':' || rel FROM mes_core.kg_edge WHERE dst_type = 'equipment' "
                        "AND dst_id = 282 ORDER BY 1", db)
                ky = [] if loai == "-" else ["equipment_class:%s:phan_loai" % loai]
                check("ca that: may 282 DJVN (tram %s, loai %s) canh vao %s" % (tram, loai, vao),
                      q1("SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'equipment' AND node_id = 282", db) == "1"
                      and tram == "-" and vao == ky)
            else:
                print("INFO DJVN khong co may 282 trong backup")
            # ---- ca that TMS
            db = DB_NM["TMS"]
            wf_djvn = q("SELECT i_work_form_id FROM public.t_md_work_form WHERE i_factory_code = 'DJVN1' ORDER BY 1", db)
            wf_trung = q("SELECT i_work_form_id FROM public.t_md_work_form WHERE i_factory_code = 'DJVN1' AND "
                         "i_work_form_id IN (SELECT i_work_form_id FROM public.t_md_work_form WHERE i_factory_code = "
                         "'FAC01') ORDER BY 1", db)
            print("INFO TMS: work_form DJVN1 trong DB TMS %s, trung id FAC01 %s" % (wf_djvn, wf_trung))
            check("ca that: DB TMS co work_form DJVN1 trung id FAC01 (ly do loc nha may)", len(wf_trung) >= 1, wf_trung)
            ten = q("SELECT n.node_id || '|' || coalesce(n.name, '') FROM mes_core.kg_node n JOIN public.t_md_work_form w "
                    "ON w.i_work_form_id = n.node_id AND w.i_factory_code = 'FAC01' AND coalesce(w.work_form_name, '') = "
                    "coalesce(n.name, '') WHERE n.node_type = 'work_form'", db)
            n_wf = q1("SELECT count(*) FROM public.t_md_work_form WHERE i_factory_code = 'FAC01'", db)
            check("ca that: moi nut work_form TMS mang ten dong FAC01 (khong lan DJVN1)", str(len(ten)) == n_wf,
                  (len(ten), n_wf))
            ma = q("SELECT i_code || ':' || count(*) FROM public.t_md_bin WHERE i_factory_code = 'FAC01' GROUP BY i_code "
                   "HAVING count(*) > 1 ORDER BY count(*) DESC, 1 LIMIT 1", db)
            if ma:
                c, n = ma[0].split(":")
                kg = q1("SELECT count(*) FROM mes_core.kg_node WHERE node_type = 'bin' AND code = '%s'" % c, db)
                check("ca that: ma bin %r trung %s dong -> %s nut rieng theo id" % (c, n, kg), kg == n, kg)
            # canh ca co ngay het hieu luc = ngay xoa cha (work_form DELETED)
            r = q("SELECT e.dst_id || '|' || e.last_date || '|' || w.i_dte_log_u::date FROM mes_core.kg_edge e JOIN "
                  "public.t_md_work_form w ON w.i_work_form_id = e.src_id AND w.i_factory_code = 'FAC01' WHERE "
                  "e.src_type = 'work_form' AND w.i_state = 'DELETED' AND w.i_dte_log_u > w.i_dte_log_i ORDER BY 1", db)
            check("ca that: canh work_form DELETED > shift co last_date <= ngay xoa work_form (%d canh)" % len(r),
                  r and all(x.split("|")[1] and x.split("|")[1] <= x.split("|")[2] for x in r), r[:5])
            # ---- 4. dot bien du lieu "nha may con" (P14): chep dong zone + bin THAT, GIU id, doi cot nha may sang DJVN1
            # (PK MES (id, nha may) cho phep — dung dang work_form that o tren). Khong loc nha may -> nut zone trung id,
            # canh zone -> bin nhan doi, ten nut lan dong DJVN1.
            def chep(bang, where, doi):
                cols = q1("SELECT string_agg(column_name, ',' ORDER BY ordinal_position) FROM "
                          "information_schema.columns WHERE table_schema = 'public' AND table_name = '%s'" % bang,
                          db).split(",")
                q("INSERT INTO public.%s (%s) SELECT %s FROM public.%s WHERE %s" % (
                    bang, ",".join(cols), ",".join(doi.get(c, c) for c in cols), bang, where), db)

            z = q1("SELECT z.i_zone_id FROM public.t_md_zone z WHERE z.i_factory_code = 'FAC01' AND z.i_state <> "
                   "'DELETED' AND EXISTS (SELECT 1 FROM public.t_md_bin b WHERE b.i_zone_id = z.i_zone_id AND "
                   "b.zone_i_factory_code = 'FAC01' AND b.i_factory_code = 'FAC01') AND NOT EXISTS (SELECT 1 FROM "
                   "public.t_md_zone y WHERE y.i_zone_id = z.i_zone_id AND y.i_factory_code <> 'FAC01') "
                   "ORDER BY 1 LIMIT 1", db)
            n_bin = q1("SELECT count(*) FROM public.t_md_bin WHERE i_zone_id = %s AND zone_i_factory_code = 'FAC01' "
                       "AND i_factory_code = 'FAC01'" % z, db)
            ten_z = q1("SELECT i_name FROM public.t_md_zone WHERE i_zone_id = %s AND i_factory_code = 'FAC01'" % z, db)
            chep("t_md_zone", "i_zone_id = %s AND i_factory_code = 'FAC01'" % z,
                 {"i_factory_code": "'DJVN1'", "i_name": "'DOT_BIEN_DJVN1'"})
            chep("t_md_bin", "i_zone_id = %s AND zone_i_factory_code = 'FAC01' AND i_factory_code = 'FAC01' AND NOT "
                 "EXISTS (SELECT 1 FROM public.t_md_bin y WHERE y.i_bin_id = t_md_bin.i_bin_id AND y.i_factory_code = "
                 "'DJVN1')" % z, {"i_factory_code": "'DJVN1'", "zone_i_factory_code": "'DJVN1'"})
            bc.build_db(db, "FAC01")
            r = q("SELECT coalesce(name, '') FROM mes_core.kg_node WHERE node_type = 'zone' AND node_id = %s" % z, db)
            check("dot bien nha may con: zone %s DJVN1 cung id -> van MOT nut, ten dong FAC01 %r" % (z, ten_z),
                  r == [ten_z or ""], r)
            r = q1("SELECT count(*) FROM mes_core.kg_edge WHERE src_type = 'zone' AND src_id = %s" % z, db)
            check("dot bien nha may con: canh zone %s > bin == %s bin FAC01 (khong nhan doi)" % (z, n_bin), r == n_bin, r)
            r = q1("SELECT count(*) FROM mes_core.kg_edge WHERE dst_type = 'zone' AND dst_id = %s" % z, db)
            check("dot bien nha may con: zone %s co dung 1 canh cha" % z, r == "1", r)
            kiem_nha_may("TMS", db, "FAC01", "TMS+dong DJVN1")
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", cname], capture_output=True)
        for k, v in env0.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
elif co_backup:
    print("BO QUA phan du lieu that: khong co docker")
    du_lieu_that_bo_qua = True

shutil.rmtree(tmp, ignore_errors=True)
# Result line must match the run_all score pattern (DAT/CO LOI/HONG — N loi).
# When the real-data part was skipped, say so on the result line itself
# instead of a bare DAT: the skipped part did not pass, it did not run.
if du_lieu_that_bo_qua and not fails:
    print("HONG — 0 loi (BO QUA phan du lieu that, %d ca) — khong phai DAT day du" % total)
else:
    print("DAT — 0 loi (%d ca)" % total if not fails else "CO LOI — %d loi (%d ca)" % (fails, total))
sys.exit(1 if fails else 0)
