# -*- coding: utf-8 -*-
"""B56c — phan loai pham vi (bang tinh PHAM_VI) + sinh viec / cau hoi / dem CAM tu job ra soat (app.ra_soat).
Khong DB, khong Groq: doc_du_lieu bi thay bang ham tra dong gia, LLM gia chon ma theo tu khoa trong cau hoi.
Chi ghi vao thu muc tempfile.mkdtemp().
Chay: python tests/test_ra_soat_phan_loai.py (tu thu muc Backend).
"""
import csv
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app import ra_soat as rs  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def rec(q, ma="y_dinh_sai", gt="Hiểu sai ý", nhom=("down",), rid=None, nha_may="FAC01", cd=True):
    rec._n = getattr(rec, "_n", 0) + 1
    r = {"request_id": rid or "req%d" % rec._n, "nhom": list(nhom), "cau_hoi": q, "nha_may": nha_may,
         "chan_doan": ({"nguyen_nhan": ma, "giai_thich": gt, "pham_vi": None, "loi": None} if cd else None)}
    return r


# ============================================================================ bang tinh
nhom_cua = {}
for ma in rs.MA_NGUYEN_NHAN + (rs.KHONG_RO,):
    check("ma %s co trong PHAM_VI" % ma, ma in rs.PHAM_VI)
    check("ma %s thuoc dung mot nhom hop le" % ma, rs.PHAM_VI.get(ma) in ("tu_lam", "hoi", "cam"))
check("PHAM_VI khong thua ma ngoai danh sach",
      set(rs.PHAM_VI) == set(rs.MA_NGUYEN_NHAN) | {rs.KHONG_RO})
check("tu_lam dung 7 ma duyet", {m for m, g in rs.PHAM_VI.items() if g == "tu_lam"} ==
      {"tu_dong_nghia", "y_dinh_sai", "hoi_lai_chua_ro", "thong_diep_kho_hieu", "loi_ma", "cham", "hien_thi"})
check("hoi = thieu_du_lieu, luat_nghiep_vu, khac, khong_ro", {m for m, g in rs.PHAM_VI.items() if g == "hoi"} ==
      {"thieu_du_lieu", "luat_nghiep_vu", "khac", "khong_ro"})
check("cam = ngoai_pham_vi", {m for m, g in rs.PHAM_VI.items() if g == "cam"} == {"ngoai_pham_vi"})
check("ma la -> hoi", rs.pham_vi_cua("ma_bi_bia") == "hoi" and rs.pham_vi_cua(None) == "hoi")

# ============================================================================ gan_pham_vi: 3 nhom + null
rs_ = [rec("aaaa", "loi_ma"), rec("bbbb", "luat_nghiep_vu"), rec("cccc", "ngoai_pham_vi"), rec("dddd", cd=False),
       rec("eeee", ma=None, gt=None)]
rs_[4]["chan_doan"]["loi"] = "429 — dừng sớm"
d = rs.gan_pham_vi(rs_)
check("dem 3 nhom + chua phan loai (%s)" % d, d == {"tu_lam": 1, "hoi": 1, "cam": 1, "chua_phan_loai": 2})
check("pham_vi gan dung", [r["chan_doan"]["pham_vi"] for r in rs_[:3]] == ["tu_lam", "hoi", "cam"])
check("chua chan doan -> chan_doan van None", rs_[3]["chan_doan"] is None)
check("loi Groq -> pham_vi null", rs_[4]["chan_doan"]["pham_vi"] is None)
# LLM khong quyet pham vi: pham_vi LLM tu dien vao bi ghi de bang bang tinh
x = rec("ffff", "ngoai_pham_vi")
x["chan_doan"]["pham_vi"] = "tu_lam"
rs.gan_pham_vi([x])
check("bang tinh ghi de pham_vi khac", x["chan_doan"]["pham_vi"] == "cam")

# ============================================================================ sinh_viec: gop
g = [rec("sản lượng line A hôm qua", "tu_dong_nghia", rid="r1"),
     rec("sản lượng line A hôm qua?", "tu_dong_nghia", rid="r2"),
     rec("sản lượng line A hôm qua", "y_dinh_sai", rid="r3"),       # cung cau, khac nguyen nhan -> viec rieng
     rec("tồn kho kho thành phẩm", "tu_dong_nghia", rid="r4"),       # cung nguyen nhan, khac cau -> viec rieng
     rec("cách tính OEE", "luat_nghiep_vu", rid="r5"),
     rec("cách tính OEE nhé", "luat_nghiep_vu", rid="r6"),
     rec("xoá dữ liệu MES giúp tôi", "ngoai_pham_vi", rid="r7"),
     rec("tạo đơn trên MES", "ngoai_pham_vi", rid="r8"),
     rec("chưa chẩn đoán", cd=False)]
rs.gan_pham_vi(g)
dx = rs.sinh_viec(g)
check("3 viec (gop r1+r2) (%s)" % [v["request_ids"] for v in dx["viec"]], len(dx["viec"]) == 3)
check("cum lon nhat dung dau", dx["viec"][0]["request_ids"] == ["r1", "r2"] and dx["viec"][0]["so_cau"] == 2)
check("khac nguyen nhan khong gop", any(v["request_ids"] == ["r3"] for v in dx["viec"]))
check("khac cau khong gop", any(v["request_ids"] == ["r4"] for v in dx["viec"]))
check("hoi gop r5+r6", len(dx["hoi"]) == 1 and dx["hoi"][0]["request_ids"] == ["r5", "r6"])
check("cam chi dem + ly do", dx["cam"] == {"ngoai_pham_vi": {"so_cau": 2, "ly_do": rs.LY_DO_CAM["ngoai_pham_vi"]}})
check("cam khong sinh viec / hoi", all("r7" not in v["request_ids"] for v in dx["viec"] + dx["hoi"]))
check("chua phan loai dem 1", dx["chua_phan_loai"] == 1)
v0 = dx["viec"][0]
check("viec co ca eval tai hien", v0["ca_eval"]["question"] == "sản lượng line A hôm qua"
      and v0["ca_eval"]["factory"] == "TMS" and v0["ca_eval"]["nguon"]["request_id"] == "r1")
check("ca eval JSON hoa duoc", json.loads(json.dumps(v0["ca_eval"], ensure_ascii=False)) == v0["ca_eval"])
check("tieu de tinh theo ma", v0["tieu_de"] == rs.TIEU_DE["tu_dong_nghia"])

# ============================================================================ tran 10 viec / ngay
many = [rec(chr(ord("a") + i) * 12, "loi_ma") for i in range(13)]
rs.gan_pham_vi(many)
dx = rs.sinh_viec(many)
check("tran 10 viec (%d)" % len(dx["viec"]), len(dx["viec"]) == rs.DE_XUAT_TOI_DA == 10)
check("bo qua 3", dx["bo_qua_viec"] == 3)
manyh = [rec(chr(ord("a") + i) * 12, "khac") for i in range(12)]
rs.gan_pham_vi(manyh)
dx = rs.sinh_viec(manyh)
check("tran 10 cau hoi", len(dx["hoi"]) == 10 and dx["bo_qua_hoi"] == 2)

# ============================================================================ che + khong so tu LLM
p = [rec("gọi 0912 345 678 hoặc mail an.nguyen@dongjin.vn về sản lượng", "hien_thi", gt="Bảng có 12 cột lệch"),
     rec("gọi 0912 345 678 hoặc mail an.nguyen@dongjin.vn về sản lượng!", "hien_thi"),
     rec("hỏi (+84) 912345678 và b.tran@dongjin.vn", "thieu_du_lieu")]
rs.gan_pham_vi(p)
dx = rs.sinh_viec(p)
blob = json.dumps(dx, ensure_ascii=False)
check("che sdt (%s)" % dx["viec"][0]["cau_hoi"], "0912" not in blob and "912345678" not in blob and "[sđt]" in blob)
check("che email", "@dongjin" not in blob and "[email]" in blob)
check("cau khac trong cum cung che", dx["viec"][0]["cau_khac"] and "[email]" in dx["viec"][0]["cau_khac"][0])
check("giai thich khong con chu so tu LLM (%s)" % dx["viec"][0]["giai_thich"], "12" not in dx["viec"][0]["giai_thich"])

# ============================================================================ run() dau-cuoi (DB gia, LLM gia)
MA_THEO_TU = (("đồng nghĩa", "tu_dong_nghia"), ("luật", "luat_nghiep_vu"), ("lương", "ngoai_pham_vi"),
              ("lạ", "ma_bi_bia"))
calls = []


def llm_gia(payload):
    calls.append(1)
    q = json.loads(payload["messages"][1]["content"])["cau_hoi"]
    ma = next((m for k, m in MA_THEO_TU if k in q), "khac")
    return {"choices": [{"message": {"content": json.dumps({"nguyen_nhan": ma, "giai_thich": "Lý do 3 ý"},
                                                          ensure_ascii=False)}}]}


NOW = dt.datetime(2026, 10, 3, 18, 30)
EMAIL = "an.nguyen@dongjin.vn"
_i = [0]


def row(t, q, sess, **kw):
    _i[0] += 1
    r = {"id": _i[0], "created_at": t, "request_id": "req%d" % _i[0], "session_id": sess, "user_id": EMAIL,
         "user_name": "Nguyễn Văn An", "factory_code": "DJVN1", "channel": "web", "question": q,
         "answer_kind": "data", "entity": "production", "result_rows": 3, "status_code": 200, "error_code": None,
         "latency_ms": 1200, "tra_loi": "Sản lượng là ...", "vote": "down", "ly_do": "sai, gọi %s" % EMAIL}
    r.update(kw)
    return r


H = dt.timedelta(hours=1)
rows = [row(NOW - 5 * H, "từ đồng nghĩa máy ép của %s" % EMAIL, "s1"),
        row(NOW - 4 * H, "luật tính tồn kho 0912345678", "s2"),
        row(NOW - 3 * H, "lương tháng này", "s3"),
        row(NOW - 2 * H, "câu lạ quá", "s4"),
        row(NOW - 2 * H, "bình thường", "s5", vote=None, ly_do=None)]


def fake_doc(dsn, tu, den):
    return [dict(r) for r in rows], []


goc = rs.doc_du_lieu
rs.doc_du_lieu = fake_doc
t = tempfile.mkdtemp(prefix="sun_test_ra_soat_pl_")
try:
    out = os.path.join(t, "ra_soat")
    ngay = "2026-10-04"
    rc = rs.run(out, toi_da=10, dsn="postgresql://x", llm=llm_gia, now=NOW, out=lambda s: None)
    check("run LLM gia -> ma 0 (%s)" % rc, rc == 0)
    check("chi ghi 4 file trong out_dir (%s)" % sorted(os.listdir(out)),
          sorted(os.listdir(out)) == sorted([ngay + ".json", ngay + ".md", ngay + "-viec.md", ngay + "-hoi.csv"]))
    rep = json.load(open(os.path.join(out, ngay + ".json"), encoding="utf-8"))
    check("pham_vi trong json (%s)" % rep.get("pham_vi"),
          rep.get("pham_vi") == {"tu_lam": 1, "hoi": 2, "cam": 1, "chua_phan_loai": 0})
    la = [c for c in rep["cau"] if c["cau_hoi"] == "câu lạ quá"]
    check("ma la -> khong_ro -> hoi trong run", len(la) == 1 and la[0]["chan_doan"]["nguyen_nhan"] == rs.KHONG_RO
          and la[0]["chan_doan"]["pham_vi"] == "hoi" and len(rep["de_xuat"]["hoi"]) == 2)
    md = open(os.path.join(out, ngay + ".md"), encoding="utf-8").read()
    check("md co 3 muc", "## TỰ LÀM" in md and "## HỎI" in md and "## CẤM" in md)
    check("md co khoi CAN CHU SAN PHAM DUYET", "**CẦN CHỦ SẢN PHẨM DUYỆT**" in md)
    check("md khong co khoi code", "```" not in md)
    viec = open(os.path.join(out, ngay + "-viec.md"), encoding="utf-8").read()
    check("viec.md co request_id + ca eval", "`req1`" in viec and '"factory": "DJVN"' in viec)
    raw = open(os.path.join(out, ngay + "-hoi.csv"), "rb").read()
    check("csv UTF-8 BOM", raw.startswith(b"\xef\xbb\xbf"))
    check("csv chi LF", b"\r" not in raw)
    rr = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    check("csv header 10 cot dung ten", rr[0] == list(rs.HOI_CSV_COT) and len(rr[0]) == 10)
    check("csv header khop docs/hoi-chu-sp", rr[0] == ["ma_cau", "ngay", "nguon", "ma_viec", "cau_hoi", "lua_chon",
                                                       "de_xuat", "trang_thai", "tra_loi", "ngay_tra_loi"])
    check("csv 2 dong hoi", len(rr) == 3 and all(len(x) == 10 for x in rr))
    check("csv ma_cau trong, trang_thai mo, nguon job",
          all(x[0] == "" and x[7] == "mo" and x[2] == "job ra_soat" and x[1] == ngay for x in rr[1:]))
    for f in os.listdir(out):
        s = open(os.path.join(out, f), encoding="utf-8").read()
        check("%s khong co email / user_id" % f, EMAIL not in s and "@dongjin" not in s)
        check("%s khong co ten nguoi dung" % f, "Nguyễn Văn An" not in s)
        check("%s khong co sdt" % f, "0912345678" not in s)
        check("%s khong co so LLM ('3 ý')" % f, "3 ý" not in s)

    # --khong-llm: 0 viec, chi dem chua phan loai, 0 luot LLM
    out2 = os.path.join(t, "ra_soat2")
    calls.clear()
    rc = rs.run(out2, khong_llm=True, dsn="postgresql://x", llm=llm_gia, now=NOW, out=lambda s: None)
    rep = json.load(open(os.path.join(out2, ngay + ".json"), encoding="utf-8"))
    check("--khong-llm ma 0, 0 luot LLM", rc == 0 and not calls)
    check("--khong-llm 0 viec 0 hoi 0 cam", not rep["de_xuat"]["viec"] and not rep["de_xuat"]["hoi"]
          and not rep["de_xuat"]["cam"])
    check("--khong-llm chua phan loai = so cau dinh (%s)" % rep["pham_vi"],
          rep["pham_vi"] == {"tu_lam": 0, "hoi": 0, "cam": 0, "chua_phan_loai": rep["so_cau_dinh"]}
          and rep["so_cau_dinh"] == 4)
    raw = open(os.path.join(out2, ngay + "-hoi.csv"), "rb").read()
    check("--khong-llm csv chi header", raw.decode("utf-8-sig").strip().count("\n") == 0)

    # Doc DB hong: bao cao HONG van ghi, khong co de_xuat -> _md khong vo
    def doc_hong(dsn, tu, den):
        raise RuntimeError("ket noi tu choi")

    rs.doc_du_lieu = doc_hong
    out3 = os.path.join(t, "ra_soat3")
    rc = rs.run(out3, khong_llm=True, dsn="postgresql://x", now=NOW, out=lambda s: None)
    check("doc DB hong -> ma 1, md van ghi", rc == 1 and os.path.exists(os.path.join(out3, ngay + ".md")))
finally:
    rs.doc_du_lieu = goc
    shutil.rmtree(t)

# Vong 1: khoa / token (quyet dinh dieu phoi) — che tien to + chuoi >= 32, giu ma nghiep vu ngan
for s in ("gsk_abc123XYZdef", "sk-proj-12345678", "Bearer abc.def-ghi", "xoxb-1234-5678", "ab12" * 8):
    check("che khoa %r" % s, s not in rs.che("dan " + s + " vao"))
for s in ("LOT-2026-10-04-A123", "CNC-01", "FAC01", "a1" * 15):
    check("giu ma ngan %r" % s, s in rs.che("ma " + s + " hom nay"))
import time as _time
_t0 = _time.time()
rs.che("a" * 100000 + " " + "a." * 50000 + "@x")
check("che chuoi dai khong bac 2 (%.2f s)" % (_time.time() - _t0), _time.time() - _t0 < 1)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
