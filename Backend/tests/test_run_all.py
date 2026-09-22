# -*- coding: utf-8 -*-
"""Kiem thu run_all.py (B03s): thoi han tung bo, SIGINT roi SIGKILL ca nhom, gioi han song song.

Chay:  python tests/test_run_all.py      (tu thu muc Backend). Python thuan: bo gia trong mkdtemp,
khong Docker, khong sun_dw, khong goi Groq/MES. ~15 giay.
"""
import io
import os
import shutil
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
    check("5 khong gioi han: < 2,5 s (%.1fs)" % d2, d2 < 2.5 and all(r["ok"] for r in res))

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
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
