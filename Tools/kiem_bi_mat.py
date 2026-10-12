#!/usr/bin/env python3
"""Quét bí mật trước khi push (chủ SP 12/10/2026).

Dùng: python3 Tools/kiem_bi_mat.py <khoảng git, vd origin/main..abc123> [--repo DIR]
Quét các dòng THÊM MỚI trong `git log -p <khoảng>` và tên file được thêm/sửa.
Mã thoát: 0 = sạch, 1 = có bí mật (KHÔNG push), 2 = lỗi gọi git.
Giá trị luôn bị che khi in (chỉ giữ 4 ký tự đầu).
"""
import hashlib
import os
import re
import subprocess
import sys

# Mẫu bí mật. Nhóm có giới hạn độ dài, không lồng (tránh ReDoS).
MAU = [
    ("groq", re.compile(r"gsk_[A-Za-z0-9]{20,200}")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{8,2000}\.eyJ[A-Za-z0-9_-]{8,4000}\.[A-Za-z0-9_-]{8,2000}")),
    ("google", re.compile(r"AIza[0-9A-Za-z_-]{30,40}")),
    ("anthropic", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,200}")),
    ("github", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,100}")),
    ("private_key", re.compile(r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----")),
    ("password", re.compile(
        r"""(?i)\b[a-z_]{0,40}(?:password|passwd|pwd)[a-z_]{0,20}\s{0,5}[:=]\s{0,5}["']([^"'\s]{4,200})["']""")),
    ("password_env", re.compile(r"""(?i)^[A-Z_]{0,40}PASSWORD[A-Z_]{0,20}=([^\s"'$]{4,200})\s*$""")),
]

# Giá trị password giả hay gặp trong test/ví dụ — không tính.
GIA = {"password", "changeme", "example", "xxxx", "xxxxxx", "secret", "test", "dummy", "your_password",
       "<password>", "***", "****", "******"}

# File cấm commit (dù nội dung gì).
FILE_CAM = re.compile(r"(^|/)(\.env(\.[^/]*)?|[^/]*groq_keys\.txt)$")
FILE_DUOC = re.compile(r"(^|/)\.env\.example$")

# sha256 các giá trị fixture test đã biết là giả (JWT mẫu…). Thêm từng dòng vào Tools/kiem_bi_mat.allow.
DUONG_ALLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kiem_bi_mat.allow")


def _doc_allow(duong=DUONG_ALLOW):
    try:
        with open(duong, encoding="utf-8") as f:
            return {l.split("#", 1)[0].strip() for l in f if l.split("#", 1)[0].strip()}
    except OSError:
        return set()


def che(v):
    return v[:4] + "…(" + str(len(v)) + " ký tự)"


def quet_dong(dong, allow):
    """Trả danh sách (loại, giá trị) tìm thấy trong một dòng."""
    ra = []
    for ten, mau in MAU:
        for m in mau.finditer(dong):
            v = m.group(1) if m.groups() else m.group(0)
            if ten.startswith("password") and (v.lower() in GIA or v.startswith(("${", "os.", "env"))):
                continue
            if hashlib.sha256(v.encode()).hexdigest() in allow:
                continue
            ra.append((ten, v))
    return ra


def quet_patch(text, allow=None):
    """Quét đầu ra `git log -p --format=COMMIT %h`. Trả list (commit, file, loại, giá trị)."""
    allow = _doc_allow() if allow is None else allow
    kq, commit, file = [], "?", "?"
    for dong in text.splitlines():
        if dong.startswith("COMMIT "):
            commit = dong[7:].strip()
        elif dong.startswith("+++ "):
            file = dong[6:] if dong.startswith("+++ b/") else dong[4:]
        elif dong.startswith("+") and not dong.startswith("+++"):
            for ten, v in quet_dong(dong[1:], allow):
                kq.append((commit, file, ten, v))
    return kq


def quet_ten_file(text):
    """Đầu ra `git log --name-status --format=COMMIT %h`: file .env*/groq_keys bị thêm/sửa."""
    kq, commit = [], "?"
    for dong in text.splitlines():
        if dong.startswith("COMMIT "):
            commit = dong[7:].strip()
            continue
        p = dong.split("\t")
        if len(p) >= 2 and p[0][:1] in "AMCR":
            f = p[-1]
            if FILE_CAM.search(f) and not FILE_DUOC.search(f):
                kq.append((commit, f))
    return kq


def _git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    khoang = argv[0]
    repo = argv[argv.index("--repo") + 1] if "--repo" in argv else "."
    try:
        patch = _git(repo, "log", "-p", "--no-color", "--no-ext-diff", "--format=COMMIT %h", khoang)
        ten = _git(repo, "log", "--no-color", "--name-status", "--format=COMMIT %h", khoang)
    except subprocess.CalledProcessError as e:
        print("LOI git:", (e.stderr or "").strip()[:300])
        return 2
    bm = quet_patch(patch)
    fc = quet_ten_file(ten)
    for c, f, t, v in bm:
        print(f"BI MAT {t:12s} commit {c} file {f}: {che(v)}")
    for c, f in fc:
        print(f"FILE CAM     commit {c}: {f}")
    if bm or fc:
        print(f"KHONG PUSH: {len(bm)} bí mật, {len(fc)} lần thêm/sửa file cấm trong {khoang}")
        return 1
    print(f"SACH: {khoang}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
