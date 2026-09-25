# -*- coding: utf-8 -*-
"""Kiem thu run_all.py (B03s): thoi han tung bo, SIGINT roi SIGKILL ca nhom, gioi han song song.

Chay:  python tests/test_run_all.py      (tu thu muc Backend). Python thuan: bo gia trong mkdtemp,
khong Docker, khong sun_dw, khong goi Groq/MES. ~16 giay.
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


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def gone_within(pid, secs):
    # Chau bi SIGKILL thanh zombie cho init don -> cho mot chut truoc khi ket luan
    end = time.time() + secs
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return not alive(pid)


t = tempfile.mkdtemp(prefix="sun_run_all_")
try:
    def fake(name, body):
        p = os.path.join(t, name + ".py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# -*- coding: utf-8 -*-\nimport os, signal, subprocess, sys, time\n" + body + "\n")
        return [p]

    ok_py = fake("ok", 'print("DAT — 0 loi")')
    hang = fake("hang", "time.sleep(600)")
    sleep1 = fake("sleep1", 'time.sleep(1)\nprint("DAT — 0 loi")')
    mark = os.path.join(t, "marker.txt")
    fin = fake("fin", "try:\n    time.sleep(600)\nfinally:\n    open(%r, 'w').write('don')" % mark)
    pidf = os.path.join(t, "pids.txt")
    # Bo lo SIGINT va sinh them mot chau cung lo SIGINT (SIG_IGN di theo exec) -> chi SIGKILL nhom moi het
    stub = fake("stub", (
        "signal.signal(signal.SIGINT, signal.SIG_IGN)\n"
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
        "open(%r, 'w').write('%%d %%d' %% (os.getpid(), c.pid))\n"
        "time.sleep(600)") % pidf)

    # 1+2. Mot bo treo bi dung, cac bo khac van xong, bang du dong dung thu tu UNIT
    unit = [("A ok", ok_py, ""), ("B treo", hang, "docker"), ("C ngu 1s", sleep1, "docker"), ("D ok", ok_py, "")]
    t0 = time.time()
    res = ra.run_unit(unit, None, {"": 10, "docker": 2}, grace=5, cwd=t)
    check("1 thu tu bang = thu tu unit", [r["title"] for r in res] == [u[0] for u in unit])
    by = {r["title"]: r for r in res}
    check("1 bo DAT -> OK, 0 loi", by["A ok"]["ok"] and by["A ok"]["score"] == "0 lỗi")
    check("1 bo docker binh thuong van OK", by["C ngu 1s"]["ok"] and by["D ok"]["ok"])
    check("2 bo treo -> HONG, QUA GIO", not by["B treo"]["ok"] and by["B treo"]["score"] == "QUA GIO")
    check("2 bo treo dung som (%.1fs)" % by["B treo"]["secs"], by["B treo"]["secs"] < 70)
    check("2 ca luot khong doi bo treo 600 s (%.1fs)" % (time.time() - t0), time.time() - t0 < 30)

    # 3. SIGINT truoc -> finally cua bo (noi xoa container tam) duoc chay
    r = ra._run("fin", fin, t, [], timeout=2, grace=10)
    check("3 QUA GIO", r["score"] == "QUA GIO" and not r["ok"])
    check("3 finally chay nho SIGINT (file dau co)", os.path.exists(mark))
    check("3 thoat ngay sau SIGINT, khong doi het grace (%.1fs)" % r["secs"], r["secs"] < 8)

    # 4. Bo lo SIGINT -> het grace thi SIGKILL ca nhom, khong con tien trinh nao
    r = ra._run("stub", stub, t, [], timeout=2, grace=1)
    check("4 QUA GIO", r["score"] == "QUA GIO" and not r["ok"])
    pids = [int(x) for x in open(pidf).read().split()] if os.path.exists(pidf) else []
    check("4 doc duoc pid bo va chau", len(pids) == 2)
    for pid in pids:
        check("4 pid %d da chet" % pid, gone_within(pid, 3))
    check("4 dung sau khoang timeout+grace (%.1fs)" % r["secs"], r["secs"] < 15)

    # 5. Gioi han song song
    three = [("S%d" % i, sleep1, "docker") for i in range(3)]
    t0 = time.time()
    res = ra.run_unit(three, 1, {"docker": 30}, cwd=t)
    d1 = time.time() - t0
    check("5 --song-song 1: >= 3 s (%.1fs)" % d1, d1 >= 3 and all(r["ok"] for r in res))
    t0 = time.time()
    res = ra.run_unit(three, None, {"docker": 30}, cwd=t)
    d2 = time.time() - t0
    # So tuong doi voi d1 (cung may, cung tai) thay vi nguong tuyet doi: 113 tai nang thi ca hai cung cham
    check("5 khong gioi han: nhanh hon ro so voi tuan tu (%.1fs vs %.1fs)" % (d2, d1),
          d2 < d1 * 0.75 and all(r["ok"] for r in res))

    # 6. Container sot: chi liet ke cai MOI, khong hoi duoc Docker thi khong bia
    check("6 chi container moi", ra._report_leftovers({"sun_test_a"}, {"sun_test_a", "sun_test_b"}) == ["sun_test_b"])
    check("6 khong Docker -> rong", ra._report_leftovers(None, {"sun_test_b"}) == [])

    # 7. main(): mot bo qua gio -> ma thoat 1; --timeout (phut) ghi de moi nhom
    seen = []
    old = (ra.UNIT, ra._sun_test_containers, sys.argv)
    try:
        ra.UNIT = [("ok", ok_py, ""), ("treo", hang, "docker")]  # duong dan tuyet doi, cwd BACKEND khong sao
        ra._sun_test_containers = lambda: seen.append(1) or set()  # khong goi Docker that
        sys.argv = ["run_all.py", "--timeout", "0.03", "--song-song", "1"]
        rc = ra.main()
    finally:
        ra.UNIT, ra._sun_test_containers, sys.argv = old
    check("7 main tra 1 khi co bo qua gio", rc == 1)
    check("7 main hoi danh sach container truoc va sau", len(seen) == 2)

    # 8. Co sai -> argparse bao loi (ma 2), khong chay bo nao
    for bad in (["--timeout", "0"], ["--timeout", "-1"], ["--timeout", "abc"], ["--song-song", "-1"]):
        old = sys.argv
        code = None
        try:
            sys.argv = ["run_all.py"] + bad
            with contextlib.redirect_stderr(io.StringIO()):
                ra.main()
        except SystemExit as e:
            code = e.code
        finally:
            sys.argv = old
        check("8 %s -> argparse loi (ma %r)" % (" ".join(bad), code), code == 2)

    # 9. Ctrl-C vao run_all (bo con o session rieng nen khong tu nhan): run_all phai chuyen tiep.
    # Cha chay trong session rieng de killpg(cha) giong Ctrl-C terminal ma khong trung tien trinh test.
    def driver(name, body):
        return fake(name, "sys.path.insert(0, %r)\nimport run_all as ra\n" % HERE + body)

    def wait_files(paths, secs):
        end = time.time() + secs
        while time.time() < end and not all(os.path.exists(x) for x in paths):
            time.sleep(0.1)
        return all(os.path.exists(x) for x in paths)

    def read_pid(path):
        try:
            return int(open(path).read().strip())
        except (OSError, ValueError):
            return None

    # 9a. Nhieu worker: bo co finally, bo lo SIGINT, bo con cho trong hang doi
    p_fin, m_fin = os.path.join(t, "p_fin"), os.path.join(t, "m_fin")
    p_ign, p_pend = os.path.join(t, "p_ign"), os.path.join(t, "p_pend")
    fin9 = fake("fin9", "open(%r, 'w').write(str(os.getpid()))\ntry:\n    time.sleep(600)\n"
                        "finally:\n    open(%r, 'w').write('don')" % (p_fin, m_fin))
    ign9 = fake("ign9", "signal.signal(signal.SIGINT, signal.SIG_IGN)\n"
                        "open(%r, 'w').write(str(os.getpid()))\ntime.sleep(600)" % p_ign)
    pend9 = fake("pend9", "open(%r, 'w').write(str(os.getpid()))\nprint('DAT — 0 loi')" % p_pend)
    drv = driver("drv_pool", "ra.run_unit([('F', %r, 'docker'), ('I', %r, 'docker'), ('P', %r, 'docker')], "
                             "2, {'docker': 300}, grace=2, cwd=%r)" % (fin9, ign9, pend9, t))
    t0 = time.time()
    dp = subprocess.Popen([sys.executable] + drv, cwd=t, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        check("9a hai bo da khoi dong", wait_files([p_fin, p_ign], 15))
        os.killpg(dp.pid, signal.SIGINT)
        rc9 = dp.wait(timeout=30)
    except subprocess.TimeoutExpired:
        rc9 = None
    finally:
        if dp.poll() is None:
            os.killpg(dp.pid, signal.SIGKILL)
            dp.wait()
    check("9a run_all thoat khi Ctrl-C (rc=%r, %.1fs)" % (rc9, time.time() - t0), rc9 not in (None, 0))
    check("9a finally cua bo con chay (file dau co)", os.path.exists(m_fin))
    for pf in (p_fin, p_ign):
        pid = read_pid(pf)
        check("9a pid %s cua %s da chet" % (pid, os.path.basename(pf)), pid is not None and gone_within(pid, 3))
    check("9a bo trong hang doi khong duoc khoi dong", not os.path.exists(p_pend))

    # 9b. Bo Python thuan chay ngay tren luong chinh (_run truc tiep)
    p_one, m_one = os.path.join(t, "p_one"), os.path.join(t, "m_one")
    one = fake("one9", "open(%r, 'w').write(str(os.getpid()))\ntry:\n    time.sleep(600)\n"
                       "finally:\n    open(%r, 'w').write('don')" % (p_one, m_one))
    drv = driver("drv_one", "ra._run('one', %r, %r, [], timeout=300, grace=5)" % (one, t))
    dp = subprocess.Popen([sys.executable] + drv, cwd=t, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        check("9b bo da khoi dong", wait_files([p_one], 15))
        os.killpg(dp.pid, signal.SIGINT)
        rc9 = dp.wait(timeout=30)
    except subprocess.TimeoutExpired:
        rc9 = None
    finally:
        if dp.poll() is None:
            os.killpg(dp.pid, signal.SIGKILL)
            dp.wait()
    check("9b run_all thoat khi Ctrl-C (rc=%r)" % rc9, rc9 not in (None, 0))
    check("9b finally cua bo con chay", os.path.exists(m_one))
    pid = read_pid(p_one)
    check("9b pid bo con da chet", pid is not None and gone_within(pid, 3))

    # 10 (B03sb c). Ma thoat 0 chua du: dong "SAI " hay khong doc duoc diem -> HONG
    def quiet_run(*a, **kw):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            r = ra._run(*a, **kw)
        return r, buf.getvalue()

    liar = fake("liar", 'print("SAI  x")\nprint("DAT — 0 loi")')
    r, log10 = quiet_run("liar", liar, t, [], timeout=10)
    check("10 in 'SAI  x' roi DAT, ma 0 -> HONG (%s)" % r, not r["ok"] and r["score"] == "1 SAI")
    check("10 log noi ro vi sao HONG", "HONG: ma thoat 0" in log10)
    mute = fake("mute", "pass")
    r, _ = quiet_run("mute", mute, t, [], timeout=10)
    check("10 ma 0 ma diem '?' -> HONG (%s)" % r, not r["ok"] and r["score"] == "?")
    mid = fake("mid", 'print("  SAI khong o dau dong la ten ca")\nprint("DAT — 0 loi")')
    r, _ = quiet_run("mid", mid, t, [], timeout=10)
    check("10 'SAI' giua dong khong tinh (%s)" % r, r["ok"] and r["score"] == "0 lỗi")
    r, _ = quiet_run("ok", ok_py, t, [], timeout=10)
    check("10 bo DAT that van OK (%s)" % r, r["ok"] and r["score"] == "0 lỗi")

    # 11 (B03sb 4). Chi SIGKILL nhom khi bo CHUA bi gat: da gat thi pid co the da thuoc tien trinh khac
    calls = []
    real_killpg = os.killpg
    try:
        os.killpg = lambda pid, sig: calls.append((pid, sig))
        pr = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
        pr.wait()
        ra._signal_group(pr, signal.SIGKILL)
        check("11 bo da gat -> khong killpg (%s)" % calls, calls == [])
        pz = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
        check("11 _wait_exit thay bo thoat", ra._wait_exit(pz, 10))
        check("11 _wait_exit khong gat (returncode van None)", pz.returncode is None)
        ra._signal_group(pz, signal.SIGKILL)
        check("11 bo thoat nhung chua gat (zombie) -> van killpg dung nhom (%s)" % calls,
              calls == [(pz.pid, signal.SIGKILL)])
        pz.wait()
    finally:
        os.killpg = real_killpg

    # 12 (B03sb e). Ctrl-C vao main(): in bang TONG HOP voi ket qua da co, bo chua xong DA DUNG, ma 130,
    # khong traceback
    p_run = os.path.join(t, "p_run12")
    # Bo tu nuot KeyboardInterrupt -> moi "Traceback" trong log la cua chinh run_all
    slow12 = fake("slow12", "open(%r, 'w').write(str(os.getpid()))\ntry:\n    time.sleep(600)\n"
                            "except KeyboardInterrupt:\n    sys.exit(1)" % p_run)
    log12 = os.path.join(t, "main12.log")
    drv = driver("drv_main", (
        "ra._sun_test_containers = lambda: set()\n"
        "ra.UNIT = [('XONG', %r, ''), ('CHAM', %r, 'docker')]\n"
        "sys.argv = ['run_all.py']\n"
        "sys.exit(ra.main())") % (ok_py, slow12))
    with open(log12, "wb") as lf:
        dp = subprocess.Popen([sys.executable] + drv, cwd=t, stdout=lf, stderr=subprocess.STDOUT,
                              start_new_session=True)
    try:
        check("12 bo cham da khoi dong", wait_files([p_run], 15))
        os.killpg(dp.pid, signal.SIGINT)
        rc12 = dp.wait(timeout=90)
    except subprocess.TimeoutExpired:
        rc12 = None
    finally:
        if dp.poll() is None:
            os.killpg(dp.pid, signal.SIGKILL)
            dp.wait()
    txt = open(log12, encoding="utf-8", errors="replace").read()
    tail = txt[txt.find("TONG HOP"):] if "TONG HOP" in txt else ""
    check("12 ma thoat 130 (rc=%r)" % rc12, rc12 == 130)
    check("12 co bang TONG HOP", bool(tail))
    check("12 bo da xong van hien OK", "OK    XONG" in tail)
    check("12 bo chua xong ghi DA DUNG", "HONG  CHAM" in tail and "DA DUNG" in tail)
    check("12 khong traceback", "Traceback" not in txt)
    pid = read_pid(p_run)
    check("12 bo cham da chet", pid is not None and gone_within(pid, 3))

    # 13 (B20 a). Tran RAM: bo xin 12 GB bi tu choi ngay (RLIMIT_AS 8 GB, khong cham RAM that) -> TRAN RAM;
    # chau thua ke tran; bo binh thuong van OK
    if os.name != "nt":
        hog = fake("hog13", "x = bytearray(12 << 30)\nprint('DAT — 0 loi')")
        with contextlib.redirect_stdout(io.StringIO()):
            r = ra._run("hog13", hog, t, [], timeout=60, grace=2)
        check("13 bo xin 12 GB -> HONG, TRAN RAM (%s)" % r["score"], not r["ok"] and r["score"] == "TRAN RAM")
        lim13 = os.path.join(t, "lim13")
        grand = fake("grand13", "import resource\nopen(%r, 'w').write(str(resource.getrlimit(resource.RLIMIT_AS)[0]))"
                     % lim13)
        kid = fake("kid13", "subprocess.run([sys.executable, %r])\nprint('DAT — 0 loi')" % grand[0])
        with contextlib.redirect_stdout(io.StringIO()):
            r = ra._run("kid13", kid, t, [], timeout=60, grace=2)
        got = open(lim13).read() if os.path.exists(lim13) else None
        check("13 chau thua ke tran 8 GB (%s)" % got, r["ok"] and got == str(ra.MEM_LIMIT_GB << 30))
        with contextlib.redirect_stdout(io.StringIO()):
            r = ra._run("hog13-khong-tran", fake("ok13", "print('DAT — 0 loi')"), t, [], timeout=60, mem_gb=None)
        check("13 mem_gb=None van chay", r["ok"])

    # 14 (B20 b). Log dai: chi giu 1 MB cuoi trong RAM, nhung dong SAI o DAU log van lam bo HONG
    lg = os.path.join(t, "log14.txt")
    with open(lg, "w", encoding="utf-8", newline="") as f:
        f.write("SAI  o dau\r\n" + ("x" * 99 + "\n") * 30000 + "y" * 200000 + "\nDAT — 0 loi\n")
    tail14, sai14 = ra._read_log(lg)
    check("14 _read_log giu <= 1 MB + dong ghi chu (%d)" % len(tail14), len(tail14) <= (1 << 20) + 100)
    check("14 dem SAI tren ca file (%d)" % sai14, sai14 == 1)
    check("14 dong x dai giua dong khong dem nham", "bo " in tail14 and tail14.rstrip().endswith("DAT — 0 loi"))
    # Nguyen nhan sap tmux 22/09, 23/09: log la symlink toi /dev/full (ca r5) -> doc ra so 0 vo tan
    for dev in ("/dev/full", "/dev/zero"):
        if os.path.exists(dev):
            ln14 = os.path.join(t, "ln14" + dev.replace("/", "_"))
            os.symlink(dev, ln14)
            t14 = time.time()
            tail_d, sai_d = ra._read_log(ln14)
            check("14 log -> %s: tra ngay, khong doc (%.2fs, %d ky tu)" % (dev, time.time() - t14, len(tail_d)),
                  time.time() - t14 < 2 and len(tail_d) < 200 and sai_d == 0)
    big14 = fake("big14", "print('SAI  som')\nfor i in range(40000):\n    print('z' * 99)\nprint('DAT — 0 loi')")
    with contextlib.redirect_stdout(io.StringIO()):
        r = ra._run("big14", big14, t, [], timeout=60)
    check("14 bo ma 0 co SAI o dau log 4 MB -> HONG (%s)" % r["score"], not r["ok"] and r["score"] == "1 SAI")
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
