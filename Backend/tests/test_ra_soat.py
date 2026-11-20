# -*- coding: utf-8 -*-
"""B56b — job ra soat hang ngay (app.ra_soat), phan Python thuan: tung luat, nhieu nhom mot cau, thu tu uu tien, tran
quota LLM, LLM gia tra JSON hong / ma la / so / 429 / loi khac, che du lieu ca nhan, answer_kind abstain, DSN tu
.env.docker khong lo mat khau, khoa (ma 3), don_dep khong dong toi ra_soat/.
Khong DB, khong Groq, khong MES: doc_du_lieu bi thay bang ham tra dong gia. Chi thu muc mkdtemp.
Chay: python tests/test_ra_soat.py (tu thu muc Backend).
"""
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
from app import response_blocks as rb  # noqa: E402
from app.dw import don_dep as dd  # noqa: E402
from app.dw import job_dem  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


T0 = dt.datetime(2026, 10, 3, 2, 0, 0)
M = dt.timedelta(minutes=1)
S = dt.timedelta(seconds=1)
_id = [0]


def row(t, q="sản lượng hôm qua", kind="data", sess="s1", user="an.nguyen@dongjin.vn", **kw):
    _id[0] += 1
    r = {"id": _id[0], "created_at": t, "request_id": "req%d" % _id[0], "session_id": sess, "user_id": user,
         "user_name": "Nguyễn Văn An", "factory_code": "FAC01", "channel": "web", "question": q, "answer_kind": kind,
         "entity": "production", "result_rows": 3, "status_code": 200, "error_code": None, "latency_ms": 1200,
         "tra_loi": "Sản lượng là ...", "vote": None, "ly_do": None}
    r.update(kw)
    return r


# ============================================================================ answer_kind / luat phu
check("answer_kind abstain", rb.answer_kind({"decision": {"mode": "abstain"}, "intent": {"source": "abstain"},
                                             "planner_result": {"data": []}}) == "abstain")
check("answer_kind data giu nguyen", rb.answer_kind({"decision": {"mode": "data"},
                                                     "planner_result": {"data": [{"a": 1}]}}) == "data")
check("answer_kind empty giu nguyen", rb.answer_kind({"decision": {"mode": "data"},
                                                      "planner_result": {"data": []}}) == "empty")
check("answer_kind clarify truoc abstain", rb.answer_kind({"needs_period": True,
                                                           "decision": {"mode": "abstain"}}) == "clarify")
check("answer_kind chat", rb.answer_kind({"decision": {"mode": "chat"}}) == "chat")
CO_DINH = ("Sun không có dữ liệu nhân sự.\n\nMình trả lời được: sản lượng, kế hoạch vs thực tế, OEE")
check("tu_choi_co_dinh nhan cau duoi app.py", rb.tu_choi_co_dinh(CO_DINH))
check("tu_choi_co_dinh nhan nha may la", rb.tu_choi_co_dinh('Mình không biết nhà máy "ABC". Hiện Sun'))
check("tu_choi_co_dinh khong nhan cau rong", not rb.tu_choi_co_dinh("Không có dữ liệu sản lượng hôm qua"))
check("noi_dung_ngoai_pham_vi: chat noi ngoai pham vi", rb.noi_dung_ngoai_pham_vi("Câu này nằm ngoài phạm vi của mình"))
check("noi_dung_ngoai_pham_vi: tieng Anh", rb.noi_dung_ngoai_pham_vi("Sorry, that is out of scope"))
check("noi_dung_ngoai_pham_vi: 'khong co du lieu' KHONG phai tu choi",
      not rb.noi_dung_ngoai_pham_vi("Không có dữ liệu về sản lượng ngày này"))
check("noi_dung_ngoai_pham_vi: None", not rb.noi_dung_ngoai_pham_vi(None))

# ============================================================================ luat don
check("binh thuong -> khong nhom", rs.luat_don(row(T0)) == set())
check("down", rs.luat_don(row(T0, vote="down")) == {"down"})
check("up khong phai down", rs.luat_don(row(T0, vote="up")) == set())
check("500 -> loi", rs.luat_don(row(T0, status_code=500)) == {"loi"})
check("503 -> loi", "loi" in rs.luat_don(row(T0, status_code=503)))
check("499 khong loi", rs.luat_don(row(T0, status_code=499)) == set())
check("status None khong loi", rs.luat_don(row(T0, status_code=None)) == set())
check("15000 ms khong cham", rs.luat_don(row(T0, latency_ms=15000)) == set())
check("15001 ms cham", rs.luat_don(row(T0, latency_ms=15001)) == {"cham"})
check("latency la chuoi rac khong vo", rs.luat_don(row(T0, latency_ms="abc")) == set())
check("empty -> rong", rs.luat_don(row(T0, kind="empty", tra_loi="Không có dữ liệu")) == {"rong"})
check("abstain -> ngoai_pham_vi", rs.luat_don(row(T0, kind="abstain")) == {"ngoai_pham_vi"})
check("du lieu cu: empty + cau tu choi co dinh -> ngoai_pham_vi, KHONG rong",
      rs.luat_don(row(T0, kind="empty", tra_loi=CO_DINH)) == {"ngoai_pham_vi"})
check("chat noi ngoai pham vi -> ngoai_pham_vi",
      rs.luat_don(row(T0, kind="chat", tra_loi="Việc này chưa hỗ trợ")) == {"ngoai_pham_vi"})
check("chat thuong -> khong nhom", rs.luat_don(row(T0, kind="chat", tra_loi="Chào bạn")) == set())
check("data noi 'chua ho tro' khong tinh (chi chat)",
      rs.luat_don(row(T0, kind="data", tra_loi="Cột này chưa hỗ trợ")) == set())
check("mot cau nhieu nhom", rs.luat_don(row(T0, vote="down", status_code=500, latency_ms=20000, kind="empty"))
      == {"down", "loi", "cham", "rong"})

# ============================================================================ luat ngu canh
check("chuan_hoa NFC + thuong + bo dau cau",
      rs.chuan_hoa("Sản LƯỢNG, hôm   qua?!") == rs.chuan_hoa("sản lượng hôm qua"))
check("giong cau rong = 0", rs.giong("", "") == 0.0 and rs.giong("?!", "...") == 0.0)
check("giong >= 0.6 khi chi doi dau cau", rs.giong("Sản lượng hôm qua?", "sản lượng hôm qua") == 1.0)


def ctx(rows, het=None):
    return rs.luat_ngu_canh(rows, het or T0 + dt.timedelta(hours=5))


a, b = row(T0, "sản lượng line 1 hôm qua"), row(T0 + 2 * M, "sản lượng line 1 hôm qua nhé")
check("hoi lai cung y trong 2 phut -> danh dau cau TRUOC", ctx([a, b]) == {0: {"hoi_lai_cung_y"}})
a, b = row(T0, "sản lượng line 1 hôm qua"), row(T0 + 3 * M, "Sản lượng line 1 hôm qua!")
check("dung 3 phut van tinh", ctx([a, b]) == {0: {"hoi_lai_cung_y"}})
a, b = row(T0, "sản lượng line 1 hôm qua"), row(T0 + 3 * M + S, "sản lượng line 1 hôm qua")
check("3 phut 1 giay khong tinh", ctx([a, b]) == {})
a, b = row(T0, "sản lượng line 1 hôm qua"), row(T0 + M, "tồn kho vật tư DJVN tuần này")
check("cau khac y khong tinh", ctx([a, b]) == {})
a, b = row(T0, "sản lượng hôm qua", sess="s1"), row(T0 + M, "sản lượng hôm qua", sess="s2")
check("khac phien khong tinh", ctx([a, b]) == {})
a, b = row(T0, "sản lượng hôm qua", user="u1"), row(T0 + M, "sản lượng hôm qua", user="u2")
check("cung session_id khac user khong tinh", ctx([a, b]) == {})
a, b = row(T0, "sản lượng hôm qua", sess=None), row(T0 + M, "sản lượng hôm qua", sess=None)
check("khong co session_id khong xet", ctx([a, b]) == {})
a, b = row(T0, "sản lượng", kind="clarify"), row(T0 + M, "sản lượng hôm qua")
check("cau truoc la clarify -> khong phai hoi lai cung y, cung khong phai clarify bo", ctx([a, b]) == {})
a = row(T0, "sản lượng", kind="clarify")
check("clarify khong co cau ke, du 30 phut -> clarify_bo", ctx([a]) == {0: {"clarify_bo"}})
check("clarify chua du 30 phut toi het_han -> chua tinh", ctx([a], T0 + 29 * M) == {})
check("clarify dung 30 phut toi het_han -> tinh", ctx([a], T0 + 30 * M) == {0: {"clarify_bo"}})
a, b = row(T0, "sản lượng", kind="clarify"), row(T0 + 31 * M, "OEE tuần này")
check("cau ke sau 31 phut -> clarify_bo", ctx([a, b]) == {0: {"clarify_bo"}})
a, b = row(T0, "sản lượng", kind="clarify"), row(T0 + 29 * M, "hôm qua")
check("cau ke trong 29 phut -> khong bo", ctx([a, b]) == {})
a, b = row(T0, "sản lượng", kind="clarify", sess="s1"), row(T0 + M, "hôm qua", sess="s2")
check("cau ke o phien KHAC khong cuu clarify", ctx([a, b]) == {0: {"clarify_bo"}})

# phan_loai: cua so, dem du nhom, cau ngoai cua so chi lam ngu canh
_id[0] = 0
TU, DEN = T0, T0 + dt.timedelta(hours=24)
rows = [
    row(TU - M, "cũ", vote="down"),                                   # truoc cua so: khong dem
    row(TU, "sản lượng line 1 hôm qua", vote="down"),                  # down + hoi_lai_cung_y
    row(TU + M, "sản lượng line 1 hôm qua ?", status_code=500),        # loi
    row(TU + 2 * M, "x", kind="clarify", sess="s9"),                   # clarify_bo
    row(DEN - M, "OEE", kind="clarify", sess="s8"),                    # cau ke sau DEN cuu no
    row(DEN + 5 * M, "OEE tuần này", sess="s8"),                       # sau cua so: chi ngu canh
]
flagged, dem, tong = rs.phan_loai(rows, TU, DEN, DEN + 30 * M)
check("tong chi dem trong cua so (%d)" % tong, tong == 4)
check("dem co du 7 nhom ke ca 0", set(dem) == set(rs.NHOM) and dem["rong"] == 0 and dem["cham"] == 0)
check("dem dung (%s)" % dem, dem["down"] == 1 and dem["loi"] == 1 and dem["hoi_lai_cung_y"] == 1
      and dem["clarify_bo"] == 1 and dem["ngoai_pham_vi"] == 0)
check("cau ke sau DEN van cuu clarify gan cuoi", all(f[0]["question"] != "OEE" for f in flagged))
f1 = [f for f in flagged if f[0]["id"] == rows[1]["id"]][0]
check("nhom xep theo thu tu NHOM", f1[1] == ["down", "hoi_lai_cung_y"])
check("cau ke gan vao hoi_lai_cung_y", f1[2] is rows[2])

# xep uu tien: down -> loi -> hoi lai -> cham -> rong -> clarify_bo -> ngoai pham vi
_id[0] = 0
# B65-4 (H44=b): them nhom gop_y — xep sau moi nhom cu
# KHOAN-410A: group chua_co_tri_thuc ranks after gop_y (CAN-S2, same precedent as B65-4)
rr = [row(T0 + i * M, "q%d" % i, sess="p%d" % i) for i in range(9)]
fl =[(rr[8], ["chua_co_tri_thuc"], None), (rr[7], ["gop_y"], None), (rr[0], ["ngoai_pham_vi"], None), (rr[1], ["clarify_bo"], None), (rr[2], ["rong"], None),
      (rr[3], ["cham", "rong"], None), (rr[4], ["hoi_lai_cung_y"], None), (rr[5], ["loi"], None),
      (rr[6], ["down", "cham"], None)]
order = [f[1][0] for f in rs.xep_uu_tien(fl)]
check("thu tu uu tien (%s)" % order, order == list(rs.NHOM))
fl2 = [(row(T0 + 5 * M), ["down"], None), (row(T0 + M), ["down"], None)]
check("cung nhom: cau som truoc", rs.xep_uu_tien(fl2)[0][0]["created_at"] == T0 + M)

# ============================================================================ che du lieu ca nhan
check("che email", rs.che("gửi cho an.nguyen+x@dongjin.co.kr nhé") == "gửi cho [email] nhé")
check("che sdt 0912345678", "[sđt]" in rs.che("gọi 0912345678") and "0912" not in rs.che("gọi 0912345678"))
check("che sdt +84 912 345 678", "345" not in rs.che("số +84 912 345 678 nha"))
check("che sdt 0912.345.678", "345" not in rs.che("số 0912.345.678"))
check("khong che ngay 01.10.2026", rs.che("ngày 01.10.2026") == "ngày 01.10.2026")
check("khong che so nho / ma line", rs.che("line 12 được 3500 sp") == "line 12 được 3500 sp")
check("che ten nguoi dung (hoa thuong)", rs.che("anh NGUYỄN VĂN AN hỏi", ["Nguyễn Văn An"]) == "anh [người dùng] hỏi")
check("ten ngan / toan so khong che", rs.che("line 123 an", ["123", "an"]) == "line 123 an")

_id[0] = 0
U1 = "an.nguyen@dongjin.vn"
SESS = "sess-bi-mat-12345"
rows = [row(T0, "sản lượng của %s, sđt 0987654321?" % U1, sess=SESS, vote="down",
            ly_do="sai rồi, liên hệ 0987 654 321 hoặc Nguyễn Văn An"),
        row(T0 + M, "hôm qua", sess=SESS, kind="clarify"),
        row(T0 + 2 * M, "OEE", user="binh.tran@dongjin.vn", sess="khac", user_name="Trần Bình", status_code=500)]
fl, _, _ = rs.phan_loai(rows, T0, T0 + dt.timedelta(hours=24), T0 + dt.timedelta(hours=24))
recs = rs.an_danh(rs.xep_uu_tien(fl), rows)
dump = json.dumps(recs, ensure_ascii=False)
check("ban ghi khong co khoa user_id/user_name/session_id",
      all(not ({"user_id", "user_name", "session_id", "email"} & set(r)) for r in recs))
for bad in (U1, "binh.tran@dongjin.vn", SESS, "Nguyễn Văn An", "Trần Bình", "0987654321", "654 321", "@dongjin"):
    check("khong lo %r trong ban ghi" % bad, bad not in dump)
check("phien danh so", sorted({r["phien"] for r in recs}) == ["phiên #1", "phiên #2"])
by_req = {r["request_id"]: r["phien"] for r in recs}
check("cung phien cung so, khac phien khac so",
      by_req[rows[0]["request_id"]] == by_req[rows[1]["request_id"]] != by_req[rows[2]["request_id"]])

# ============================================================================ LLM gia
_id[0] = 0
recs = rs.an_danh(rs.xep_uu_tien([(row(T0 + i * M, "câu %d của %s" % (i, U1), vote="down"), ["down"], None)
                                  for i in range(10)]), [row(T0, user=U1)])
calls = []


def llm_tot(payload):
    calls.append(payload)
    return {"choices": [{"message": {"content": '{"nguyen_nhan": "y_dinh_sai", "giai_thich": "Hiểu sai ý"}'}}]}


st = rs.chan_doan(recs, llm_tot, 3, out=lambda s: None)
check("tran quota: 3 luot (%d)" % len(calls), len(calls) == 3 and st["so_luot"] == 3)
check("3 cau dau co chan doan, con lai None",
      all(r["chan_doan"] for r in recs[:3]) and all(r["chan_doan"] is None for r in recs[3:]))
check("pham_vi luon null", all(r["chan_doan"]["pham_vi"] is None for r in recs[:3]))
check("nguyen_nhan dung ma", recs[0]["chan_doan"]["nguyen_nhan"] == "y_dinh_sai")
check("payload khong lo email", all(U1 not in json.dumps(p, ensure_ascii=False) for p in calls))
check("payload co prompt ep JSON + danh sach ma",
      all("JSON" in p["messages"][0]["content"] and "tu_dong_nghia" in p["messages"][0]["content"] for p in calls))
calls.clear()
st = rs.chan_doan([dict(r, chan_doan=None) for r in recs], llm_tot, 0, out=lambda s: None)
check("toi_da 0 -> 0 luot", not calls and st["so_luot"] == 0)
calls.clear()
rs.chan_doan([dict(r, chan_doan=None) for r in recs], llm_tot, 30, out=lambda s: None)
check("it cau hon toi_da -> dung so cau (%d)" % len(calls), len(calls) == 10)


def tra(content):
    return {"choices": [{"message": {"content": content}}]}


for ten, data, ma, loi in (
    ("JSON hong", tra("khong phai json {"), rs.KHONG_RO, "json_hong"),
    ("JSON la mang", tra('["y_dinh_sai"]'), rs.KHONG_RO, "json_hong"),
    ("ma la", tra('{"nguyen_nhan": "bia_dat", "giai_thich": "x"}'), rs.KHONG_RO, "ma_la"),
    ("ma khong phai chuoi", tra('{"nguyen_nhan": 5}'), rs.KHONG_RO, "ma_la"),
    ("ma viet hoa", tra('{"nguyen_nhan": "CHAM"}'), rs.KHONG_RO, "ma_la"),
    ("JSON boc chu thua", tra('Đây: {"nguyen_nhan": "cham", "giai_thich": "Chậm"} xong'), "cham", None),
    ("thieu choices", {"loi": 1}, rs.KHONG_RO, "phan_hoi_hong"),
    ("content None", tra(None), rs.KHONG_RO, "json_hong"),
):
    cd = rs.doc_tra_loi(data)
    check("%s -> %s/%s (%s)" % (ten, ma, loi, cd), cd["nguyen_nhan"] == ma and cd["loi"] == loi
          and cd["pham_vi"] is None)
cd = rs.doc_tra_loi(tra('{"nguyen_nhan": "thieu_du_lieu", "giai_thich": "Thiếu 3.500 sản phẩm, 12% lỗi; '
                        'liên hệ x@y.com ' + "a" * 400 + '"}'))
check("giai_thich khong co chu so", not any(ch.isdigit() for ch in cd["giai_thich"]))
check("giai_thich che email", "x@y.com" not in cd["giai_thich"])
check("giai_thich <= 200 ky tu (%d)" % len(cd["giai_thich"]), len(cd["giai_thich"]) <= rs.GIAI_THICH_MAX)

calls.clear()


def llm_429(payload):
    calls.append(payload)
    if len(calls) == 2:
        raise RuntimeError("Toan bo 3 key Groq dang bi gioi han (key som nhat con 50s): rate limit")
    return tra('{"nguyen_nhan": "khac", "giai_thich": "ok"}')


rr = [dict(r, chan_doan=None) for r in recs]
st = rs.chan_doan(rr, llm_429, 30, out=lambda s: None)
check("429 -> dung som sau luot 2 (%d)" % len(calls), len(calls) == 2 and st["dung_som"] == "429")
check("429: cau thu 2 ghi loi, sau do None", rr[1]["chan_doan"]["loi"] and rr[2]["chan_doan"] is None)
calls.clear()


def llm_hong(payload):
    calls.append(payload)
    if len(calls) % 2:
        raise RuntimeError("Groq HTTP 500: upstream an.nguyen@dongjin.vn")
    return tra('{"nguyen_nhan": "khac", "giai_thich": "ok"}')


rr = [dict(r, chan_doan=None) for r in recs]
st = rs.chan_doan(rr, llm_hong, 4, out=lambda s: None)
check("Groq hong tung cau -> van chay het 4 luot, 2 loi", len(calls) == 4 and st["loi_groq"] == 2
      and st["dung_som"] is None)
check("loi Groq ghi vao cau, che email", rr[0]["chan_doan"]["loi"].startswith("RuntimeError")
      and "@dongjin" not in rr[0]["chan_doan"]["loi"] and rr[0]["chan_doan"]["nguyen_nhan"] is None)

# ============================================================================ DSN tu .env.docker
t = tempfile.mkdtemp(prefix="sun_test_ra_soat_")
try:
    envf = os.path.join(t, "env")
    with open(envf, "w", encoding="utf-8") as f:
        f.write("X=1\nDATABASE_URL=postgresql+asyncpg://u:p%40ss@postgres:5432/sun_mes\n")
    d = rs.dsn_tu_env(envf, 25999)
    check("DSN doi host/port, bo +asyncpg (%s)" % d.replace("p%40ss", "***"),
          d == "postgresql://u:p%40ss@127.0.0.1:25999/sun_mes")
    with open(envf, "w", encoding="utf-8") as f:
        f.write("DATABASE_URL=mysql://u:matkhau@h/x\n")
    try:
        rs.dsn_tu_env(envf, 25999)
        check("DSN sai scheme -> ValueError", False)
    except ValueError as e:
        check("ValueError khong chua mat khau", "matkhau" not in str(e))
    check("_loi_an che mat khau", "s3cret" not in rs._loi_an(RuntimeError("FATAL s3cret here"),
                                                            "postgresql://u:s3cret@h:1/d"))

    # ======================================================================== run() dau-cuoi (DB gia)
    _id[0] = 0
    NOW = dt.datetime(2026, 10, 3, 18, 30)
    rows = [row(NOW - dt.timedelta(hours=2), "sản lượng của %s" % U1, vote="down", sess="sA"),
            row(NOW - dt.timedelta(hours=1), "lương tháng này", kind="abstain", sess="sB"),
            row(NOW - dt.timedelta(minutes=50), "tồn kho", kind="empty", latency_ms=16000, sess="sC")]
    seen = {}

    def fake_doc(dsn, tu, den):
        seen["arg"] = (dsn, tu, den)
        return [dict(r) for r in rows], []

    goc = rs.doc_du_lieu
    rs.doc_du_lieu = fake_doc
    try:
        out = os.path.join(t, "job_dem", "ra_soat")
        calls.clear()
        lines = []
        rc = rs.run(out, khong_llm=True, dsn="postgresql://x", llm=llm_tot, now=NOW, out=lines.append)
        check("--khong-llm -> ma 0 (%s)" % lines, rc == 0)
        check("--khong-llm -> 0 luot LLM", not calls)
        check("cua so mac dinh [now-30p-24h, now-30p), doc them toi now (%s)" % (seen["arg"][1:],),
              seen["arg"][1] == NOW - dt.timedelta(hours=24, minutes=30) and seen["arg"][2] == NOW)
        ngay = "2026-10-04"  # 18:30 UTC = 01:30 VN hom sau
        check("ten file theo ngay VN (%s)" % sorted(os.listdir(out)),
              sorted(os.listdir(out)) == [ngay + "-hoi.csv", ngay + "-viec.md", ngay + ".json", ngay + ".md"])
        with open(os.path.join(out, ngay + ".json"), encoding="utf-8") as f:
            raw = f.read()
        rep = json.loads(raw)
        check("json: dem du 7 nhom", set(rep["dem"]) == set(rs.NHOM))
        check("json: so dem (%s)" % rep["dem"], rep["dem"]["down"] == 1 and rep["dem"]["ngoai_pham_vi"] == 1
              and rep["dem"]["rong"] == 1 and rep["dem"]["cham"] == 1 and rep["dem"]["loi"] == 0)
        check("json: llm 0 luot", rep["llm"]["so_luot"] == 0 and rep["che_do"] == "khong_llm")
        check("json: khong lo email / session", U1 not in raw and "@dongjin" not in raw and '"sA"' not in raw
              and "user_id" not in raw and "session_id" not in raw and "user_name" not in raw)
        with open(os.path.join(out, ngay + ".md"), encoding="utf-8") as f:
            md = f.read()
        check("md dong dau DAT", md.splitlines()[0] == "DAT")
        check("md co ca nhom 0 (Lỗi)", "| Lỗi (5xx) (`loi`) | 0 |" in md)
        check("md khong lo email", "@dongjin" not in md)

        calls.clear()
        rc = rs.run(out, toi_da=2, dsn="postgresql://x", llm=llm_tot, now=NOW, out=lambda s: None)
        rep = json.load(open(os.path.join(out, ngay + ".json"), encoding="utf-8"))
        check("co LLM: 2 luot, cau down truoc", rc == 0 and len(calls) == 2 and rep["llm"]["so_luot"] == 2
              and rep["cau"][0]["nhom"][0] == "down" and rep["cau"][0]["chan_doan"]["nguyen_nhan"] == "y_dinh_sai")
        check("cau ngoai toi_da khong co chan doan", rep["cau"][2]["chan_doan"] is None)

        calls.clear()
        rc = rs.run(out, toi_da=5, dsn="postgresql://x", llm=llm_hong, now=NOW, out=lambda s: None)
        md = open(os.path.join(out, ngay + ".md"), encoding="utf-8").read()
        check("Groq hong -> ma 6, dong dau HONG một phần (%s)" % md.splitlines()[0],
              rc == rs.EXIT_MOT_PHAN and md.startswith("HONG một phần"))

        # Khoa: lan chay khac dang giu -> ma 3, khong ghi de bao cao
        lock = os.path.join(out, rs.LOCK_NAME)
        tok = job_dem.acquire_lock(lock)
        mt = os.path.getmtime(os.path.join(out, ngay + ".json"))
        calls.clear()
        rc = rs.run(out, toi_da=5, dsn="postgresql://x", llm=llm_tot, now=NOW, out=lambda s: None)
        check("khoa dang giu -> ma 3, khong goi LLM", rc == 3 and not calls)
        check("khoa dang giu -> khong ghi bao cao", os.path.getmtime(os.path.join(out, ngay + ".json")) == mt)
        job_dem.release_lock(lock, tok)
        check("chay xong khong de lai khoa / tmp", sorted(os.listdir(out)) == [ngay + "-hoi.csv", ngay + "-viec.md",
                                                                              ngay + ".json", ngay + ".md"])

        # DB hong -> ma 1, bao cao HONG, khong lo mat khau
        def doc_hong(dsn, tu, den):
            raise RuntimeError('connection to "127.0.0.1" failed for password matkhau9')

        rs.doc_du_lieu = doc_hong
        rc = rs.run(out, dsn="postgresql://u:matkhau9@127.0.0.1:25999/d", now=NOW, out=lambda s: None)
        raw = open(os.path.join(out, ngay + ".json"), encoding="utf-8").read()
        check("DB hong -> ma 1, HONG, khong lo mat khau", rc == 1 and '"HONG"' in raw and "matkhau9" not in raw)
        check("tu >= den -> ma 2", rs.run(out, tu=NOW, den=NOW, dsn="x", now=NOW, out=lambda s: None) == 2)

        # Luu luong eval (userId co dinh run_eval): loai truoc khi xet luat, ke ca lam ngu canh; ghi so da loai
        _id[0] = 0
        ev = "eval@dongjin.vn"
        rows[:] = [row(NOW - 3 * dt.timedelta(hours=1), "sản lượng line 1 hôm qua", user=ev, sess="E", vote="down"),
                   row(NOW - 3 * dt.timedelta(hours=1) + M, "sản lượng line 1 hôm qua?", user=ev, sess="E",
                       status_code=500),
                   row(NOW - 2 * dt.timedelta(hours=1), "OEE", user="EVAL@dongjin.vn ", sess="E2", kind="clarify"),
                   row(NOW - dt.timedelta(hours=1), "tồn kho", sess="T", status_code=500)]
        rs.doc_du_lieu = fake_doc
        rc = rs.run(out, khong_llm=True, dsn="x", now=NOW, out=lambda s: None)
        rep = json.load(open(os.path.join(out, ngay + ".json"), encoding="utf-8"))
        md = open(os.path.join(out, ngay + ".md"), encoding="utf-8").read()
        check("eval: loai 3 cau (hoa thuong / khoang trang), chi con cau that (%s)" % rep["dem"],
              rc == 0 and rep["loai_eval"] == 3 and rep["tong_cau"] == 1 and rep["dem"]["loi"] == 1
              and rep["dem"]["down"] == 0 and rep["dem"]["clarify_bo"] == 0 and rep["dem"]["hoi_lai_cung_y"] == 0)
        check("eval: md ghi so cau da loai, khong in email eval", "Đã loại 3 câu eval" in md and "eval@" not in md)
        # B56d: 👎 cua cau eval khong vao phieu (dem SAU tach_eval)
        check("eval: phieu khong tinh vote eval (%s)" % rep.get("phieu"), rep.get("phieu") == {"up": 0, "down": 0}
              and "Phiếu: 👍 0 · 👎 0" in md)
        check("tach_eval: cau eval ngoai cua so khong dem",
              rs.tach_eval([row(NOW, user=ev)], NOW - dt.timedelta(hours=2), NOW - M)[1] == 0)

        # Thu muc ra khong ghi duoc -> ma 2 + thong diep, khong traceback
        ro = os.path.join(t, "chi_doc")
        os.makedirs(ro)
        os.chmod(ro, 0o500)
        try:
            msgs = []
            rc = rs.run(os.path.join(ro, "con"), khong_llm=True, dsn="x", now=NOW, out=msgs.append)
            check("thu muc cha chi doc -> ma 2 (%s %s)" % (rc, msgs), rc == 2 and any("khong ghi duoc" in m
                                                                                       for m in msgs))
            rc = rs.run(ro, khong_llm=True, dsn="x", now=NOW, out=msgs.append)
            check("thu muc ra chi doc -> ma 2", rc == 2)
        finally:
            os.chmod(ro, 0o700)
    finally:
        rs.doc_du_lieu = goc
    check("CLI moc sai -> ma 2", rs.main(["--tu", "khong-phai-ngay", "--out-dir", os.path.join(t, "o2")]) == 2)
    check("_moc doi mui gio ve UTC", rs._moc("2026-10-03T08:00+07:00") == dt.datetime(2026, 10, 3, 1, 0))

    # ======================================================================== don_dep khong dong toi ra_soat/
    logd = os.path.join(t, "logdem")
    sub = os.path.join(logd, "ra_soat")
    os.makedirs(sub)
    for x in ("2026-08-01.log", "2026-08-01.jsonl", "2026-08-01.json", "2026-08-01.md"):
        open(os.path.join(sub, x), "w").close()
    open(os.path.join(logd, "2026-08-01.log"), "w").close()
    today = dt.date(2026, 10, 4)
    picked = dd.pick_logs(logd, today) + dd.pick_jsonl(logd, today)
    check("don_dep chi chon log cap dau (%s)" % picked, picked == [os.path.join(logd, "2026-08-01.log")])
    dest = os.path.join(t, "backup_trong")
    os.makedirs(dest)
    rc = dd.run(dest, logd, today=today, out=lambda s: None)
    check("don_dep xoa log cu cap dau", rc == 0 and not os.path.exists(os.path.join(logd, "2026-08-01.log")))
    check("don_dep giu nguyen ra_soat/", sorted(os.listdir(sub)) == ["2026-08-01.json", "2026-08-01.jsonl",
                                                                      "2026-08-01.log", "2026-08-01.md"])
finally:
    shutil.rmtree(t)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
