# -*- coding: utf-8 -*-
"""3.2 (ATDD) - TEST CHAP NHAN luat kiem tang 1 cho truong `thoi_gian` cua khung: hieu_cau.kiem_khung (thiet ke §4).
Viet TRUOC ma; Muse (G2) lam cho XANH, khong duoc sua file nay. 0 LLM / MES / DB / Redis.

Chu ky hien co: hieu_cau.kiem_khung(obj, cau, ctx=None, khung_truoc=None) -> dict khung da lam sach | None.
  obj = {"kind", "tool", "args", "khung": {"loai_cau", "chi_so", "cum_ky_nguyen_van", ..., "thoi_gian": {...}}}.

Luat (§4), ap bang DUNG luat chuoi con cua cum_ky_nguyen_van (hieu_cau._la_chuoi_con: NFC, bo ky tu an, khong phan biet
hoa thuong, co / khong dau, ranh tu, dai 2..200):
  1. kieu ngoai tap, hoac truong liet ke ngoai tap  -> BO `thoi_gian`.
  2. nguyen_van va moi *_nguyen_van (ke ca khung con tu / den / moc) khong la chuoi con cua cau -> BO `thoi_gian`.
  3. chu so nao ngoai chuoi *_nguyen_van (LLM tu sinh so) -> BO `thoi_gian`.
  4. cum_ky_nguyen_van va thoi_gian.nguyen_van phai cai nay chua cai kia hoac trung nhau; khong -> BO `thoi_gian`.
  5. from / to tu LLM -> BO `thoi_gian` (args.from/to van bi bo nhu cu).
KY VONG: bo DUNG truong `thoi_gian`; phan con lai cua ket qua giong HET khi khung khong co `thoi_gian`.
Khung hop le thi `thoi_gian` duoc GIU (nguyen_van tra ve la doan that trong cau, so sanh khong phan biet hoa thuong).
Cac khung hop le + bien dang tu bo cau tests/du_lieu/cau_kieu_thoi_gian.yaml (co ca chu Han; ratchet bai59 cam chu Han
trong .py).

Gia dinh: co HIEU_CAU_THOI_GIAN dat `bat` trong tien trinh nay; luat kiem khong phu thuoc co (co chi quyet dinh prompt /
duong chay). Neu ma G2 muon kiem tra co thi `bat` va `bong` deu phai giu khung.
Chay: python tests/test_kiem_khung_thoi_gian_chap_nhan.py (tu Backend, python cua .venv)."""
import copy
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"TOOL_SCHEMA_ENABLED": "true", "REDIS_ENABLED": "false", "DATABASE_ENABLED": "false",
                   "HIEU_CAU_THOI_GIAN": "bat"})
import logging  # noqa: E402

logging.disable(logging.CRITICAL)
import yaml  # noqa: E402

fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:300])


try:
    from app.planner import hieu_cau as hc
    kiem_khung = hc.kiem_khung
except Exception as e:  # noqa: BLE001
    print("DO  khong nap duoc hieu_cau.kiem_khung: %s: %s" % (type(e).__name__, e))
    sys.exit(1)


def obj_k(cau, tg, cum=None, args=None, **them):
    k = {"loai_cau": "data", "chi_so": ["oee"]}
    if cum is not None:
        k["cum_ky_nguyen_van"] = cum
    if tg is not None:
        k["thoi_gian"] = tg
    k.update(them)
    o = {"kind": "data", "khung": k}
    if args is not None:
        o["args"] = args
    return o


def kk(o, cau):
    return kiem_khung(copy.deepcopy(o), cau)


def bo_tg(o):
    o2 = copy.deepcopy(o)
    o2["khung"].pop("thoi_gian", None)
    return o2


def thuong(x):
    """Ha chu thuong moi chuoi (kiem_khung tra doan that trong cau, giu hoa thuong cua cau)."""
    if isinstance(x, str):
        return x.lower()
    if isinstance(x, dict):
        return {k: thuong(v) for k, v in x.items()}
    if isinstance(x, list):
        return [thuong(v) for v in x]
    return x


def phai_bo(ten, cau, tg, cum=None, args=None):
    o = obj_k(cau, tg, cum, args)
    co = kk(o, cau)
    goc = kk(bo_tg(o), cau)
    check(ten + ": khung van con (khong bo ca khung)", co is not None and goc is not None, (co, goc))
    if co is None or goc is None:
        return
    check(ten + ": BO thoi_gian", "thoi_gian" not in co, co.get("thoi_gian"))
    check(ten + ": phan con lai giu nguyen", co == goc, {k: (co.get(k), goc.get(k)) for k in set(co) | set(goc)
                                                          if co.get(k) != goc.get(k)})


def phai_giu(ten, cau, tg, cum=None, mong=None):
    o = obj_k(cau, tg, cum)
    co = kk(o, cau)
    goc = kk(bo_tg(o), cau)
    check(ten + ": khung ton tai", co is not None and goc is not None, (co, goc))
    if co is None or goc is None:
        return
    check(ten + ": GIU thoi_gian", thuong(co.get("thoi_gian")) == thuong(mong if mong is not None else tg), co.get("thoi_gian"))
    co2 = {k: v for k, v in co.items() if k != "thoi_gian"}
    check(ten + ": phan con lai giu nguyen", co2 == goc, (co2, goc))


def phai_khong_ro(ten, cau, tg, cum=None, args=None, mong=None):
    # E721 (a): a bad span asks back as khong_ro, carrying the remaining
    # verbatim phrase when the code returns one (mong holds the exact frame).
    o = obj_k(cau, tg, cum, args)
    co = kk(o, cau)
    goc = kk(bo_tg(o), cau)
    check(ten + ": khung van con (khong bo ca khung)", co is not None and goc is not None, (co, goc))
    if co is None or goc is None:
        return
    check(ten + ": khong_ro (E721 a)", thuong(co.get("thoi_gian")) == thuong(mong), co.get("thoi_gian"))
    co2 = {k: v for k, v in co.items() if k != "thoi_gian"}
    check(ten + ": phan con lai giu nguyen", co2 == goc, (co2, goc))


def ky(nv, don_vi="thang", vi_tri="truoc", **k):
    return dict({"kieu": "ky_lich", "nguyen_van": nv, "don_vi": don_vi, "vi_tri": vi_tri}, **k)


# ================================================================ A. khung HOP LE duoc giu (tay)
phai_giu("A1 ky_lich", "lỗi tháng trước", ky("tháng trước"), "tháng trước")
phai_giu("A2 trong_ngay sang gio, cum trung", "sản lượng sáng giờ",
         {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca",
          "ket_thuc": "bay_gio"}, "sáng giờ")
TG_SG = {"kieu": "trong_ngay", "nguyen_van": "sáng giờ", "ngay": {"vi_tri": "nay"}, "bat_dau": "dau_ca", "ket_thuc": "bay_gio"}
phai_giu("A3 cum CHUA thoi_gian.nguyen_van", "lỗi từ sáng giờ", TG_SG, "từ sáng giờ")
phai_giu("A4 thoi_gian.nguyen_van CHUA cum", "lỗi từ sáng giờ", dict(TG_SG, nguyen_van="từ sáng giờ"), "sáng giờ")
phai_giu("A5 khong co cum_ky_nguyen_van", "lỗi sáng giờ", TG_SG, None)
phai_giu("A6 hoa thuong khac cau", "Lỗi HÔM NAY", ky("hôm nay", "ngay", "nay"), "hôm nay")
phai_giu("A7 cau khong dau", "san luong thang truoc", ky("thang truoc"), "thang truoc")
phai_giu("A8 LLM tra co dau, cau khong dau", "san luong thang truoc", ky("tháng trước"), "thang truoc",
         mong=ky("thang truoc"))
phai_giu("A9 khong_co", "sản lượng EOLE", {"kieu": "khong_co"})
phai_giu("A10 khong_ro", "oee hồi mùa gặt", {"kieu": "khong_ro", "nguyen_van": "mùa gặt"})
phai_giu("A11 khoang hai khung con", "sản lượng từ 1/10 đến 15/10",
         {"kieu": "khoang", "nguyen_van": "từ 1/10 đến 15/10",
          "tu": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"},
          "den": {"kieu": "ngay_ten", "nguyen_van": "15/10", "ngay_nguyen_van": "15/10"}}, "từ 1/10 đến 15/10")
phai_giu("A12 gan_day", "lỗi 3 ngày gần đây", {"kieu": "gan_day", "nguyen_van": "3 ngày gần đây", "don_vi": "ngay",
                                                "so_nguyen_van": "3 ngày"}, "3 ngày gần đây")
phai_giu("A13 ca", "sản lượng ca 2 hôm qua", {"kieu": "ca", "nguyen_van": "ca 2 hôm qua", "ca_nguyen_van": "ca 2",
                                               "ngay": {"vi_tri": "truoc"}}, "ca 2 hôm qua")
phai_giu("A14 tu_moc_den_nay", "sản lượng từ đầu tháng tới giờ",
         {"kieu": "tu_moc_den_nay", "nguyen_van": "từ đầu tháng tới giờ", "moc": ky("đầu tháng", "thang", "nay")},
         "từ đầu tháng tới giờ")
# khong co thoi_gian -> khong co khoa
r = kk(obj_k("lỗi tháng trước", None, "tháng trước"), "lỗi tháng trước")
check("A15 khung khong co thoi_gian -> ket qua khong co khoa thoi_gian", r is not None and "thoi_gian" not in r, r)
# args.from / args.to van bi bo (luat cu) ke ca khi thoi_gian hop le
o = obj_k("lỗi tháng trước", ky("tháng trước"), "tháng trước", args={"from": "2026-09-01", "to": "2026-09-30", "top": 5})
r = kk(o, "lỗi tháng trước")
check("A16 args.from/to LLM van bi bo, thoi_gian hop le van giu",
      r is not None and "from" not in r["args"] and "to" not in r["args"] and "thoi_gian" in r, r)

# ================================================================ B. khung SAI -> bo dung truong thoi_gian (tay, >= 20)
LONG = "lỗi " + "x" * 220 + " hôm qua"
phai_bo("B1 kieu la", "sản lượng tuần sau", {"kieu": "tuan_sau", "nguyen_van": "tuần sau"}, "tuần sau")
phai_bo("B2 kieu la ma cum hop le", "sản lượng tuần sau", {"kieu": "ky_lich_x", "nguyen_van": "tuần sau",
                                                          "don_vi": "tuan", "vi_tri": "truoc"}, None)
phai_bo("B3 kieu khong phai chuoi", "lỗi hôm qua", dict(ky("hôm qua", "ngay", "truoc"), kieu=5), "hôm qua")
phai_bo("B4 kieu la list", "lỗi hôm qua", dict(ky("hôm qua", "ngay", "truoc"), kieu=["ky_lich"]), "hôm qua")
phai_bo("B5 ky_lich don_vi ngoai tap", "lỗi tháng trước", ky("tháng trước", "ngay_lam_viec", "truoc"), "tháng trước")
# KHOAN-E631-A (GS E472): 'sau'/'sau_nua' are legal ky_lich vi_tri (future periods) since NGAY-TUAN-SUA-V1-L2,
# so the out-of-tap value is 'mai' (mirrors B10), keeping the case's intent.
phai_bo("B6 ky_lich vi_tri ngoai tap", "lỗi tháng trước", ky("tháng trước", "thang", "mai"), "tháng trước")
phai_bo("B7 ky_lich thieu don_vi", "lỗi tháng trước",
        {"kieu": "ky_lich", "nguyen_van": "tháng trước", "vi_tri": "truoc"}, "tháng trước")
phai_bo("B8 trong_ngay bat_dau la gio do LLM sinh (08:00)", "sản lượng từ 8h đến giờ",
        dict(TG_SG, nguyen_van="từ 8h đến giờ", bat_dau="08:00"), "từ 8h đến giờ")
phai_bo("B9 trong_ngay ket_thuc ngoai tap", "sản lượng sáng giờ", dict(TG_SG, ket_thuc="het_ngay"), "sáng giờ")
phai_bo("B10 trong_ngay ngay.vi_tri ngoai tap", "sản lượng sáng giờ", dict(TG_SG, ngay={"vi_tri": "mai"}), "sáng giờ")
phai_bo("B11 gan_day don_vi ngoai tap", "lỗi 3 phút gần đây",
        {"kieu": "gan_day", "nguyen_van": "3 phút gần đây", "don_vi": "phut", "so_nguyen_van": "3 phút"}, "3 phút gần đây")
phai_bo("B12 gan_day co so do LLM sinh", "lỗi 3 ngày gần đây",
        {"kieu": "gan_day", "nguyen_van": "3 ngày gần đây", "don_vi": "ngay", "so_nguyen_van": "3 ngày", "so": 3},
        "3 ngày gần đây")
phai_bo("B13 gan_day so_nguyen_van khong co trong cau", "lỗi 3 ngày gần đây",
        {"kieu": "gan_day", "nguyen_van": "3 ngày gần đây", "don_vi": "ngay", "so_nguyen_van": "5 ngày"}, "3 ngày gần đây")
phai_bo("B14 gan_day so 7 khong co trong cau", "lỗi mấy ngày gần đây",
        {"kieu": "gan_day", "nguyen_van": "ngày gần đây", "don_vi": "ngay", "so_nguyen_van": "7 ngày"}, "ngày gần đây")
phai_bo("B15 nguyen_van khong phai chuoi con", "lỗi hôm qua", ky("hôm kia", "ngay", "truoc_nua"), "hôm qua")
phai_bo("B16 nguyen_van la so", "lỗi hôm qua", dict(ky("hôm qua", "ngay", "truoc"), nguyen_van=123), "hôm qua")
phai_bo("B17 nguyen_van rong", "lỗi hôm qua", dict(ky("hôm qua", "ngay", "truoc"), nguyen_van=""), "hôm qua")
phai_bo("B18 nguyen_van 1 ky tu", "lỗi a", dict(ky("a", "ngay", "truoc")), None)
phai_bo("B19 nguyen_van qua dai (> 200)", LONG, ky(LONG[4:], "ngay", "truoc"), None)
phai_bo("B20 nguyen_van cat giua tu ('ang nay' trong 'thang nay')", "lỗi tháng này", ky("ang nay", "thang", "nay"), None)
# E721 (a): a lost hour / day span would widen the period, so the frame asks
# back with the remaining verbatim phrase instead of dropping.
phai_khong_ro("B21 gio_bat_dau_nguyen_van khong co trong cau", "sản lượng từ 8h tới giờ",
              dict(TG_SG, nguyen_van="từ 8h tới giờ", bat_dau="gio", gio_bat_dau_nguyen_van="9h"),
              "từ 8h tới giờ", mong={"kieu": "khong_ro", "nguyen_van": "từ 8h tới giờ"})
phai_khong_ro("B22 ngay_nguyen_van khong co trong cau", "lỗi ngày 21/10",
              {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "22/10"},
              "ngày 21/10", mong={"kieu": "khong_ro", "nguyen_van": "ngày 21/10"})
phai_bo("B23 ngay_ten co nam do LLM sinh", "lỗi ngày 21/10",
        {"kieu": "ngay_ten", "nguyen_van": "ngày 21/10", "ngay_nguyen_van": "21/10", "nam": 2025}, "ngày 21/10")
phai_bo("B24 trong_ngay ngay co so do LLM sinh", "sản lượng sáng giờ",
        dict(TG_SG, ngay={"vi_tri": "nay", "ngay": 21}), "sáng giờ")
phai_bo("B25 gia tri liet ke chua so ('truoc2')", "lỗi tháng trước", ky("tháng trước", "thang", "truoc2"), "tháng trước")
phai_bo("B26 thoi_gian mau thuan cum_ky ('thang nay' vs 'hom qua')", "lỗi tháng này hôm qua",
        ky("hôm qua", "ngay", "truoc"), "tháng này")
phai_bo("B27 cum_ky va nguyen_van chi chung mot phan", "lỗi từ sáng giờ tới giờ",
        dict(TG_SG, nguyen_van="sáng giờ tới"), "từ sáng giờ")
phai_bo("B28 co from / to do LLM sinh", "lỗi tháng trước", dict(ky("tháng trước"), **{"from": "2026-09-01", "to": "2026-09-30"}),
        "tháng trước")
phai_bo("B29 chi co from", "lỗi tháng trước", dict(ky("tháng trước"), **{"from": "2026-09-01"}), "tháng trước")
phai_bo("B30 khong_co kem from", "sản lượng EOLE", {"kieu": "khong_co", "from": "2026-01-01"})
phai_bo("B31 khoang: khung con nguyen_van khong phai chuoi con", "sản lượng từ 1/10 đến 15/10",
        {"kieu": "khoang", "nguyen_van": "từ 1/10 đến 15/10",
         "tu": {"kieu": "ngay_ten", "nguyen_van": "1/10", "ngay_nguyen_van": "1/10"},
         "den": {"kieu": "ngay_ten", "nguyen_van": "16/10", "ngay_nguyen_van": "16/10"}}, "từ 1/10 đến 15/10")
phai_bo("B32 khoang: khung con kieu `ca` khong duoc phep", "sản lượng từ ca 1 đến ca 2",
        {"kieu": "khoang", "nguyen_van": "từ ca 1 đến ca 2",
         "tu": {"kieu": "ca", "nguyen_van": "ca 1", "ca_nguyen_van": "ca 1", "ngay": {"vi_tri": "nay"}},
         "den": {"kieu": "ca", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "nay"}}}, "từ ca 1 đến ca 2")
phai_bo("B33 tu_moc: moc kieu `khoang` khong duoc phep", "sản lượng từ 1/10 đến 5/10 tới giờ",
        {"kieu": "tu_moc_den_nay", "nguyen_van": "từ 1/10 đến 5/10 tới giờ",
         "moc": {"kieu": "khoang", "nguyen_van": "từ 1/10 đến 5/10"}}, None)
phai_bo("B34 thoi_gian la chuoi", "lỗi tháng trước", "tháng trước", "tháng trước")
phai_bo("B35 thoi_gian la list", "lỗi tháng trước", [ky("tháng trước")], "tháng trước")
phai_bo("B36 ca_nguyen_van khong co trong cau", "sản lượng ca 2 hôm qua",
        {"kieu": "ca", "nguyen_van": "ca 2 hôm qua", "ca_nguyen_van": "ca 3", "ngay": {"vi_tri": "truoc"}}, "ca 2 hôm qua")
phai_bo("B37 khong_ro nguyen_van bia", "oee hồi mùa gặt", {"kieu": "khong_ro", "nguyen_van": "mùa lúa"})

# ================================================================ C. bo cau YAML (vi / en / ko): moi khung hop le duoc GIU; dot bien -> BO
with open(os.path.join(HERE, "du_lieu", "cau_kieu_thoi_gian.yaml"), encoding="utf-8") as f:
    YAML = yaml.safe_load(f)
check("C0 co du 120 cau YAML", len(YAML) >= 120, len(YAML))

LIET_KE = ("don_vi", "vi_tri", "bat_dau", "ket_thuc")
for i, c in enumerate(YAML):
    cau, tg = c["cau"], c["thoi_gian"]
    ten = "C#%d %s" % (i, cau[:30])
    cum = tg.get("nguyen_van")
    phai_giu(ten + " hop le", cau, tg, cum)
    # dot bien 1: kieu la
    phai_bo(ten + " kieu la", cau, dict(tg, kieu="khac"), cum)
    # dot bien 2: nguyen_van khong phai chuoi con (khong co khong_co)
    if cum:
        # E721 (a): an unresolvable named date asks back in every case (Q19);
        # other kinds still drop a fabricated top verbatim (old rule 2).
        if tg.get("kieu") == "ngay_ten":
            phai_khong_ro(ten + " nguyen_van bia", cau, dict(tg, nguyen_van="zq " + cum), None,
                          mong={"kieu": "khong_ro"})
        else:
            phai_bo(ten + " nguyen_van bia", cau, dict(tg, nguyen_van="zq " + cum), None)
    # dot bien 3: from / to
    phai_bo(ten + " co from/to", cau, dict(tg, **{"from": "2026-10-01", "to": "2026-10-31"}), cum)
    # dot bien 4: so do LLM sinh
    phai_bo(ten + " so LLM sinh", cau, dict(tg, so=5), cum)
    # dot bien 5: truong liet ke ngoai tap (neu khung co)
    for k in LIET_KE:
        if k in tg and isinstance(tg[k], str):
            phai_bo(ten + " %s ngoai tap" % k, cau, dict(tg, **{k: "bia"}), cum)
            break
    # dot bien 6: gan *_nguyen_van mot chuoi khong co trong cau
    for k in sorted(tg):
        if k.endswith("_nguyen_van") and isinstance(tg[k], str):
            # E721 (a): losing a day / month / year span (named date, rule (3))
            # or an hour span (intraday frame, rule (6)) would widen the period,
            # so the frame asks back; any other fake verbatim still drops it.
            if tg.get("kieu") == "ngay_ten" or k in ("gio_bat_dau_nguyen_van",
                                                    "gio_ket_thuc_nguyen_van"):
                phai_khong_ro(ten + " %s bia" % k, cau, dict(tg, **{k: "zq " + tg[k]}), cum,
                              mong={"kieu": "khong_ro", "nguyen_van": tg["nguyen_van"]})
            else:
                phai_bo(ten + " %s bia" % k, cau, dict(tg, **{k: "zq " + tg[k]}), cum)
            break

print("TONG: %d kiem, %d sai (tay: 16 hop le + 37 sai; YAML: %d cau x 6-9 dot bien)" % (total, fails, len(YAML)))
print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))  # dong ket qua chuan cho run_all (_SCORE_RES)
sys.exit(1 if fails else 0)
