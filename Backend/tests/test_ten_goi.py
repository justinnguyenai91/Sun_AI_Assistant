# -*- coding: utf-8 -*-
"""Kiem thu B07a — ung vien ten goi thuc the (app/dw/ten_goi.py) tren du lieu GIA, khong docker / DB / LLM.

Chay:  python tests/test_ten_goi.py      (tu thu muc Backend)
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import ten_goi as tg  # noqa: E402

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)


EMAIL = "banhang.abc@example.vn"

# ------------------------------------------------------------------ 1. chuoi
check("khoa bo dau + gop khoang", tg.khoa("  Chuyền   2 ") == "chuyen 2")
check("khoa NFD = NFC", tg.khoa(unicodedata.normalize("NFD", "Công đoạn")) == tg.khoa("Công đoạn"))
check("khoa đ", tg.khoa("Đầu") == "dau")
texts = [tg.khoa(t) for t in ["xem line CA01 hôm qua", "line ca010 thôi", "Chuyen 2 sao roi", "LINE CA01!"]]
check("dem tron tu", tg.dem_xuat_hien("line CA01", texts) == 2)
check("dem khong dau", tg.dem_xuat_hien("chuyền 2", texts) == 1)
check("dem chuoi rong", tg.dem_xuat_hien("", texts) == 0)

# ------------------------------------------------------------------ 2. luat bien the
v = tg.bien_the_line("CA02", "CASE ASS'Y - B")
for want in ("chuyền 2", "line 2", "ca02", "line CA02", "line case b", "line case"):
    check("line CA02 co '%s' (%s)" % (want, v), want in v)
v = tg.bien_the_line("ASSA", "ASS-Line A")
check("line ASSA khong co 'chuyen N' (%s)" % v, not any(x.startswith("chuyền ") and x[-1].isdigit() for x in v))
check("line ASSA co 'line ass a'", "line ass a" in v)
v = tg.bien_the_may("TMS-012-0001", "ROT01-010", "Laser marking")
check("may so N (%s)" % v, "máy laser marking số 12" in v and "máy TMS-012-0001" in v)
v = tg.bien_the_may("1709BL04-054-0001", "Balance 054C", "")
check("may khong loai -> lay ten (%s)" % v, "máy balance 054c số 54" in v)
check("may khong so", not any("số" in x for x in tg.bien_the_may("ENV-SERVER-0001", "ENV", "ENV")))
check("model RA1", "model RA1" in tg.bien_the_model("10101-RA1"))
check("model ho G5097", "model G5097" in tg.bien_the_model("G5097-HA0-LHD"))
check("model T66638C chi mot", tg.bien_the_model("T66638C") == ["model T66638C"])
check("cong doan mot tram", tg.bien_the_cong_doan("0201", ["Laser printer Rotor"])[0] == "công đoạn laser printer rotor")
check("cong doan nhieu tram -> chi ma", tg.bien_the_cong_doan("1508", ["BAL 1", "BAL 2"]) == ["công đoạn 1508"])
check("ten ngan NCC", tg.ten_ngan_ncc("CTY TNHH DAECHANG RUBBER VIETNAM") == "daechang rubber vietnam")
check("ten ngan NCC 2", tg.ten_ngan_ncc("Hitech mould co.,ltd") == "hitech mould")
check("bien the khong trung", len(tg.bien_the_line("L1", "L1")) == len(set(tg.khoa(x) for x in tg.bien_the_line("L1", "L1"))))

# ------------------------------------------------------------------ 3. loc
check("ten nguoi", tg.giong_ten_nguoi("Nguyen Van An") and tg.giong_ten_nguoi("Huynh Lai"))
check("cong ty khong phai ten nguoi", not tg.giong_ten_nguoi("CTY TNHH ABC VIET NAM"))
check("mot chu khong phai ten nguoi", not tg.giong_ten_nguoi("POSCO"))
check("co so khong phai ten nguoi", not tg.giong_ten_nguoi("ABC 123"))
check("cong ty mang ten nguoi", tg.giong_ten_nguoi("CTY CỔ PHẦN NGÔ HAN"))
check("cong ty ten thuong", not tg.giong_ten_nguoi("CTY TNHH DAECHANG RUBBER VIETNAM"))
check("nut HR", tg.la_nut_hr({"code": "HR01", "name": "Phòng nhân sự"}))
check("nut HR ten", tg.la_nut_hr({"code": "T01", "name": "HR Office"}))
check("ro le HR705 khong phai HR", not tg.la_nut_hr({"code": "SPP-RL", "name": "RƠ LE AC 220V-HR705-4PL"}))
check("co_email", tg.co_email({"a": "x", "b": "y@z"}) and not tg.co_email({"a": 1}))


# ------------------------------------------------------------------ 4. du lieu gia day du
def fake_nodes():
    nodes, nid = [], 0

    def add(fac, loai, code, name, freq, **kw):
        nonlocal nid
        nid += 1
        d = {"factory": fac, "loai": loai, "node_id": nid, "code": code, "name": name, "freq": freq}
        d.update(kw)
        nodes.append(d)
        return d

    for fac in tg.FACTORIES:
        p = "T" if fac == "FAC01" else "D"
        for i in range(1, 9):
            add(fac, "line", "%sL%02d" % (p, i), "LINE%s%d ASS'Y - A" % (p, i), 1000 - i)
            add(fac, "máy", "%sM-%03d-0001" % (p, i), "MC%d" % i, 500 - i, class_name="Press %s%d" % (p, i))
            add(fac, "model", "1010%d-%sA%d" % (i, p, i), "MODEL %d" % i, 900 - i)
            add(fac, "vật tư", "%sV%03d" % (p, i), "BEARING %s%d" % (p, i), 800 - i)
            add(fac, "công đoạn", "%sP%02d" % (p, i), "D0160%02d" % i, 700 - i, ws_names=["Tram %s %d" % (p, i)])
            add(fac, "NCC", "%sN%02d" % (p, i), "CTY TNHH NHA CUNG CAP %s%d" % (p, i), 600 - i)
    # ma line KHONG duy nhat (nhu line TMS): hai nut cung ma TL99 -> "line TL99" mo ho, phai ra ca hai node_id
    a = add("FAC01", "line", "TL99", "ZETA ASS'Y", 5)
    b = add("FAC01", "line", "TL99", "ZETA ASS'Y", 4)
    # cung ma o nha may kia: KHONG duoc gop vao nhom mo ho cua FAC01
    c = add("DJVN1", "line", "TL99", "ZETA ASS'Y", 3)
    # nut tan suat thap nhung co trong chat -> phai duoc chon, nguon chat
    low = add("DJVN1", "máy", "DM-999-0001", "MC999", 0, class_name="Rare press")
    # rac phai bi loc
    hr = add("FAC01", "line", "HR01", "HR Office", 99999)
    mail = add("FAC01", "NCC", "MAIL", "ABC Co., Ltd " + EMAIL, 99999)
    person = add("DJVN1", "NCC", "PERS", "Nguyen Van An", 99999)
    return nodes, (a, b, c, low, hr, mail, person)


nodes, (a, b, c, low, hr, mail, person) = fake_nodes()
chat = ["sản lượng line TL99 hôm qua", "máy DM-999-0001 dừng mấy lần", "gửi " + EMAIL]
groups = tg.sinh_ung_vien(nodes, chat, ["chuyền 2 sao rồi?"])
g99 = [g for g in groups if g["factory"] == "FAC01" and g["loai"] == "line" and g["khoa"] == "line tl99"]
check("nhom line TL99 FAC01 co 2 nut", len(g99) == 1 and {n["node_id"] for n in g99[0]["nodes"]} == {a["node_id"], b["node_id"]})
check("TL99 nha may kia tach rieng", all(c["node_id"] not in {n["node_id"] for n in g["nodes"]}
                                         for g in groups if g["factory"] == "FAC01"))
check("nguon mo ho", g99 and tg.nguon_cua(g99[0]) == "mo_ho")
check("khong nhom nao cua nut HR / ten nguoi",
      not any(n["node_id"] in (hr["node_id"], person["node_id"]) for g in groups for n in g["nodes"]))

rows = tg.chon_dong(groups)
check("tong 96 dong (%d)" % len(rows), len(rows) == 96)
check("kiem_dong sach (%s)" % tg.kiem_dong(rows), tg.kiem_dong(rows) == [])
check("stt lien tuc", [r["stt"] for r in rows] == list(range(1, len(rows) + 1)))
ids = {(r["nha_may"], r["node_id"]) for r in rows}
check("mo ho ra du hai nut", ("FAC01", a["node_id"]) in ids and ("FAC01", b["node_id"]) in ids)
check("mo ho cung ten_goi", {r["nguon"] for r in rows if r["ma"] == "TL99" and r["nha_may"] == "FAC01"
                             and r["ten_goi"] == "line TL99"} == {"mo_ho"})
check("nut it dung nhung co trong chat duoc chon",
      any(r["node_id"] == low["node_id"] and r["nguon"] == "chat" for r in rows))
check("eval 'chuyen 2' -> nguon eval",
      any(r["ten_goi"] == "chuyền 2" and r["nguon"] == "eval" for r in rows))
check("HR khong ra", ("FAC01", hr["node_id"]) not in ids)
check("ten nguoi khong ra", ("DJVN1", person["node_id"]) not in ids and not any("nguyen van" in tg.khoa(r["ten_goi"])
                                                                                 for r in rows))
check("email khong ra", not any(EMAIL in str(v) or "@" in str(v) for r in rows for v in r.values()))
check("node co email (ten nha cung cap) bi bo", ("FAC01", mail["node_id"]) not in ids)
check("moi dong co node_id that", all(isinstance(r["node_id"], int) for r in rows))
for fac in tg.FACTORIES:
    for loai in tg.LOAI:
        k = sum(1 for r in rows if r["nha_may"] == fac and r["loai"] == loai)
        check("o %s/%s >= 5 (%d)" % (fac, loai, k), k >= 5)

# mot nut khong chiem het o: o line FAC01 phai co it nhat 4 nut khac nhau
check("o line da dang", len({r["node_id"] for r in rows if r["nha_may"] == "FAC01" and r["loai"] == "line"}) >= 4)

# kiem_dong bat loi
check("kiem_dong bat o thieu", any("o FAC01 / line" in e for e in
                                   tg.kiem_dong([r for r in rows if not (r["nha_may"] == "FAC01" and r["loai"] == "line")])))
check("kiem_dong bat tong", any("tong" in e for e in tg.kiem_dong(rows[:50])))
bad = [dict(r) for r in rows]
bad[0]["ten_goi"] = "x@y"
check("kiem_dong bat @", any("@" in e for e in tg.kiem_dong(bad)))

# mo ho qua nua o khong ai noi -> bo; nghe trong chat thi van lay
big = [{"factory": "FAC01", "loai": "line", "node_id": i, "code": "X%d" % i, "name": "BIG", "freq": 10 - i,
        "variants": ["line big", "line X%d" % i]} for i in range(6)]
gs = tg.sinh_ung_vien([dict(n) for n in big], [], [])
check("mo ho lon khong nghe -> bo", all(g["khoa"] != "line big" for g in tg.chon_o(gs, 8)))
gs = tg.sinh_ung_vien([dict(n) for n in big], ["line BIG dau"], [])
check("mo ho lon co trong chat -> lay", any(g["khoa"] == "line big" for g in tg.chon_o(gs, 8)))

# model: moi nut mot ten trong o
for fac in tg.FACTORIES:
    mids = [r["node_id"] for r in rows if r["nha_may"] == fac and r["loai"] == "model"]
    check("model %s khong lap nut (%s)" % (fac, mids), len(mids) == len(set(mids)))

# ------------------------------------------------------------------ 4b. vong 2: mo ho tren TOAN BO danh muc
def vt(i, name, freq):
    return {"factory": "DJVN1", "loai": "vật tư", "node_id": i, "code": "G%d-F03" % i, "name": name, "freq": freq}


cand = [vt(1, "LOWER GASKET", 100), vt(2, "UPPER CASE", 90)]
full = [vt(1, "LOWER GASKET", 100), vt(2, "UPPER CASE", 90), vt(3, "LOWER GASKET ", 0), vt(4, "lower gasket", 0)]
gs = tg.sinh_ung_vien(cand, [], [], full)
glg = [g for g in gs if g["khoa"] == "lower gasket"]
check("lower gasket gom ca nut ngoai top", glg and {n["node_id"] for n in glg[0]["nodes"]} == {1, 3, 4})
check("lower gasket mo_ho", glg and tg.nguon_cua(glg[0]) == "mo_ho")
check("chi sinh nhom cho ung vien", not any(g["khoa"] == "vat tu g3-f03" for g in gs))
picked = tg.chon_o(gs, 8)
ids_lg = [n["node_id"] for g in picked if g["khoa"] == "lower gasket" for n in g["nodes"]]
check("chon mo ho thi xuat du 3 nut", sorted(ids_lg) == [1, 3, 4])
rr = [{"nha_may": "DJVN1", "loai": "vật tư", "ten_goi": g["ten_goi"], "node_id": n["node_id"],
       "nguon": tg.nguon_cua(g)} for g in picked for n in g["nodes"]]
check("kiem_mo_ho sach", tg.kiem_mo_ho(rr, full) == [])
check("kiem_mo_ho bat thieu nut", any("thieu" in e for e in tg.kiem_mo_ho([r for r in rr if r["node_id"] != 4], full)))
bad = [dict(r, nguon="tan_suat") if r["node_id"] == 1 and r["ten_goi"] == "lower gasket" else r for r in rr]
check("kiem_mo_ho bat nguon sai", any("nguon" in e for e in tg.kiem_mo_ho(bad, full)))
# lo ra ban vong 1: chi xet ung vien -> 1 nut, tan_suat; kiem tren toan bo phai bat
v1 = [{"nha_may": "DJVN1", "loai": "vật tư", "ten_goi": "lower gasket", "node_id": 1, "nguon": "tan_suat"}]
check("kiem_mo_ho bat loi vong 1", tg.kiem_mo_ho(v1, full) != [])
check("kiem_mo_ho nut la", any("khong co" in e for e in tg.kiem_mo_ho([dict(v1[0], node_id=99)], full)))

# vat tu: ten ngan
check("vt cat quy cach", tg.ten_ngan_vat_tu("S/A HYBRID [IPI90] [600W] (P42QR NISSAN) M2") == "s/a hybrid")
check("vt ngoac tron", tg.ten_ngan_vat_tu("CASING ( Black painting)") == "casing")
check("vt toi da 3 chu", tg.ten_ngan_vat_tu("CONDENSER MPFC Blue 1.0?") == "condenser mpfc blue")
check("vt gach duoi", tg.ten_ngan_vat_tu("S/A BRACKET_STEEL SHAFT") == "s/a bracket steel")
check("vt bien the", tg.bien_the_vat_tu("G5591-F03", "LOWER GASKET") == ["lower gasket", "vật tư G5591-F03"])
check("vt ten ngan xep truoc", tg._thu_tu(vt(5, "LOWER GASKET", 10)) < tg._thu_tu(vt(6, "WIRE HARNESS [NISSAN]", 999)))
check("co dung xep truoc khong dung", tg._thu_tu(dict(vt(7, "A", 1), loai="máy")) < tg._thu_tu(dict(vt(8, "A", 0),
                                                                                                    loai="máy")))

# NCC: noi bo + cat hau to
for name, code in (("DONGJIN VIETNAM JSC", "1DJV"), ("Dong Jin Electric & Machinery Co., Ltd", "DJEM"),
                   ("DJVN-TEMP", "DJVN"), ("DONG JIN MOTOR INDUSTRY CO.,LTD", "DJMS")):
    check("noi bo: %s" % name, tg.la_ncc_noi_bo({"name": name, "code": code}))
check("POSCO khong noi bo", not tg.la_ncc_noi_bo({"name": "POSCO", "code": "POSC"}))
check("ten ngan IMI (%s)" % tg.ten_ngan_ncc("Integrated Micro-Electronics Inc. (IMI) | Botevgrad, Bulgaria"),
      tg.ten_ngan_ncc("Integrated Micro-Electronics Inc. (IMI) | Botevgrad, Bulgaria") == "integrated micro-electronics imi")
check("ten ngan box-pak", tg.ten_ngan_ncc("CTY TNHH BOX-PAK VN") == "box-pak vn")
check("ho kinh doanh", tg.giong_ten_nguoi("HỘ KINH DOANH TRẦN NGỌC QUÝ") and tg.giong_ten_nguoi("Cửa hàng Lan"))
check("ncc noi bo khong ra", not any(tg.la_ncc_noi_bo({"name": r["ten_danh_muc"], "code": r["ma"]})
                                     for r in tg.chon_dong(tg.sinh_ung_vien(
                                         [{"factory": "FAC01", "loai": "NCC", "node_id": 1, "code": "1DJV",
                                           "name": "DONGJIN VIETNAM JSC", "freq": 9}], [], []))))

# o it nut: 5 line -> 5 dong, moi line mot lan, du chat nhac mot line nhieu ten
five = [{"factory": "FAC01", "loai": "line", "node_id": i, "code": "%s01" % c, "name": "%s ASS'Y - A" % c,
         "freq": 100 - i} for i, c in enumerate(["SA", "RA", "CA", "MO", "BA"], 1)]
gs = tg.sinh_ung_vien(five, ["line CA01", "line CA01 nhe", "ca01", "line case"], [])
cell = [g for g in gs if g["factory"] == "FAC01" and g["loai"] == "line"]
check("so_dong_o = so nut", tg.so_dong_o(cell) == 5)
pk = tg.chon_o(cell, tg.so_dong_o(cell))
pid = [n["node_id"] for g in pk for n in g["nodes"]]
check("5 line moi line mot lan (%s)" % pid, sorted(pid) == [1, 2, 3, 4, 5])
check("ten co tu goi truoc ma tran", any(g["ten_goi"] == "line CA01" for g in pk)
      and not any(g["ten_goi"] == "ca01" for g in pk))
check("so_dong_o toi thieu O_MIN", tg.so_dong_o(cell[:1]) == tg.O_MIN)

# boc / mo o CSV
for s in ("-RA1", "=1+1", "'abc", "''=x", "@x", "\tx", "binh thuong", ""):
    check("boc/mo khu nhau %r" % s, tg.mo_o(tg.boc_o(s)) == s)
check("boc o nguy hiem", tg.boc_o("-RA1") == "'-RA1" and tg.boc_o(5) == "5")

# ------------------------------------------------------------------ 4c. vong 3-4: tu khoa nguoi dung go tren MES
s = tg.sql_tu_khoa("2026-09-30")
check("sql tu khoa read only + rollback", s.startswith("BEGIN READ ONLY;") and s.rstrip().endswith("ROLLBACK;"))
check("sql tu khoa moc 365 ngay", "DATE '2026-09-30' - 365" in s)
low = s.lower()
check("sql khong doc cot nguoi dung / url", not any(c in low for c in ("i_user_id", "i_url", "i_remote_address",
                                                                        "additional_info", "i_description")))
check("sql khong co khoa password/email", "password" not in low and "email" not in low)
check("sql khong doc khoa danh sach (equipmentCodes)", "equipmentcodes" not in low)
check("sql cam *Name ten nguoi", "user|employee" in s and "Name$" in s)
check("sql gop dem trong DB", "count(*)" in s and "group by" in low)
check("sql gioi han do dai param", "length(i_param) BETWEEN 3 AND %d" % tg.TU_KHOA_PARAM_MAX in s)

# phan loai khoa tham so
check("go tay", all(tg.la_khoa_go_tay(k) for k in ("searchKeyword", "keyword", "search", "materialName", "lineName")))
check("chon", not any(tg.la_khoa_go_tay(k) for k in ("materialCode", "supplier", "lineCode", "Name")))
check("khoa hop le", all(tg.khoa_tham_so_hop_le(k) for k in ("materialName", "supplier", "searchKeyword", "code")))
check("khoa cam", not any(tg.khoa_tham_so_hop_le(k) for k in ("userName", "employeeName", "fullName", "pageName",
                                                             "fileName", "equipmentCodes", "password", "email",
                                                             "Name", "createdByName")))

kw = tg.gop_tu_khoa([
    {"src": "q", "k": "materialName", "v": "lower+gasket", "n": 3},
    {"src": "j", "k": "searchKeyword", "v": "Lower Gasket", "n": 5},
    {"src": "q", "k": "materialCode", "v": "lower%20gasket", "n": 2},
    {"src": "q", "k": "materialCode", "v": "G5591%2DF03", "n": 2},
    {"src": "q", "k": "equipmentCode", "v": "TMS-012-0001%2CTMS-016-0001", "n": 4},
    {"src": "q", "k": "equipmentCodes", "v": "TMS-012-0001", "n": 21000},
    {"src": "q", "k": "userName", "v": "Nguyen Van A", "n": 9},
    {"src": "q", "k": "supplier", "v": "ban%40hang.vn", "n": 9},
    {"src": "j", "k": "searchKeyword", "v": "  ", "n": 1},
    {"src": "q", "k": "code", "v": "ab", "n": 7},
    {"src": "q", "k": "code", "v": "x" * 200, "n": 1},
])
lg = kw.get("lower gasket", {})
check("gop theo ten khoa (%s)" % lg, lg.get("keys") == {"materialName": 3, "searchKeyword": 5, "materialCode": 2})
check("so go / chon", tg.so_go_chon(lg) == (8, 2))
check("dang hien nhieu nhat", lg.get("hien") == "Lower Gasket")
check("giai ma %xx", kw.get("g5591-f03", {}).get("keys") == {"materialCode": 2})
check("bo gia tri co dau phay", "tms-012-0001" not in kw and "tms-016-0001" not in kw)
check("bo khoa danh sach / ten nguoi", "nguyen van a" not in kw)
check("bo email", not any("@" in v["hien"] or "hang.vn" in k for k, v in kw.items()))
check("bo ngan / rong / qua dai", "ab" not in kw and not any(len(k) > tg.TU_KHOA_GIA_TRI_MAX for k in kw))
check("phan_tich_raw", tg.phan_tich_raw("FAC01=raw_tms_20260930,DJVN1=raw_djvn_20261001")
      == {"FAC01": "raw_tms_20260930", "DJVN1": "raw_djvn_20261001"})
for bad in ("TMS=raw_tms_20260930", "FAC01=raw_tms_20260930,FAC01=raw_tms_20261001"):
    try:
        tg.phan_tich_raw(bad)
        check("phan_tich_raw phai loi: %s" % bad, False)
    except ValueError:
        pass


def K(go=0, chon=0, hien="x"):
    keys = {}
    if go:
        keys["searchKeyword"] = go
    if chon:
        keys["materialCode"] = chon
    return {"hien": hien, "keys": keys}


# tu khoa vao nhom: go tay khac ma -> go_tay; go dung ma / chon -> tan suat chon; uu tien go tay > chat > chon > fact
kn = [vt(11, "LOWER GASKET", 5), vt(12, "LOWER GASKET", 0), vt(13, "UPPER CASE", 100), vt(14, "FAN NATURAL", 50)]
kn += [vt(20 + i, "PART %d" % i, 40 - i) for i in range(8)]
kws = {"DJVN1": {"lower gasket": K(go=8, chon=2, hien="Lower Gasket"),
                 "g14-f03": K(go=30, chon=3, hien="G14-F03"),          # go dung ma -> chi la tan suat
                 "g27-f03": K(chon=500, hien="G27-F03"),                 # chon nhieu nhat -> xep dau vong tan suat
                 "khong co trong danh muc": K(go=99, hien="khong co trong danh muc")},
       "FAC01": {"g14-f03": K(go=77, hien="G14-F03")}}
check("loc_da_khop chi giu tu khoa khop", set(tg.loc_da_khop(kws, kn)["DJVN1"]) == {"lower gasket", "g14-f03",
                                                                                    "g27-f03"})
check("loc_da_khop nha may khong co nut", tg.loc_da_khop(kws, kn)["FAC01"] == {})
gs = tg.sinh_ung_vien(kn[:6], ["upper case dang loi"], [], kn, kws)
gk = {g["khoa"]: g for g in gs}
check("go dung ma khong thanh nhom go tay", not gk.get("g14-f03", {}).get("tu_khoa"))
by_id = {n["node_id"]: n for n in kn}
check("go dung ma + chon -> tan suat chon cua nut", by_id[14]["chon"] == 33)
check("chon ma nut ngoai ung vien", by_id[27]["chon"] == 500)
check("go tay khop ten mo ho -> du 2 nut", {n["node_id"] for n in gk.get("lower gasket", {}).get("nodes", [])}
      == {11, 12} and gk["lower gasket"]["tu_khoa"] == 8)
check("go tay mo ho: phan chon cong vao nut", by_id[11]["chon"] == 2 and by_id[12]["chon"] == 2)
check("tu khoa khong khop danh muc khong vao", "khong co trong danh muc" not in gk)
check("goi lai khong cong don chon", tg.sinh_ung_vien(kn[:6], [], [], kn, kws) and by_id[14]["chon"] == 33)
gs = tg.sinh_ung_vien(kn[:6], ["upper case dang loi"], [], kn, kws)
dong = tg.chon_dong(gs)
dv = [r for r in dong if r["nha_may"] == "DJVN1" and r["loai"] == "vật tư"]
src = [r["nguon"] for r in dv]
check("o vat tu: go tay (mo ho) dau tien (%s)" % [(r["ten_goi"], r["nguon"]) for r in dv[:4]],
      dv and tg.khoa(dv[0]["ten_goi"]) == "lower gasket")
check("go tay mo ho: so lan go o ca hai dong", all(r["so_lan_dung"] == 8 for r in dv if r["node_id"] in (11, 12)))
check("chat sau go tay", "chat" in src and src.index("chat") == 2)
r14 = [r for r in dv if r["node_id"] == 14]
check("nguon chon, so_lan_dung = so lan chon (%s)" % r14, r14 and r14[0]["nguon"] == "chon"
      and r14[0]["so_lan_dung"] == 33)
ich = [i for i, x in enumerate(src) if x == "chon"]
its = [i for i, x in enumerate(src) if x == "tan_suat"]
check("chon truoc tan suat fact", ich and (not its or max(ich) < min(its)))
check("khong dong go tay nao chua khop", not any("khong co" in r["ten_goi"] for r in dong))
check("kiem_mo_ho nhan nhom tu khoa", tg.kiem_mo_ho(dv, kn) == [])
check("khoa_cua_nut bo tu goi", "ra1" in tg.khoa_cua_nut({"factory": "FAC01", "loai": "model", "node_id": 1,
                                                          "code": "10101-RA1", "name": "ROTOR", "freq": 1}))
check("khoa ngan khong lay", "2" not in tg.khoa_cua_nut({"factory": "FAC01", "loai": "line", "node_id": 1,
                                                         "code": "CA02", "name": "CASE", "freq": 1}))

# vong 5: go tay trung het ten danh muc DAY DU (> 3 tu hoac co [ ( _) -> chi la tan suat chon
check("ten day du > 3 tu", tg.la_ten_day_du("CÔNG TY TNHH SX VÀ TM THANH LUÂN"))
check("ten day du co [", tg.la_ten_day_du("EOLE MOTOR [P42QR]") and tg.la_ten_day_du("A (B)")
      and tg.la_ten_day_du("S/A BRACKET_STEEL"))
check("ten ngan khong phai day du", not tg.la_ten_day_du("FRONT FLANGE") and not tg.la_ten_day_du("MOTOR CASE AB"))
fn = [vt(41, "EOLE BRUSHLESS MOTOR [P42QR NISSAN M2]", 5), vt(42, "CÔNG TY TNHH SX VÀ TM THANH LUÂN", 4),
      vt(43, "FRONT FLANGE", 3), vt(44, "MAGNET BONDING SHEET", 2)]
fk = {"DJVN1": {tg.khoa(fn[0]["name"]): K(go=14, chon=1, hien=fn[0]["name"]),
                tg.khoa(fn[1]["name"]): K(go=5, hien=fn[1]["name"]),
                "front flange": K(go=9, hien="front flange"),
                "magnet bonding sheet": K(go=6, hien="magnet bonding sheet"),
                "eole brushless motor": K(go=3, hien="EOLE BRUSHLESS MOTOR")}}
gs = tg.sinh_ung_vien(fn, [], [], fn, fk)
gk = {g["khoa"]: g for g in gs}
by_id = {n["node_id"]: n for n in fn}
check("ten day du co [ -> khong go tay", not gk.get(tg.khoa(fn[0]["name"]), {}).get("tu_khoa"))
check("ten day du co [ -> tan suat chon", by_id[41]["chon"] == 15)
check("ten day du > 3 tu -> tan suat chon", by_id[42]["chon"] == 5
      and not gk.get(tg.khoa(fn[1]["name"]), {}).get("tu_khoa"))
check("ten ngan trung het van la go tay", gk.get("front flange", {}).get("tu_khoa") == 9 and by_id[43]["chon"] == 0)
check("3 tu khong ngoac van la go tay", gk.get("magnet bonding sheet", {}).get("tu_khoa") == 6)
check("go mot phan ten dai van la go tay", gk.get("eole brushless motor", {}).get("tu_khoa") == 3
      or "eole brushless motor" not in {k for (_f, _l, k) in tg.lap_chi_muc(fn)})
cd5 = {"factory": "FAC01", "loai": "công đoạn", "node_id": 51, "code": "0428", "name": "D016028", "freq": 1,
       "ws_names": ["Assemble Cass Ass'y and Stator Assy and bolting"]}
check("cong doan: ten tram day du -> trung danh muc", tg.trung_danh_muc(tg.khoa(cd5["ws_names"][0]), cd5))
check("cong doan: ten tram ngan khong", not tg.trung_danh_muc("balance machine",
                                                               dict(cd5, ws_names=["Balance machine"])))
rows5 = tg.chon_dong(gs, 8)
check("dong ten day du nguon chon", any(r["node_id"] == 41 and r["nguon"] == "chon" and r["so_lan_dung"] == 15
                                        for r in rows5))
check("khong dong go_tay nao la ten day du", not any(r["nguon"] == "go_tay" and tg.la_ten_day_du(r["ten_goi"])
                                                      for r in rows5))

# NCC noi bo chu SP xac nhan
for code, name in (("PRTM", "PRESS-TMS"), ("GL01", "G-Line")):
    check("noi bo DJVN %s" % code, tg.la_ncc_noi_bo({"factory": "DJVN1", "code": code, "name": name}))
check("PPLC la cong ty, giu", not tg.bi_loc({"factory": "FAC01", "loai": "NCC", "code": "PPLC",
                                            "name": "Công Ty TNHH MTV Phương Phương Linh"}))

# ------------------------------------------------------------------ 5. CSV + nguon doc (tam, tu xoa)
t = tempfile.mkdtemp(prefix="sun_test_ten_goi_")
try:
    p = os.path.join(t, "sub", "ung-vien.csv")
    tg.ghi_csv(rows, p)
    raw = open(p, "rb").read()
    check("BOM", raw.startswith(b"\xef\xbb\xbf"))
    check("khong @ trong file", b"@" not in raw)
    back = tg.doc_csv(p)
    check("cot dung thu tu", list(back[0].keys()) == tg.COLUMNS)
    check("so dong doc lai", len(back) == len(rows))
    check("dung_sai / sua_thanh trong", all(r["dung_sai"] == "" and r["sua_thanh"] == "" for r in back))
    check("tieng Viet giu nguyen", any(r["loai"] == "công đoạn" for r in back))
    check("kiem_dong tren file doc lai", tg.kiem_dong(back) == [])

    # kiem_db: SQL noi theo (factory, node_type, node_id) va so ma — gia lap _json, khong DB
    seen = {}

    def fake_json(sql, what):
        seen["sql"] = sql
        return [{"f": "FAC01", "typ": "line", "i": 1, "c": "TL01", "code": "TL02"},
                {"f": "FAC01", "typ": "process", "i": 10, "c": "208", "code": "0208"},   # Excel lam roi so 0 dau
                {"f": "FAC01", "typ": "process", "i": 11, "c": "99", "code": "0499"},    # khac that, khong phai so 0
                {"f": "FAC01", "typ": "line", "i": 9, "c": "X9", "code": None}]

    old = tg._json
    tg._json = fake_json
    try:
        errs = tg.kiem_db(back[:3])
    finally:
        tg._json = old
    check("kiem_db mat so 0 dau chi canh bao (%s)" % errs, not any(" 208 " in e for e in errs))
    check("kiem_db khac that van loi", any(" 99 " in e for e in errs) and any("<khong co nut>" in e for e in errs)
          and len(errs) == 3)
    check("mat_so_0", tg.mat_so_0("208", "0208") and tg.mat_so_0("8", "0008") and not tg.mat_so_0("0208", "0208")
          and not tg.mat_so_0("2080", "0208") and not tg.mat_so_0("208", None) and not tg.mat_so_0("0208", "208"))

    # kiem_tho: tieu de, so cot, o chua boc tren dia
    check("kiem_tho sach", tg.kiem_tho(tg.COLUMNS, [["1"] * len(tg.COLUMNS)]) == [])
    check("kiem_tho tieu de sai", tg.kiem_tho(tg.COLUMNS[:-1], []) != [])
    check("kiem_tho thieu cot", tg.kiem_tho(tg.COLUMNS, [["1"]]) != [])
    check("kiem_tho o chua boc", tg.kiem_tho(tg.COLUMNS, [["=1"] + [""] * (len(tg.COLUMNS) - 1)]) != [])
    check("kiem_tho o da boc", tg.kiem_tho(tg.COLUMNS, [["'=1"] + [""] * (len(tg.COLUMNS) - 1)]) == [])
    check("kiem_tho NUL", tg.kiem_tho(tg.COLUMNS, [["a\x00b"] + [""] * (len(tg.COLUMNS) - 1)]) != [])
    check("kiem_tho xuong dong trong o van duoc", tg.kiem_tho(tg.COLUMNS, [["a\nb"] + [""] * (len(tg.COLUMNS) - 1)]) == [])
    # vong 7: mat_so_0 chi cho ma toan so; node_id chi [0-9]; trung theo khoa(ten_goi)
    check("mat_so_0 ma co chu la ma sai", not any(tg.mat_so_0(a_, b_) for a_, b_ in
                                                  (("6S1", "06S1"), ("A", "0A"), ("1E5", "01E5"), ("", "0"),
                                                   ("", "00"), ("²", "0²"))))
    r7 = [dict(r) for r in rows]
    r7[0]["node_id"] = "²"
    check("kiem_dong node_id '²'", any("node_id" in e for e in tg.kiem_dong(r7)))
    r7 = [dict(r) for r in rows] + [dict(rows[0], ten_goi=" " + str(rows[0]["ten_goi"]).upper() + " ")]
    check("kiem_dong trung theo khoa(ten_goi)", any("trung" in e for e in tg.kiem_dong(r7)))
    # --kiem tren file that: doc_csv_tho tra dung tieu de va dong nguyen
    hd, rw, rr = tg.doc_csv_tho(p)
    check("doc_csv_tho", hd == tg.COLUMNS and len(rw) == len(rr) == len(rows))
    s = seen.get("sql", "")
    check("kiem_db noi factory + node_id", "n.factory = v.f" in s and "n.node_id = v.i" in s and "n.node_type = v.t" in s)
    check("kiem_db so ma", "IS DISTINCT FROM v.c" in s)
    check("kiem_db model -> material", "'material'" in s or not any(r["loai"] == "model" for r in back[:3]))
    check("kiem_db bao loi", errs and errs[0].startswith("khong khop"))
    check("kiem_db file rong", tg.kiem_db([]) == ["file rong"])

    ev = os.path.join(t, "eval")
    os.makedirs(ev)
    with open(os.path.join(ev, "cases_a.yaml"), "w", encoding="utf-8") as f:
        f.write('cases:\n  - id: A1\n    question: "chuyền 2 sao rồi?"\n    expect:\n      note: "line CA01"\n'
                "  - question: 'máy TMS-012-0001'\n")
    q = tg.doc_eval(ev)
    check("doc_eval chi question (%s)" % q, q == ["chuyền 2 sao rồi?", "máy TMS-012-0001"])

    # doc_chat: lenh gia thay psql — ghi lai SQL nhan duoc, tra JSON
    sqlf = os.path.join(t, "sql.txt")
    os.environ[tg.CHAT_EXEC_ENV] = ("sh -c 'cat > \"%s\"; printf \"%%s\" \"[\\\"line CA01\\\", null, \\\"\\\"]\"' x"
                                    % sqlf)
    try:
        msgs = tg.doc_chat()
    finally:
        os.environ.pop(tg.CHAT_EXEC_ENV, None)
    check("doc_chat parse (%s)" % msgs, msgs == ["line CA01"])
    sql = open(sqlf, encoding="utf-8").read()
    check("doc_chat chi cot content, role user", "json_agg(content)" in sql and "role = 'user'" in sql)
    check("doc_chat khong lay nguoi dung", not any(w in sql.lower() for w in ("user_id", "email", "conversation", "name")))

    # doc_tu_khoa: DW_PG_EXEC gia — ghi SQL nhan duoc, tra JSON gop dem; ten DB la bi chan truoc khi chay gi
    sqlk = os.path.join(t, "kw.sql")
    old_exec = os.environ.get("DW_PG_EXEC")
    os.environ["DW_PG_EXEC"] = ("sh -c 'cat > \"%s\"; printf \"%%s\" \"[{\\\"src\\\":\\\"q\\\",\\\"k\\\":\\\"materialCode\\\","
                                "\\\"v\\\":\\\"G5591%%2DF03\\\",\\\"n\\\":4}]\"' x" % sqlk)
    try:
        got = tg.doc_tu_khoa({"DJVN1": "raw_djvn_20261001"})
        try:
            tg.doc_tu_khoa({"DJVN1": "sun_core; DROP"})
            check("ten DB la phai loi", False)
        except ValueError:
            pass
    finally:
        if old_exec is None:
            os.environ.pop("DW_PG_EXEC", None)
        else:
            os.environ["DW_PG_EXEC"] = old_exec
    check("doc_tu_khoa (%s)" % got, got == {"DJVN1": {"g5591-f03": {"hien": "G5591-F03",
                                                                      "keys": {"materialCode": 4}}}})
    # file tam: ghi trong mkdtemp rieng, doc lai y nguyen, quyen 600; xoa bang chinh bien duong dan
    kp = tg.ghi_tu_khoa_tam(got)
    try:
        check("file tu khoa nam trong mkdtemp rieng", os.path.basename(os.path.dirname(kp)).startswith("sun_b07_tu_khoa_")
              and not os.path.abspath(kp).startswith(os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))))
        check("file tu khoa doc lai", tg.doc_tu_khoa_tam(kp) == got)
        check("file tu khoa quyen 600", (os.stat(kp).st_mode & 0o777) == 0o600)
        # file sua tay: khoa cam bi bo khi doc, muc chi con khoa cam thi bo ca muc; so am / chuoi -> ValueError
        with open(kp, "w", encoding="utf-8") as f:
            json.dump({"DJVN1": {"a1": {"hien": "A1", "keys": {"password": 3, "materialCode": 2}},
                                 "b1": {"hien": "B1", "keys": {"userName": 9}}}}, f)
        check("file tu khoa bo khoa cam", tg.doc_tu_khoa_tam(kp) == {"DJVN1": {"a1": {"hien": "A1",
                                                                                      "keys": {"materialCode": 2}}}})
        for bad in ({"DJVN1": {"a1": {"hien": "A1", "keys": {"materialCode": -1}}}},
                    {"DJVN1": {"a1": {"hien": 5, "keys": {}}}}, {"TMS": {}}, [1]):
            with open(kp, "w", encoding="utf-8") as f:
                json.dump(bad, f)
            try:
                tg.doc_tu_khoa_tam(kp)
                check("file tu khoa sai phai ValueError: %s" % bad, False)
            except ValueError:
                pass
        check("main --tu-khoa-file sai -> 2", tg.main(["--xuat", os.path.join(t, "x.csv"), "--tu-khoa-file", kp]) == 2)
        check("so_go_chon bo khoa cam / so am", tg.so_go_chon({"hien": "x", "keys": {"password": 5, "search": 2,
                                                                                    "supplier": -3, "code": 4}})
              == (2, 4))
    finally:
        shutil.rmtree(os.path.dirname(kp))
    check("doc_tu_khoa moc tu ten DB", "DATE '2026-10-01' - 365" in open(sqlk, encoding="utf-8").read())
finally:
    shutil.rmtree(t)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
