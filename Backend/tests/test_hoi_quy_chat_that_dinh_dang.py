# -*- coding: utf-8 -*-
"""B65-5-L0: kiem DINH DANG fixture hoi quy chat that + bo cham `cham()` (0 Groq / MES / DB).

Chay: python tests/test_hoi_quy_chat_that_dinh_dang.py  (tu thu muc Backend)
"""
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hoi_quy_chat_that as H  # noqa: E402

fails = 0
n = 0


def ok(cond, msg):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI  " + msg)


# ------------------------------------------------------------------ fixture
with open(H.FIXTURE, encoding="utf-8") as f:
    raw = f.read()
data = yaml.safe_load(raw)
luot = data["luot"]
tools = H._tool_entity()

LOAI = {"chao", "cam_xuc", "chat", "huong_dan_mes", "du_lieu", "hoi_lai", "tu_choi", "bieu_do"}
KQ = {"DUNG", "SAI", "CHUA_RO"}
CHAM = {"day_du", "mot_phan"}
DAP_AN = {"duyet", "can_duyet"}
BAT_BUOC = ("id", "thoi_diem_vn", "nha_may_phien", "phien_ban_prod", "cau", "that", "ky_vong", "cham", "ket_qua_that", "dap_an")
RE_NGAY = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")

ok(len(luot) >= 60, "so luot %d < 60" % len(luot))
ids = [l.get("id") for l in luot]
ok(len(ids) == len(set(ids)), "id trung")
for l in luot:
    i = l.get("id")
    for k in BAT_BUOC:
        ok(l.get(k) not in (None, ""), "%s thieu truong %s" % (i, k))
    kv, th = l.get("ky_vong") or {}, l.get("that") or {}
    ok(kv.get("loai") in LOAI, "%s ky_vong.loai %r" % (i, kv.get("loai")))
    ok(th.get("loai") in LOAI, "%s that.loai %r" % (i, th.get("loai")))
    ok(l.get("ket_qua_that") in KQ, "%s ket_qua_that" % i)
    ok(l.get("cham") in CHAM, "%s cham" % i)
    ok(l.get("dap_an") in DAP_AN, "%s dap_an" % i)
    if kv.get("cong_cu") is not None:
        ok(kv["cong_cu"] in tools, "%s cong_cu %r khong co trong tools.yaml" % (i, kv["cong_cu"]))
    f_, t_ = kv.get("from"), kv.get("to")
    for nm, v in (("from", f_), ("to", t_)):
        if v is not None:
            ok(bool(RE_NGAY.match(str(v))), "%s %s sai dinh dang %r" % (i, nm, v))
    if f_ is not None and t_ is not None:
        ok(str(f_) <= str(t_), "%s from > to" % i)
    ts = l.get("tang_sai")
    if ts is not None:
        ok(isinstance(ts, list) and all(isinstance(x, int) and 0 <= x <= 7 for x in ts), "%s tang_sai ngoai 0..7" % i)
    if l.get("ket_qua_that") == "SAI":
        ok(bool(ts), "%s ket_qua_that=SAI ma khong co tang_sai" % i)
    for d in kv.get("doi_tuong") or []:
        ok(bool((d or {}).get("nguyen_van")) and bool((d or {}).get("loai")), "%s doi_tuong thieu nguyen_van/loai" % i)
    tl = th.get("tra_loi")
    if tl is not None:
        ok(len(str(tl)) <= 700, "%s tra_loi dai %d > 700" % (i, len(str(tl))))

# Khong email / khoa / token
ok(re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw) is None, "fixture co dia chi email")
for pat in ("gsk_", "Bearer", "eyJ"):
    ok(pat not in raw, "fixture co chuoi giong khoa: %s" % pat)
# Khong anchor / alias YAML (kiem bang su kien parse, khong grep: '*thang 8*' trong markdown la hop le)
anchor = [e for e in yaml.parse(raw) if getattr(e, "anchor", None) or isinstance(e, yaml.AliasEvent)]
ok(not anchor, "fixture co anchor/alias YAML (%d)" % len(anchor))

# ------------------------------------------------------------------ cham() ca tu dung
KV = {"loai": "du_lieu", "cong_cu": "san_luong", "nha_may": "TMS", "from": "2026-10-01", "to": "2026-10-31",
      "group_by": ["line"], "doi_tuong": [{"nguyen_van": "CA01", "loai": "line"}]}
KQ_DUNG = {"loai": "du_lieu", "entity": "production",
           "ke_hoach": {"entity": "production", "nha_may": "FAC01", "from": "2026-10-01", "to": "2026-10-31",
                        "group_by": ["lineCode", "date"], "bo_loc_khac": {"lineCode": "ca01"}},
           "tra_loi": "ok"}


def dat(kv, kq, **kw):
    return H.cham(kv, kq, **kw)[0]


def sua(kq, **kh):
    kq = {k: (dict(v) if isinstance(v, dict) else v) for k, v in kq.items()}
    kq["ke_hoach"].update(kh)
    return kq


ok(dat(KV, KQ_DUNG), "ca dung het phai DAT: %s" % H.cham(KV, KQ_DUNG)[1])
ok(not dat(KV, dict(KQ_DUNG, entity="defect", ke_hoach=dict(KQ_DUNG["ke_hoach"], entity="defect"))), "sai entity phai KHONG dat")
ok(dat(dict(KV, group_by="line"), KQ_DUNG), "group_by chuoi vs list")
ok(dat(dict(KV, group_by="line"), sua(KQ_DUNG, group_by="line")), "group_by chuoi vs chuoi")
ok(not dat(dict(KV, group_by=["model"]), KQ_DUNG), "group_by thieu phai KHONG dat")
ok(dat(dict(KV, nha_may="FAC01"), sua(KQ_DUNG, nha_may="TMS")), "TMS == FAC01")
ok(dat(dict(KV, nha_may="DJVN1"), sua(KQ_DUNG, nha_may="DJVN")), "DJVN1 == DJVN")
ok(not dat(dict(KV, nha_may="DJVN"), KQ_DUNG), "DJVN != TMS")
ok(not dat(KV, sua(KQ_DUNG, **{"from": "2026-09-30"})), "from lech ngay phai KHONG dat")
ok(dat(KV, sua(KQ_DUNG, **{"from": "2026-09-30"}), so_ngay=False), "khac ngay chay: bo so from/to")
d_, ld_ = H.cham(dict(KV, **{"from": "2026-10-01T06:00"}), KQ_DUNG)
ok(d_ and any("thieu gio" in x for x in ld_), "ky vong co gio, ket qua khong: chi so ngay + ghi chu")
ok(not dat(dict(KV, **{"from": "2026-10-01T06:00"}), sua(KQ_DUNG, **{"from": "2026-10-01T07:00"})), "gio lech phai KHONG dat")
ok(not dat(KV, sua(KQ_DUNG, bo_loc_khac=None)), "doi_tuong khong thay trong bo_loc_khac")
ok(not dat(dict(KV, pham_vi={"loai_nhap": "?"}), KQ_DUNG), "pham_vi thieu truong phai KHONG dat")
ok(dat(dict(KV, pham_vi={"loai_nhap": "?"}), sua(KQ_DUNG, pham_vi={"loai_nhap": "?"})), "pham_vi co truong phai dat")
ok(not dat(dict(KV, hien_thi={"partner": "ten"}), KQ_DUNG), "hien_thi thieu truong phai KHONG dat")
ok(not dat(dict(KV, tra_loi_khong_chua=["OK"]), KQ_DUNG), "tra_loi_khong_chua (khong phan biet hoa thuong)")
d_, ld_ = H.cham(dict(KV, khong_bia=True), KQ_DUNG)
ok(d_ and "can cham tay: khong_bia" in ld_, "khong_bia khong anh huong dat, chi ghi ly do")
ok(dat({"loai": "chao"}, {"loai": "chat", "tra_loi": "chao ban"}), "chao khop chat")
ok(not dat({"loai": "chao"}, {"loai": "du_lieu"}), "chao != du_lieu")
ok(not dat({"loai": "hoi_lai"}, {"loai": "chat"}), "hoi_lai != chat")
ok(not dat({"loai": "du_lieu"}, {"loai": "hoi_lai"}), "du_lieu != hoi_lai")
ok(dat({"loai": "du_lieu", "chap_nhan_hoi_lai": True}, {"loai": "hoi_lai"}), "chap_nhan_hoi_lai")
ok(dat({"loai": "du_lieu", "chap_nhan_tu_choi": True}, {"loai": "tu_choi"}), "chap_nhan_tu_choi")
ok(not dat({"loai": "du_lieu"}, {"loai": "tu_choi"}), "tu_choi khong chap nhan thi KHONG dat")
d_, ld_ = H.cham(KV, {"loai": "du_lieu", "entity": "production", "ke_hoach": None, "tra_loi": None})
ok(d_ and any(x.startswith("mot_phan") for x in ld_), "thieu ke_hoach/tra_loi: chi cham loai+entity, danh dau mot_phan")
ok(not dat(KV, {"loai": "du_lieu", "entity": "defect", "ke_hoach": None, "tra_loi": None}), "mot_phan van cham entity")

# ------------------------------------------------------------------ dot bien
# Sua ma nguon cua bo cham (bo mot luat), nap lai thanh module rieng, roi chay CHINH cac ca o tren:
# ca phai ra ket qua SAI (= test se do). Neu mutant van cho ket qua dung -> test khong bat duoc luat do.
def mutant(cu, moi):
    with open(H.__file__, encoding="utf-8") as f:
        src = f.read()
    ok(src.count(cu) == 1, "dot bien: mau '%s' phai xuat hien dung 1 lan trong bo cham" % cu)
    ns = {"__name__": "mutant", "__file__": H.__file__}
    exec(compile(src.replace(cu, moi), "mutant", "exec"), ns)
    return ns["cham"]


sai_entity = dict(KQ_DUNG, entity="defect", ke_hoach=dict(KQ_DUNG["ke_hoach"], entity="defect"))
m_a = mutant("elif ent_kv != ent_kq:", "elif False:")
ok(m_a(KV, sai_entity)[0] is True, "dot bien (a): bo luat so entity thi ca 'sai entity' phai LOT => test do")
ok(not dat(KV, sai_entity), "nguyen ban: ca 'sai entity' phai do")
m_b = mutant("if str(s).lower() in low:", "if False:")
ca_kc = dict(KV, tra_loi_khong_chua=["OK"])
ok(m_b(ca_kc, KQ_DUNG)[0] is True, "dot bien (b): bo luat khong_chua thi ca phai LOT => test do")
ok(not dat(ca_kc, KQ_DUNG), "nguyen ban: ca 'khong_chua' phai do")

# ------------------------------------------------------------------ --that chay duoc
dong = []
tong = H.bao_cao_that(luot, ra=dong.append)
ok(tong["n"] == len(luot) and 0 < tong["dat"] <= tong["n"], "bao_cao_that so lieu vo ly: %s" % tong)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
