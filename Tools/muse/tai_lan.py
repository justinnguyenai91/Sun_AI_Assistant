#!/usr/bin/env python3
"""Đo tải làn Muse và bật/tắt chia tải sang làn dự phòng M3 (chủ SP 27/10 15:50).

Bận = khoảng làn đang chạy Cline: từ dòng "nhan <mã>" tới "xong <mã>" trong log chung /srv/muse/log/<làn>.log
(runner chép log chung cả lúc nhận lẫn lúc xong). Dòng "bat dau luong" (runner khởi động lại) đóng khoảng đang mở.
Khoảng còn mở ở cuối log = đang chạy, tính tới bây giờ.

Luật (KE-HOACH N.9):
  TAT -> BAT khi trung bình % bận M1+M2 trong 4 giờ gần nhất >= 70 VÀ còn >= 2 gói việc chính chưa ai nhận.
  BAT -> TAT khi trung bình < 50 VÀ đã BAT ít nhất 1 giờ (khoảng đệm, không bật tắt liên tục).
  Gói việc chính = gói chưa xong, chưa khoá, M1 hoặc M2 nhận được, không có dòng "Loại: phụ".
Khi BAT: gói chưa ai nhận có "Luồng" đúng tập {M1, M2} được ghi lại thành "Luồng: M1|M2|M3" kèm dòng đánh dấu;
khi về TAT: chỉ gói mang dấu đó (chưa ai nhận) được trả lại "Luồng: M1|M2". Gói ghi một làn (luật chấm chéo) không đụng.
Trường hợp làn hỏng mất chấm chéo: S2 giao M3 đích danh, không qua file này.

Dùng: tai_lan.py --in          (in 1 dòng, không đổi gì)
      tai_lan.py --cap-nhat    (gọi từ nap_goi mỗi 10 phút: tính, đổi trạng thái, ghi gói, ghi log)
Biến môi trường (để test): MUSE_LOGCHUNG, MUSE_INBOX, MUSE_OUTBOX, MUSE_HANG_CHO, MUSE_BAY_GIO (epoch).
KHÔNG BAO GIỜ xoá gì.
"""
import os
import re
import sys
import time
from datetime import datetime, timezone

LOGCHUNG = os.environ.get("MUSE_LOGCHUNG", "/srv/muse/log")
INBOX = os.environ.get("MUSE_INBOX", "/srv/muse/inbox")
OUTBOX = os.environ.get("MUSE_OUTBOX", "/srv/muse/outbox")
HANG = os.environ.get("MUSE_HANG_CHO", os.path.join(INBOX, ".hang_cho"))
BAY_GIO = int(os.environ.get("MUSE_BAY_GIO") or time.time())

LAN_CHINH = ("M1", "M2")
DU_PHONG = "M3"
CUA_SO = 4 * 3600
NGUONG_BAT = 70
NGUONG_TAT = 50
GIU_TOI_THIEU = 3600
GOI_TOI_THIEU = 2
DAU = "Chia tải M3: tự động"
TRANG_THAI = os.path.join(LOGCHUNG, "m3_tai")
LOG = os.path.join(LOGCHUNG, "tai_lan.log")

_DONG_LOG = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (nhan|xong|bat dau luong) ?(\S*)")
_LUONG = re.compile(r"^ *(\*\*)?lu.{1,3}ng(\*\*)? *:(.*)$", re.I)
_KHONG_GIAO = re.compile(r"^ *(\*\*)?kh.{1,3}ng +giao(\*\*)? *:(.*)$", re.I)
_LOAI_PHU = re.compile(r"^ *(\*\*)?lo.{1,3}i(\*\*)? *: *ph.{1,3} *$", re.I)
_VONG = re.compile(r"^ *(\*\*)?v.{1,3}ng(\*\*)? *: *(\d{1,3})", re.I)


def _epoch(s):
    # runner ghi `date '+%F %T'` trên máy chạy UTC
    return int(datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp())


def phan_tram_ban(lan):
    try:
        with open(os.path.join(LOGCHUNG, lan + ".log"), encoding="utf-8", errors="replace") as f:
            dong = f.read().splitlines()
    except OSError:
        return 0
    dau_cs = BAY_GIO - CUA_SO
    khoang, mo = [], None
    for d in dong:
        m = _DONG_LOG.match(d)
        if not m:
            continue
        t = _epoch(m.group(1))
        if m.group(2) == "nhan":
            if mo is not None:
                khoang.append((mo, t))
            mo = t
        elif mo is not None:  # xong hoặc runner khởi động lại
            khoang.append((mo, t))
            mo = None
    if mo is not None:
        khoang.append((mo, BAY_GIO))
    ban = sum(max(0, min(b, BAY_GIO) - max(a, dau_cs)) for a, b in khoang)
    return round(100 * ban / CUA_SO)


def _doc(p):
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _gia_tri(rx, noi_dung):
    for d in noi_dung.splitlines():
        m = rx.match(d)
        if m:
            return m.group(3).replace("*", "").strip()
    return ""


def _tap_lan(gia_tri):
    if re.fullmatch(r"(?i)b.{1,3}t k.{1,3}|any", gia_tri):
        return {"*"}
    return {t.upper() for t in re.split(r"[|,/;+\s]+", gia_tri) if t}


def _goi_chua_nhan(goc, ma, trong_hang):
    """Đường de-bai.md nếu gói chưa xong và chưa ai giữ khoá vòng hiện tại; ngược lại None."""
    db = os.path.join(goc, "de-bai.md")
    if not os.path.isfile(db):
        return None
    if not trong_hang:
        for k in ("XONG.txt", "KHONG-XONG.txt", "XONG-BO.txt", "DA-CHUYEN.txt"):
            if os.path.exists(os.path.join(OUTBOX, ma, k)):
                return None
        nd = _doc(db) or ""
        m = next((_VONG.match(d) for d in nd.splitlines() if _VONG.match(d)), None)
        if os.path.isdir(os.path.join(OUTBOX, ma, ".nhan-v" + (m.group(3) if m else "1"))):
            return None
    return db


def cac_goi_chua_nhan():
    for goc_cha, trong_hang in ((HANG, True), (INBOX, False)):
        try:
            ten = sorted(os.listdir(goc_cha))
        except OSError:
            continue
        for t in ten:
            if t.startswith(".") or not re.fullmatch(r"[A-Za-z0-9._-]+", t):
                continue
            ma = re.sub(r"^\d{3}-", "", t) if trong_hang else t
            db = _goi_chua_nhan(os.path.join(goc_cha, t), ma, trong_hang)
            if db:
                yield db


def la_viec_chinh(nd):
    if any(_LOAI_PHU.match(d) for d in nd.splitlines()):
        return False
    lan = _tap_lan(_gia_tri(_LUONG, nd))
    kg = _tap_lan(_gia_tri(_KHONG_GIAO, nd))
    return "*" in lan or bool((lan & set(LAN_CHINH)) - kg)


def _ghi_luong(db, nd, moi, dau):
    out, xong = [], False
    for d in nd.splitlines(keepends=True):
        if not xong and _LUONG.match(d):
            out.append("Luồng: " + moi + "\n")
            if dau:
                out.append(DAU + "\n")
            xong = True
        elif d.strip() == DAU:
            continue
        else:
            out.append(d)
    tam = db + ".tai_moi"
    with open(tam, "w", encoding="utf-8") as f:
        f.write("".join(out))
    os.replace(tam, db)


def doi_goi(bat):
    n = 0
    for db in cac_goi_chua_nhan():
        nd = _doc(db)
        if nd is None:
            continue
        lan = _tap_lan(_gia_tri(_LUONG, nd))
        co_dau = any(d.strip() == DAU for d in nd.splitlines())
        try:
            if bat and lan == set(LAN_CHINH):
                _ghi_luong(db, nd, "|".join(LAN_CHINH + (DU_PHONG,)), True)
                n += 1
            elif not bat and co_dau:
                _ghi_luong(db, nd, "|".join(LAN_CHINH), False)
                n += 1
        except OSError:
            continue
    return n


def doc_trang_thai():
    s = (_doc(TRANG_THAI) or "").split()
    if len(s) >= 2 and s[0] in ("BAT", "TAT") and s[1].isdigit():
        return s[0], int(s[1])
    return "TAT", 0


def tinh():
    pt = {lan: phan_tram_ban(lan) for lan in LAN_CHINH + (DU_PHONG,)}
    tb = round(sum(pt[l] for l in LAN_CHINH) / len(LAN_CHINH))
    so_goi = 0
    for db in cac_goi_chua_nhan():
        nd = _doc(db)
        if nd and la_viec_chinh(nd):
            so_goi += 1
    return pt, tb, so_goi


def quyet(cu, tu_luc, tb, so_goi):
    if cu == "TAT" and tb >= NGUONG_BAT and so_goi >= GOI_TOI_THIEU:
        return "BAT"
    if cu == "BAT" and tb < NGUONG_TAT and BAY_GIO - tu_luc >= GIU_TOI_THIEU:
        return "TAT"
    return cu


def main():
    che_do = sys.argv[1] if len(sys.argv) > 1 else "--in"
    pt, tb, so_goi = tinh()
    cu, tu_luc = doc_trang_thai()
    moi = quyet(cu, tu_luc, tb, so_goi)
    dong = "ban 4h: M1 %d%% M2 %d%% M3 %d%% | TB M1+M2 %d%% | goi chinh cho %d | M3 chia tai %s" % (
        pt["M1"], pt["M2"], pt["M3"], tb, so_goi, moi)
    if che_do == "--cap-nhat":
        if moi != cu:
            with open(TRANG_THAI + ".moi", "w") as f:
                f.write("%s %d\n" % (moi, BAY_GIO))
            os.replace(TRANG_THAI + ".moi", TRANG_THAI)
            dong += " (doi tu %s)" % cu
        n = doi_goi(moi == "BAT")
        if n:
            dong += " | ghi lai Luong %d goi" % n
        with open(LOG, "a") as f:
            f.write(datetime.fromtimestamp(BAY_GIO, timezone.utc).strftime("%Y-%m-%d %H:%M:%S ") + dong + "\n")
    print(dong)


if __name__ == "__main__":
    main()
