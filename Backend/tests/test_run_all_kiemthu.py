# -*- coding: utf-8 -*-
"""Kiem thu doc lap B03s (run_all.py): cac ca co tinh lam hong.

Chay:  python tests/test_run_all_kiemthu.py   (tu thu muc Backend). Python thuan, bo gia trong mkdtemp,
khong Docker, khong Groq. ~60 giay.
"""
import contextlib
import io
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import run_all as ra  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name)
    else:
        print("ok  ", name)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_file(path, secs):
    end = time.time() + secs
    while time.time() < end:
        if os.path.exists(path):
            return True
        time.sleep(0.1)
    return os.path.exists(path)


t = tempfile.mkdtemp(prefix="sun_run_all_kt_")
stray = []  # pid tien trinh do chinh test sinh ra, giet khi xong
try:
    def fake(name, body):
        p = os.path.join(t, name + ".py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# -*- coding: utf-8 -*-\nimport os, signal, subprocess, sys, time\n" + body + "\n")
        return [p]

    # K1. Output lon ca stdout va stderr (vuot xa bo dem ong 64 KB) -> khong treo, doc duoc dong cuoi
    big = fake("big", "for i in range(200000):\n    print('x' * 40)\n    sys.stderr.write('y' * 40 + '\\n')\n"
                      "print('DAT — 0 loi')")
    r = ra._run("big", big, t, [], timeout=60, grace=5)
    check("K1 output ~16 MB khong treo, OK, 0 loi (%.1fs)" % r["secs"], r["ok"] and r["score"] == "0 lỗi")

    # K2. Thoat ma 3, khong in DAT
    ex3 = fake("ex3", "print('chet giua chung'); sys.exit(3)")
    r = ra._run("ex3", ex3, t, [], timeout=10)
    check("K2 ma thoat 3 -> HONG, score ?", not r["ok"] and r["score"] == "?")

    # K3. Ma thoat 0 nhung in CO LOI -> ok theo ma thoat (hanh vi cu), score van hien so loi
    lie = fake("lie", "print('CO LOI — 2 loi')")
    r = ra._run("lie", lie, t, [], timeout=10)
    check("K3 score '2 lỗi' duoc bao", r["score"] == "2 lỗi")

    # K4. Byte khong UTF-8 tren stdout/stderr
    bad = fake("bad", "sys.stdout.flush(); os.write(1, b'\\xff\\xfe\\xc3(\\n'); os.write(2, b'\\x80\\n');"
                      " print('DAT — 0 loi')")
    r = ra._run("bad", bad, t, [], timeout=10)
    check("K4 byte khong UTF-8 khong lam vo run_all", r["ok"] and r["score"] == "0 lỗi")

    # K5. run_unit workers=0 / 1 / 99 deu chay du, dung thu tu
    ok_py = fake("ok", "print('DAT — 0 loi')")
    unit = [("P", ok_py, ""), ("D1", ok_py, "docker"), ("D2", ok_py, "nang")]
    for w in (0, 1, 99):
        res = ra.run_unit(unit, w, {"": 10, "docker": 10, "nang": 10}, cwd=t)
        check("K5 workers=%d du 3 dong, OK" % w, [x["title"] for x in res] == ["P", "D1", "D2"]
              and all(x["ok"] for x in res))

    # K6. --timeout 0 / am: moi bo, ke ca bo xong tuc thi, thanh QUA GIO? (nen bi argparse chan hoac = khong han)
    for val in ("0", "-1"):
        old = (ra.UNIT, ra._sun_test_containers, sys.argv)
        try:
            ra.UNIT = [("ok", ok_py, "")]
            ra._sun_test_containers = lambda: set()
            sys.argv = ["run_all.py", "--timeout", val]
            try:
                rc = ra.main()
            except SystemExit as e:  # argparse tu choi -> chap nhan
                rc = "argparse:%s" % e.code
        finally:
            ra.UNIT, ra._sun_test_containers, sys.argv = old
        check("K6 --timeout %s khong bien bo DAT thanh HONG (rc=%s)" % (val, rc), rc != 1)

    # K7. Chau tach session (setsid) giu ong stdout: bo chinh thoat binh thuong ngay
    pidf = os.path.join(t, "detached.pid")
    det = fake("det", (
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(40)'], start_new_session=True)\n"
        "open(%r, 'w').write(str(c.pid))\n"
        "print('DAT — 0 loi')") % pidf)
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        r = ra._run("det", det, t, [], timeout=3, grace=1)
    if os.path.exists(pidf):
        stray.append(int(open(pidf).read()))
    check("K7 run_all khong treo theo chau tach session (%.1fs)" % r["secs"], r["secs"] < 40)
    # B03sb: log ra file, cho bang p.wait -> chau giu fd khong con lam bo DAT thanh QUA GIO / mat log
    check("K7 bo DAT (ma 0) co chau setsid giu fd -> OK, 0 loi (%s/%s)" % (r["ok"], r["score"]),
          r["ok"] and r["score"] == "0 lỗi")
    check("K7 log cua bo con (co dong DAT)", "DAT — 0 loi" in buf.getvalue())

    # K9. --song-song am / khong phai so -> argparse chan
    for val in ("-1", "abc"):
        old = (ra.UNIT, ra._sun_test_containers, sys.argv)
        try:
            ra.UNIT = [("ok", ok_py, "")]
            ra._sun_test_containers = lambda: set()
            sys.argv = ["run_all.py", "--song-song", val]
            try:
                rc = ra.main()
            except SystemExit as e:
                rc = "argparse:%s" % e.code
        finally:
            ra.UNIT, ra._sun_test_containers, sys.argv = old
        check("K9 --song-song %s bi argparse chan (rc=%s)" % (val, rc), rc == "argparse:2")

    # K8. Ctrl-C vao chinh run_all khi bo docker dang chay: bo phai nhan SIGINT (finally chay), run_all thoat nhanh
    for stage, kind in (("docker", "docker"), ("python thuan", "")):
        mark = os.path.join(t, "fin_%s.txt" % (kind or "py"))
        fin = fake("fin_" + (kind or "py"), (
            "try:\n    time.sleep(25)\nfinally:\n    open(%r, 'w').write('don')") % mark)
        drv = os.path.join(t, "drv_%s.py" % (kind or "py"))
        with open(drv, "w", encoding="utf-8") as f:
            f.write("import sys\nsys.path.insert(0, %r)\nimport run_all as ra\n"
                    "ra.run_unit([('fin', %r, %r)], None, {'': 300, 'docker': 300}, grace=10, cwd=%r)\n"
                    % (HERE, fin, kind, t))
        # start_new_session: mo phong terminal gui SIGINT cho nhom tien trinh foreground cua run_all
        drv_p = subprocess.Popen([sys.executable, drv], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(2)
        t0 = time.time()
        os.killpg(drv_p.pid, signal.SIGINT)
        try:
            drv_p.wait(timeout=10)
            quit_secs = time.time() - t0
        except subprocess.TimeoutExpired:
            quit_secs = None
            drv_p.kill()
            drv_p.wait()
        check("K8 %s: Ctrl-C -> run_all thoat trong 10 s (thuc te: %s)" % (stage, quit_secs), quit_secs is not None)
        check("K8 %s: Ctrl-C -> finally cua bo chay trong 10 s" % stage, wait_file(mark, 10 - (time.time() - t0) + 0.5))
        wait_file(mark, 30)  # cho bo mo coi tu ket thuc truoc khi rmtree
finally:
    for pid in stray:
        if alive(pid):
            os.kill(pid, signal.SIGKILL)
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
