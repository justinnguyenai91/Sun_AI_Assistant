# -*- coding: utf-8 -*-
"""Kiem thu TANG1-SS: run_all chay song song nhom Python thuan, nhom TUAN_TU chay sau mot minh.

  T1 bang TUAN_TU: moi file co that, nam trong nhom Python thuan, ly do khong rong; la_tuan_tu xet moi file cua lenh.
  T2 thuan=4: bo Python thuan chong nhau (<= 4), chay cung luc voi docker; TUAN_TU bat dau sau khi moi bo khac
     xong va khong chong nhau; bang dung thu tu unit; khoi log tung bo khong tron dong.
  T3 thuan=1: giu dung thu tu cu (Python thuan ke ca TUAN_TU tuan tu theo unit, roi docker).
  T4 bo treo trong be song song -> QUA GIO, bo khac van OK, khong doi het 600 s.
  T5 main: mac dinh 8, SUN_RUN_ALL_JOBS, --song-song-thuan, --tuan-tu -> 1, gia tri hong -> argparse ma 2.
  T6 Ctrl-C giua be song song: ma 130, bang TONG HOP, bo dang chay nhan SIGINT (finally chay), bo cho khong chay.
  T7 dong tong ket giu dinh dang cu (TAT CA DAT / n tang HONG).

Chay:  python tests/test_tang1_ss.py      (tu thu muc Backend). Python thuan: bo gia trong mkdtemp, khong Docker,
khong sun_dw, khong Groq/MES. ~40 giay.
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
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import run_all as ra  # noqa: E402

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0


def check(name, cond, extra=None):
    global fails
    if not cond:
        fails += 1
        print("SAI ", name, "" if extra is None else extra)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def gone_within(pid, secs):
    end = time.time() + secs
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return not alive(pid)


# ---------------------------------------------------------------------------- T1 bang TUAN_TU
groups = {}
for _t, _c, _k in ra.UNIT:
    for _f in _c:
        groups.setdefault(_f, set()).add(_k)
for f, why in ra.TUAN_TU.items():
    check("T1 %s co file that" % f, os.path.isfile(os.path.join(BACKEND, f)))
    # Bo docker/nang khong qua la_tuan_tu (da song song tu truoc) -> muc do nam nham nhom la vo tac dung
    check("T1 %s nam trong nhom Python thuan cua UNIT (%s)" % (f, groups.get(f)), groups.get(f) == {""})
    check("T1 %s co ly do" % f, isinstance(why, str) and len(why.strip()) >= 8)
check("T1 la_tuan_tu xet ca file thu hai cua bo gop",
      ra.la_tuan_tu(["tests/khong_co.py", "tests/test_b69_v2.py"]) and not ra.la_tuan_tu(["tests/khong_co.py"]))
check("T1 la_tuan_tu lenh rong / None -> False", ra.la_tuan_tu([]) is False and ra.la_tuan_tu(None) is False)
check("T1 DEFAULT_SONG_SONG_THUAN = 8, DEFAULT_SONG_SONG giu 8",
      ra.DEFAULT_SONG_SONG_THUAN == 8 and ra.DEFAULT_SONG_SONG == 8)
check("T1 nhom TUAN_TU khong rong, nhom song song van con bo",
      0 < sum(1 for _t, _c, _k in ra.UNIT if not _k and ra.la_tuan_tu(_c))
      < sum(1 for _t, _c, _k in ra.UNIT if not _k))

t = tempfile.mkdtemp(prefix="sun_tang1_ss_")
try:
    LOG = os.path.join(t, "moc.txt")

    def fake(name, body):
        p = os.path.join(t, name + ".py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# -*- coding: utf-8 -*-\nimport os, signal, sys, time\n"
                    "def moc(s):\n"
                    "    fd = os.open(%r, os.O_WRONLY | os.O_APPEND | os.O_CREAT)\n"
                    "    os.write(fd, ('%%s %%s %%.4f\\n' %% (%r, s, time.time())).encode())\n"
                    "    os.close(fd)\n" % (LOG, name) + body + "\n")
        return [p]

    def doc_moc():
        st, en = {}, {}
        if os.path.exists(LOG):
            for ln in open(LOG, encoding="utf-8"):
                n, s, ts = ln.split()
                (st if s == "bat" else en)[n] = float(ts)
        return st, en

    def max_chong(names, st, en):
        ev = sorted([(st[n], 1) for n in names if n in st] + [(en[n], -1) for n in names if n in en],
                    key=lambda x: (x[0], x[1]))
        cur = best = 0
        for _, d in ev:
            cur += d
            best = max(best, cur)
        return best

    def ngu(name, secs, n_dong=4):
        return fake(name, "moc('bat')\n" + "".join(
            "print('dong %%d cua %s' %% %d, flush=True)\ntime.sleep(%r)\n" % (name, i, secs / n_dong)
            for i in range(n_dong)) + "moc('xong')\nprint('DAT — 0 loi')")

    # ------------------------------------------------------------------------ T2 thuan=4
    py = ["P%d" % i for i in range(8)]
    dk = ["D%d" % i for i in range(2)]
    tt = ["TT%d" % i for i in range(2)]
    unit, tt_files = [], {}
    order = ["P0", "TT0", "P1", "D0", "P2", "P3", "TT1", "P4", "D1", "P5", "P6", "P7"]
    for n in order:
        cmd = ngu(n, 2.0 if n.startswith("D") else 1.0)
        if n.startswith("TT"):
            tt_files[cmd[0]] = "do thoi gian: bo gia T2"
        unit.append((n, cmd, "docker" if n.startswith("D") else ""))
    old_tt = ra.TUAN_TU
    ra.TUAN_TU = {**old_tt, **tt_files}
    try:
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            t0 = time.time()
            res = ra.run_unit(unit, 8, {"": 60, "docker": 60}, cwd=t, thuan=4)
            d_par = time.time() - t0
    finally:
        ra.TUAN_TU = old_tt
    st, en = doc_moc()
    check("T2 bang dung thu tu unit", [r["title"] for r in res] == order, [r["title"] for r in res])
    check("T2 moi bo OK", all(r["ok"] and r["score"] == "0 lỗi" for r in res), [(r["title"], r["score"]) for r in res])
    check("T2 moi bo da chay (moc bat + xong)", all(n in st and n in en for n in order), sorted(st))
    mc = max_chong(py, st, en)
    check("T2 Python thuan chong nhau 2..4 bo (lon nhat %d)" % mc, 2 <= mc <= 4)
    check("T2 docker chay cung luc voi Python thuan (khong doi nhom thuan xong)",
          min(st[d] for d in dk) < max(en[p] for p in py))
    het_song_song = max(en[n] for n in py + dk)
    check("T2 TUAN_TU bat dau sau khi moi bo song song xong",
          all(st[n] >= het_song_song - 0.01 for n in tt), (het_song_song, [st.get(n) for n in tt]))
    check("T2 TUAN_TU khong chong nhau", max_chong(tt, st, en) == 1)
    check("T2 TUAN_TU theo thu tu unit (TT0 truoc TT1)", st["TT0"] < st["TT1"])
    # 8 bo 1 s / 4 cung luc ~2 s, docker 2 s cung luc, + 2 bo TUAN_TU 1 s = ~4 s; tuan tu se ~14 s
    check("T2 nhanh hon ro so voi tuan tu (%.1f s)" % d_par, d_par < 9)
    out = buf.getvalue()
    blocks = re.split(r"^={70}\n(.+)\n={70}\n", out, flags=re.M)
    seen = {}
    for i in range(1, len(blocks) - 1, 2):
        title, body = blocks[i], blocks[i + 1]
        lines = [x for x in body.splitlines() if x.startswith("dong ")]
        seen[title] = lines
        check("T2 khoi log %s chi co dong cua chinh no, du 4 dong theo thu tu" % title,
              lines == ["dong %d cua %s" % (j, title) for j in range(4)], lines)
    check("T2 moi bo co dung mot khoi log", sorted(seen) == sorted(order) and len(blocks) == 2 * len(order) + 1,
          sorted(seen))

    # ------------------------------------------------------------------------ T3 thuan=1 giu thu tu cu
    os.remove(LOG)  # file do chinh test tao trong mkdtemp t
    ra.TUAN_TU = {**old_tt, **tt_files}
    try:
        u3 = [(n, c, k) for n, c, k in unit if n in ("P0", "TT0", "P1", "D0", "TT1")]
        with contextlib.redirect_stdout(io.StringIO()):
            res = ra.run_unit([(n, ngu(n, 0.3), k) for n, c, k in u3], 4, {"": 60, "docker": 60}, cwd=t)
    finally:
        ra.TUAN_TU = old_tt
    st, en = doc_moc()
    seq = sorted(st, key=lambda n: st[n])
    check("T3 thuan mac dinh = 1: Python thuan ke ca TUAN_TU theo thu tu unit, roi docker (%s)" % seq,
          seq == ["P0", "TT0", "P1", "TT1", "D0"])
    check("T3 tuan tu that (khong chong nhau)", max_chong(seq, st, en) == 1)
    check("T3 moi bo OK", all(r["ok"] for r in res))

    # ------------------------------------------------------------------------ T4 bo treo trong be song song
    treo = fake("treo4", "moc('bat')\ntime.sleep(600)")
    ok4 = ngu("ok4", 0.2, 1)
    u4 = [("treo", treo, ""), ("ok a", ok4, ""), ("ok b", ok4, ""), ("ok d", ok4, "docker")]
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        res = ra.run_unit(u4, 2, {"": 2, "docker": 30}, grace=3, cwd=t, thuan=3)
    by = {r["title"]: r for r in res}
    check("T4 bo treo -> QUA GIO", by["treo"]["score"] == "QUA GIO" and not by["treo"]["ok"], by["treo"])
    check("T4 bo khac OK", all(by[n]["ok"] for n in ("ok a", "ok b", "ok d")))
    check("T4 khong doi bo treo 600 s (%.1f s)" % (time.time() - t0), time.time() - t0 < 30)

    # ------------------------------------------------------------------------ T5 main: so tien trinh
    def goi_main(argv, env_val):
        seen5 = {}
        old = (ra.run_unit, ra._sun_test_containers, ra._don_container_cu, sys.argv,
               os.environ.get(ra.ENV_SONG_SONG_THUAN))

        def gia(unit_, workers=None, timeouts=None, **kw):
            seen5.update(workers=workers, **kw)
            return []
        try:
            ra.run_unit, ra._sun_test_containers, ra._don_container_cu = gia, (lambda: set()), (lambda: [])
            sys.argv = ["run_all.py"] + argv
            if env_val is None:
                os.environ.pop(ra.ENV_SONG_SONG_THUAN, None)
            else:
                os.environ[ra.ENV_SONG_SONG_THUAN] = env_val
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc = ra.main()
            except SystemExit as e:
                rc = "argparse:%s" % e.code
        finally:
            ra.run_unit, ra._sun_test_containers, ra._don_container_cu, sys.argv = old[:4]
            if old[4] is None:
                os.environ.pop(ra.ENV_SONG_SONG_THUAN, None)
            else:
                os.environ[ra.ENV_SONG_SONG_THUAN] = old[4]
        return rc, seen5

    for argv, env_val, want_thuan, want_w in (
            ([], None, 8, 8), ([], "3", 3, 8), ([], " 4 ", 4, 8), (["--song-song-thuan", "2"], "3", 2, 8),
            (["--tuan-tu"], "5", 1, 1), (["--tuan-tu", "--song-song-thuan", "6"], None, 1, 1),
            (["--song-song-thuan", "1"], None, 1, 8), ([], "", 8, 8)):
        rc, s5 = goi_main(argv, env_val)
        check("T5 %s env=%r -> thuan %r workers %r (%s, rc=%s)" % (argv, env_val, want_thuan, want_w, s5, rc),
              rc == 0 and s5.get("thuan") == want_thuan and s5.get("workers") == want_w)
    for argv, env_val in ((["--song-song-thuan", "0"], None), (["--song-song-thuan", "-2"], None),
                          (["--song-song-thuan", "x"], None), ([], "0"), ([], "abc"), ([], "-1"), ([], "2.5")):
        rc, s5 = goi_main(argv, env_val)
        check("T5 %s env=%r -> argparse ma 2, khong chay bo nao (rc=%s)" % (argv, env_val, rc),
              rc == "argparse:2" and not s5)

    # ------------------------------------------------------------------------ T6 Ctrl-C giua be song song
    pids = [os.path.join(t, "pid6_%d" % i) for i in range(6)]
    marks = [os.path.join(t, "fin6_%d" % i) for i in range(6)]
    u6 = []
    for i in range(6):
        u6.append(("CHAM%d" % i, fake("cham6_%d" % i, (
            "open(%r, 'w').write(str(os.getpid()))\ntry:\n    time.sleep(600)\n"
            "except KeyboardInterrupt:\n    sys.exit(1)\nfinally:\n"
            "    open(%r, 'w').write('don')") % (pids[i], marks[i])), ""))
    log6 = os.path.join(t, "main6.log")
    drv = fake("drv6", (
        "sys.path.insert(0, %r)\nimport run_all as ra\n"
        "ra._sun_test_containers = lambda: set()\nra._don_container_cu = lambda: []\n"
        "ra.UNIT = %r\nsys.argv = ['run_all.py']\nsys.exit(ra.main())") % (HERE, u6))
    env6 = {**os.environ, ra.ENV_SONG_SONG_THUAN: "3"}
    with open(log6, "wb") as lf:
        dp = subprocess.Popen([sys.executable] + drv, cwd=t, stdout=lf, stderr=subprocess.STDOUT,
                              start_new_session=True, env=env6)
    try:
        end = time.time() + 20
        while time.time() < end and sum(os.path.exists(p) for p in pids) < 3:
            time.sleep(0.1)
        time.sleep(0.3)
        n_bat = sum(os.path.exists(p) for p in pids)
        check("T6 dung 3 bo dang chay truoc Ctrl-C (%d)" % n_bat, n_bat == 3)
        os.killpg(dp.pid, signal.SIGINT)
        rc6 = dp.wait(timeout=90)
    except subprocess.TimeoutExpired:
        rc6 = None
    finally:
        if dp.poll() is None:
            os.killpg(dp.pid, signal.SIGKILL)
            dp.wait()
    txt = open(log6, encoding="utf-8", errors="replace").read()
    tail = txt[txt.find("TONG HOP"):] if "TONG HOP" in txt else ""
    check("T6 ma thoat 130 (rc=%r)" % rc6, rc6 == 130, txt[-800:])
    check("T6 bang TONG HOP du 6 dong DA DUNG", tail.count("DA DUNG") >= 6 and all(
        "HONG  CHAM%d" % i in tail for i in range(6)), tail[:600])
    check("T6 khong traceback", "Traceback" not in txt)
    started = [i for i in range(6) if os.path.exists(pids[i])]
    check("T6 bo trong hang doi khong duoc khoi dong (%s)" % started, len(started) == 3)
    for i in started:
        check("T6 finally cua bo %d chay (SIGINT toi bo)" % i, os.path.exists(marks[i]))
        try:
            pid = int(open(pids[i]).read())
        except (OSError, ValueError):
            pid = None
        check("T6 pid bo %d da chet" % i, pid is not None and gone_within(pid, 5))

    # ------------------------------------------------------------------------ T7 dong tong ket giu nguyen
    hong = fake("hong7", "print('SAI  ca gia')\nprint('CO LOI — 1 loi')\nsys.exit(1)")
    okp = ngu("ok7", 0.1, 1)
    for u7, want_rc, want_last in (([("A7", okp, ""), ("B7", okp, "")], 0, "TAT CA DAT"),
                                   ([("A7", okp, ""), ("H7", hong, "")], 1, "1 tang HONG")):
        old = (ra.UNIT, ra._sun_test_containers, ra._don_container_cu, sys.argv)
        try:
            ra.UNIT, ra._sun_test_containers, ra._don_container_cu = u7, (lambda: set()), (lambda: [])
            sys.argv = ["run_all.py", "--song-song-thuan", "2"]
            with contextlib.redirect_stdout(io.StringIO()) as b7:
                rc7 = ra.main()
        finally:
            ra.UNIT, ra._sun_test_containers, ra._don_container_cu, sys.argv = old
        o7 = b7.getvalue().rstrip().splitlines()
        check("T7 ma thoat %d, dong cuoi %r (%r)" % (want_rc, want_last, o7[-1:]), rc7 == want_rc and o7[-1] == want_last)
        check("T7 dong bang dang cu 'OK    A7 ...'", any(re.match(r"^OK    A7 +0 lỗi +\d+\.\ds$", x) for x in o7), o7[-6:])
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
