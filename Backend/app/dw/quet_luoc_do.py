# -*- coding: utf-8 -*-
"""Mo hinh mien (chu SP 22/10) — quet LUOC DO cac bang danh muc t_md_* cua MES tu file backup, CHI DOC.

  python -m app.dw.quet_luoc_do [--backup TMS=<file> --backup DJVN=<file>] [--manifest <load_manifest.json>]
                                [--khong-dem] [--ra <file.md>]

Nguon: file backup pg_dump dang custom (PGDMP) ma job dem da tai ve (drive_fetch.default_dest(): <NM>_backup_*.sql). Doc bang
`pg_restore -s -f -` (chi luoc do) va `pg_restore -a -t <bang> -f -` (dem dong) — KHONG noi DB nao (MES hay kho).

Moi bang t_md_* = mot CAP. Quan he cha–con lay tu:
  1) rang buoc FOREIGN KEY khai trong luoc do (nguon chinh, ghi "fk");
  2) cot i_<x>_id / <x>_id ma KHONG co FK nhung co bang t_md_<x> (ghi "ten" — suy theo ten, can xac nhan).
Cot ma nha may di kem trong FK ghep (cot con tro toi cot *factory_code cua cha, vd pr_i_factory_code ->
t_md_process.i_factory_code) tach khoi cot khoa: hien thi chi cot khoa, ban JSON giu rieng `cot_nha_may` cua canh (MHM-P2a:
noi dung KG can no de noi con voi dung dong cha). Ban JSON giu ca danh sach cot cua moi loai cap (B tham chieu cot co
nhu final_yn cua process).
Phia CHA cua FK (MHM-P2a vong 2): moi FK t_md_* -> t_md_* tro dung KHOA CHINH (PK) cua bang cha (backup 22/10: 165/165 o
ca hai nha may) -> ban JSON giu PK MOT lan o loai cap (`khoa` + `khoa_nha_may`, tach cung luat voi FK) thay vi chep cot
cha vao tung canh; quet kiem bat bien do, FK lech (tro UNIQUE khac PK, cha khong co PK) -> ma 3, KHONG ghi JSON (A khong
dien ta duoc, can mo rong A — khong doan).
In ra: cac cay (goc = bang khong co cha t_md_*), bang le, khac biet luoc do TMS/DJVN, FK ra ngoai t_md_*.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from collections import defaultdict

from app.dw.drive_fetch import default_dest
from app.planner.factory_registry import LIVE_MAP  # single source of truth for backup source names

TIEN_TO = "t_md_"
HAU_TO_LICH_SU = "_history"

_CREATE_RE = re.compile(r"^CREATE TABLE public\.(\w+) \(\n(.*?)\n\);", re.S | re.M)
_FK_RE = re.compile(r"ALTER TABLE ONLY public\.(\w+)\s+ADD CONSTRAINT (\w+) FOREIGN KEY \(([^)]*)\) "
                    r"REFERENCES public\.(\w+)\(([^)]*)\)")
_PK_RE = re.compile(r"ALTER TABLE ONLY public\.(\w+)\s+ADD CONSTRAINT \w+ PRIMARY KEY \(([^)]*)\)")
_COT_ID_RE = re.compile(r"^(?:i_)?(\w+?)_id$")


def _la_cot_nha_may(cot):
    return cot.endswith("factory_code")


def tach_cot_nha_may(cot, cot_cha):
    """FK ghep (cot con ghep voi cot cha theo vi tri) -> (cot khoa, cot nha may cua cha): cot con nao tro toi cot ma nha
    may cua cha (*factory_code o phia CHA) la cot nha may. FK chi gom cot nha may (khong ghep) -> chinh no la khoa."""
    nha_may = [c for c, p in zip(cot, cot_cha) if _la_cot_nha_may(p)]
    khoa = [c for c in cot if c not in nha_may]
    return (khoa, nha_may) if khoa else (list(cot), [])


def tach_khoa_chinh(pk):
    """PK cua mot bang -> (cot id, cot ma nha may): CUNG luat voi FK (phia cha cua FK chinh la PK nay)."""
    return tach_cot_nha_may(pk, pk)


def fk_lech_khoa(fk, khoa):
    """FK t_md_* -> t_md_* KHONG tro dung PK cua bang cha (tro UNIQUE khac, cha khong co PK) -> [mo ta]. A suy phia cha
    cua canh tu PK cua cha, nen lech thi A sai im lang -> nguoi goi phai dung."""
    return ["%s %s(%s) -> %s(%s): PK cua %s la %s" % (ten, con, ",".join(cot), cha, ",".join(cot_cha), cha,
                                                       khoa.get(cha) or "(khong co)")
            for con, cot, cha, cot_cha, ten in fk if con.startswith(TIEN_TO) and cha.startswith(TIEN_TO)
            and sorted(cot_cha) != sorted(khoa.get(cha) or [])]


def doc_luoc_do(file_backup):
    """-> phan_tich_ddl cua luoc do trong file backup (pg_restore -s)."""
    p = subprocess.run(["pg_restore", "-s", "-f", "-", file_backup], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=600, check=True)
    return phan_tich_ddl(p.stdout.decode("utf-8", "replace"))


def phan_tich_ddl(sql):
    """-> (bang: {ten: [cot]}, fk: [(con, [cot], cha, [cot_cha], ten_rang_buoc)], khoa: {ten: [cot PK theo DDL]})"""
    bang = {}
    for m in _CREATE_RE.finditer(sql):
        cot = []
        for dong in m.group(2).split("\n"):
            dong = dong.strip()
            if dong and not dong.upper().startswith(("CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK")):
                cot.append(dong.split()[0].strip('"'))
        bang[m.group(1)] = cot
    fk = [(m.group(1), [c.strip().strip('"') for c in m.group(3).split(",")], m.group(4),
           [c.strip().strip('"') for c in m.group(5).split(",")], m.group(2)) for m in _FK_RE.finditer(sql)]
    khoa = {m.group(1): [c.strip().strip('"') for c in m.group(2).split(",")] for m in _PK_RE.finditer(sql)}
    return bang, fk, khoa


def dem_dong(file_backup, ten_bang):
    p = subprocess.run(["pg_restore", "-a", "-t", ten_bang, "-f", "-", file_backup], stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=600)
    if p.returncode != 0:
        return None
    n, trong_copy = 0, False
    for dong in p.stdout.split(b"\n"):
        if dong.startswith(b"COPY "):
            trong_copy = True
        elif dong == b"\\.":
            trong_copy = False
        elif trong_copy:
            n += 1
    return n


def canh_cha_con(bang, fk):
    """Canh con -> cha giua hai bang t_md_*: {(con, cha): {"cot": {khoa}, "cot_nha_may": {cot nha may cua cha},
    "nguon": "fk"|"ten"}} (canh "ten" khong co FK -> cot_nha_may rong). Tu tro rieng."""
    canh, tu_tro, ra_ngoai = {}, defaultdict(list), defaultdict(set)
    for con, cot, cha, cot_cha, _ten in fk:
        if not con.startswith(TIEN_TO):
            continue
        cot_hien, cot_nm = tach_cot_nha_may(cot, cot_cha)
        if not cha.startswith(TIEN_TO):
            ra_ngoai[con].add("%s(%s)" % (cha, ",".join(cot_hien)))
        elif cha == con:
            tu_tro[con].append(",".join(cot_hien))
        else:
            v = canh.setdefault((con, cha), {"cot": set(), "cot_nha_may": set(), "nguon": "fk"})
            v["cot"].update(cot_hien)
            v["cot_nha_may"].update(cot_nm)
    co_fk = {(con, c) for con, cot, _cha, _cc, _t in fk for c in cot}
    for con, cot in bang.items():
        if not con.startswith(TIEN_TO):
            continue
        for c in cot:
            m = _COT_ID_RE.match(c)
            if not m or (con, c) in co_fk:
                continue
            cha = TIEN_TO + m.group(1)
            if cha in bang and cha != con and (con, cha) not in canh:
                canh[(con, cha)] = {"cot": {c}, "cot_nha_may": set(), "nguon": "ten"}
    return canh, tu_tro, ra_ngoai


def rut_gon_bac_cau(canh):
    """MES khai khoa toi MOI to tien (vd t_md_equipment_id tro plant/team/.../work_station) -> giu canh con->cha chi khi
    cha KHONG la to tien cua mot cha khac cua con (rut gon bac cau). Tra (canh giu, canh bo)."""
    cha_cua = defaultdict(set)
    for (con, cha) in canh:
        cha_cua[con].add(cha)
    nho = {}

    def to_tien(b, dang=frozenset()):
        if b in nho:
            return nho[b]
        kq = set()
        for c in cha_cua[b]:
            if c in dang:  # vong (hiem) -> khong lan tiep
                continue
            kq.add(c)
            kq |= to_tien(c, dang | {b})
        if not dang:
            nho[b] = kq
        return kq
    giu, bo = {}, {}
    for (con, cha), v in canh.items():
        thua = any(cha in to_tien(q) for q in cha_cua[con] if q != cha)
        (bo if thua else giu)[(con, cha)] = v
    return giu, bo


def _cac_cay(bang_md, canh):
    cha_cua, con_cua = defaultdict(set), defaultdict(set)
    for (con, cha) in canh:
        cha_cua[con].add(cha)
        con_cua[cha].add(con)
    goc = sorted(b for b in bang_md if not cha_cua[b] and con_cua[b])
    le = sorted(b for b in bang_md if not cha_cua[b] and not con_cua[b])
    return goc, le, cha_cua, con_cua


def _cay_cua(bang, canh_du):
    """Mot nha may: (tat_ca_md, lich_su, bang_md, canh da rut gon, canh bo, goc, le, cha_cua, con_cua).
    Dung chung cho Markdown va JSON de hai ban ra tu CUNG mot phep tinh."""
    tat_ca_md = sorted(b for b in bang if b.startswith(TIEN_TO))
    # Bang lich su (*_history) la ban sao kiem toan cua bang goc, khong phai cap -> ra khoi cay, chi dem
    lich_su = [b for b in tat_ca_md if b.endswith(HAU_TO_LICH_SU)]
    bang_md = [b for b in tat_ca_md if not b.endswith(HAU_TO_LICH_SU)]
    canh, canh_bo = rut_gon_bac_cau({k: v for k, v in canh_du.items()
                                     if not k[0].endswith(HAU_TO_LICH_SU) and not k[1].endswith(HAU_TO_LICH_SU)})
    goc, le, cha_cua, con_cua = _cac_cay(bang_md, canh)
    return tat_ca_md, lich_su, bang_md, canh, canh_bo, goc, le, cha_cua, con_cua


# 2 (MHM-P2a): them `cot` + `khoa` / `khoa_nha_may` (PK) cua moi loai cap va `cot_nha_may` cua moi canh. Vong 2 them
# khoa vao CUNG phien ban 2: P2a chua merge / deploy, khong co ban 2 nao thieu khoa da ra ngoai nhanh.
PHIEN_BAN_JSON = 2
EXIT_DOI = 6  # luoc do khac ban truoc (job dem bao)
EXIT_FK_LECH = 3  # FK t_md_* khong tro PK cua cha -> khong ghi A
LUOC_DO_REPO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "luoc_do_mes.json")


def ve_json(ket_qua, nap_kho):
    """Ban may doc (dict, ghi bang json.dump): theo tung nha may, loai cap = bang t_md_* (khong *_history) kem danh
    sach cot, canh cha–con da rut gon bac cau (nguon fk | ten; cot khoa + cot ma nha may cua cha), so dong. KHONG co dau
    thoi gian — ban chay lai tren cung backup ra cung noi dung (so dong doi theo backup)."""
    nm_list = list(ket_qua)
    nha_may = {}
    for nm in nm_list:
        k = ket_qua[nm]
        _tat, lich_su, bang_md, canh, canh_bo, goc, le, cha_cua, con_cua = _cay_cua(k["bang"], k["canh"])
        pk = {b: tach_khoa_chinh(k["khoa"].get(b, [])) for b in bang_md}
        nha_may[nm] = {
            "file": os.path.basename(k["file"]),
            "loai_cap": {b: {"so_dong": k["dong"].get(b) if k["dong"] else None, "kho": b in nap_kho,
                             "goc": b in goc, "le": b in le,
                             "khoa": pk[b][0], "khoa_nha_may": pk[b][1], "cot": sorted(k["bang"][b])} for b in bang_md},
            "canh": [{"con": con, "cha": cha, "cot": sorted(v["cot"]), "cot_nha_may": sorted(v["cot_nha_may"]),
                      "nguon": v["nguon"]} for (con, cha), v in sorted(canh.items())],
            "bo_bac_cau": len(canh_bo),
            "tu_tro": {b: sorted(v) for b, v in sorted(k["tu_tro"].items()) if b in bang_md},
            "ra_ngoai": {b: sorted(v) for b, v in sorted(k["ra_ngoai"].items()) if b in bang_md},
            "bang_lich_su": len(lich_su),
        }
    return {"phien_ban": PHIEN_BAN_JSON, "nguon": "app.dw.quet_luoc_do:generated_from_backup,not_handwritten",
            "nha_may": nha_may}


def tap_loai_cap(j):
    """Hop cac loai cap (ten bang t_md_*) cua moi nha may trong ban JSON."""
    return {b for v in j["nha_may"].values() for b in v["loai_cap"]}


def so_sanh(cu, moi):
    """Khac biet LUOC DO (loai cap + cot / PK cua loai cap + canh cha–con + nguon canh + cot khoa / cot nha may cua
    canh) giua hai ban JSON; bo qua so dong/file. Truong ban cu chua co (phien ban truoc) thi bao doi phien ban, khong so
    truong do. [] = giong."""
    kq = []
    if cu.get("phien_ban") != moi.get("phien_ban"):
        kq.append("phien ban JSON %s -> %s" % (cu.get("phien_ban"), moi.get("phien_ban")))
    for nm in sorted(set(cu["nha_may"]) | set(moi["nha_may"])):
        a, b = cu["nha_may"].get(nm), moi["nha_may"].get(nm)
        if a is None or b is None:
            kq.append("%s: %s nha may" % (nm, "them" if a is None else "mat"))
            continue
        ba, bb = set(a["loai_cap"]), set(b["loai_cap"])
        ca = {(c["con"], c["cha"], c["nguon"]) for c in a["canh"]}
        cb = {(c["con"], c["cha"], c["nguon"]) for c in b["canh"]}
        cot_a, cot_b = set(), set()
        for t in ba & bb:
            if "cot" in a["loai_cap"][t] and "cot" in b["loai_cap"][t]:
                cot_a.update("%s.%s" % (t, c) for c in a["loai_cap"][t]["cot"])
                cot_b.update("%s.%s" % (t, c) for c in b["loai_cap"][t]["cot"])
        doi_khoa = set()  # PK cua loai cap = phia cha cua moi FK tro toi no
        for t in ba & bb:
            for truong in ("khoa", "khoa_nha_may"):
                x, y = a["loai_cap"][t].get(truong), b["loai_cap"][t].get(truong)
                if x is not None and y is not None and x != y:
                    doi_khoa.add("%s %s [%s] -> [%s]" % (t, truong, ",".join(x), ",".join(y)))
        khoa_a ={(c["con"], c["cha"]): c for c in a["canh"]}
        doi_cot = set()
        for c in b["canh"]:
            x = khoa_a.get((c["con"], c["cha"]))
            for truong in ("cot", "cot_nha_may"):
                if x is not None and truong in x and truong in c and sorted(x[truong]) != sorted(c[truong]):
                    doi_cot.add("%s>%s %s [%s] -> [%s]" % (c["con"], c["cha"], truong, ",".join(sorted(x[truong])),
                                                          ",".join(sorted(c[truong]))))
        for ten, tap in (("them bang", bb - ba), ("mat bang", ba - bb),
                         ("them canh", {"%s>%s(%s)" % x for x in cb - ca}), ("mat canh", {"%s>%s(%s)" % x for x in ca - cb}),
                         ("them cot", cot_b - cot_a), ("mat cot", cot_a - cot_b), ("doi cot canh", doi_cot),
                         ("doi khoa", doi_khoa)):
            if tap:
                kq.append("%s: %s %s" % (nm, ten, ", ".join(sorted(tap))))
    return kq


def ve_markdown(ket_qua, nap_kho):
    nm_list = list(ket_qua)
    goc_nm = nm_list[0]
    bang, canh_du, tu_tro, ra_ngoai, dong = (ket_qua[goc_nm][k] for k in ("bang", "canh", "tu_tro", "ra_ngoai", "dong"))
    tat_ca_md, lich_su, bang_md, canh, canh_bo, goc, le, cha_cua, con_cua = _cay_cua(bang, canh_du)

    def so_dong(b):
        return " / ".join("%s %s" % (nm, "?" if ket_qua[nm]["dong"].get(b) is None else ket_qua[nm]["dong"][b])
                          for nm in nm_list if b in ket_qua[nm]["bang"]) if any(ket_qua[nm]["dong"] for nm in nm_list) \
            else ""

    ra = ["## Appendix A", "",
          "generator:app.dw.quet_luoc_do,not_handwritten",
          "sources: %s" % ", ".join("%s `%s`" % (nm, os.path.basename(ket_qua[nm]["file"])) for nm in nm_list),
          "base-plant: %s" % goc_nm,
          "t_md_tables: %d" % len(tat_ca_md),
          "history-tables: %d" % len(lich_su),
          "excluded: history-tables",
          "history-tables: audit-copies",
          "examined-tables: %d" % len(bang_md),
          "direct-edges: %d" % len(canh),
          "fk-edges: %d" % sum(1 for v in canh.values() if v["nguon"] == "fk"),
          "name-inferred-edges: %d" % sum(1 for v in canh.values() if v["nguon"] == "ten"),
          "dropped-transitive-edges: %d" % len(canh_bo),
          "note:dropped-edges-point-to-distant-ancestors",
          "dropped: transitive-reduction",
          "roots: %d" % len(goc),
          "orphans: %d" % len(le),
          "legend: [kho]=loaded",
          "loaded-into: mes_raw",
          "loaded-from: load_manifest",
          "legend: (ten)=name-inferred",
          "legend: (ten)=no-FK",
          "legend: ↺=self-referencing",
          "legend: ⇈=multiple-parents",
          "legend: ⇈=not-pure-tree", ""]

    da_qua = set()

    def ve(b, sau, cot, nguon):
        nhan = "%s%s" % (b, " [kho]" if b in nap_kho else "")
        phu = []
        if cot:
            phu.append("via `%s`%s" % (",".join(sorted(cot)), " (name)" if nguon == "ten" else ""))
        if tu_tro.get(b):
            phu.append("↺ `%s`" % ";".join(tu_tro[b]))
        if len(cha_cua[b]) > 1:
            phu.append("⇈ parents: %s" % ", ".join(sorted(cha_cua[b])))
        sd = so_dong(b)
        if sd:
            phu.append(sd)
        ra.append("%s- **%s**%s" % ("  " * sau, nhan, (" — " + "; ".join(phu)) if phu else ""))
        if b in da_qua:
            ra[-1] += " — *(listed-above)*" if con_cua[b] else ""
            return
        da_qua.add(b)
        for c in sorted(con_cua[b]):
            v = canh[(c, b)]
            ve(c, sau + 1, v["cot"], v["nguon"])

    ra += ["### A.1 Trees (root-to-leaf)", ""]
    for g in goc:
        ve(g, 0, None, None)
    ra += ["", "### A.2 Orphan t_md_* tables", "no-parent, no-child", ""]
    for b in le:
        extra = []
        if tu_tro.get(b):
            extra.append("↺ `%s`" % ";".join(tu_tro[b]))
        if ra_ngoai.get(b):
            extra.append("points-out: %s" % ", ".join(sorted(ra_ngoai[b])))
        sd = so_dong(b)
        if sd:
            extra.append(sd)
        ra.append("- %s%s%s" % (b, " [kho]" if b in nap_kho else "", (" — " + "; ".join(extra)) if extra else ""))
    ra += ["", "### A.3 External keys", "scope: in-tree-tables", "examples: common-codes, partners", ""]
    for b in sorted(set(ra_ngoai) - set(le) - set(lich_su)):
        ra.append("- %s → %s" % (b, ", ".join(sorted(ra_ngoai[b]))))
    if len(nm_list) > 1:
        ra += ["", "### A.4 Cross-plant schema differences", "scope: t_md_*-only", ""]
        khac = False
        for nm in nm_list[1:]:
            b2 = {b for b in ket_qua[nm]["bang"] if b.startswith(TIEN_TO) and not b.endswith(HAU_TO_LICH_SU)}
            c2 = set(rut_gon_bac_cau({k: v for k, v in ket_qua[nm]["canh"].items()
                                      if not k[0].endswith(HAU_TO_LICH_SU) and not k[1].endswith(HAU_TO_LICH_SU)})[0])
            for ten, tap in (("tables-only-in %s" % goc_nm, set(bang_md) - b2), ("tables-only-in %s" % nm, b2 - set(bang_md)),
                             ("edges-only-in %s" % goc_nm, set(canh) - c2), ("edges-only-in %s" % nm, c2 - set(canh))):
                if tap:
                    khac = True
                    ra.append("- %s: %s" % (ten, ", ".join(sorted("%s→%s" % x if isinstance(x, tuple) else x
                                                                  for x in tap))))
        if not khac:
            ra.append("- No difference")
            ra.append("same-tables,same-edges")
    return "\n".join(ra) + "\n"


def _backup_moi_nhat(nm):
    ds = sorted(glob.glob(os.path.join(default_dest(), "%s_backup_*.sql" % nm)))
    return ds[-1] if ds else None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Quet luoc do cay danh muc t_md_* tu file backup MES (chi doc)")
    ap.add_argument("--backup", action="append", default=[], help="NM=<file>, lap lai cho tung nha may")
    ap.add_argument("--manifest", default=None, help="mac dinh: <thu muc backup cua job dem>/load_manifest.json")
    ap.add_argument("--khong-dem", action="store_true", help="khong dem so dong")
    ap.add_argument("--ra", default=None, help="ghi Markdown (Phu luc A)")
    ap.add_argument("--json", default=None, help="ghi ban may doc (JSON) tu CUNG ket qua quet")
    ap.add_argument("--so-sanh", action="store_true",
                    help="voi --json: so voi noi dung cu cua file do (chua co: voi ban trong repo); doi -> ma %d" % 6)
    a = ap.parse_args(argv)
    nguon = dict(x.split("=", 1) for x in a.backup) or {nm: _backup_moi_nhat(nm) for nm in LIVE_MAP}
    nguon = {nm: f for nm, f in nguon.items() if f}
    if not nguon:
        print("khong co file backup", file=sys.stderr)
        return 2
    nap_kho = set()
    try:
        with open(a.manifest or os.path.join(default_dest(), "load_manifest.json"), encoding="utf-8") as f:
            for db in (json.load(f).get("dbs") or {}).values():
                nap_kho.update(db.get("toc_tables") or [])
    except (OSError, ValueError):
        pass
    ket_qua = {}
    for nm, file_bk in nguon.items():
        bang, fk, khoa = doc_luoc_do(file_bk)
        lech = fk_lech_khoa(fk, khoa)
        if lech:
            print("%s: FK khong tro PK cua bang cha — A suy phia cha tu PK nen KHONG ghi A (mo rong A truoc):\n  %s"
                  % (nm, "\n  ".join(lech)), file=sys.stderr)
            return EXIT_FK_LECH
        canh, tu_tro, ra_ngoai = canh_cha_con(bang, fk)
        dong = {} if a.khong_dem else {b: dem_dong(file_bk, b) for b in bang if b.startswith(TIEN_TO)}
        ket_qua[nm] = {"file": file_bk, "bang": bang, "canh": canh, "tu_tro": tu_tro, "ra_ngoai": ra_ngoai,
                       "dong": dong, "khoa": khoa}
    j = ve_json(ket_qua, nap_kho)
    if a.ra:
        with open(a.ra, "w", encoding="utf-8") as f:
            f.write(ve_markdown(ket_qua, nap_kho))
    elif not a.json:
        sys.stdout.write(ve_markdown(ket_qua, nap_kho))
    khac = []
    if a.json:
        cu = None
        if a.so_sanh:  # ban truoc = noi dung cu cua chinh file --json; chua co thi so voi ban luu trong repo
            for p in (a.json, LUOC_DO_REPO):
                try:
                    with open(p, encoding="utf-8") as f:
                        cu = json.load(f)
                    break
                except (OSError, ValueError):
                    continue
        if cu is not None:
            khac = so_sanh(cu, j)
        tmp = a.json + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(j, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, a.json)
        if a.so_sanh:
            print("KET QUA: %s" % ("LUOC DO DOI — " + "; ".join(khac) if khac else
                                   ("luoc do khong doi" if cu is not None else "chua co ban truoc de so")))
    return EXIT_DOI if khac else 0


if __name__ == "__main__":
    sys.exit(main())
