# -*- coding: utf-8 -*-
"""Kiem thu run_all.py (B03s): thoi han tung bo, SIGINT roi SIGKILL ca nhom, gioi han song song.

Chay:  python tests/test_run_all.py      (tu thu muc Backend). Python thuan: bo gia trong mkdtemp,
khong Docker, khong sun_dw, khong goi Groq/MES. ~25 giay.
"""
import contextlib
import io
import os
import re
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
    # CT4e: bo treo o nhom "nang" han 2 s, bo ngu 1 s o "docker" han 30 s (cung be song song). Truoc day ca hai chung han
    # 2 s -> 113 tai cao thi khoi dong Python + ngu 1 s vuot 2 s, "C ngu 1s" QUA GIO gia (do lot qua test_tester_b05o)
    unit = [("A ok", ok_py, ""), ("B treo", hang, "nang"), ("C ngu 1s", sleep1, "docker"), ("D ok", ok_py, "")]
    t0 = time.time()
    res = ra.run_unit(unit, None, {"": 10, "docker": 30, "nang": 2}, grace=5, cwd=t)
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

    # 15 (B20c 1). Ca chap chon in SAI som roi in dai: khoi log chi 4.000 ky tu cuoi, TONG HOP phai in lai dong
    # SAI (ca stdout lan stderr) va dong CO LOI; bo OK khong in gi; bo hong hang loat bi chan so dong
    flaky = fake("flaky15", "print('SAI  ca_som_15 (lock_timeout)')\nsys.stderr.write('SAI  ca_err_15\\n')\n"
                            "for i in range(2000):\n    print('z' * 99)\nprint('CO LOI — 2 loi')\nsys.exit(1)")
    many = fake("many15", "for i in range(500):\n    print('SAI  hang_loat_%d' % i)\nprint('CO LOI — 500 loi')\n"
                          "sys.exit(1)")
    with contextlib.redirect_stdout(io.StringIO()) as buf15:
        r = ra._run("flaky15", flaky, t, [], timeout=60)
    blk15 = buf15.getvalue()
    check("15 khoi log 4.000 ky tu cuoi KHONG con dong SAI (tien de cua ca)", "ca_som_15" not in blk15)
    check("15 _run giu dong SAI + CO LOI tren ca log (%s)" % r.get("sai_lines"),
          r.get("sai_lines") == ["SAI  ca_som_15 (lock_timeout)", "CO LOI — 2 loi", "SAI  ca_err_15"])
    old = (ra.UNIT, ra._sun_test_containers, sys.argv)
    try:
        ra.UNIT = [("ok15", ok_py, ""), ("flaky15", flaky, ""), ("many15", many, "")]
        ra._sun_test_containers = lambda: set()
        sys.argv = ["run_all.py"]
        with contextlib.redirect_stdout(io.StringIO()) as buf15:
            rc15 = ra.main()
    finally:
        ra.UNIT, ra._sun_test_containers, sys.argv = old
    out15 = buf15.getvalue()
    sum15 = out15[out15.find("TONG HOP"):]
    check("15 main tra 1 (%r)" % rc15, rc15 == 1)
    check("15 TONG HOP in dong SAI som + stderr + CO LOI cua bo hong",
          "SAI  ca_som_15 (lock_timeout)" in sum15 and "SAI  ca_err_15" in sum15 and "CO LOI — 2 loi" in sum15
          and "[flaky15]" in sum15)
    check("15 bo OK khong co khoi SAI", "[ok15]" not in sum15)
    n15 = sum15.count("SAI  hang_loat_")
    check("15 bo hong hang loat: chi %d dong dau + ghi con bao nhieu (%d dong)" % (ra.SAI_SHOW_LINES, n15),
          n15 == ra.SAI_SHOW_LINES and "con %d dong SAI nua" % (500 - ra.SAI_SHOW_LINES) in sum15)
    lg15 = os.path.join(t, "log15.txt")
    with open(lg15, "w", encoding="utf-8", newline="") as f:
        f.write("SAI  " + "d" * 5000 + "\n  SAI giua dong\nxx\rSAI  sau_cr\nCO LOI — 1 loi\n")
    got15 = []
    ra._read_log(lg15, lines=got15)
    check("15 dong dai bi cat, SAI giua dong bo qua, sau \\r van lay (%s)" % [x[:20] for x in got15],
          len(got15) == 3 and len(got15[0]) == ra.SAI_SHOW_CHARS and got15[1] == "SAI  sau_cr"
          and got15[2] == "CO LOI — 1 loi")

    # 16 (B20c 2). Bo chay qua 60% thoi han nhom -> CANH BAO trong TONG HOP; bo nhanh, bo QUA GIO thi khong
    fake_res = [{"title": "cham", "ok": True, "score": "0 lỗi", "secs": 61.0, "limit": 100},
                {"title": "vua", "ok": True, "score": "0 lỗi", "secs": 59.0, "limit": 100},
                {"title": "treo", "ok": False, "score": "QUA GIO", "secs": 160.0, "limit": 100},
                {"title": "khong_han", "ok": True, "score": "0 lỗi", "secs": 999.0, "limit": None},
                {"title": "dung", "ok": False, "score": "DA DUNG", "secs": 0.0}]
    w16 = ra._slow_warnings(fake_res)
    check("16 chi bo 61%% bi canh bao (%s)" % w16, len(w16) == 1 and w16[0].startswith("CANH BAO: cham ")
          and "61%" in w16[0])
    check("16 nguong mac dinh 60%% (%s)" % ra.SLOW_FRAC, ra.SLOW_FRAC == 0.6)
    # B05r: ve lai 25 phut (check_db mot phien psql), nguong 60% = 15 phut. So thang 1500, khong 25 * 60: hang so
    # viet lai y het cong thuc trong run_all se dat ca khi ai sua ca hai cho.
    check("16 nhom docker/nang: han 25 phut, nguong = 15 phut (%s)" % ra.TIMEOUTS,
          ra.TIMEOUTS["nang"] == 1500 and ra.TIMEOUTS["docker"] == 1500
          and ra.TIMEOUTS["nang"] * ra.SLOW_FRAC == 900)
    check("16 CANH BAO ghi so phut tu han that (%s)" % w16, "= 1 phut" in w16[0] if w16 else False)
    slow16 = fake("slow16", "time.sleep(4.5)\nprint('DAT — 0 loi')")
    old = (ra.UNIT, ra._sun_test_containers, sys.argv)
    try:
        ra.UNIT = [("nhanh16", ok_py, ""), ("cham16", slow16, "docker")]
        ra._sun_test_containers = lambda: set()
        sys.argv = ["run_all.py", "--timeout", "0.1"]  # 6 s; bo ngu 4,5 s = 75%
        with contextlib.redirect_stdout(io.StringIO()) as buf16:
            rc16 = ra.main()
    finally:
        ra.UNIT, ra._sun_test_containers, sys.argv = old
    sum16 = buf16.getvalue()[buf16.getvalue().find("TONG HOP"):]
    check("16 main: bo cham OK nhung CANH BAO, bo nhanh khong (rc=%r)" % rc16,
          rc16 == 0 and "CANH BAO: cham16 " in sum16 and "CANH BAO: nhanh16" not in sum16
          and "Dong SAI" not in sum16)
finally:
    shutil.rmtree(t, ignore_errors=True)


# 17. (B05o) Moi bo dang ky trong UNIT phai in dong ket qua ma _SCORE_RES nhan. test_tester_b05m in
# "KET QUA: DAT (n/n)" -> bang TONG HOP ghi "?" suot tu B05m ma khong ai thay. Kiem tinh tren ma nguon
# (khong chay bo), tung dong: %d -> 2; %s -> tung chu DAT / CO LOI / HONG ma chinh dong do viet trong
# ngoac kep (khong viet chu nao, vd MAU = "%s — %d loi", thi thu ca ba), roi dua moi doan khop qua
# chinh ra._score. Vong 2: 12 bo in "HONG — n loi" o nhanh hong ma _score chi doc DAT|CO LOI -> bo hong
# hien "?" dung luc can so loi nhat; nen dong phai cho ca "0 lỗi" (nhanh dat) lan "2 lỗi" (nhanh hong).
# Chi thu chu dong do that su in: thay CO LOI vao dong in HONG thi regex cu cung qua -> ca nay mu.
# Tung dong (khong ca file) de chuoi 'DAT — 0 loi' viet cung o cho khac khong che mat dong in that.
# Dong dang "%d/%d ca dung" khong co nhanh chu -> chi can ra ti so.
# B05p: dong chu thich khong in gi -> bo qua (truoc day '# in "DAT — 0 loi"' lot luoi). Dong f-string: moi {..}
# co viet chu DAT/CO LOI/HONG trong ngoac kep coi nhu %s, {..} con lai coi nhu %d (vd {fails}).
# Kiem truc tiep bo loc nay: ca 19 (B05q gom tu test_tester_b05o, truoc day exec rieng than ham).
def _co_mau_ket_qua(src):
    _TU_KQ = ("DAT", "CO LOI", "HONG")
    for dong in src.splitlines():
        if dong.lstrip().startswith("#"):
            continue
        d = re.sub(r"%[-0-9.]*d", "2", dong)
        # B05q: moi tien to f-string (f, F, rf, Rf, fr, fR, ...) — truoc chi `f` nen rf/F/fr dung bi loai (bao
        # dong gia); \b giu `elif"` khong bi coi la f-string
        if re.search(r"\b(?:[rR]?[fF]|[fF][rR])[\"']", d):
            d = re.sub(r"\{[^{}]*\}", lambda m: "%s" if any(("'%s'" % tu) in m.group(0) or ('"%s"' % tu) in m.group(0)
                                                             for tu in _TU_KQ) else "2", d)
        if "%s" in d:
            # tim chu tren dong goc: o dong f-string chu nam trong {..} da bi thay bang %s
            tus = [tu for tu in _TU_KQ if ('"%s"' % tu) in dong or ("'%s'" % tu) in dong]
            bans = [d.replace("%s", tu) for tu in (tus or _TU_KQ)]
        else:
            bans = [d]
        diem = {ra._score(m.group(0)) for b in bans for rx in ra._SCORE_RES for m in rx.finditer(b)}
        if {"0 lỗi", "2 lỗi"} <= diem or any(re.fullmatch(r"\d+/\d+", x) for x in diem):
            return True
    return False


# Tu kiem bo loc: dong cu cua b05m phai bi loai, dong chuan phai qua (khong thi ca 17 vo nghia)
check("17 bo loc loai dong 'KET QUA: %s (%d/%d)'",
      not _co_mau_ket_qua('print("KET QUA: %s (%d/%d)" % ("DAT", 1, 1))'))
check("17 bo loc nhan dong '%s — %d loi'",
      _co_mau_ket_qua('print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))'))
check("17 bo loc loai dong chi co nhanh DAT", not _co_mau_ket_qua('print("%s — %d loi" % ("DAT", 0))'))
check("17 bo loc khong nhan chuoi cung 'DAT — 0 loi' (nhanh hong khong co so)",
      not _co_mau_ket_qua('print("DAT — 0 loi")'))
# Dat lai regex cu (chi DAT|CO LOI): dong in HONG o nhanh hong phai bi loai -> ca 17 bat duoc loi vong 1
_old_res = ra._SCORE_RES
try:
    ra._SCORE_RES = [re.compile(r"(DAT|CO LOI) — (\d+) loi")]
    check("17 regex cu: dong in HONG o nhanh hong bi loai",
          not _co_mau_ket_qua('print("%s — %d loi" % ("DAT" if not fails else "HONG", fails))'))
finally:
    ra._SCORE_RES = _old_res
check("17 bo loc nhan dong khong %%s: 'DAT — 0 loi' if ... else 'CO LOI — %%d loi'",
      _co_mau_ket_qua('print("DAT — 0 loi" if fails == 0 else "CO LOI — %d loi" % fails)'))
check("17 _score doc 'HONG — 3 loi' = 3 lỗi", ra._score("HONG — 3 loi (7 ca)") == "3 lỗi")
check("17 bo loc bo qua dong chu thich",
      not _co_mau_ket_qua('# print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))\nprint("KET QUA")'))
check("17 bo loc nhan f-string hai nhanh",
      _co_mau_ket_qua('print(f"{\'DAT\' if not fails else \'CO LOI\'} — {fails} loi")'))
check("17 bo loc loai f-string chi nhanh DAT", not _co_mau_ket_qua('print(f"{\'DAT\'} — {fails} loi")'))
check("17 bo loc loai f-string sai mau", not _co_mau_ket_qua('print(f"KET QUA: {\'DAT\' if ok else \'HONG\'}")'))
_backend = os.path.dirname(HERE)
for _title, _argv, _grp in ra.UNIT:
    # B70a v2: _run ghep [python] + argv -> file .py thu hai tro di chi la doi so, KHONG chay
    check("17 %s: moi bo chi MOT file test (file sau bi bo qua)" % _title,
          not any(str(x).endswith(".py") for x in _argv[1:]))
    _p = os.path.join(_backend, _argv[0])
    if not os.path.isfile(_p):
        check("17 %s: khong thay file %s" % (_title, _argv[0]), False)
        continue
    with open(_p, encoding="utf-8") as _f:
        check("17 %s: khong in dong ket qua _SCORE_RES nhan (%s)" % (_title, _argv[0]),
              _co_mau_ket_qua(_f.read()))

# 18. (B05q, chuyen tu test_tester_b05o ca 6i-j, 7, 8, 9a-i) _score / _verdict truc tiep.
# Khong viet nguyen van mau diem ("<a>/<b> ca_dung") trong chuoi: ca 17 va run_all doc tung dong nguon/log
_R = "ca " + "dung"
_v = ra._verdict
check("18 6i _score 'HONG — 0 loi' = 0 lỗi", ra._score("HONG — 0 loi") == "0 lỗi")
check("18 6j _score 'hong — 3 loi' (chu thuong) khong bia -> ?", ra._score("hong — 3 loi") == "?")
check("18 7a 'CO LOI — 12 loi' thoat 0 -> HONG 12 lỗi (hai chu so)",
      _v(0, "CO LOI — 12 loi", False, False) == (False, "12 lỗi"))
check("18 7b 'HONG — 3 loi' ma None (bo bi giet) -> HONG, giu 3 lỗi",
      _v(None, "HONG — 3 loi", False, False) == (False, "3 lỗi"))
check("18 7c 'HONG — 3 loi' ma 0 + qua gio -> QUA GIO", _v(0, "HONG — 3 loi", True, False) == (False, "QUA GIO"))
check("18 7d log rong ma 0 -> HONG ?", _v(0, "", False, False) == (False, "?"))
check("18 7e 'HONG — 3 loi' + dong 'SAI ' ma 0 -> HONG (SAI dem truoc)",
      _v(0, "SAI  x\nHONG — 3 loi", False, False)[0] is False)
check("18 7f 'DAT — 0 loi' ma 0 -> OK 0 lỗi (doi chung)", _v(0, "DAT — 0 loi (9 ca)", False, False) == (True, "0 lỗi"))
check("18 7g 'HONG — 3 loi' ma 0 + da dung -> HONG (khong thanh OK)", _v(0, "HONG — 3 loi", False, True)[0] is False)
check("18 7h ma 1 + 'DAT — 0 loi' + da dung -> DA DUNG", _v(1, "DAT — 0 loi", False, True) == (False, "DA DUNG"))
check("18 7i tieng Anh 'FAILED — 3 loi' ma 0 -> ? (khong bia)", _v(0, "FAILED — 3 loi", False, False) == (False, "?"))
check("18 8a ti so 5/5 roi 'CO LOI 2 loi_' ma 0 -> HONG 2 lỗi (dong cuoi thang, khong theo thu tu regex)",
      _v(0, "5/5 " + _R + "\nCO LOI — 2 loi", False, False) == (False, "2 lỗi"))
check("18 8b 'CO LOI 2 loi_' roi ti so 5/5 -> doc 5/5 (dong cuoi)", ra._score("CO LOI — 2 loi\n5/5 " + _R) == "5/5")
check("18 8c UNIT: ti so 3/5 ma 0 -> HONG 3/5", _v(0, "3/5 " + _R, False, False, unit=True) == (False, "3/5"))
check("18 8d EVAL (mac dinh): ti so 3/5 ma 0 -> OK 3/5", _v(0, "3/5 " + _R, False, False) == (True, "3/5"))
check("18 8f UNIT: Passed 0/10 ma 0 -> HONG", _v(0, "Passed: 0/10", False, False, unit=True)[0] is False)
check("18 8g UNIT: 3/5 ma 1 -> HONG (khong doi)", _v(1, "3/5 " + _R, False, False, unit=True)[0] is False)
check("18 9a _score chuoi rong -> ?", ra._score("") == "?")
check("18 9b UNIT so sanh so nguyen, khong so sanh chuoi: 10/100 -> HONG",
      _v(0, "10/100 " + _R, False, False, unit=True) == (False, "10/100"))
check("18 9c UNIT 100/99 (a>b) khong bi coi la a<b", _v(0, "100/99 " + _R, False, False, unit=True)[0] is True)
check("18 9d UNIT 'DIEM: 2/5' ma 0 -> HONG; nhom EVAL giu OK",
      _v(0, "DIEM: 2/5", False, False, unit=True) == (False, "2/5") and _v(0, "DIEM: 2/5", False, False)[0] is True)
check("18 9e UNIT sai=0 truyen vao (log dai) van HONG ti so 3/5",
      _v(0, "3/5 " + _R, False, False, 0, True) == (False, "3/5"))
check("18 9f cung mot dong: ti so roi 'HONG n loi_' -> lay cai dung sau",
      ra._score("3/3 " + _R + " — HONG — 2 loi") == "2 lỗi")
check("18 9g UNIT dong ket 'DAT 0 loi_' roi ghi chu co ti so 1/2 -> dong cuoi thang (HONG)",
      _v(0, "DAT — 0 loi\nGHI CHU 1/2 " + _R, False, False, unit=True)[0] is False)
check("18 9h UNIT 3/5 + da dung -> HONG giu diem", _v(0, "3/5 " + _R, False, True, unit=True) == (False, "3/5"))
check("18 9i UNIT tieng Anh '3/5 passed' ma 0 -> ? (khong bia)",
      _v(0, "3/5 passed", False, False, unit=True) == (False, "?"))
# B05q: bo khong chay ca nao (0/0) ma thoat 0 khong phai DAT; EVAL giu nguyen (ma thoat la phan quyet)
check("18 UNIT 0/0 ma 0 -> HONG 0/0", _v(0, "0/0 " + _R, False, False, unit=True) == (False, "0/0"))
check("18 EVAL 0/0 ma 0 -> OK 0/0 (khong doi)", _v(0, "0/0 " + _R, False, False) == (True, "0/0"))
# Tester B05q A1/A10: bat dot bien `<` -> `<=` (a==b cung HONG) va dong cuoi qua _verdict (khong chi _score)
check("18 A1 UNIT 5/5 ma 0 -> OK 5/5 (a==b khong phai a<b)",
      _v(0, "5/5 " + _R, False, False, unit=True) == (True, "5/5"))
check("18 A10 'DAT 0 loi_' roi 'HONG 5 loi_' ma 0 -> HONG 5 lỗi (dong cuoi)",
      _v(0, "DAT — 0 loi\nHONG — 5 loi", False, False) == (False, "5 lỗi"))
print("GHI CHU  'HONG 3 loi_' roi 'DAT 0 loi_' ma 0 -> ok=%s (lay dong cuoi)"
      % _v(0, "HONG — 3 loi\nDAT — 0 loi", False, False)[0])
print("GHI CHU  'HONG 0 loi_' ma 0 -> ok=%s" % _v(0, "HONG — 0 loi", False, False)[0])

# 19. (B05q, chuyen tu test_tester_b05o ca 1, 2, 3, 9j-o) bo loc tinh _co_mau_ket_qua cua ca 17
co_mau = _co_mau_ket_qua
check("19 1 in qua bien MAU % (...) duoc nhan",
      co_mau('MAU = "%s — %d loi"\nprint(MAU % ("DAT" if not fails else "CO LOI", fails))'))
check("19 2a 'KET QUA: %s (%d/%d)' bi loai", not co_mau('print("KET QUA: %s (%d/%d)" % ("DAT", 1, 1))'))
check("19 2b 'DAT - %d loi' (gach ngang thuong) bi loai", not co_mau('print("DAT - %d loi" % fails)'))
check("19 2c file rong bi loai", not co_mau(""))
_hong_src = 'print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))'
check("19 3 bo in 'HONG — 2 loi' khi hong: _score doc duoc hoac ca 17 loai",
      ra._score("HONG — 2 loi (5 ca)") != "?" or not co_mau(_hong_src))
check("19 9j f-string {fails:d} van duoc nhan",
      co_mau('print(f"{\'DAT\' if not fails else \'CO LOI\'} — {fails:d} loi")'))
check("19 9k f-string nhay don, chu trong ngoac kep", co_mau("print(f'{\"DAT\" if not fails else \"HONG\"} — {fails} loi')"))
check("19 9l f-string khong co nhanh DAT bi loai", not co_mau('print(f"{\'HONG\' if fails else \'CO LOI\'} — {fails} loi")'))
check("19 9m chu thich thut le bi loai",
      not co_mau('    # print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))'))
check("19 9n .format() (khong phai f-string) khong duoc nhan nham",
      not co_mau('print("{} — {} loi".format("DAT" if not fails else "CO LOI", fails))'))
check("19 9o 'elif\"' khong bi coi la f-string", not co_mau('x = elif"{\'DAT\'} — {n} loi"'))
# B05q: moi tien to f-string hop le phai duoc nhan (truoc chi `f` -> bao dong gia)
for _tt in ("rf", "F", "fr", "Rf", "fR"):
    check("19 tien to %s-string dung duoc nhan" % _tt,
          co_mau('print(%s"{\'DAT\' if not fails else \'CO LOI\'} — {fails} loi")' % _tt))
print("GHI CHU  mau chi nam trong chu thich CUOI dong code van duoc nhan (lot luoi): %s" % co_mau(
    'print("KET QUA")  # "%s — %d loi" % ("DAT" if not fails else "CO LOI", n)'))

# 21. (B05t) Mac dinh gioi han so bo docker/nang cung luc: 60 bo cung initdb tren 113 tai cao -> HONG gia
# "postgres ... khong san sang". Kiem ca co (main -> run_unit nhan gi) lan hanh vi (dem bo gia chong nhau).
check("21 DEFAULT_SONG_SONG = 8 (%r)" % ra.DEFAULT_SONG_SONG, ra.DEFAULT_SONG_SONG == 8)
_seen21 = []
_old21 = (ra.run_unit, ra._sun_test_containers, sys.argv)
try:
    ra.run_unit = lambda unit, workers=None, timeouts=None, **kw: _seen21.append(workers) or []
    ra._sun_test_containers = lambda: set()
    for _argv21 in ([], ["--song-song", "0"], ["--song-song", "3"], ["--tuan-tu"]):
        sys.argv = ["run_all.py"] + _argv21
        with contextlib.redirect_stdout(io.StringIO()):
            ra.main()
finally:
    ra.run_unit, ra._sun_test_containers, sys.argv = _old21
check("21 khong co: workers = DEFAULT_SONG_SONG; --song-song 0 -> None (tat ca); 3 -> 3; --tuan-tu -> 1 (%r)"
      % _seen21, _seen21 == [ra.DEFAULT_SONG_SONG, None, 3, 1])

# Han docker/nang la 25 phut tu B05r: docstring (--help cua nguoi doc) khong con con so cu 40
check("21 docstring run_all khong con '40 phut'", "40 phut" not in (ra.__doc__ or ""))

t21 = tempfile.mkdtemp(prefix="sun_run_all21_")
try:
    # Moi bo gia ghi moc bat dau / ket thuc vao file rieng -> dem so bo chong nhau lon nhat. Bo sau chi
    # duoc sinh khi bo truoc da thoat (da ghi moc ket thuc) nen chong nhau dem duoc khong vuot so luong.
    _n21 = ra.DEFAULT_SONG_SONG + 4
    _bo21 = os.path.join(t21, "bo.py")
    with open(_bo21, "w", encoding="utf-8") as f:
        f.write("import os, sys, time\n"
                "p = os.path.join(%r, 'moc_%%d_%%s.txt' %% (os.getpid(), time.time()))\n"
                "a = time.time()\n"
                "time.sleep(2)\n"
                "open(p, 'w').write('%%r %%r' %% (a, time.time()))\n"
                "print('DAT — 0 loi')\n" % t21)
    _old21 = (ra.UNIT, ra._sun_test_containers, sys.argv)
    try:
        ra.UNIT = [("GIA21 %d" % i, [_bo21], "docker" if i % 2 else "nang") for i in range(_n21)]
        ra._sun_test_containers = lambda: set()
        sys.argv = ["run_all.py", "--timeout", "1"]  # khong --song-song: phai dung mac dinh
        with contextlib.redirect_stdout(io.StringIO()):
            rc21 = ra.main()
    finally:
        ra.UNIT, ra._sun_test_containers, sys.argv = _old21
    _iv21 = []
    for _fn in os.listdir(t21):
        if _fn.startswith("moc_"):
            with open(os.path.join(t21, _fn), encoding="utf-8") as f:
                _a, _b = (float(x) for x in f.read().split())
            _iv21.append((_a, _b))
    # Quet su kien: ket thuc truoc bat dau khi trung moc (bo xong roi bo moi moi bat dau)
    _ev21 = sorted([(a, 1) for a, _ in _iv21] + [(b, -1) for _, b in _iv21], key=lambda e: (e[0], e[1]))
    _cur21 = _max21 = 0
    for _, _d in _ev21:
        _cur21 += _d
        _max21 = max(_max21, _cur21)
    check("21 du %d bo gia chay va OK (rc=%r, moc=%d)" % (_n21, rc21, len(_iv21)), rc21 == 0 and len(_iv21) == _n21)
    check("21 khong bao gio vuot %d bo cung luc (lon nhat %d)" % (ra.DEFAULT_SONG_SONG, _max21),
          _max21 <= ra.DEFAULT_SONG_SONG)
    # Doi chung: gioi han phai la N chu khong phai tuan tu ngam (ngu 2 s, du cho ca N bo chong nhau)
    check("21 co luc chay du %d bo cung luc (lon nhat %d)" % (ra.DEFAULT_SONG_SONG, _max21),
          _max21 == ra.DEFAULT_SONG_SONG)
finally:
    shutil.rmtree(t21, ignore_errors=True)

# 20. (B05q, chuyen tu test_tester_b05o ca 6) ra.main() voi 6 bo gia: TONG HOP doc dung so loi / phan quyet
t20 = tempfile.mkdtemp(prefix="sun_run_all20_")
try:
    def _bo20(ten, noidung, ma):
        p = os.path.join(t20, ten + ".py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("import sys\nprint(%r)\nsys.exit(%d)\n" % (noidung, ma))
        return p

    _cases20 = [
        ("GIA20 hong3", _bo20("hong3", "HONG — 3 loi (7 ca)", 1)),          # thoat 1, in so loi
        ("GIA20 dat0ma1", _bo20("dat0ma1", "DAT — 0 loi (5 ca)", 1)),        # noi DAT nhung thoat 1
        ("GIA20 hong3ma0", _bo20("hong3ma0", "HONG — 3 loi (7 ca)", 0)),     # noi HONG nhung thoat 0
        ("GIA20 coloi2ma0", _bo20("coloi2ma0", "CO LOI — 2 loi (4 ca)", 0)),  # noi CO LOI nhung thoat 0
        ("GIA20 hongam", _bo20("hongam", "HONG — -3 loi", 1)),               # so am -> khong doc duoc
        ("GIA20 dat0ok", _bo20("dat0ok", "DAT — 0 loi (5 ca)", 0)),          # doi chung: phai OK
    ]
    old = (ra.UNIT, ra._sun_test_containers, sys.argv)
    try:
        ra.UNIT = [(ti, [p], "") for ti, p in _cases20]
        ra._sun_test_containers = lambda: set()  # khong goi Docker that
        sys.argv = ["run_all.py", "--timeout", "1"]
        with contextlib.redirect_stdout(io.StringIO()) as buf20:
            rc20 = ra.main()
    finally:
        ra.UNIT, ra._sun_test_containers, sys.argv = old
    tong20 = buf20.getvalue().split("TONG HOP", 1)[-1]

    def _dong20(ti):
        return next((ln for ln in tong20.splitlines() if ti + " " in ln), "")

    check("20 6a 'HONG — 3 loi' thoat 1 -> TONG HOP 'HONG ... 3 lỗi': %r" % _dong20("GIA20 hong3"),
          _dong20("GIA20 hong3").startswith("HONG") and "3 lỗi" in _dong20("GIA20 hong3"))
    check("20 6b 'DAT — 0 loi' thoat 1 -> HONG: %r" % _dong20("GIA20 dat0ma1"), _dong20("GIA20 dat0ma1").startswith("HONG"))
    check("20 6c 'HONG — 3 loi' thoat 0 -> van phai HONG (bo quen cong loi vao ma thoat): %r"
          % _dong20("GIA20 hong3ma0"), _dong20("GIA20 hong3ma0").startswith("HONG"))
    check("20 6d 'CO LOI — 2 loi' thoat 0 -> van phai HONG: %r" % _dong20("GIA20 coloi2ma0"),
          _dong20("GIA20 coloi2ma0").startswith("HONG"))
    check("20 6e 'HONG — -3 loi' -> HONG, khong bia so: %r" % _dong20("GIA20 hongam"),
          _dong20("GIA20 hongam").startswith("HONG") and "3 lỗi" not in _dong20("GIA20 hongam"))
    check("20 6f doi chung 'DAT — 0 loi' thoat 0 -> OK 0 lỗi: %r" % _dong20("GIA20 dat0ok"),
          _dong20("GIA20 dat0ok").startswith("OK") and "0 lỗi" in _dong20("GIA20 dat0ok"))
    check("20 6g main tra 1 (%r)" % rc20, rc20 == 1)
finally:
    shutil.rmtree(t20, ignore_errors=True)

# B111-t1: --chi <file>[,<file>] chon tap bo; ten khong khop bo nao -> loi, thoat != 0 (khong chay 0 bo im lang)
import argparse as _ap  # noqa: E402

_p = _ap.ArgumentParser()
check("--chi khong dat -> None (chay het)", ra._chon_chi([], _p) is None)
check("--chi chuan hoa ten: tests/x.py, x.py, x, dau phay, lap lai",
      ra._chon_chi(["tests/test_run_all.py,test_b111_khong_token.py", "test_ghim_goi"], _p)
      == {"test_run_all", "test_b111_khong_token", "test_ghim_goi"})
for _sai in (["test_khong_co_bo_nay"], ["test_run_all,test_khong_co_bo_nay"], [","], [" "]):
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            ra._chon_chi(_sai, _p)
            _thoat = None
        except SystemExit as _e:
            _thoat = _e.code
    check("--chi %r -> thoat != 0 (%r)" % (_sai, _thoat), _thoat not in (None, 0))
_r = subprocess.run([sys.executable, os.path.join(HERE, "run_all.py"), "--chi", "test_khong_co_bo_nay.py"],
                    cwd=os.path.dirname(HERE), capture_output=True, text=True, timeout=60)
check("run_all.py --chi ten sai (tien trinh that) -> ma thoat != 0 + bao ten (%d)" % _r.returncode,
      _r.returncode != 0 and "test_khong_co_bo_nay" in _r.stderr)
_u = [u for u in ra.UNIT if {"test_b111_khong_token"} & ra._ten_file_bo(u)]
check("--chi test_b111_khong_token khop dung 1 bo", len(_u) == 1)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
