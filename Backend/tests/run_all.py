# -*- coding: utf-8 -*-
"""MOT LENH chay toan bo kiem thu cua Sun.

  python tests/run_all.py                 # chi tang 1 day du (khong ton quota Groq) — truoc moi commit
  python tests/run_all.py --nhanh         # tang 1, BO QUA 5 bo "nang" dung mes_core — moi lan sua (~3 phut)
  python tests/run_all.py --tuan-tu       # nhu cu: tung bo mot (mac dinh cac bo docker chay song song)
  python tests/run_all.py --song-song 2   # toi da 2 bo docker cung luc (mac dinh: tat ca cung luc)
  python tests/run_all.py --timeout 40    # thoi han MOI bo (phut), ghi de mac dinh 5 / 25 phut
  python tests/run_all.py --eval          # + tang 2: eval A/C phat lai du lieu MES da ghi
  python tests/run_all.py --legacy        # + tang 3: 76 cau hoi thuc te (MES that qua tunnel)
  python tests/run_all.py --all --delay 3 # ca ba tang

Moi tang can moi truong khac nhau, vi vay tach co:
  tang 1  — khong can gi (chi Python + thu vien trong requirements).
  tang 2  — Sun chay bang docker-compose.eval.yml (MES tro vao bo phat lai), cong 18081.
  tang 3  — Sun chay binh thuong, co tunnel toi MES that, cong 18081.
Tang 2 va 3 goi Groq: dung --delay 3 de khong tu gay rate-limit.

Ket thuc in bang tong hop; ma thoat 1 neu co tang nao hong.

Moi bo co thoi han (B03s): qua han -> SIGINT ca nhom tien trinh (de finally cua bo — docker rm container
tam — kip chay), sau 60 s van con thi SIGKILL; bo do ghi "QUA GIO", cac bo khac chay tiep. Co bo qua gio
thi in cac container sun_test_* moi con sot kem lenh xoa (khong tu xoa).
"""
import argparse
import os
import re
import signal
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
    ("Mốc go-live DJVN — ca hỏng", ["tests/test_build_core_golive_hong.py"], "docker"),
    ("Mốc go-live DJVN — kiểm thử độc lập", ["tests/test_build_core_golive_kiemthu.py"], "docker"),
    ("B03z — kiểm thử độc lập", ["tests/test_build_core_b03z_kiemthu.py"], "docker"),
    ("Chạy toàn bộ — quá giờ/song song", ["tests/test_run_all.py"], ""),
]
# Thoi han mac dinh (giay) theo nhom: Python thuan chi vai giay nen 5 phut da rat rong; bo docker lau
# nhat do duoc 11,5 phut (fact hong, 22/09) -> 25 phut chua du cho may ban ma van chan duoc bo treo vo han.
TIMEOUTS = {"": 5 * 60, "docker": 25 * 60, "nang": 25 * 60}
# Sau SIGINT cho bo 60 s de finally xoa container tam; qua nua thi coi nhu treo that.
GRACE_SECS = 60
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


def _signal_group(p: subprocess.Popen, sig) -> None:
    # Gui ca nhom (start_new_session) vi bo thuong sinh them tien trinh con (docker exec, psql);
    # chi giet tien trinh python thi con chau giu ong stdout va communicate() treo tiep.
    try:
        if os.name == "nt":
            p.kill()
        else:
            os.killpg(p.pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass  # nhom da het tien trinh


# Moi bo con dang chay. start_new_session tach bo ra khoi nhom cua run_all (de killpg khong trung
# run_all), cai gia la Ctrl-C o terminal KHONG con toi bo -> run_all phai tu chuyen tiep, neu khong
# Postgres/docker cua bo mo coi toi het thoi han. _STOP bat thi khong khoi dong them bo nao.
_LIVE = set()
_LIVE_LOCK = threading.Lock()
_STOP = threading.Event()


def _stop_procs(procs: list, grace: float) -> None:
    """SIGINT ca nhom tung bo, cho toi `grace` giay cho finally chay, roi SIGKILL ca nhom."""
    for p in procs:
        _signal_group(p, signal.SIGINT)
    end = time.time() + grace
    try:
        while time.time() < end and any(p.poll() is None for p in procs):
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass  # Ctrl-C lan hai: nguoi chay khong muon cho -> SIGKILL ngay
    # Giet ca nhom ke ca khi bo chinh da thoat: con chau (docker exec, psql) co the con song
    for p in procs:
        _signal_group(p, signal.SIGKILL)


def _run(title: str, cmd: list, cwd: str, extra: list, timeout=None, grace: float = GRACE_SECS) -> dict:
    t0 = time.time()
    kw = {} if os.name == "nt" else {"start_new_session": True}
    with _LIVE_LOCK:
        # Kiem _STOP va dang ky trong cung khoa: khong co bo nao lot vao sau khi run_unit da chup _LIVE
        if _STOP.is_set():
            return {"title": title, "ok": False, "score": "DA DUNG", "secs": 0.0}
        p = subprocess.Popen([sys.executable] + cmd + extra, cwd=cwd, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **kw)
        _LIVE.add(p)
    late = False
    try:
        try:
            so, se = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            late = True
            # SIGINT truoc: bo nhan KeyboardInterrupt, finally cua no xoa container tam sun_test_*
            _signal_group(p, signal.SIGINT)
            try:
                so, se = p.communicate(timeout=grace)
            except subprocess.TimeoutExpired:
                _signal_group(p, signal.SIGKILL)
                try:
                    so, se = p.communicate(timeout=30)
                except subprocess.TimeoutExpired:
                    # Con tien trinh thoat khoi nhom ma van giu ong: bo log, khong de run_all treo theo
                    so, se = "", "(khong doc duoc log sau SIGKILL)"
            if p.returncode is None:
                p.kill()
                p.wait()
    except BaseException:
        # Ctrl-C vao run_all (chi toi luong chinh): chuyen tiep cho bo roi moi thoat
        _stop_procs([p], grace)
        raise
    finally:
        with _LIVE_LOCK:
            _LIVE.discard(p)
    out = (so or "") + (se or "")
    if late:
        out = out.rstrip() + "\n\nQUA GIO: dung sau %.0f s (thoi han %.0f s = %.1f phut)" % (
            time.time() - t0, timeout, timeout / 60)
    # In ca khoi mot lan, khi bo da xong: nhieu bo chay song song ma in tung dong thi log tron vao nhau
    with _PRINT:
        print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70, flush=True)
        print(out.rstrip()[-4000:], flush=True)
    return {"title": title, "ok": p.returncode == 0 and not late,
            "score": "QUA GIO" if late else _score(out), "secs": time.time() - t0}


def run_unit(unit: list, workers=None, timeouts=None, grace: float = GRACE_SECS, cwd: str = BACKEND) -> list:
    """Chay tang 1, tra ket qua dung thu tu `unit`. workers=None -> moi bo docker cung luc."""
    timeouts = TIMEOUTS if timeouts is None else timeouts
    _STOP.clear()
    # Python thuan chay truoc, tuan tu (vai giay, hong thi thay ngay); docker chay song song
    results = {t: _run(t, c, cwd, [], timeouts.get(k), grace) for t, c, k in unit if not k}
    heavy = [u for u in unit if u[2]]
    n = workers if workers else max(1, len(heavy))
    ex = ThreadPoolExecutor(max_workers=max(1, n))
    try:
        futs = {t: ex.submit(_run, t, c, cwd, [], timeouts.get(k), grace) for t, c, k in heavy}
        results.update({t: f.result() for t, f in futs.items()})
    except BaseException:
        # Ctrl-C chi toi luong chinh; cac luong khac van dang communicate() -> dung het bo dang chay
        # va huy bo chua bat dau, neu khong chung chay tiep toi het thoi han sau khi run_all "da thoat"
        with _LIVE_LOCK:
            _STOP.set()
            live = list(_LIVE)
        _stop_procs(live, grace)
        ex.shutdown(wait=True, cancel_futures=True)
        raise
    ex.shutdown(wait=True)
    return [results[t] for t, _, _ in unit]  # bang tong hop giu dung thu tu UNIT


def _sun_test_containers():
    """Ten cac container sun_test_* hien co; None neu khong hoi duoc Docker (may khong co Docker)."""
    try:
        p = subprocess.run(["docker", "ps", "-a", "--filter", "name=sun_test_", "--format", "{{.Names}}"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return {x.strip() for x in p.stdout.splitlines() if x.strip().startswith("sun_test_")}


def _report_leftovers(before, after) -> list:
    # Chi in, khong tu xoa: container cu co the cua lan chay khac dang do (quy tac: khong xoa thu minh
    # khong chac la cua minh). Chi liet ke container MOI sinh trong luot nay.
    if before is None or after is None:
        print("\n(khong hoi duoc Docker — tu kiem: docker ps -a --filter name=sun_test_)")
        return []
    new = sorted(after - before)
    if new:
        print("\nContainer sun_test_* sinh trong luot nay con sot (bo qua gio khong kip don):")
        for n in new:
            print("  " + n)
        # So truoc/sau chi theo thoi gian, khong biet container la cua ai
        print("(co the gom container cua mot luot run_all khac dang chay cung luc — kiem truoc khi xoa)")
        print("Xoa khi chac khong con bo nao dung:  docker rm -f " + " ".join(new))
    return new


def _positive_float(s: str) -> float:
    # --timeout 0 hay am -> moi bo QUA GIO ngay, khong ai muon vay
    try:
        v = float(s)
    except ValueError:
        raise argparse.ArgumentTypeError("can mot so phut, nhan %r" % s)
    if not v > 0:
        raise argparse.ArgumentTypeError("phai > 0 phut, nhan %s" % s)
    return v


def _non_negative_int(s: str) -> int:
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError("can mot so nguyen, nhan %r" % s)
    if v < 0:
        raise argparse.ArgumentTypeError("phai >= 0 (0 = tat ca cung luc), nhan %s" % s)
    return v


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
                    help="chay tung bo mot (= --song-song 1; may yeu, hoac de do loi). Log: cac bo Python "
                         "thuan truoc, roi cac bo docker/nang theo thu tu UNIT")
    ap.add_argument("--song-song", type=_non_negative_int, default=0, metavar="N",
                    help="toi da N bo docker cung luc (mac dinh 0 = tat ca cung luc)")
    ap.add_argument("--timeout", type=_positive_float, default=None, metavar="PHUT",
                    help="thoi han moi bo (phut), ghi de moi nhom; mac dinh Python thuan 5, docker/nang 25")
    a = ap.parse_args()

    unit = [u for u in UNIT if not (a.nhanh and u[2] == "nang")]
    timeouts = TIMEOUTS if a.timeout is None else {k: a.timeout * 60 for k in TIMEOUTS}
    # --tuan-tu = mot bo docker mot luc; Python thuan von da chay tuan tu truoc
    workers = 1 if a.tuan_tu else (a.song_song if a.song_song > 0 else None)
    before = _sun_test_containers()
    results = run_unit(unit, workers, timeouts)

    net = ["--base-url", a.base_url] + (["--api-key", a.api_key] if a.api_key else [])
    if a.delay:
        net += ["--delay", str(a.delay)]
    # Tang 2, 3 goi Groq that, thoi luong phu thuoc rate-limit -> chi dat han khi nguoi chay yeu cau
    net_to = a.timeout * 60 if a.timeout is not None else None
    if a.eval or a.all:
        for t, c in EVAL:
            results.append(_run(t, c, os.path.join(HERE, "eval"), net, net_to))
    if a.legacy or a.all:
        for t, c in LEGACY:
            results.append(_run(t, c, BACKEND, net, net_to))

    if any(r["score"] == "QUA GIO" for r in results):
        _report_leftovers(before, _sun_test_containers())

    print("\n" + "=" * 70 + "\nTONG HOP\n" + "=" * 70)
    for r in results:
        print("%s  %-32s %-10s %6.1fs" % ("OK  " if r["ok"] else "HONG", r["title"], r["score"], r["secs"]))
    bad = [r for r in results if not r["ok"]]
    print("\n%s" % ("TAT CA DAT" if not bad else "%d tang HONG" % len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
