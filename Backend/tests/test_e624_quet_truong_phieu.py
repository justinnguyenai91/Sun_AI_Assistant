# -*- coding: utf-8 -*-
"""E624 ticket-field sweep: every leaf field of the ticket schema rides
one minimal valid ticket through the real path, with NO code change.

    ticket -> ticket_adapter.to_legacy_obj
           -> hieu_cau.kiem_khung (validated frame)

One case per leaf field (44 leaves, walked automatically from
build_ticket_schema; see the guard at the end). Each case pins where
the field lands after the adapter and after kiem_khung, so a later
round that fixes a ROT field must move its expectation on purpose.

Counts by verdict: 41 DI_TOI, 2 TIEU_THU_CO_CHU_DICH, 1 ROT (detail
only; nha_may flipped to DI_TOI in round 2 via the env stub below).
Factory routing keys (DJVN, TMS) only count when MES_FACTORY_BASE_URLS
lists them (stubbed below before the first import); without that env
the regex fallback drops them - see the nha_may cases.

Verdicts: DI_TOI (lands on the validated frame / legacy obj as-is,
possibly renamed), TIEU_THU_CO_CHU_DICH (the content reaches a
consumer under another key), ROT (a consumer exists but the value
never reaches it). 'detail' has NO case here on purpose: M3 is
checking its real path separately (brief item 5); the guard counts
it as the one known leaf without a case.

Table (field | adapter puts it | after kiem_khung | first consumer
| verdict). Consumer = first grep hit in tool_selector / app / adapters.

loai_cau | obj.loai_cau | frame.kind=data | tool_selector.py:1584 | DI_TOI
cong_cu | obj.tool=loi | frame.tool=loi | tool_selector.py:172 | DI_TOI
chi_so[] | khung.chi_so | frame.chi_so | tool_selector.py:1211 | DI_TOI
y_dinh | khung.y_dinh | frame.y_dinh | tool_selector.py:2820 | DI_TOI
nha_may | args.factory=DJVN | frame.args.factory=DJVN (env stub; TMS likewise) | tool_selector.py:689 | DI_TOI
nha_may_nguyen_van | khung.nha_may_nguyen_van | frame.nha_may_nguyen_van + frame.nha_may=[DJVN1] | tool_selector.py:3174 | DI_TOI
thoi_gian.kieu | khung.thoi_gian.kieu | frame.thoi_gian.kieu | tool_selector.py:1129 | DI_TOI
thoi_gian.nguyen_van | khung.thoi_gian.nguyen_van + khung.cum_ky_nguyen_van | frame.thoi_gian.nguyen_van + frame.cum_ky_nguyen_van | app.py:496 | DI_TOI
thoi_gian.don_vi | khung.thoi_gian.don_vi | frame.thoi_gian.don_vi | tool_selector.py:1129 | DI_TOI
thoi_gian.vi_tri | khung.thoi_gian.vi_tri | frame.thoi_gian.vi_tri (ky_lich) / frame.thoi_gian.ngay.vi_tri (trong_ngay, ca) | tool_selector.py:1129 | DI_TOI
thoi_gian.ngay_tuan | khung.thoi_gian.ngay_tuan | frame.thoi_gian.ngay_tuan | tool_selector.py:1129 | DI_TOI
thoi_gian.so_nguyen_van | khung.thoi_gian.so_nguyen_van | frame.thoi_gian.so_nguyen_van (value must be the whole phrase) | tool_selector.py:1129 | DI_TOI
thoi_gian.ngay_nguyen_van | khung.thoi_gian.ngay_nguyen_van | frame.thoi_gian.ngay_nguyen_van | tool_selector.py:1129 | DI_TOI
thoi_gian.thang_nguyen_van | khung.thoi_gian.thang_nguyen_van | frame.thoi_gian.thang_nguyen_van | tool_selector.py:1129 | DI_TOI
thoi_gian.nam_nguyen_van | khung.thoi_gian.nam_nguyen_van | frame.thoi_gian.nam_nguyen_van | tool_selector.py:1129 | DI_TOI
thoi_gian.chot | khung.thoi_gian.chot | frame.thoi_gian.chot | tool_selector.py:1129 | DI_TOI
thoi_gian.bat_dau | khung.thoi_gian.bat_dau | frame.thoi_gian.bat_dau | tool_selector.py:1129 | DI_TOI
thoi_gian.ket_thuc | khung.thoi_gian.ket_thuc | frame.thoi_gian.ket_thuc | tool_selector.py:1129 | DI_TOI
"""
# Table (continued):
# thoi_gian.gio_bat_dau_nguyen_van | khung.thoi_gian.gio_bat_dau_nguyen_van (+ bat_dau=gio filled by adapter) | frame.thoi_gian.gio_bat_dau_nguyen_van | tool_selector.py:1129 | DI_TOI
# thoi_gian.gio_ket_thuc_nguyen_van | khung.thoi_gian.gio_ket_thuc_nguyen_van (+ ket_thuc=gio filled by adapter) | frame.thoi_gian.gio_ket_thuc_nguyen_van | tool_selector.py:1129 | DI_TOI
# thoi_gian.ca_nguyen_van | khung.thoi_gian.ca_nguyen_van | frame.thoi_gian.ca_nguyen_van | tool_selector.py:1129 | DI_TOI
# thoi_gian.tu_nguyen_van | khung.thoi_gian.tu (sub-frame, khoang) | frame.thoi_gian.tu.nguyen_van | tool_selector.py:1129 | TIEU_THU_CO_CHU_DICH
# thoi_gian.den_nguyen_van | khung.thoi_gian.den (sub-frame, khoang) | frame.thoi_gian.den.nguyen_van | tool_selector.py:1129 | TIEU_THU_CO_CHU_DICH
# doi_tuong[].loai | khung.doi_tuong[].loai + args.line | frame.doi_tuong[].loai + frame.args.line | tool_selector.py:768 | DI_TOI
# doi_tuong[].nguyen_van | khung.doi_tuong[].nguyen_van + args.line | frame.doi_tuong[].nguyen_van + frame.args.line | tool_selector.py:768 | DI_TOI
# pham_vi[].khoa | khung.pham_vi.ca | frame.pham_vi.ca | tool_selector.py:575 | DI_TOI
# pham_vi[].gia_tri | khung.pham_vi.ca.gia_tri | frame.pham_vi.ca.gia_tri | tool_selector.py:575 | DI_TOI
# pham_vi[].nguyen_van | khung.pham_vi.ca.nguyen_van | frame.pham_vi.ca.nguyen_van | tool_selector.py:575 | DI_TOI
# chia_theo[] | args.group_by + khung.chieu | frame.args.group_by + frame.chieu | tool_selector.py:172 | DI_TOI
# dims_mode | khung.dims_mode | frame.dims_mode | tool_selector.py:2972 | DI_TOI
# detail | (nowhere: adapter drops it) | MAT | dem_serial_service.py:1373 args.detail | ROT (CAN-S2, no case: fixed on M3 branch, flips at dot-14 merge)
# sap_xep.chieu | khung.sap_xep.chieu | frame.sap_xep.chieu | tool_selector.py:4538 | DI_TOI
# sap_xep.so_luong_nguyen_van | args.top + khung.sap_xep.nguyen_van + khung.sap_xep.so_luong_nguyen_van | frame.args.top + frame.sap_xep.nguyen_van + frame.sap_xep.so_luong_nguyen_van (GS E834: digits keep the key, a bare comparative word drops it) | tool_selector.py:4538 | DI_TOI
# phep_tinh.loai | obj.phep_tinh.loai | frame.phep_tinh.loai | tool_selector.py:1688 | DI_TOI
# phep_tinh.muc_tieu_nguyen_van | obj.phep_tinh.muc_tieu (float) | frame.phep_tinh.muc_tieu | tool_selector.py:1688 | DI_TOI
# hien_thi.ten_ma | khung.hien_thi.ten_ma | frame.hien_thi.ten_ma | tool_selector.py:1261 | DI_TOI
# hien_thi.bieu_do | khung.hien_thi.bieu_do | frame.hien_thi.bieu_do | tool_selector.py:1261 | DI_TOI
# hien_thi.an_cot[] | khung.hien_thi.an_cot | frame.hien_thi.an_cot (value must be a known column/metric) | tool_selector.py:1261 | DI_TOI
# tham_chieu | khung.tham_chieu_cau_truoc | frame.tham_chieu_cau_truoc | tool_selector.py:1125 | DI_TOI
# thieu[] | obj.missing=[topic] | (not a frame field) | tool_selector.py:1584 obj.missing | DI_TOI
# nguong.che_do | khung.lenh_nguong.che_do | frame.lenh_nguong.che_do (only when loai_cau=lenh_nguong) | app.py:4042 | DI_TOI
# nguong.nguyen_van[] | khung.lenh_nguong.nguyen_van (joined) + khung.lenh_nguong.nguong[] | frame.lenh_nguong.nguyen_van + frame.lenh_nguong.nguong[] (with parsed gia_tri) | app.py:4042 | DI_TOI
# chua_hieu[].nguyen_van | khung.chua_hieu[].nguyen_van | frame.chua_hieu[].nguyen_van | tool_selector.py:775 | DI_TOI
# chua_hieu[].loai | khung.chua_hieu[].loai | frame.chua_hieu[].loai | tool_selector.py:775 | DI_TOI
#
# Sentences below are hand-written for this sweep, none copied from any
# real chat sentence or from another test file's tables. A value only
# counts when the question itself anchors it (the validators drop
# unanchored numbers, factories and spans by design), so each case
# carries its value inside its own question.
#
# Run: python tests/test_e624_quet_truong_phieu.py (from Backend).
# Last line "DAT - 0 loi / N ca" or "HONG - M loi / N ca".
import copy
import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)
# Stub factory map: fake URLs, never fetched. Must be set BEFORE the
# first import: scope_filters caches the known codes on first call.
_FACTORY_ENV_STUB = (
    '{"TMS": "http://stub.invalid", "DJVN": "http://stub.invalid", '
    '"FAC01": "http://stub.invalid", "DJVN1": "http://stub.invalid"}'
)
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false",
                   "REDIS_ENABLED": "false",
                   "MES_FACTORY_BASE_URLS": _FACTORY_ENV_STUB})

from app.planner import ticket_adapter as ta  # noqa: E402
from app.planner.hieu_cau import kiem_khung  # noqa: E402
from app.planner import scope_filters as _sf  # noqa: E402
from app.planner.ticket_schema import build_ticket_schema  # noqa: E402

FAILS = []
TOTAL = [0]


def check(name, got, want):
    TOTAL[0] += 1
    if got != want:
        FAILS.append("%s: got %r want %r" % (name, got, want))



def base_ticket():
    """One minimal valid ticket: a defect question about last week."""
    return {
        "loai_cau": "du_lieu", "cong_cu": "loi", "chi_so": ["defect_count"],
        "y_dinh": "", "nha_may": "", "nha_may_nguyen_van": "",
        "thoi_gian": {"kieu": "ky_lich", "nguyen_van": "tuan truoc",
                      "don_vi": "tuan", "vi_tri": "truoc", "ngay_tuan": "",
                      "so_nguyen_van": "", "ngay_nguyen_van": "",
                      "thang_nguyen_van": "", "nam_nguyen_van": "", "chot": "",
                      "bat_dau": "", "ket_thuc": "",
                      "gio_bat_dau_nguyen_van": "",
                      "gio_ket_thuc_nguyen_van": "", "ca_nguyen_van": "",
                      "tu_nguyen_van": "", "den_nguyen_van": ""},
        "doi_tuong": [], "pham_vi": [], "chia_theo": [], "dims_mode": "",
        "detail": False,
        "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
        "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
        "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
        "tham_chieu": "khong", "thieu": [],
        "nguong": {"che_do": "", "nguyen_van": []}, "chua_hieu": [],
    }


def run_path(ticket, question):
    """Ticket through the real path; returns (legacy obj, validated frame)."""
    obj = ta.to_legacy_obj(copy.deepcopy(ticket))
    frame = kiem_khung(copy.deepcopy(obj), question, {})
    return obj, frame


def frame_time(frame):
    return (frame or {}).get("thoi_gian") or {}


def frame_args(frame):
    return (frame or {}).get("args") or {}


def set_time(ticket, **fields):
    ticket["thoi_gian"].update(fields)
    return ticket


# --- top-level fields -----------------------------------------------------
_obj, _fr = run_path(base_ticket(), "loi tuan truoc")
check("loai_cau-obj", _obj.get("loai_cau"), "du_lieu")
check("loai_cau-frame-kind", (_fr or {}).get("kind"), "data")
check("cong_cu-obj-tool", _obj.get("tool"), "loi")
check("cong_cu-frame-tool", (_fr or {}).get("tool"), "loi")
check("chi_so-frame", (_fr or {}).get("chi_so"), ["defect_count"])

_t = base_ticket()
_t["y_dinh"] = "theo_doi"
_obj, _fr = run_path(_t, "loi tuan truoc")
check("y_dinh-frame", (_fr or {}).get("y_dinh"), "theo_doi")

# DI_TOI (round 2): with the env stub above, known_factory_codes() holds
# the routing keys (TMS, DJVN) as well as the API codes (FAC01, DJVN1),
# so is_factory_code accepts them and kiem_khung keeps args.factory when
# the question names the factory (its span is in the question).
check("nha_may-known-codes", sorted(_sf.known_factory_codes()),
      ["DJVN", "DJVN1", "FAC01", "TMS"])
_t = base_ticket()
_t["nha_may"] = "DJVN"
_obj, _fr = run_path(_t, "loi tuan truoc o DJVN")
check("nha_may-adapter-args-factory", (_obj.get("args") or {}).get("factory"), "DJVN")
check("nha_may-frame-args-factory", frame_args(_fr).get("factory"), "DJVN")
_t = base_ticket()
_t["nha_may"] = "TMS"
_obj, _fr = run_path(_t, "loi tuan truoc o TMS")
check("nha_may-tms-adapter-args-factory", (_obj.get("args") or {}).get("factory"), "TMS")
check("nha_may-tms-frame-args-factory", frame_args(_fr).get("factory"), "TMS")
# No env: the known set is empty, so is_factory_code falls back to the
# regex [A-Z]{2,6}\d{1,4}, which drops a digit-less routing key like
# 'DJVN'. This is test-only behaviour (not a prod path): on prod the map
# always lists the routing keys. Reset the module cache so the next call
# re-reads the (absent) env, then restore the stub for the cases below.
_sf._FACTORY_CACHE = None
os.environ.pop("MES_FACTORY_BASE_URLS", None)
_sf._FACTORY_CACHE = None
_t = base_ticket()
_t["nha_may"] = "DJVN"
_obj, _fr = run_path(_t, "loi tuan truoc o DJVN")
check("nha_may-no-env-adapter-args-factory", (_obj.get("args") or {}).get("factory"), "DJVN")
check("nha_may-no-env-frame-args-no-factory", "factory" not in frame_args(_fr), True)
check("nha_may-no-env-frame-no-nha_may", "nha_may" not in (_fr or {}), True)
os.environ["MES_FACTORY_BASE_URLS"] = _FACTORY_ENV_STUB
_sf._FACTORY_CACHE = None
_t = base_ticket()
_t["nha_may"] = "DJVN"
_obj, _fr = run_path(_t, "loi tuan truoc o DJVN")
check("nha_may-restore-frame-args-factory", frame_args(_fr).get("factory"), "DJVN")

_t = base_ticket()
_t["nha_may_nguyen_van"] = "DJVN"
_obj, _fr = run_path(_t, "loi tuan truoc o DJVN")
check("nha_may_nguyen_van-frame-span", (_fr or {}).get("nha_may_nguyen_van"), "DJVN")
check("nha_may_nguyen_van-frame-codes", (_fr or {}).get("nha_may"), ["DJVN1"])

# --- thoi_gian fields ------------------------------------------------------
_obj, _fr = run_path(base_ticket(), "loi tuan truoc")
check("tg.kieu", frame_time(_fr).get("kieu"), "ky_lich")
check("tg.nguyen_van", frame_time(_fr).get("nguyen_van"), "tuan truoc")
check("tg.nguyen_van-cum", (_fr or {}).get("cum_ky_nguyen_van"), "tuan truoc")
check("tg.don_vi", frame_time(_fr).get("don_vi"), "tuan")
check("tg.vi_tri", frame_time(_fr).get("vi_tri"), "truoc")

_t = set_time(base_ticket(), nguyen_van="thu nam tuan truoc", ngay_tuan="thu5")
_obj, _fr = run_path(_t, "loi thu nam tuan truoc")
check("tg.ngay_tuan", frame_time(_fr).get("ngay_tuan"), "thu5")

_t = set_time(base_ticket(), kieu="gan_day", nguyen_van="3 ng\u00e0y qua",
              don_vi="ngay", so_nguyen_van="3 ng\u00e0y qua")
_obj, _fr = run_path(_t, "loi 3 ng\u00e0y qua")
check("tg.so_nguyen_van", frame_time(_fr).get("so_nguyen_van"), "3 ng\u00e0y qua")

_t = set_time(base_ticket(), kieu="ngay_ten", nguyen_van="ngay 3 thang 4",
              ngay_nguyen_van="ngay 3", thang_nguyen_van="thang 4")
_obj, _fr = run_path(_t, "loi ngay 3 thang 4")
check("tg.ngay_nguyen_van", frame_time(_fr).get("ngay_nguyen_van"), "ngay 3")
check("tg.thang_nguyen_van", frame_time(_fr).get("thang_nguyen_van"), "thang 4")

_t = set_time(base_ticket(), kieu="ngay_ten", nguyen_van="thang 3 nam 2024",
              thang_nguyen_van="thang 3", nam_nguyen_van="nam 2024")
_obj, _fr = run_path(_t, "loi thang 3 nam 2024")
check("tg.nam_nguyen_van", frame_time(_fr).get("nam_nguyen_van"), "nam 2024")

_t = set_time(base_ticket(), kieu="ngay_ten", nguyen_van="cuoi thang 3",
              thang_nguyen_van="thang 3", chot="cuoi")
_obj, _fr = run_path(_t, "loi cuoi thang 3")
check("tg.chot", frame_time(_fr).get("chot"), "cuoi")


_t = set_time(base_ticket(), kieu="trong_ngay", nguyen_van="hom nay",
              vi_tri="nay", bat_dau="dau_ca", ket_thuc="het_ca")
_obj, _fr = run_path(_t, "loi hom nay")
check("tg.bat_dau", frame_time(_fr).get("bat_dau"), "dau_ca")
check("tg.ket_thuc", frame_time(_fr).get("ket_thuc"), "het_ca")
check("tg.vi_tri-trong_ngay-ngay", frame_time(_fr).get("ngay"), {"vi_tri": "nay"})

_t = set_time(base_ticket(), kieu="trong_ngay", nguyen_van="7h toi den gio",
              vi_tri="nay", gio_bat_dau_nguyen_van="7h toi", ket_thuc="bay_gio")
_obj, _fr = run_path(_t, "loi 7h toi den gio")
check("tg.gio_bat_dau", frame_time(_fr).get("gio_bat_dau_nguyen_van"), "7h toi")
check("tg.gio_bat_dau-mark", frame_time(_fr).get("bat_dau"), "gio")

_t = set_time(base_ticket(), kieu="trong_ngay", nguyen_van="7h toi den 9h",
              vi_tri="nay", gio_bat_dau_nguyen_van="7h toi",
              gio_ket_thuc_nguyen_van="9h")
_obj, _fr = run_path(_t, "loi 7h toi den 9h")
check("tg.gio_ket_thuc", frame_time(_fr).get("gio_ket_thuc_nguyen_van"), "9h")
check("tg.gio_ket_thuc-mark", frame_time(_fr).get("ket_thuc"), "gio")

_t = set_time(base_ticket(), kieu="ca", nguyen_van="ca 1 hom nay",
              vi_tri="nay", ca_nguyen_van="ca 1")
_obj, _fr = run_path(_t, "loi ca 1 hom nay")
check("tg.ca_nguyen_van", frame_time(_fr).get("ca_nguyen_van"), "ca 1")
check("tg.vi_tri-ca-ngay", frame_time(_fr).get("ngay"), {"vi_tri": "nay"})

# tu/den: the endpoints do not survive as flat fields; each becomes a
# ky_lich sub-frame (TIEU_THU_CO_CHU_DICH).
_t = set_time(base_ticket(), kieu="khoang", nguyen_van="tu tuan truoc den tuan nay",
              tu_nguyen_van="tuan truoc", den_nguyen_van="tuan nay")
_obj, _fr = run_path(_t, "loi tu tuan truoc den tuan nay")
check("tg.tu_nguyen_van-sub", frame_time(_fr).get("tu"),
      {"kieu": "ky_lich", "nguyen_van": "tuan truoc", "don_vi": "tuan", "vi_tri": "truoc"})
check("tg.den_nguyen_van-sub", frame_time(_fr).get("den"),
      {"kieu": "ky_lich", "nguyen_van": "tuan nay", "don_vi": "tuan", "vi_tri": "nay"})

# --- doi_tuong / pham_vi / chia_theo / dims_mode ---------------------------
_t = base_ticket()
_t["doi_tuong"] = [{"loai": "line", "nguyen_van": "line CA01"}]
_obj, _fr = run_path(_t, "loi line CA01 tuan truoc")
check("doi_tuong.loai", (_fr or {}).get("doi_tuong"),
      [{"nguyen_van": "line CA01", "loai": "line"}])
check("doi_tuong.nguyen_van", ((_fr or {}).get("doi_tuong") or [{}])[0].get("nguyen_van"), "line CA01")
check("doi_tuong-args-line", frame_args(_fr).get("line"), "LINE CA01")

_t = base_ticket()
_t["pham_vi"] = [{"khoa": "ca", "gia_tri": "ca_1", "nguyen_van": "ca 1"}]
_obj, _fr = run_path(_t, "loi ca 1 tuan truoc")
check("pham_vi.khoa", (_fr or {}).get("pham_vi"),
      {"ca": {"gia_tri": "ca_1", "nguyen_van": "ca 1"}})
check("pham_vi.gia_tri", ((_fr or {}).get("pham_vi") or {}).get("ca", {}).get("gia_tri"), "ca_1")
check("pham_vi.nguyen_van", ((_fr or {}).get("pham_vi") or {}).get("ca", {}).get("nguyen_van"), "ca 1")

_t = base_ticket()
_t["chia_theo"] = ["shift"]
_obj, _fr = run_path(_t, "loi tuan truoc")
check("chia_theo-frame-chieu", (_fr or {}).get("chieu"), ["shift"])
check("chia_theo-frame-args-group_by", frame_args(_fr).get("group_by"), ["shift"])

_t = base_ticket()
_t["dims_mode"] = "add"
_t["tham_chieu"] = "cau_truoc"
_t["chia_theo"] = ["shift"]
_obj, _fr = run_path(_t, "tuan truoc, them ca nua xem sao")
check("dims_mode-frame", (_fr or {}).get("dims_mode"), "add")
check("dims_mode-time-kept", frame_time(_fr).get("kieu"), "ky_lich")


# --- sap_xep / phep_tinh ----------------------------------------------------
_t = base_ticket()
_t["sap_xep"] = {"chieu": "giam", "so_luong_nguyen_van": "top 5"}
_obj, _fr = run_path(_t, "loi top 5 tuan truoc")
check("sap_xep.chieu", ((_fr or {}).get("sap_xep") or {}).get("chieu"), "giam")
# so_luong_nguyen_van: GS E834 — "top 5" states a count (digits), so the
# literal key is kept on the validated frame, and its content also survives
# as args.top and as frame.sap_xep.nguyen_van.
check("sap_xep.so_luong-args-top", frame_args(_fr).get("top"), 5)
check("sap_xep.so_luong-frame-nguyen_van", ((_fr or {}).get("sap_xep") or {}).get("nguyen_van"), "top 5")
check("sap_xep.so_luong-literal-key-kept", ((_fr or {}).get("sap_xep") or {}).get("so_luong_nguyen_van"), "top 5")

# GS E834: a bare comparative word states no count, so the literal key is
# dropped and no args.top is set.
_t = base_ticket()
_t["sap_xep"] = {"chieu": "giam", "so_luong_nguyen_van": "nhi\u1ec1u nh\u1ea5t"}
_obj, _fr = run_path(_t, "loi nhieu nhat tuan truoc")
check("sap_xep.so_luong-superlative-args-top", frame_args(_fr).get("top"), None)
check("sap_xep.so_luong-superlative-literal-key-dropped", "so_luong_nguyen_van" not in ((_fr or {}).get("sap_xep") or {}), True)

_t = base_ticket()
_t["phep_tinh"] = {"loai": "tong", "muc_tieu_nguyen_van": "100"}
_obj, _fr = run_path(_t, "loi tong muc tieu 100 tuan truoc")
check("phep_tinh.loai", ((_fr or {}).get("phep_tinh") or {}).get("loai"), "tong")
check("phep_tinh.muc_tieu", ((_fr or {}).get("phep_tinh") or {}).get("muc_tieu"), 100.0)

# --- hien_thi / tham_chieu / thieu ------------------------------------------
_t = base_ticket()
_t["hien_thi"] = {"ten_ma": "ten", "bieu_do": "", "an_cot": []}
_obj, _fr = run_path(_t, "loi tuan truoc")
check("hien_thi.ten_ma", ((_fr or {}).get("hien_thi") or {}).get("ten_ma"), "ten")

_t = base_ticket()
_t["hien_thi"] = {"ten_ma": "", "bieu_do": "bar", "an_cot": []}
_obj, _fr = run_path(_t, "loi tuan truoc")
check("hien_thi.bieu_do", ((_fr or {}).get("hien_thi") or {}).get("bieu_do"), "bar")

_t = base_ticket()
_t["hien_thi"] = {"ten_ma": "ten", "bieu_do": "", "an_cot": ["defect_count"]}
_obj, _fr = run_path(_t, "loi tuan truoc")
check("hien_thi.an_cot", ((_fr or {}).get("hien_thi") or {}).get("an_cot"), ["defect_count"])

_t = base_ticket()
_t["tham_chieu"] = "cau_truoc"
_obj, _fr = run_path(_t, "loi tuan truoc")
check("tham_chieu-frame", (_fr or {}).get("tham_chieu_cau_truoc"), True)

_t = base_ticket()
_t["thieu"] = ["chu_de"]
_obj, _fr = run_path(_t, "loi tuan truoc")
check("thieu-obj-missing", _obj.get("missing"), ["topic"])
check("thieu-frame-present", _fr is not None, True)

# --- nguong (only meaningful when loai_cau=lenh_nguong) ----------------------
def _lenh_ticket():
    _t = base_ticket()
    _t["loai_cau"] = "lenh_nguong"
    _t["cong_cu"] = ""
    _t["chi_so"] = []
    return _t

_t = _lenh_ticket()
_t["nguong"] = {"che_do": "ke_lai", "nguyen_van": ["ke lai"]}
_obj, _fr = run_path(_t, "ke lai cho toi khi loi vuot nguong")
check("nguong.che_do", ((_fr or {}).get("lenh_nguong") or {}).get("che_do"), "ke_lai")

_t = _lenh_ticket()
_t["nguong"] = {"che_do": "ke_lai", "nguyen_van": ["duoi 80"]}
_obj, _fr = run_path(_t, "ke lai khi loi duoi 80")
check("nguong.nguyen_van", ((_fr or {}).get("lenh_nguong") or {}).get("nguyen_van"), "duoi 80")
check("nguong.nguyen_van-parsed", ((_fr or {}).get("lenh_nguong") or {}).get("nguong"),
      [{"nguyen_van": "duoi 80", "gia_tri": 80.0}])

# --- chua_hieu ---------------------------------------------------------------
_t = base_ticket()
_t["chua_hieu"] = [{"nguyen_van": "zzz", "loai": "doi_tuong"}]
_obj, _fr = run_path(_t, "loi tuan truoc zzz")
check("chua_hieu.nguyen_van", (_fr or {}).get("chua_hieu"),
      [{"nguyen_van": "zzz", "loai": "doi_tuong"}])
check("chua_hieu.loai", ((_fr or {}).get("chua_hieu") or [{}])[0].get("loai"), "doi_tuong")

# --- schema guard: a new schema field must fail this file -------------------
EXPECTED_LEAVES = {
    "loai_cau", "cong_cu", "chi_so[]", "y_dinh", "nha_may",
    "nha_may_nguyen_van",
    "thoi_gian.kieu", "thoi_gian.nguyen_van", "thoi_gian.don_vi",
    "thoi_gian.vi_tri", "thoi_gian.ngay_tuan", "thoi_gian.so_nguyen_van",
    "thoi_gian.ngay_nguyen_van", "thoi_gian.thang_nguyen_van",
    "thoi_gian.nam_nguyen_van", "thoi_gian.chot", "thoi_gian.bat_dau",
    "thoi_gian.ket_thuc", "thoi_gian.gio_bat_dau_nguyen_van",
    "thoi_gian.gio_ket_thuc_nguyen_van", "thoi_gian.ca_nguyen_van",
    "thoi_gian.tu_nguyen_van", "thoi_gian.den_nguyen_van",
    "doi_tuong[].loai", "doi_tuong[].nguyen_van",
    "pham_vi[].khoa", "pham_vi[].gia_tri", "pham_vi[].nguyen_van",
    "chia_theo[]", "dims_mode",
    "sap_xep.chieu", "sap_xep.so_luong_nguyen_van",
    "phep_tinh.loai", "phep_tinh.muc_tieu_nguyen_van",
    "hien_thi.ten_ma", "hien_thi.bieu_do", "hien_thi.an_cot[]",
    "tham_chieu", "thieu[]", "nguong.che_do", "nguong.nguyen_van[]",
    "chua_hieu[].nguyen_van", "chua_hieu[].loai",
}


def schema_leaves(node, prefix):
    out = set()
    if not isinstance(node, dict):
        return out
    kind = node.get("type")
    if kind == "object":
        for key, sub in (node.get("properties") or {}).items():
            out |= schema_leaves(sub, prefix + "." + key if prefix else key)
    elif kind == "array":
        out |= schema_leaves(node.get("items") or {}, prefix + "[]")
    else:
        out.add(prefix)
    return out


_leaves = set()
for _key, _node in build_ticket_schema().get("properties", {}).items():
    _leaves |= schema_leaves(_node, _key)
# 'detail' is the one leaf with no case here (M3 lane; fixed on M3 branch,
# flips at dot-14 merge).
check("schema-leaves", _leaves, EXPECTED_LEAVES | {"detail"})
check("schema-leaf-count", len(_leaves), 44)

if FAILS:
    print("HONG - %d loi / %d ca" % (len(FAILS), TOTAL[0]))
    for _fail in FAILS:
        print("  SAI: " + _fail)
else:
    print("DAT - 0 loi / %d ca" % TOTAL[0])

