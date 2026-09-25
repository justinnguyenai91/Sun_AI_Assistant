# -*- coding: utf-8 -*-
"""MOT LENH chay toan bo kiem thu cua Sun.

  python tests/run_all.py                 # chi tang 1 day du (khong ton quota Groq) — truoc moi commit
  python tests/run_all.py --nhanh         # tang 1, BO QUA 10 bo "nang" dung mes_core/sun_core — moi lan sua (~3 phut)
  python tests/run_all.py --tuan-tu       # nhu cu: tung bo mot (mac dinh cac bo docker chay song song)
  python tests/run_all.py --eval          # + tang 2: eval A/C phat lai du lieu MES da ghi
  python tests/run_all.py --legacy        # + tang 3: 76 cau hoi thuc te (MES that qua tunnel)
  python tests/run_all.py --all --delay 3 # ca ba tang

Moi tang can moi truong khac nhau, vi vay tach co:
  tang 1  — khong can gi (chi Python + thu vien trong requirements).
  tang 2  — Sun chay bang docker-compose.eval.yml (MES tro vao bo phat lai), cong 18081.
  tang 3  — Sun chay binh thuong, co tunnel toi MES that, cong 18081.
Tang 2 va 3 goi Groq: dung --delay 3 de khong tu gay rate-limit.

Ket thuc in bang tong hop; ma thoat 1 neu co tang nao hong.
"""
import argparse
import os
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)

# Ten cac tang co dau tieng Viet; khi chuyen huong ra file, stdout cua Windows ve cp1252 va ca lan
# chay chet ngay o dong tieu de dau tien (UnicodeEncodeError) — bao cao hong vi may chu khong phai
# vi kiem thu. Ep utf-8 o day de khong ai phai nho dat PYTHONIOENCODING.
for _stream in (sys.stdout, sys.stderr):
    try:
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except ValueError:  # stdout da bi thay bang doi tuong khong doi duoc ma hoa
        pass

# Nhom thu ba: "" = Python thuan (vai giay), "docker" = dung container tam sun_test_<ngau nhien>,
# "nang" = docker VA mat tren 5 phut -> --nhanh bo qua. Do tren 113 ngay 22/09, run_all day du song song
# (B03z): dung 5,1 / ca hong 2,9 / fact hong 11,5 / dung may-lich-kiem 6,3 / ton 5,3 phut; ca bo ~11,5 phut
# (truoc B03z: fact hong mot file 26-30 phut). Bo nao vuot 15 phut thi tach tiep (xem _fact_base.py).
# Cac bo docker/nang chay SONG SONG: moi bo co container rieng, khoa trong mkdtemp rieng, bien
# moi truong rieng tung process (da kiem 21/09) -> khong giam len nhau.
UNIT = [
    ("Mốc thời gian (vi/en/ko)", ["tests/test_time_expressions.py"], ""),
    ("Ngôn ngữ trả lời", ["tests/test_locale.py"], ""),
    ("Cảnh báo dữ liệu", ["tests/test_data_notes.py"], ""),
    ("Tên cột chuẩn", ["tests/test_columns.py"], ""),
    ("Đối chiếu lời gốc (schema)", ["tests/test_reconcile.py"], ""),
    ("Tải backup Drive", ["tests/test_drive_fetch.py"], ""),
    ("Nạp mes_raw", ["tests/test_load_raw.py"], "docker"),
    ("Khóa nạp mes_raw", ["tests/test_load_raw_lock.py"], "docker"),
    ("Dựng mes_core", ["tests/test_build_core.py"], "nang"),
    ("Dựng mes_core — ca hỏng", ["tests/test_build_core_hong.py"], "nang"),
    ("Dựng mes_core — fact hỏng", ["tests/test_build_core_fact_hong.py"], "nang"),
    ("Dựng mes_core — dừng máy/lịch/kiểm hỏng", ["tests/test_build_core_fact_hong_klm.py"], "nang"),
    ("Tồn cuối kỳ — ca hỏng", ["tests/test_build_core_stock_hong.py"], "nang"),
    ("Nhập/xuất kho — ca hỏng", ["tests/test_build_core_move_hong.py"], "nang"),
    ("Nhập/xuất kho — kiểm thử độc lập", ["tests/test_build_core_move_kiemthu.py"], "docker"),
    ("Tồn theo nhãn — ca hỏng", ["tests/test_build_core_onhand_hong.py"], "nang"),
    ("Tồn theo nhãn — kiểm thử độc lập", ["tests/test_build_core_onhand_kiemthu.py"], "docker"),
    ("Mốc go-live DJVN — ca hỏng", ["tests/test_build_core_golive_hong.py"], "docker"),
    ("Mốc go-live DJVN — kiểm thử độc lập", ["tests/test_build_core_golive_kiemthu.py"], "docker"),
    ("B03z — kiểm thử độc lập", ["tests/test_build_core_b03z_kiemthu.py"], "docker"),
    ("Người trực line × ngày — ca hỏng", ["tests/test_build_core_workforce_hong.py"], "docker"),
    ("Role chỉ đọc sun_reader", ["tests/test_dw_reader.py"], "docker"),
    ("DB sun_core gộp hai nhà máy", ["tests/test_build_sun_core.py"], "nang"),
    ("DB sun_core — kiểm thử độc lập", ["tests/test_build_sun_core_kiemthu.py"], "nang"),
    ("DB sun_core — sửa view phải bị bắt", ["tests/test_build_sun_core_kiemthu2.py"], "nang"),
]
EVAL = [
    ("Eval A — số liệu kỳ cũ", ["record_and_eval.py", "--mode", "replay", "--cases", "cases_a.yaml"]),
    ("Eval C — ranh giới", ["record_and_eval.py", "--mode", "replay", "--cases", "cases_c.yaml"]),
]
LEGACY = [
    ("Hội thoại (22)", ["tests/run_chat_tests.py", "--cases", "tests/chat_test_cases_conversational.yaml"]),
    ("Cách hỏi người dùng (54)", ["tests/run_chat_tests.py", "--cases", "tests/chat_test_cases_user_style.yaml"]),
]

# Dong ket qua cua tung loai runner
_SCORE_RES = [
    re.compile(r"(\d+)/(\d+) ca dung"),
    re.compile(r"DIEM: (\d+)/(\d+)"),
    re.compile(r"Passed: (\d+)/(\d+)"),
    re.compile(r"(DAT|CO LOI) — (\d+) loi"),
]


def _score(out: str) -> str:
    for rx in _SCORE_RES:
        m = None
        for m in rx.finditer(out):
            pass
        if m:
            if m.group(1) in ("DAT", "CO LOI"):
                return "0 lỗi" if m.group(1) == "DAT" else "%s lỗi" % m.group(2)
            return "%s/%s" % (m.group(1), m.group(2))
    return "?"


_PRINT = threading.Lock()


def _run(title: str, cmd: list, cwd: str, extra: list) -> dict:
    t0 = time.time()
    p = subprocess.run([sys.executable] + cmd + extra, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    out = (p.stdout or "") + (p.stderr or "")
    # In ca khoi mot lan, khi bo da xong: nhieu bo chay song song ma in tung dong thi log tron vao nhau
    with _PRINT:
        print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70, flush=True)
        print(out.rstrip()[-4000:], flush=True)
    return {"title": title, "ok": p.returncode == 0, "score": _score(out), "secs": time.time() - t0}


def main() -> int:
    ap = argparse.ArgumentParser(description="Chay toan bo kiem thu Sun")
    ap.add_argument("--eval", action="store_true", help="them eval A/C (phat lai du lieu MES da ghi)")
    ap.add_argument("--legacy", action="store_true", help="them 76 cau hoi thuc te (MES that)")
    ap.add_argument("--all", action="store_true", help="ca ba tang")
    ap.add_argument("--delay", type=float, default=0.0, help="nghi giua cac cau (giay) o tang 2, 3")
    ap.add_argument("--base-url", default=os.getenv("SUN_BASE_URL", "http://localhost:18081"))
    ap.add_argument("--api-key", default=os.getenv("SUN_API_KEY", ""))
    ap.add_argument("--nhanh", action="store_true",
                    help="bo cac bo 'nang' (dung mes_core, tren 5 phut) — dung moi lan sua; truoc commit chay day du")
    ap.add_argument("--tuan-tu", action="store_true",
                    help="chay tung bo mot nhu cu (may yeu, hoac can log theo thu tu de do loi)")
    a = ap.parse_args()

    unit = [u for u in UNIT if not (a.nhanh and u[2] == "nang")]
    if a.tuan_tu:
        results = [_run(t, c, BACKEND, []) for t, c, _ in unit]
    else:
        # Python thuan chay truoc, tuan tu (vai giay, hong thi thay ngay); docker chay song song
        results = {t: _run(t, c, BACKEND, []) for t, c, k in unit if not k}
        with ThreadPoolExecutor(max_workers=max(1, sum(1 for u in unit if u[2]))) as ex:
            futs = {t: ex.submit(_run, t, c, BACKEND, []) for t, c, k in unit if k}
            results.update({t: f.result() for t, f in futs.items()})
        results = [results[t] for t, _, _ in unit]  # bang tong hop giu dung thu tu UNIT

    net = ["--base-url", a.base_url] + (["--api-key", a.api_key] if a.api_key else [])
    if a.delay:
        net += ["--delay", str(a.delay)]
    if a.eval or a.all:
        for t, c in EVAL:
            results.append(_run(t, c, os.path.join(HERE, "eval"), net))
    if a.legacy or a.all:
        for t, c in LEGACY:
            results.append(_run(t, c, BACKEND, net))

    print("\n" + "=" * 70 + "\nTONG HOP\n" + "=" * 70)
    for r in results:
        print("%s  %-32s %-10s %6.1fs" % ("OK  " if r["ok"] else "HONG", r["title"], r["score"], r["secs"]))
    bad = [r for r in results if not r["ok"]]
    print("\n%s" % ("TAT CA DAT" if not bad else "%d tang HONG" % len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
