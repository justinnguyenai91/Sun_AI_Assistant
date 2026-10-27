#!/usr/bin/env python3
"""Test giả lập cho tai_lan.py (đo % bận làn Muse, bật/tắt chia tải M3) — thư mục tạm mkdtemp, KHÔNG chạm /srv/muse.

Dùng: python3 Tools/muse/test_tai_lan.py               (ca + đột biến)
      python3 Tools/muse/test_tai_lan.py --chi-ca <tai_lan.py>
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

AQUI = os.path.dirname(os.path.abspath(__file__))
GOC = os.path.join(AQUI, "tai_lan.py")
# Mốc giả: 2026-10-27 12:00:00 UTC
BAY_GIO = int(datetime(2026, 10, 27, 12, 0, 0, tzinfo=timezone.utc).timestamp())


def ts(gio, phut=0):
    return "2026-10-27 %02d:%02d:00" % (gio, phut)


class MoiTruong:
    def __init__(self, script):
        self.script = script
        self.w = tempfile.mkdtemp()
        for d in ("in/.hang_cho", "out", "log"):
            os.makedirs(os.path.join(self.w, d))

    def log(self, lan, dong):
        with open(os.path.join(self.w, "log", lan + ".log"), "w") as f:
            f.write("\n".join(dong) + "\n")

    def goi(self, ma, luong, hang=False, them=""):
        goc = os.path.join(self.w, "in", ".hang_cho" if hang else "", ma)
        os.makedirs(goc)
        with open(os.path.join(goc, "de-bai.md"), "w") as f:
            f.write("Luồng: %s\nVòng: 1\nThứ tự: 1\n%s\n# de\n" % (luong, them))
        return os.path.join(goc, "de-bai.md")

    def khoa(self, ma):
        os.makedirs(os.path.join(self.w, "out", ma, ".nhan-v1"))

    def trang_thai(self, tt, tu):
        with open(os.path.join(self.w, "log", "m3_tai"), "w") as f:
            f.write("%s %d\n" % (tt, tu))

    def doc_tt(self):
        with open(os.path.join(self.w, "log", "m3_tai")) as f:
            return f.read().split()[0]

    def chay(self, che_do="--cap-nhat", bay_gio=BAY_GIO):
        env = dict(os.environ, MUSE_LOGCHUNG=os.path.join(self.w, "log"), MUSE_INBOX=os.path.join(self.w, "in"),
                   MUSE_OUTBOX=os.path.join(self.w, "out"), MUSE_BAY_GIO=str(bay_gio))
        env.pop("MUSE_HANG_CHO", None)
        r = subprocess.run([sys.executable, "-I", self.script, che_do], env=env, capture_output=True, text=True,
                           timeout=30)
        if r.returncode != 0:
            raise AssertionError("rc=%d %s" % (r.returncode, r.stderr[-400:]))
        return r.stdout.strip()

    def don(self):
        shutil.rmtree(self.w)


def ban_cao(mt):
    """M1, M2 bận 3h/4h (75%)."""
    mt.log("M1", ["%s nhan A" % ts(8), "%s xong A rc=0 sau 1s" % ts(11)])
    mt.log("M2", ["%s nhan B" % ts(9), "%s xong B rc=0 sau 1s" % ts(12)])


def ban_vua(mt):
    """M1 bận 2h (50%), M2 bận 2.4h (60%) -> TB 55%."""
    mt.log("M1", ["%s nhan A" % ts(8), "%s xong A rc=0 sau 1s" % ts(10)])
    mt.log("M2", ["%s nhan B" % ts(9, 36), "%s xong B rc=0 sau 1s" % ts(12)])


def ban_thap(mt):
    """M1 bận 1h (25%), M2 0% -> TB 13%."""
    mt.log("M1", ["%s nhan A" % ts(10), "%s xong A rc=0 sau 1s" % ts(11)])
    mt.log("M2", [])


def ca_phan_tram(mt):
    # cửa sổ 08:00–12:00. M1: khoảng trước cửa sổ bị cắt (07:00–09:00 -> 1h), 10:00 nhận rồi runner khởi động lại
    # 10:30 (đóng khoảng), 11:00 nhận còn mở -> tới 12:00. Tổng 1 + 0.5 + 1 = 2.5h = 62.5% -> 62 (round của Python làm tròn về số chẵn).
    mt.log("M1", ["%s nhan A" % ts(7), "%s xong A rc=0 sau 1s" % ts(9), "%s nhan B" % ts(10),
                  "%s bat dau luong M1, tai khoan x" % ts(10, 30), "%s nhan C" % ts(11)])
    mt.log("M2", ["rac khong phai dong log", "%s nhan D" % ts(8), "%s xong D rc=1 sau 1s" % ts(9)])
    out = mt.chay("--in")
    assert "M1 62%" in out and "M2 25%" in out and "TB M1+M2 44%" in out, out


def ca_bat(mt):
    ban_cao(mt)
    mt.goi("P-1", "M1|M2"); mt.goi("P-2", "M2", hang=True)
    out = mt.chay()
    assert mt.doc_tt() == "BAT" and "doi tu TAT" in out, out


def ca_khong_bat_thieu_goi(mt):
    ban_cao(mt)
    mt.goi("P-1", "M1|M2")
    mt.goi("P-2", "M1|M2", them="Loại: phụ")      # việc phụ không tính
    mt.goi("P-3", "M1"); mt.khoa("P-3")            # đã có làn nhận
    mt.goi("P-4", "M3")                            # chỉ M3 nhận được
    mt.goi("P-5", "M1|M2", them="Không giao: M1 M2")
    out = mt.chay()
    assert "goi chinh cho 1" in out and "M3 chia tai TAT" in out, out


def ca_khong_bat_tai_thap(mt):
    ban_vua(mt)
    mt.goi("P-1", "M1|M2"); mt.goi("P-2", "M1|M2")
    out = mt.chay()
    assert "TB M1+M2 55%" in out and "M3 chia tai TAT" in out, out


def ca_dem_giu_bat(mt):
    # tải 55% nằm trong khoảng đệm 50–70 -> giữ BAT
    ban_vua(mt); mt.trang_thai("BAT", BAY_GIO - 7200)
    mt.chay()
    assert mt.doc_tt() == "BAT"


def ca_tat_sau_1h(mt):
    ban_thap(mt); mt.trang_thai("BAT", BAY_GIO - 3600)
    mt.chay()
    assert mt.doc_tt() == "TAT"


def ca_chua_du_1h(mt):
    ban_thap(mt); mt.trang_thai("BAT", BAY_GIO - 1800)
    mt.chay()
    assert mt.doc_tt() == "BAT"


def ca_ghi_luong(mt):
    ban_cao(mt)
    a = mt.goi("P-1", "M1|M2")
    b = mt.goi("001-P-2", "M2 | M1", hang=True)
    c = mt.goi("P-3", "M1")                         # một làn (luật chấm chéo) -> không đụng
    d = mt.goi("P-4", "M1|M2"); mt.khoa("P-4")      # đã có làn nhận -> không đụng
    mt.chay()
    da, db, dc, dd = (open(p).read() for p in (a, b, c, d))
    assert da.startswith("Luồng: M1|M2|M3\nChia tải M3: tự động\nVòng: 1"), da
    assert db.startswith("Luồng: M1|M2|M3\n"), db
    assert dc.startswith("Luồng: M1\n") and dd.startswith("Luồng: M1|M2\n"), (dc, dd)
    # chạy lại khi vẫn BAT: không ghi đôi dấu
    mt.chay()
    assert open(a).read().count("Chia tải M3") == 1
    # về TAT: chỉ gói mang dấu được trả lại
    ban_thap(mt); mt.trang_thai("BAT", BAY_GIO - 7200)
    e = mt.goi("P-5", "M1|M2|M3")                   # S2 tự ghi (không có dấu) -> giữ
    mt.chay()
    assert open(a).read().startswith("Luồng: M1|M2\nVòng: 1"), open(a).read()
    assert "Chia tải" not in open(a).read()
    assert open(e).read().startswith("Luồng: M1|M2|M3\n")


def ca_in_khong_doi(mt):
    ban_cao(mt)
    a = mt.goi("P-1", "M1|M2"); mt.goi("P-2", "M1|M2")
    mt.chay("--in")
    assert not os.path.exists(os.path.join(mt.w, "log", "m3_tai"))
    assert not os.path.exists(os.path.join(mt.w, "log", "tai_lan.log"))
    assert open(a).read().startswith("Luồng: M1|M2\n")


CA = [ca_phan_tram, ca_bat, ca_khong_bat_thieu_goi, ca_khong_bat_tai_thap, ca_dem_giu_bat, ca_tat_sau_1h,
      ca_chua_du_1h, ca_ghi_luong, ca_in_khong_doi]


def chay_ca(script, im=False):
    loi = 0
    for ca in CA:
        mt = MoiTruong(script)
        try:
            ca(mt)
            im or print("  DAT", ca.__name__)
        except Exception as e:  # noqa: BLE001 — test runner tự viết
            loi += 1
            im or print("  SAI", ca.__name__, str(e)[:300])
        finally:
            mt.don()
    return loi


DOT_BIEN = [
    ("bo khoang dem (tat o 70)", r"NGUONG_TAT = 50", "NGUONG_TAT = 70"),
    ("bo dieu kien so goi", r"and so_goi >= GOI_TOI_THIEU", ""),
    ("bo giu toi thieu 1h", r"and BAY_GIO - tu_luc >= GIU_TOI_THIEU", ""),
    ("bat dau khong dong khoang", r'elif mo is not None:  # xong', 'elif m.group(2) == "xong" and mo is not None:  #'),
    ("tra lai ca goi khong dau", r"elif not bat and co_dau:", "elif not bat and lan == {'M1', 'M2', 'M3'}:"),
    ("ghi lai goi da khoa", r'if os.path.isdir\(os.path.join\(OUTBOX, ma, ".nhan-v"', 'if False and os.path.isdir(os.path.join(OUTBOX, ma, ".nhan-v"'),
]


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--chi-ca":
        sys.exit(1 if chay_ca(sys.argv[2]) else 0)
    print("== Ca that")
    loi = chay_ca(GOC)
    print("== Dot bien")
    src = open(GOC).read()
    lot = 0
    tmp = tempfile.mkdtemp()
    try:
        for ten, cu, moi in DOT_BIEN:
            m = re.sub(cu, moi, src, count=1)
            if m == src:
                print("  KHONG DOI duoc ma:", ten); lot += 1; continue
            p = os.path.join(tmp, "mut.py")
            open(p, "w").write(m)
            n = chay_ca(p, im=True)
            if n:
                print("  DO nhu mong doi (%d ca do): %s" % (n, ten))
            else:
                print("  LOT:", ten); lot += 1
    finally:
        shutil.rmtree(tmp)
    print("TONG: ca loi %d, dot bien lot %d" % (loi, lot))
    sys.exit(1 if loi or lot else 0)


if __name__ == "__main__":
    main()
