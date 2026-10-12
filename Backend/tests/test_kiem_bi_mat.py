"""Tools/kiem_bi_mat.py: quét bí mật trước khi push (chủ SP 12/10/2026). 0 mạng, repo git tạm trong mkdtemp.

Giá trị giả ghép bằng nối chuỗi để chính file này không bị máy quét bắt.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time

GOC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location("kiem_bi_mat", os.path.join(GOC, "Tools", "kiem_bi_mat.py"))
kbm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(kbm)

total = 0
fails = 0


def check(ten, ok, chi_tiet=""):
    global total, fails
    total += 1
    if not ok:
        fails += 1
        print("SAI  %s %s" % (ten, chi_tiet))


GROQ = "gsk" + "_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3"
JWT = "ey" + "JhbGciOiJIUzI1NiJ9" + ".ey" + "JzdWIiOiIxMjM0NTY3ODkwIn0" + ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
GOOGLE = "AI" + "za" + "SyA1234567890abcdefghijklmnopqrstu"
ANT = "sk-" + "ant-" + "api03-abcdefghijklmnopqrstuvwxyz"
GH = "gh" + "p_" + "abcdefghijklmnopqrstuvwxyz0123456789"
PK = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"


def loai(dong):
    return [t for t, _ in kbm.quet_dong(dong, set())]


def main():
    # 1) từng mẫu bắt được
    check("groq", loai("key = '%s'" % GROQ) == ["groq"], loai("x" + GROQ))
    check("jwt", "jwt" in loai("Authorization: Bearer " + JWT))
    check("google", loai(GOOGLE) == ["google"])
    check("anthropic", loai(ANT) == ["anthropic"])
    check("github", loai(GH) == ["github"])
    check("private key", loai(PK) == ["private_key"])
    check("password = 'chuỗi cố định'", "password" in loai("DB_PASSWORD = 'Xk9#pq77'"))
    check("PASSWORD= trong .env", "password_env" in loai("POSTGRES_PASSWORD=Xk9pq77zz"))
    # 2) không bắt nhầm
    check("password giả 'changeme'", loai("password = 'changeme'") == [])
    check("password từ biến môi trường", loai("PASSWORD=${PG_PASS}") == [] and loai("password = os.environ['P']") == [])
    check("gsk_ ngắn không phải khoá", loai("gsk_abc") == [])
    check("eyJ một đoạn không phải JWT", loai("eyJhbGciOiJIUzI1NiJ9") == [])
    check("dòng thường", loai("SELECT sum(qty) FROM core.facts_daily_output") == [])
    # 3) allowlist theo sha256
    import hashlib
    h = hashlib.sha256(JWT.encode()).hexdigest()
    check("JWT fixture trong allow bị bỏ qua", kbm.quet_dong("t = '%s'" % JWT, {h}) == [])
    check("JWT khác vẫn bị bắt khi allow có hash khác", kbm.quet_dong(JWT, {"0" * 64}) != [])
    # 4) che giá trị
    check("che chỉ giữ 4 ký tự", kbm.che(GROQ).startswith(GROQ[:4]) and GROQ[4:10] not in kbm.che(GROQ))
    # 5) tên file cấm
    ten = "COMMIT abc\nM\tBackend/.env.docker\nA\tBackend/.env.example\nA\tapp/config/groq_keys.txt\nD\tFrontend/.env\nA\tx.py\n"
    fc = kbm.quet_ten_file(ten)
    check("file cấm: .env.docker + groq_keys, không .env.example, không file bị xoá",
          fc == [("abc", "Backend/.env.docker"), ("abc", "app/config/groq_keys.txt")], fc)
    # 6) patch: chỉ dòng thêm
    patch = "COMMIT c1\n+++ b/a.py\n-old = '%s'\n+new = 1\n COMMIT x\n" % GROQ
    check("dòng bị xoá không tính", kbm.quet_patch(patch, set()) == [])
    patch2 = "COMMIT c2\n+++ b/a.py\n+k = '%s'\n" % GROQ
    check("dòng thêm có commit + file", [(c, f, t) for c, f, t, _ in kbm.quet_patch(patch2, set())] == [("c2", "a.py", "groq")])
    # 7) ReDoS
    for s in ("gsk_" + "a" * 50000, "eyJ" + "a" * 50000 + ".", "password = '" + "a" * 50000, "A" * 50000 + "PASSWORD="):
        t0 = time.time()
        kbm.quet_dong(s, set())
        check("ReDoS %r…" % s[:12], time.time() - t0 < 1.0, "%.2fs" % (time.time() - t0))
    # 8) đầu cuối trên repo git tạm
    d = tempfile.mkdtemp(prefix="kbm_")
    try:
        g = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, check=True)
        g("init", "-q")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        open(os.path.join(d, "a.py"), "w").write("x = 1\n")
        g("add", "a.py")
        g("commit", "-qm", "goc")
        goc = g("rev-parse", "HEAD").stdout.strip()
        open(os.path.join(d, "b.py"), "w").write("y = 2\n")
        g("add", "b.py")
        g("commit", "-qm", "sach")
        script = os.path.join(GOC, "Tools", "kiem_bi_mat.py")
        r = subprocess.run([sys.executable, script, goc + "..HEAD", "--repo", d], capture_output=True, text=True)
        check("repo sạch → mã 0", r.returncode == 0 and "SACH" in r.stdout, r.stdout + r.stderr)
        open(os.path.join(d, "c.py"), "w").write("K = '%s'\n" % GROQ)
        g("add", "c.py")
        g("commit", "-qm", "lo")
        r = subprocess.run([sys.executable, script, goc + "..HEAD", "--repo", d], capture_output=True, text=True)
        check("có khoá → mã 1", r.returncode == 1 and "KHONG PUSH" in r.stdout, r.stdout)
        check("không in nguyên khoá", GROQ not in r.stdout and GROQ[6:20] not in r.stdout)
        g("reset", "-q", "--hard", "HEAD~1")
        open(os.path.join(d, ".env"), "w").write("A=1\n")
        g("add", "-f", ".env")
        g("commit", "-qm", "env")
        r = subprocess.run([sys.executable, script, goc + "..HEAD", "--repo", d], capture_output=True, text=True)
        check("commit có .env → mã 1", r.returncode == 1 and "FILE CAM" in r.stdout, r.stdout)
        r = subprocess.run([sys.executable, script, "khong..co", "--repo", d], capture_output=True, text=True)
        check("khoảng sai → mã 2", r.returncode == 2, r.stdout)
    finally:
        shutil.rmtree(d, ignore_errors=True)

    print("%d/%d ca dung" % (total - fails, total))
    print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
