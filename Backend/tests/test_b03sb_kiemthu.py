# -*- coding: utf-8 -*-
"""Kiem thu doc lap B03sb: file gac chiem khoa mo coi (load_raw) + run_all chan dat sai / log ra file.

Chay:  python tests/test_b03sb_kiemthu.py   (tu thu muc Backend). Python thuan, vai giay: chi dung
thu muc tam mkdtemp, khong Docker, khong sun_dw, khong goi Groq/MES. Ca "GHI NHAN" la hanh vi da biet
(khong tinh loi), in ra de nguoi doc thay.
"""
import contextlib
import io
import logging
import os
import sys
import tempfile
import threading
import time
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))

from app.dw import load_raw as lr  # noqa: E402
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


def note(msg):
    print("  GHI NHAN " + msg)


class Cap(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, rec):
        self.lines.append(rec.getMessage())


cap = Cap()
logging.getLogger().addHandler(cap)
logging.getLogger().setLevel(logging.DEBUG)
lr.log.addHandler(cap) if hasattr(lr, "log") and lr.log is not None else None


def stale_lock(d, secs=None):
    lock = os.path.join(d, lr.LOCK_NAME)
    with open(lock, "w", encoding="utf-8") as f:
        f.write("pid=1 at=2020-01-01T00:00:00\n")
    old = time.time() - (lr.LOCK_STALE_SECS + 60 if secs is None else secs)
    os.utime(lock, (old, old))
    return lock


def guard_at(lock, age):
    g = lock + lr.GUARD_SUFFIX
    open(g, "w").close()
    os.utime(g, (time.time() - age, time.time() - age))
    return g


def leftovers(d):
    return sorted(x for x in os.listdir(d) if x != lr.LOCK_NAME)


# ============================================================================ KHOA
# (k1) Thu muc khoa khong ghi duoc + khoa mo coi: truoc B03sb os.rename loi -> log, tra None.
# Nay tao file gac bang os.open -> PermissionError khong duoc bat?
if os.geteuid() != 0:
    tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
    try:
        lock = stale_lock(tmp)
        os.chmod(tmp, 0o555)
        try:
            tok = lr.acquire_lock(tmp)
            err = None
        except Exception as e:  # noqa: BLE001
            tok, err = None, "%s: %s" % (type(e).__name__, e)
        check("k1 thu muc khoa chi doc + khoa mo coi -> tra None, khong nem (%s)" % err, err is None and tok is None)
    finally:
        os.chmod(tmp, 0o755)
        shutil.rmtree(tmp, ignore_errors=True)
else:
    note("k1 bo qua (dang chay bang root, chmod khong chan)")

# (k2) Gac mo coi con moi (< 10 phut: tien trinh chet dung luc chiem) + khoa mo coi -> nhuong,
# khong dung khoa/gac; log phai noi ro file gac de nguoi van hanh biet vi sao lan nap dem bi bo
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
try:
    lock = stale_lock(tmp)
    g = guard_at(lock, 60)
    cap.lines.clear()
    tok = lr.acquire_lock(tmp)
    check("k2 gac moi 1 phut -> nhuong", tok is None)
    check("k2 khoa mo coi va gac con nguyen", os.path.exists(g) and open(lock).read().startswith("pid=1 "))
    msg = " | ".join(cap.lines)
    if lr.GUARD_SUFFIX not in msg:
        note("k2 log khi nhuong khong neu file gac/thoi han 10 phut: %r" % msg)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# (k3) Chet sau khi tao khoa moi, truoc khi tra gac: khoa moi (cua tien trinh chet) + gac cu.
# -> "dang co lan nap khac" (khong dung gac); 6 gio sau khoa mo coi + gac cu -> chiem, don sach.
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
try:
    lock = stale_lock(tmp, secs=30)
    g = guard_at(lock, 30)
    check("k3 khoa moi + gac sot -> nhuong", lr.acquire_lock(tmp) is None)
    check("k3 khong dung gac khi khoa con moi", os.path.exists(g))
    old = time.time() - lr.LOCK_STALE_SECS - 60
    os.utime(lock, (old, old))
    os.utime(g, (old, old))
    tok = lr.acquire_lock(tmp)
    check("k3 sau 6 gio: chiem duoc", bool(tok) and lr.lock_is_mine(tmp, tok))
    check("k3 khong con gac/.stale sot (%s)" % leftovers(tmp), leftovers(tmp) == [])
    lr.release_lock(tmp, tok)
    check("k3 release xong khong con khoa", not os.path.exists(lock))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# (k4) Gac co mtime TUONG LAI (dong ho lech / NTP nhay) -> tuoi am, khong bao gio "cu" cho toi khi
# dong ho duoi kip. Khong duoc nem; ghi nhan thoi gian bi chan.
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
try:
    lock = stale_lock(tmp)
    g = guard_at(lock, -86400)
    try:
        tok, err = lr.acquire_lock(tmp), None
    except Exception as e:  # noqa: BLE001
        tok, err = None, repr(e)
    check("k4 gac mtime tuong lai: khong nem (%s)" % err, err is None)
    if tok is None:
        note("k4 gac mtime +1 ngay chan chiem khoa ~1 ngay + 10 phut (giong khoa mtime tuong lai co tu truoc)")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# (k5) Gac la THU MUC (ai do mkdir nham) -> khong nem, nhuong; khong xoa thu muc do
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
try:
    lock = stale_lock(tmp)
    gd = lock + lr.GUARD_SUFFIX
    os.mkdir(gd)
    old = time.time() - lr.GUARD_STALE_SECS - 60
    os.utime(gd, (old, old))
    try:
        tok, err = lr.acquire_lock(tmp), None
    except Exception as e:  # noqa: BLE001
        tok, err = None, repr(e)
    check("k5 gac la thu muc cu: khong nem (%s)" % err, err is None)
    check("k5 gac la thu muc: nhuong (tok=%s)" % tok, tok is None)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# (k6) Gac bien mat giua O_EXCL va getmtime ca hai lan (ben khac vua tra) -> tra None, khong nem
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
_real_open = os.open
try:
    lock = stale_lock(tmp)
    gpath = lock + lr.GUARD_SUFFIX

    def busy_open(p, flags, *a, **kw):
        if os.path.abspath(p) == os.path.abspath(gpath):
            raise FileExistsError(p)  # gac "vua co" roi bien mat -> getmtime FileNotFoundError
        return _real_open(p, flags, *a, **kw)

    os.open = busy_open
    try:
        tok, err = lr.acquire_lock(tmp), None
    except Exception as e:  # noqa: BLE001
        tok, err = None, repr(e)
    os.open = _real_open
    check("k6 gac chap chon: khong nem, nhuong (tok=%s err=%s)" % (tok, err), err is None and tok is None)
    check("k6 khoa mo coi con nguyen", open(lock).read().startswith("pid=1 "))
finally:
    os.open = _real_open
    shutil.rmtree(tmp, ignore_errors=True)

# (k7) Loi bat ngo trong luc giu gac (tao khoa moi nem) -> gac van duoc tra (finally), khong ket vinh vien
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
_real_create = lr._create_lock
try:
    lock = stale_lock(tmp)
    n = {"c": 0}

    def boom_create(p):
        n["c"] += 1
        if n["c"] >= 2:
            raise OSError(28, "No space left on device")
        return _real_create(p)

    lr._create_lock = boom_create
    try:
        lr.acquire_lock(tmp)
        err = None
    except OSError as e:
        err = e
    lr._create_lock = _real_create
    check("k7 loi giua chung duoc nem ra (%r)" % err, err is not None)
    check("k7 gac da tra du loi (%s)" % leftovers(tmp), not os.path.exists(lock + lr.GUARD_SUFFIX))
finally:
    lr._create_lock = _real_create
    shutil.rmtree(tmp, ignore_errors=True)

# (k8) release_lock khi khoa da bi chiem: khong go khoa cua ben kia, khong tao gac; khoa mat han -> khong nem
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
try:
    lock = os.path.join(tmp, lr.LOCK_NAME)
    tok_a = lr.acquire_lock(tmp)
    old = time.time() - lr.LOCK_STALE_SECS - 60
    os.utime(lock, (old, old))  # A "treo" qua 6 gio khong touch -> B chiem
    tok_b = lr.acquire_lock(tmp)
    check("k8 B chiem khoa mo coi cua A", bool(tok_b) and tok_b != tok_a and lr.lock_is_mine(tmp, tok_b))
    lr.release_lock(tmp, tok_a)
    check("k8 A release khong go khoa cua B", lr.lock_is_mine(tmp, tok_b))
    check("k8 khong gac/.stale sot (%s)" % leftovers(tmp), leftovers(tmp) == [])
    lr.release_lock(tmp, tok_b)
    try:
        lr.release_lock(tmp, tok_b)
        lr.release_lock(tmp, None)
        err = None
    except Exception as e:  # noqa: BLE001
        err = repr(e)
    check("k8 release lan hai / token None khong nem (%s)" % err, err is None)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# (k9) Hai ben cung thay gac CU va cung xoa (khe dua da ghi trong docstring _take_guard):
# A giu gac moi va dang chiem; B (da doc mtime gac cu) xoa gac cua A, tao gac rieng, chiem truoc.
# Chi A, B: phep kiem lai sau rename van giu dung 1 ben. Them D chen trong khe A rename -> ghi nhan.
for with_d in (False, True):
    tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
    _real_rename, _real_gm = os.rename, os.path.getmtime
    try:
        lock = stale_lock(tmp)
        gpath = guard_at(lock, lr.GUARD_STALE_SECS + 60)
        old_g = _real_gm(gpath)
        st = {"armed": True, "b": None, "d": None, "b_in": False}

        def gm(p):
            if st["b_in"] and os.path.abspath(p) == os.path.abspath(gpath):
                return old_g  # B doc mtime cua gac cu (truoc khi A thay gac moi)
            return _real_gm(p)

        def rn(src, dst, *a, **kw):
            if st["armed"] and os.path.abspath(src) == os.path.abspath(lock):
                st["armed"] = False
                st["b_in"] = True
                st["b"] = lr.acquire_lock(tmp)  # B chay tron trong khi A giu gac, ngay truoc rename cua A
                st["b_in"] = False
                _real_rename(src, dst, *a, **kw)  # A rename (lay mat khoa moi cua B)
                if with_d:
                    st["d"] = lr.acquire_lock(tmp)
                return None
            return _real_rename(src, dst, *a, **kw)

        os.rename, os.path.getmtime = rn, gm
        a_tok = lr.acquire_lock(tmp)
        os.rename, os.path.getmtime = _real_rename, _real_gm
        holders = {k: v for k, v in (("A", a_tok), ("B", st["b"]), ("D", st["d"])) if v}
        real = [k for k, v in holders.items() if lr.lock_is_mine(tmp, v)]
        if not with_d:
            check("k9 gac cu bi hai ben cung xoa (A,B): toi da 1 ben giu token (%s)" % sorted(holders),
                  len(holders) <= 1 and set(real) == set(holders))
        else:
            if len(holders) > 1:
                note("k9 gac cu bi hai ben cung xoa + ben thu ba chen: %s cung giu token, khoa tren dia cua %s "
                     "(khe dua da chap nhan trong _take_guard; can ca tien trinh chet trong khe vai ms)"
                     % (sorted(holders), real))
            else:
                check("k9 (A,B,D) toi da 1 ben", True)
    finally:
        os.rename, os.path.getmtime = _real_rename, _real_gm
        shutil.rmtree(tmp, ignore_errors=True)

# (k10) 16 luong cung chiem mot khoa mo coi trong cung tien trinh (mo phong nhieu may cham) -> dung 1
tmp = tempfile.mkdtemp(prefix="sun_test_b03sb_")
try:
    lock = stale_lock(tmp)
    go = threading.Event()
    toks = []

    def worker():
        go.wait()
        t = lr.acquire_lock(tmp)
        if t:
            toks.append(t)

    ths = [threading.Thread(target=worker) for _ in range(16)]
    for t in ths:
        t.start()
    go.set()
    for t in ths:
        t.join()
    check("k10 16 luong chiem khoa mo coi -> dung 1 ben (%d)" % len(toks), len(toks) == 1)
    check("k10 khong gac/.stale sot (%s)" % leftovers(tmp), leftovers(tmp) == [])
finally:
    shutil.rmtree(tmp, ignore_errors=True)


# ============================================================================ RUN_ALL
t = tempfile.mkdtemp(prefix="sun_run_all_b03sb_")
try:
    def fake(name, body):
        p = os.path.join(t, name + ".py")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# -*- coding: utf-8 -*-\nimport os, sys, time\n" + body + "\n")
        return [p]

    def quiet_run(*a, **kw):
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            r = ra._run(*a, **kw)
        return r, buf.getvalue()

    # (r1) Eval that: run_eval in "SAI  A07 ..." cho ca sai nhung ma thoat 0 (min-score mac dinh 0)
    ev = fake("ev", 'print("OK   A01 cau hoi 1.2s")\nprint("SAI  A07 cau hoi 2.0s\\n      - lech so")\n'
                    'print("\\nDIEM: 19/20 = 95.0% \\u00b7 token: 1")')
    r, _ = quiet_run("ev", ev, t, [], timeout=10)
    check("r1 eval 19/20 ma 0 -> HONG (%s)" % r, not r["ok"])
    if r["score"] != "19/20":
        note("r1 cot diem eval hien %r thay vi 19/20 (mat so a/b trong bang)" % r["score"])

    # (r2) "SAI " tren stderr, stdout khong xuong dong cuoi -> van phai bat
    se = fake("se", 'sys.stdout.write("DAT — 0 loi")\nsys.stdout.flush()\nsys.stderr.write("SAI  tren stderr\\n")')
    r, _ = quiet_run("se", se, t, [], timeout=10)
    check("r2 'SAI ' dau dong stderr, stdout thieu '\\n' cuoi -> HONG (%s)" % r, not r["ok"])

    # (r3) Cac bien the khong phai dong SAI: "SAI" dung mot minh, "SAIGON", "  SAI" -> khong tinh
    vr = fake("vr", 'print("SAIGON 1")\nprint("xSAI y")\nprint("\\tSAI z")\nprint("DAT — 0 loi")')
    r, _ = quiet_run("vr", vr, t, [], timeout=10)
    check("r3 SAIGON / xSAI / tab SAI khong bi bat nham (%s)" % r, r["ok"] and r["score"] == "0 lỗi")

    # (r4) CRLF: "SAI " sau \r\n van la dau dong
    cr = fake("cr", 'sys.stdout.buffer.write(b"ok\\r\\nSAI  crlf\\r\\nDAT \\xe2\\x80\\x94 0 loi\\r\\n")')
    r, _ = quiet_run("cr", cr, t, [], timeout=10)
    check("r4 dong 'SAI ' ket thuc CRLF -> HONG (%s)" % r, not r["ok"])

    # (r5) O dia day khi ghi log: stdout/stderr cua bo tro vao /dev/full -> bo khong the "DAT"
    if os.path.exists("/dev/full"):
        real_mkdtemp = ra.tempfile.mkdtemp

        def full_mkdtemp(*a, **kw):
            d = real_mkdtemp(*a, **kw)
            os.symlink("/dev/full", os.path.join(d, "stdout.txt"))
            os.symlink("/dev/full", os.path.join(d, "stderr.txt"))
            return d

        ok_py = fake("okfull", 'print("DAT — 0 loi")')
        ra.tempfile.mkdtemp = full_mkdtemp
        try:
            r, _ = quiet_run("full", ok_py, t, [], timeout=10)
            err = None
        except Exception as e:  # noqa: BLE001
            r, err = None, repr(e)
        finally:
            ra.tempfile.mkdtemp = real_mkdtemp
        check("r5 log ghi vao dia day -> HONG, khong nem (%s %s)" % (r, err), err is None and r and not r["ok"])
        check("r5 /dev/full van con (rmtree khong theo symlink)", os.path.exists("/dev/full"))

    # (r6) mkdtemp loi (/tmp day hoac khong ghi duoc) -> bo ghi HONG, khong nem ra khoi run_unit (mat bang)
    real_mkdtemp = ra.tempfile.mkdtemp

    def no_space(*a, **kw):
        raise OSError(28, "No space left on device")

    ok_py = fake("ok6", 'print("DAT — 0 loi")')
    ra.tempfile.mkdtemp = no_space
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            res = ra.run_unit([("ok6", ok_py, "")], None, {"": 10}, grace=2, cwd=t)
        err = None
    except BaseException as e:  # noqa: BLE001
        res, err = None, repr(e)
    finally:
        ra.tempfile.mkdtemp = real_mkdtemp
    check("r6 /tmp day (mkdtemp loi) -> run_unit van tra bang, bo HONG (res=%s err=%s)" % (res, err),
          err is None and res and not res[0]["ok"])
finally:
    shutil.rmtree(t, ignore_errors=True)

print("%s — %d loi" % ("DAT" if fails == 0 else "CO LOI", fails))
sys.exit(1 if fails else 0)
