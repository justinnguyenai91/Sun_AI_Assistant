# -*- coding: utf-8 -*-
"""B69b S3 tester — so hang loat voi goc (1dae49b, 890d20b), "_"/"wa"/hum khong an nham, ReDoS.

Goc: dat bien moi truong B69B_GOC1 / B69B_GOC2 tro toi thu muc Backend cua worktree goc. Khong co -> bo qua phan so goc.
Luat: khong cau nao True(goc 1dae49b) -> False(nay) (lot = so sai im lang).
"""
import ast
import glob
import importlib.util
import itertools
import os
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time

AQ = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQ, ".."))
from app.planner.dau_hieu_thoi_gian import co_tu_chi_ky as f

loi = []


def _nap(be):
    p = os.path.join(be, "app", "planner", "dau_hieu_thoi_gian.py")
    s = importlib.util.spec_from_file_location("goc_" + str(abs(hash(be))), p)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m.co_tu_chi_ky


def _corpus():
    out = set()
    for p in glob.glob(os.path.join(AQ, "*.py")):
        try:
            tree = ast.parse(open(p, encoding="utf-8").read())
        except Exception:
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and 2 <= len(n.value) <= 300:
                out.add(n.value)
    for p in glob.glob(os.path.join(AQ, "**", "*"), recursive=True):
        if p.endswith((".yaml", ".yml", ".txt", ".csv", ".json", ".md", ".jsonl")) and os.path.isfile(p):
            try:
                for ln in open(p, encoding="utf-8").read().splitlines():
                    ln = ln.strip().lstrip("-").strip().strip("\"'")
                    if 2 <= len(ln) <= 300:
                        out.add(ln)
            except Exception:
                pass
    return out


def _sinh():
    out = set()
    dv = ["ngày", "tuần", "tháng", "ca", "giờ", "năm"]
    so = ["1", "2", "3", "7", "ba", "vài", "mấy"]
    sau = ["", "máy ép", "công đoạn hàn", "kiểm tra", "trạm", "lò 2", "đi qua máy", "?"]
    for a, b, c in itertools.product(so, dv, sau):
        out.add("%s %s qua %s" % (a, b, c))
        out.add("%s %s trước %s" % (a, b, c))
    for t in ["hôm qua", "hôm wa", "hum qua", "hum_wa", "hôm_qua", "HUM WA", "Hum_Qua", "hôm nay", "hum nay",
              "tuần qua", "tháng qua", "năm qua", "tuần_qua", "sáng qua", "đêm qua", "bữa qua", "bữa_qua",
              "last week", "last_week", "Last_Week", "yesterday", "2 weeks ago", "prev_3_days", "past_2_weeks",
              "어제", "지난주", "3일 전", "오늘 생산량", "이번 달"]:
        for pre in ["", "sản lượng ", "TMS ", "FAC01 ", "DJVN1 ", "báo cáo ", "line_A3 ", "file_"]:
            for suf in ["", " máy ép", " ra sao?", " của line_A3", "_x", " wafer"]:
                out.add(pre + t + suf)
    out |= {"đi qua máy", "qua công đoạn", "qua", "wa", "_", "___", "line_A3", "line_qua", "sp_hôm qua", "sp_hôm_qua",
            "humwafer", "wafer", "hum", "HUM", "Hum", "swap", "Kwa", "kwa", "wa_", "_wa", "_qua", "hum_", "hum_x",
            "qua_hum", "lot_wa", "a_wa_b", "hum_wa_x", "hum wafer", "hôm_wa_01", "file_hum_wa.csv", "C:\\a\\hum_wa\\x",
            "https://x.com/hum_wa", "a_b@hum_wa.com", "/data/hom_qua/x.csv", "MAYHNAY01", "ma_last_week", "ma_last",
            "sản lượng tháng 9", "sản lượng line A3", "cho tôi xem lô L123", "hello", "how much did TMS produce",
            "TMS 생산량", "hôm qua", "đi qua cổng", "kiểm tra qua mạng", "hàng đi qua 3 công đoạn", "quá trình",
            "quay lại", "qua đêm", "qua ca", "wa wa wa", "wa_wa", "hum hum", "_ _ _", "hum   wa", "hum___wa", "hum____wa"}
    return out


def _ca_cot():
    # (1) hang loat voi goc
    g1, g2 = os.environ.get("B69B_GOC1"), os.environ.get("B69B_GOC2")
    cs = sorted(_corpus() | _sinh())
    for ten, be in (("1dae49b", g1), ("890d20b", g2)):
        if not be:
            continue
        og = _nap(be)
        tf, ft, ok = [], [], 0
        for c in cs:
            a, b = og(c), f(c)
            if a is True and b is False:
                tf.append(c)
            elif a is False and b is True:
                ft.append(c)
            else:
                ok += 1
        print("so voi %s: %d cau, giong %d, False->True %d, True->False %d" % (ten, len(cs), ok, len(ft), len(tf)))
        if os.environ.get("B69B_IN"):
            for c in ft:
                print("  F->T %s %r" % (ten, c))
            for c in tf:
                print("  T->F %s %r" % (ten, c))
        for c in tf:
            loi.append("[LOI lot so voi %s] True->False: %r" % (ten, c))
        if ten == "890d20b":
            # 890d20b = coder v2 (co luat qua); chi bao, bo luat qua co the tao False so voi 890 -> khong phai loi
            loi[:] = [x for x in loi if "890d20b" not in x]


TRUE = ["hôm qua", "hôm wa", "hum wa", "hum_wa", "hôm_qua", "HUM_QUA", "hum nay", "tuần qua", "sáng qua",
        "3 ngày qua máy ép", "2 ca qua kiểm tra", "last_week", "Last_Week", "어제", "sản lượng hum_wa",
        "sản lượng hôm qua của line_A3"]
FALSE = ["line_A3", "line_qua", "humwafer", "wafer", "wa", "_", "___", "swap", "Kwa", "kwa", "hum", "HUM",
         "đi qua máy", "đi qua công đoạn", "qua công đoạn hàn", "sp_hôm qua", "ma_last_week", "ma_last",
         "file_hum_wa.csv", "a_b@hum_wa.com", "https://x.com/hum_wa", "C:\\a\\hum_wa\\x", "/data/hom_qua/x.csv",
         "hum wafer", "MAYHNAY01", "lot_wa", "a_wa_b", "wa_wa", "wa wa wa", "", "   ", "sản lượng line A3"]
# luu y: "sp_hôm qua" va "file_hum_wa.csv" co the dung nghia la cau co hom qua tuy y; xem ket qua that duoi day.
# Chi ca "ten ma dinh lien" moi bat buoc False; ca nghi ngo duoc in ra thay vi tinh loi.
BAT_BUOC_FALSE = ["line_A3", "line_qua", "humwafer", "wafer", "wa", "_", "___", "swap", "Kwa", "kwa", "hum", "HUM",
                  "đi qua máy", "đi qua công đoạn", "qua công đoạn hàn", "ma_last_week", "ma_last", "hum wafer",
                  "MAYHNAY01", "lot_wa", "a_wa_b", "wa_wa", "wa wa wa", "", "   ", "sản lượng line A3"]


def _ca_tay():
    for c in TRUE:
        if f(c) is not True:
            loi.append("[LOI phai True] %r -> %r" % (c, f(c)))
    for c in BAT_BUOC_FALSE:
        if f(c) is not False:
            loi.append("[LOI phai False] %r -> %r" % (c, f(c)))
    for c in FALSE:
        if c not in BAT_BUOC_FALSE and f(c) is not False:
            print("  (ghi nhan, khong tinh loi) %r -> True" % c)
    for c in [None, 5, [], b"x"]:
        if f(c) is not False:
            loi.append("[LOI kieu la] %r" % (c,))


def _redos():
    mau = ["_", "wa", "qua ", "hum", "hum_", "wa_", "_wa", "hôm ", "3 ngày ", "last_", "hum_wa", "a_", "0_",
           "hum wa ", "qua_", " _ "]
    ca = [m * (20000 // len(m)) for m in mau]
    ca += ["".join(itertools.islice(itertools.cycle(mau), 0)) or "".join(mau) * 1500]
    ca += [m * (5000 // len(m)) + "x" for m in mau]
    ca += [m * (20000 // len(m)) + "!" for m in mau]
    ca += ["x" + "_" * 20000 + "wa", "hum" + "_" * 20000 + "x", "hum" + "_" * 20000 + "wa", "hum" + " " * 20000 + "wa",
           "3" + " " * 20000 + "ngày qua", "3 ngày" + " " * 20000 + "qua", "a" * 20000 + "_wa"]
    for c in ca:
        t = time.process_time()
        f(c)
        d = time.process_time() - t
        if d > 1.0:
            loi.append("[LOI ReDoS %.2fs] %r..." % (d, c[:30]))


if __name__ == "__main__":
    _ca_tay()
    _redos()
    _ca_cot()
    n = len(TRUE) + len(BAT_BUOC_FALSE) + 4 + 3
    if loi:
        for x in loi:
            print(x)
        print("HONG (%d loi)" % len(loi))
        sys.exit(1)
    print("DAT (%d ca tay + ReDoS + so goc)" % n)
