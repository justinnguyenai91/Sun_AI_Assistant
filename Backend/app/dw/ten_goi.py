"""B07a: danh sach UNG VIEN ten goi thuc the (line, may, model, vat tu, cong doan, NCC) cho chu SP danh dau dung/sai.

  python -m app.dw.ten_goi --xuat ../docs/ten-goi/ung-vien-B07.csv   # doc sun_core + chat, ghi CSV, tu kiem
  python -m app.dw.ten_goi --kiem ../docs/ten-goi/ung-vien-B07.csv   # chi kiem lai mot file co san

Ten goi SINH THEO LUAT (khong LLM): "CA02" -> "chuyen 2" / "line 2"; ma may -> "may <loai may> so N"; "10101-RA1" ->
"model RA1"... Luat co the sai cach xuong goi — chinh phan do chu SP se danh dau (cot dung_sai / sua_thanh de trong).

Nguon:
  * Danh muc: core.kg_node (+ dim_equipment, dim_org, fact_production_order cho model) trong sun_core, doc bang role
    sun_reader nhu chatbot (build_sun_core._reader). Ma KHONG duy nhat (line TMS, vat tu, NCC, cong doan DJVN) nen moi
    dong mang (nha_may, node_id) — noi lai luon theo cap do, khong theo ma.
  * Cau nguoi dung that: tests/eval/cases_{a,b,c}.yaml (chi cot question) va messages.content role='user' trong
    sun_postgres. Chi lay noi dung tin nhan — khong user_id, email, ten — va chi dung de DEM: khong cau chat nao
    duoc ghi ra CSV, ten_goi luon sinh tu danh muc.
  * so_lan_dung = so dong fact 90 ngay gan nhat (tinh tu ngay moi nhat cua tung bang, tung nha may) cua nut: luot quet
    (line, cong doan; may theo tram cua may; model theo ma model, cong so PO theo plan_date), dong loi (line, cong doan, vat tu linh kien), dong
    nhap/xuat (vat tu; NCC chi tinh nhap mua). Day la thuoc do "ma nay hay xuat hien", dung de xep hang.

Chon dong (chon_o): moi o (nha may x loai) SO_DONG_MOI_O dong. Truoc het ten goi co trong chat, roi eval; sau do lan
luot tung nut theo so_lan_dung, moi vong lay mot bien the cua moi nut (de mot nut khong chiem het o). Ten goi mo ho
(mot ten khop nhieu nut cung nha may cung loai) thi lay TAT CA nut cua no, nguon = mo_ho; khong vua cho con lai cua o
thi bo ca ten (khong cat nua chung — chu SP can thay du cac nut ma ten do co the chi); ten mo ho khong ai noi ma
qua nua o cung bo, de o con cho ten khac.

Loc truoc khi ghi: bo moi dong co "@" o bat ky cot nao, bo nut HR (to chuc nhan su), bo NCC trong giong ten nguoi
(2-4 chu, khong co dau hieu cong ty) — NCC ca the la ten nguoi that, khong duoc lot ra file chia se.
"""
import argparse
import csv
import json
import logging
import os
import re
import shlex
import subprocess
import sys
import unicodedata

log = logging.getLogger("ten_goi")

FACTORIES = ("FAC01", "DJVN1")
# Thu tu cot CSV — chu SP mo bang Excel, dien hai cot cuoi
COLUMNS = ["stt", "nha_may", "loai", "ten_goi", "ma", "ten_danh_muc", "node_id", "nguon", "so_lan_dung", "dung_sai",
           "sua_thanh"]
# loai (nhan tieng Viet trong CSV) -> node_type trong core.kg_node. Model la nut material (model_material_id cua PO).
LOAI = {"line": "line", "máy": "equipment", "model": "material", "vật tư": "material", "công đoạn": "process",
        "NCC": "partner"}
SO_DONG_MOI_O = 8
HEARD_PER_NODE = 2
TONG_MIN, TONG_MAX, O_MIN = 90, 110, 5
NGAY = 90
# Ung vien vat tu / NCC: chi top theo tan suat (DJVN 4.395 vat tu RUNNING — doc het chi de bo di)
TOP_CANDIDATES = 300

EVAL_FILES = ("cases_a.yaml", "cases_b.yaml", "cases_c.yaml")
CHAT_EXEC_ENV = "TEN_GOI_CHAT_EXEC"
CHAT_EXEC_DEFAULT = "docker exec -i sun_postgres psql -U sun_user -d sun_mes"


# ----------------------------------------------------------------------------------------------- chuoi
def chuan_hoa(s) -> str:
    """NFC + chu thuong + gop khoang trang. NFC truoc: cung chu 'e' co dau go tu hai bo go khac nhau la hai chuoi."""
    s = unicodedata.normalize("NFC", str(s or ""))
    return re.sub(r"\s+", " ", s).strip().lower()


def bo_dau(s: str) -> str:
    # 'đ' khong tach duoc bang NFD (khong phai d + dau) -> thay tay
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def khoa(s) -> str:
    """Khoa so khop / gom mo ho: nguoi dung go "chuyen 2" hay "chuyền 2" deu la mot ten."""
    return bo_dau(chuan_hoa(s))


def dem_xuat_hien(ten_goi: str, texts: list) -> int:
    """So cau (da qua khoa()) chua ten_goi tron tu: "line ca01" khong duoc khop "line ca010"."""
    k = khoa(ten_goi)
    if not k:
        return 0
    pat = re.compile(r"(?<!\w)" + re.escape(k) + r"(?!\w)")
    return sum(1 for t in texts if pat.search(t))


def _tu_dau(name: str) -> str:
    m = re.match(r"[^\W\d_]+", chuan_hoa(name))
    return m.group(0) if m else ""


def _chu_cuoi(name: str) -> str:
    """'ARM-Line A' / "STATOR ASS'Y - A" -> 'a' (chu cai don cuoi ten = chuyen A/B/C cua cung mot xuong)."""
    m = re.search(r"(?:^|[\s\-])([a-z])$", chuan_hoa(name))
    return m.group(1) if m else ""


# ----------------------------------------------------------------------------------------------- bien the theo luat
def bien_the_line(code: str, name: str) -> list:
    out = []
    w, x = _tu_dau(name), _chu_cuoi(name)
    if w and w != "line":
        out.append("line %s %s" % (w, x) if x else "line " + w)
        if x:
            out.append("line " + w)
        out.append("chuyền " + w)
    m = re.match(r"^[A-Za-z]+0*(\d+)$", code or "")
    if m:
        out += ["chuyền %d" % int(m.group(1)), "line %d" % int(m.group(1))]
    if code:
        out.append("line " + code)
        out.append(code.lower())
    return _uniq(out)


def bien_the_may(code: str, name: str, class_name: str) -> list:
    out = []
    # so may in tren tem may: doan 3 so giua ma (TMS-012-0001 -> 12, 1709BL04-054-0001 -> 54)
    m = re.search(r"-(\d{3})-\d{4}$", code or "")
    loai = chuan_hoa(class_name) or chuan_hoa(name)
    if m and loai:
        out.append("máy %s số %d" % (loai, int(m.group(1))))
    if name:
        out.append("máy " + chuan_hoa(name))
    if code:
        out.append("máy " + code)
    return _uniq(out)


def bien_the_model(code: str) -> list:
    out = []
    c = code or ""
    m = re.match(r"^\d+-([A-Za-z0-9]+)$", c)
    if m:  # 10101-RA1 -> RA1: phan dau la so ho san pham, xuong goi bang duoi
        out.append("model " + m.group(1))
    m = re.match(r"^([A-Za-z]\d{3,})-", c)
    if m:  # G5097-HA0-LHD -> G5097: goi theo ho, bo bien the
        out.append("model " + m.group(1))
    if c:
        out.append("model " + c)
    return _uniq(out)


def bien_the_vat_tu(code: str, name: str) -> list:
    out = []
    if name:
        out.append(chuan_hoa(name))
    if code:
        out.append("vật tư " + code)
    return _uniq(out)


def bien_the_cong_doan(code: str, ws_names: list) -> list:
    out = []
    # cong doan ghi ten bang ma chung (D016xxx) — ten doc duoc chi co o tram; mot tram duy nhat thi muon ten tram
    names = sorted({chuan_hoa(n) for n in ws_names or [] if chuan_hoa(n)})
    if len(names) == 1:
        out.append("công đoạn " + names[0])
    if code:
        out.append("công đoạn " + code)
    return _uniq(out)


_CONG_TY = re.compile(
    r"\b(c[oô]ng ty|cty|ct|tnhh|mtv|m[oộ]t th[aà]nh vi[eê]n|c[oổ] ph[aầ]n|cp|li[eê]n doanh|co\.?|ltd\.?|limited|"
    r"pte\.?|inc\.?|gmbh|corp\.?|corporation|jsc|company|industry|industrial|electronics?|vi[eệ]t nam|vn)\b[.,]*",
    re.I)


def ten_ngan_ncc(name: str) -> str:
    s = _CONG_TY.sub(" ", chuan_hoa(name))
    s = re.sub(r"[(),.]+", " ", s)
    return re.sub(r"\s+", " ", s).strip(" -&")


def bien_the_ncc(code: str, name: str) -> list:
    out = []
    short = ten_ngan_ncc(name)
    if short:
        out.append("ncc " + short)
    if code:
        out.append("ncc " + code.strip())
    return _uniq(out)


def _uniq(xs: list) -> list:
    seen, out = set(), []
    for x in xs:
        x = re.sub(r"\s+", " ", x).strip()
        if x and khoa(x) not in seen:
            seen.add(khoa(x))
            out.append(x)
    return out


# ----------------------------------------------------------------------------------------------- loc
_HR = re.compile(r"(?<![a-z0-9])(hr|nh[aâ]n s[uự]|human resources?|personnel)(?![a-z0-9])")


def la_nut_hr(node: dict) -> bool:
    """Nut thuoc phong nhan su (team/part/line ten HR...). Vat tu "RO LE ...-HR705" khong tinh: chi khop tron tu."""
    return any(_HR.search(chuan_hoa(node.get(k))) for k in ("code", "name"))


def giong_ten_nguoi(name: str) -> bool:
    """NCC ca the dang ky bang ten nguoi ("PHAM TRAN", "Huynh Lai"): 2-4 chu cai, khong dau hieu cong ty, khong so;
    hoac cong ty ma phan ten rieng bat dau bang ho Viet. Bo nham mot so ten cong ty ngan ("SINO STEEL") — chap nhan:
    lot ten nguoi ra file chia se te hon thieu mot NCC."""
    s = chuan_hoa(name)
    if not s or re.search(r"\d", s):
        return False
    if _CONG_TY.search(s):
        # "CTY CO PHAN NGO HAN": cong ty mang ten nguoi — bo dau hieu cong ty, con 2-4 chu bat dau bang ho Viet
        short = khoa(ten_ngan_ncc(s)).split()
        return 2 <= len(short) <= 4 and short[0] in _HO_VIET
    return _hai_bon_chu(s)


_HO_VIET = {"nguyen", "tran", "le", "pham", "hoang", "huynh", "phan", "vu", "vo", "dang", "bui", "do", "ho", "ngo",
            "duong", "ly", "dinh", "truong", "trinh", "mai", "lam", "luong", "doan", "cao", "ha", "ta", "tong"}


def _hai_bon_chu(s: str) -> bool:
    words = re.sub(r"\([^)]*\)", " ", s).split()
    return 2 <= len(words) <= 4 and all(re.fullmatch(r"[^\W\d_]+", w) for w in words)


def co_email(row: dict) -> bool:
    return any("@" in str(v) for v in row.values())


# ----------------------------------------------------------------------------------------------- sinh + chon
def sinh_ung_vien(nodes: list, chat: list, eval_q: list) -> list:
    """nodes: dict factory, loai, node_id, code, name, freq, (class_name | ws_names | ten_danh_muc). Tra ve danh sach
    nhom {factory, loai, ten_goi, khoa, nodes:[...], chat, eval, rank} — mot nhom = mot ten goi trong mot o."""
    chat_k = [khoa(t) for t in chat]
    eval_k = [khoa(t) for t in eval_q]
    groups = {}
    for n in nodes:
        # loc "@" ngay o day (khong chi o chon_dong): nut bi bo sau khi chon thi o thieu dong
        if la_nut_hr(n) or co_email(n) or (n["loai"] == "NCC" and giong_ten_nguoi(n.get("name"))):
            continue
        n["variants"] = _bien_the(n)
        for i, v in enumerate(n["variants"]):
            g = groups.setdefault((n["factory"], n["loai"], khoa(v)),
                                  {"factory": n["factory"], "loai": n["loai"], "ten_goi": v, "khoa": khoa(v),
                                   "nodes": []})
            if all((m["node_id"] != n["node_id"]) for m in g["nodes"]):
                g["nodes"].append(n)
    for g in groups.values():
        g["nodes"].sort(key=lambda m: (-m["freq"], m["node_id"]))
        g["chat"] = dem_xuat_hien(g["ten_goi"], chat_k)
        g["eval"] = dem_xuat_hien(g["ten_goi"], eval_k)
    return list(groups.values())


def _bien_the(n: dict) -> list:
    loai = n["loai"]
    if loai == "line":
        return bien_the_line(n["code"], n.get("name"))
    if loai == "máy":
        return bien_the_may(n["code"], n.get("name"), n.get("class_name"))
    if loai == "model":
        return bien_the_model(n["code"])
    if loai == "vật tư":
        return bien_the_vat_tu(n["code"], n.get("name"))
    if loai == "công đoạn":
        return bien_the_cong_doan(n["code"], n.get("ws_names"))
    if loai == "NCC":
        return bien_the_ncc(n["code"], n.get("name"))
    raise ValueError("loai la: %r" % loai)


def nguon_cua(g: dict) -> str:
    if len(g["nodes"]) > 1:
        return "mo_ho"
    if g["chat"]:
        return "chat"
    if g["eval"]:
        return "eval"
    return "tan_suat"


def chon_o(groups: list, q: int = SO_DONG_MOI_O) -> list:
    """Chon nhom cho MOT o, tong so dong (= tong so nut cua cac nhom) toi da q. Tra ve danh sach nhom da chon."""
    picked, used = [], 0
    taken = set()
    # Ten mo ho chi nghe tu luat (khong ai noi) toi da nua o: "model G5097" 7 nut / "magnet" 8 nut se chiem tron o,
    # chu SP khong con thay ten nao khac cua loai do
    mo_ho_max = max(2, q // 2)

    def take(g):
        nonlocal used
        size = len(g["nodes"])
        if g["khoa"] in taken or used + size > q:
            return False
        if size > mo_ho_max and not (g["chat"] or g["eval"]):
            return False
        taken.add(g["khoa"])
        picked.append(g)
        used += size
        return True

    # Ten nghe trong chat/eval truoc, nhung moi nut toi da HEARD_PER_NODE ten: chat lap mot cau 39 lan ("line CA01",
    # "ca01", "line case" cung la CA01) se lap day o bang mot hai line
    heard = [g for g in groups if g["chat"] or g["eval"]]
    per_node = {}
    for g in sorted(heard, key=lambda g: (-g["chat"], -g["eval"], -g["nodes"][0]["freq"], g["khoa"])):
        ids = [n["node_id"] for n in g["nodes"]]
        if any(per_node.get(i, 0) >= HEARD_PER_NODE for i in ids):
            continue
        if take(g):
            for i in ids:
                per_node[i] = per_node.get(i, 0) + 1
    by_key = {g["khoa"]: g for g in groups}
    nodes = {}
    for g in groups:
        for n in g["nodes"]:
            nodes[(n["node_id"])] = n
    order = sorted(nodes.values(), key=lambda n: (-n["freq"], n["node_id"]))
    rnd = 0
    while used < q and any(rnd < len(n["variants"]) for n in order):
        for n in order:
            if used >= q:
                break
            if rnd < len(n["variants"]):
                g = by_key.get(khoa(n["variants"][rnd]))
                if g is not None:
                    take(g)
        rnd += 1
    return picked


def chon_dong(groups: list, q: int = SO_DONG_MOI_O) -> list:
    """Chia theo o (nha may x loai) roi dat thanh dong CSV (chua stt). Dong co '@' bi bo o day — lop chan cuoi."""
    rows = []
    for fac in FACTORIES:
        for loai in LOAI:
            cell = [g for g in groups if g["factory"] == fac and g["loai"] == loai]
            for g in chon_o(cell, q):
                src = nguon_cua(g)
                for n in g["nodes"]:
                    r = {"nha_may": fac, "loai": loai, "ten_goi": g["ten_goi"], "ma": n["code"],
                         "ten_danh_muc": n.get("ten_danh_muc") or n.get("name") or "", "node_id": n["node_id"],
                         "nguon": src, "so_lan_dung": n["freq"], "dung_sai": "", "sua_thanh": ""}
                    if not co_email(r):
                        rows.append(r)
    for i, r in enumerate(rows, 1):
        r["stt"] = i
    return rows


def kiem_dong(rows: list) -> list:
    """Loi hinh dang file (khong can DB): tong dong, moi o, khong '@'."""
    errs = []
    if not TONG_MIN <= len(rows) <= TONG_MAX:
        errs.append("tong %d dong, can %d-%d" % (len(rows), TONG_MIN, TONG_MAX))
    for fac in FACTORIES:
        for loai in LOAI:
            k = sum(1 for r in rows if r["nha_may"] == fac and r["loai"] == loai)
            if k < O_MIN:
                errs.append("o %s / %s chi %d dong (can >= %d)" % (fac, loai, k, O_MIN))
    if any(co_email(r) for r in rows):
        errs.append("co dong chua '@'")
    return errs


def ghi_csv(rows: list, path: str) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    # utf-8-sig: Excel tren Windows chi doc dung tieng Viet khi co BOM
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in COLUMNS})


def doc_csv(path: str) -> list:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ----------------------------------------------------------------------------------------------- doc nguon
def doc_eval(eval_dir: str) -> list:
    """Chi dong `question:` — phan expect co ten cot / so lieu, khong phai cach nguoi dung noi."""
    out = []
    for fn in EVAL_FILES:
        p = os.path.join(eval_dir, fn)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            for ln in f:
                m = re.match(r"\s*-?\s*question:\s*(.+?)\s*$", ln)
                if m:
                    out.append(m.group(1).strip("\"'"))
    return out


def doc_chat() -> list:
    """Noi dung tin nhan nguoi dung trong sun_postgres. CHI cot content — khong user, conversation hay gio."""
    args = shlex.split(os.getenv(CHAT_EXEC_ENV, "").strip() or CHAT_EXEC_DEFAULT)
    sql = "SELECT coalesce(json_agg(content), '[]') FROM messages WHERE role = 'user';\n"
    p = subprocess.run(args + ["-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"], input=sql,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if p.returncode != 0:
        raise RuntimeError("doc chat thoat %d: %s" % (p.returncode, (p.stderr or "").strip()[-500:]))
    return [t for t in json.loads(p.stdout or "[]") if t]


def _json(sql: str, what: str) -> list:
    from app.dw import build_sun_core as bsc
    out = bsc._reader("SELECT coalesce(json_agg(t), '[]') FROM (%s) t" % sql, what).strip()
    return json.loads(out or "[]")


def _lit(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


def _cutoff(table: str, f: str) -> str:
    # 90 ngay tinh tu ngay moi nhat CUA BANG: kho la ban sao ngoai tuyen, hom nay co the chua co du lieu
    return "date > (SELECT max(date) FROM core.%s WHERE factory = %s) - %d" % (table, f, NGAY)


def doc_danh_muc() -> list:
    nodes = []
    for fac in FACTORIES:
        f = _lit(fac)
        scan = "core.fact_production_scan WHERE factory = %s AND %s" % (f, _cutoff("fact_production_scan", f))
        defect = "core.fact_defect WHERE factory = %s AND %s" % (f, _cutoff("fact_defect", f))
        move = "core.fact_stock_move WHERE factory = %s AND %s" % (f, _cutoff("fact_stock_move", f))
        q = {
            "line": """SELECT n.node_id, n.code, n.name, coalesce(s.c, 0) + coalesce(d.c, 0) AS freq
                FROM core.kg_node n
                LEFT JOIN (SELECT line_id AS id, count(*) c FROM {scan} GROUP BY 1) s ON s.id = n.node_id
                LEFT JOIN (SELECT line_id AS id, count(*) c FROM {defect} GROUP BY 1) d ON d.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'line' AND n.state = 'RUNNING'""",
            "công đoạn": """SELECT n.node_id, n.code, n.name, coalesce(s.c, 0) + coalesce(d.c, 0) AS freq,
                       o.lines, o.ws_names
                FROM core.kg_node n
                LEFT JOIN (SELECT process_id AS id, count(*) c FROM {scan} GROUP BY 1) s ON s.id = n.node_id
                LEFT JOIN (SELECT process_id AS id, count(*) c FROM {defect} GROUP BY 1) d ON d.id = n.node_id
                LEFT JOIN (SELECT process_id AS id, array_agg(DISTINCT line_code) AS lines,
                                  array_agg(DISTINCT workstation_name) FILTER (WHERE workstation_name IS NOT NULL
                                                                               AND state = 'RUNNING') AS ws_names
                           FROM core.dim_org WHERE factory = {f} GROUP BY 1) o ON o.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'process' AND n.state = 'RUNNING'""",
            "máy": """SELECT n.node_id, n.code, n.name, e.equipment_class_name AS class_name, coalesce(s.c, 0) AS freq
                FROM core.kg_node n
                JOIN core.dim_equipment e ON e.factory = n.factory AND e.equipment_id = n.node_id
                LEFT JOIN (SELECT workstation_id AS id, count(*) c FROM {scan} GROUP BY 1) s ON s.id = e.workstation_id
                WHERE n.factory = {f} AND n.node_type = 'equipment' AND n.state = 'RUNNING'""",
            # model = nut material ma PO tro toi (model_material_id); ma model cua PO phai trung ma nut (kiem o --kiem)
            "model": """SELECT n.node_id, n.code, n.name, coalesce(p.c, 0) + coalesce(s.c, 0) AS freq
                FROM (SELECT DISTINCT model_material_id AS id FROM core.fact_production_order
                      WHERE factory = {f} AND model_material_id IS NOT NULL) m
                JOIN core.kg_node n ON n.factory = {f} AND n.node_type = 'material' AND n.node_id = m.id
                LEFT JOIN (SELECT model_material_id AS id, count(*) c FROM core.fact_production_order
                           WHERE factory = {f} AND plan_date > (SELECT max(plan_date) FROM core.fact_production_order
                                                                WHERE factory = {f}) - {ngay}
                           GROUP BY 1) p ON p.id = n.node_id
                LEFT JOIN (SELECT model_code AS code, count(*) c FROM {scan} GROUP BY 1) s ON s.code = n.code
                WHERE n.state = 'RUNNING' ORDER BY freq DESC, n.node_id LIMIT {top}""",
            "vật tư": """SELECT n.node_id, n.code, n.name, coalesce(mv.c, 0) + coalesce(d.c, 0) AS freq
                FROM core.kg_node n
                LEFT JOIN (SELECT material_id AS id, count(*) c FROM {move} GROUP BY 1) mv ON mv.id = n.node_id
                LEFT JOIN (SELECT part_material_id AS id, count(*) c FROM {defect} GROUP BY 1) d ON d.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'material' AND n.state = 'RUNNING'
                  AND n.node_id NOT IN (SELECT model_material_id FROM core.fact_production_order
                                        WHERE factory = {f} AND model_material_id IS NOT NULL)
                ORDER BY freq DESC, n.node_id LIMIT {top}""",
            "NCC": """SELECT n.node_id, n.code, n.name, coalesce(mv.c, 0) AS freq
                FROM core.kg_node n
                LEFT JOIN (SELECT partner_id AS id, count(*) c FROM {move} AND move_type = 'purchase' GROUP BY 1) mv
                       ON mv.id = n.node_id
                WHERE n.factory = {f} AND n.node_type = 'partner' AND n.state = 'RUNNING'
                ORDER BY freq DESC, n.node_id LIMIT {top}""",
        }
        for loai, sql in q.items():
            rows = _json(sql.format(f=f, scan=scan, defect=defect, move=move, top=TOP_CANDIDATES, ngay=NGAY),
                         "danh muc %s %s" % (fac, loai))
            for r in rows:
                r.update(factory=fac, loai=loai, node_id=int(r["node_id"]), freq=int(r["freq"] or 0))
                if loai == "công đoạn":
                    lines = ", ".join(x for x in (r.get("lines") or []) if x)
                    ws = sorted(x for x in (r.get("ws_names") or []) if x)
                    r["ten_danh_muc"] = "%s (line %s; trạm: %s)" % (r.get("name") or "", lines or "-",
                                                                   "; ".join(ws[:3]) + (" ..." if len(ws) > 3 else "")
                                                                   if ws else "-")
                if loai == "máy" and r.get("class_name"):
                    r["ten_danh_muc"] = "%s (%s)" % (r.get("name") or "", r["class_name"])
                nodes.append(r)
            log.info("%s %s: %d nut", fac, loai, len(rows))
    return nodes


def kiem_db(rows: list) -> list:
    """SELECT doc lap: moi (nha_may, node_type, node_id) phai co trong core.kg_node VA ma phai dung ma cua nut do."""
    if not rows:
        return ["file rong"]
    vals = ",".join("(%s, %s, %d, %s)" % (_lit(r["nha_may"]), _lit(LOAI[r["loai"]]), int(r["node_id"]), _lit(r["ma"]))
                    for r in rows)
    sql = ("SELECT v.f || ' ' || v.t || ' ' || v.i || ' ' || v.c || ' -> ' || coalesce(n.code, '<khong co nut>') AS x "
           "FROM (VALUES %s) v(f, t, i, c) LEFT JOIN core.kg_node n ON n.factory = v.f AND n.node_type = v.t "
           "AND n.node_id = v.i WHERE n.code IS DISTINCT FROM v.c" % vals)
    return ["khong khop: " + r["x"] for r in _json(sql, "kiem (factory, node_id)")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--xuat", metavar="CSV")
    g.add_argument("--kiem", metavar="CSV")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.xuat:
        here = os.path.dirname(os.path.abspath(__file__))
        eval_q = doc_eval(os.path.join(here, "..", "..", "tests", "eval"))
        chat = doc_chat()
        log.info("eval %d cau, chat %d tin nhan nguoi dung", len(eval_q), len(chat))
        rows = chon_dong(sinh_ung_vien(doc_danh_muc(), chat, eval_q))
        errs = kiem_dong(rows)
        if errs:
            for e in errs:
                log.error(e)
            return 1
        ghi_csv(rows, a.xuat)
        log.info("ghi %d dong -> %s", len(rows), a.xuat)
        path = a.xuat
    else:
        path = a.kiem
    rows = doc_csv(path)
    errs = kiem_dong(rows) + kiem_db(rows)
    for e in errs:
        log.error(e)
    log.info("kiem %s: %d dong, %d loi", path, len(rows), len(errs))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
