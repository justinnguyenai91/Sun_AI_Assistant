# -*- coding: utf-8 -*-
"""BAI 56 vong 4 — may quet 'chuoi cau nguoi dung doc' nam NGOAI khung_tra_loi.py (dung chung cho test va cho script sinh danh sach).

Dem theo (file, ham) cac ung vien:
  A. hang chuoi co dau tieng Viet, >= 12 ky tu (nhu vong 3)
  B. manh hang trong f-string (JoinedStr) co dau tieng Viet (>= 3 chu cai) hoac >= 4 tu
  C. chuoi noi bang '+' (cac manh ghep thanh mot cau): ghep lai roi xet nhu A / D
  D. hang chuoi KHONG dau hoac tieng Anh/Latin dai >= 5 tu (dang cau)
Khong dem: docstring; doi so cua logger.* / print / warnings.warn / add_argument; khoa dict, chi so subscript, toan hang so sanh,
  doi so dau cua .get(...) (dang khoa ky thuat) — ap dung cho B/C/D, con A giu y vong 3 (khoa tieng Viet nam trong loai KEY);
  chuoi trung ma/khoa duoc KHAI BAO o noi khai ma (khoa cua khung_tra_loi._CAU, chi_so.SO) va chuoi giong het gia tri catalog.
"""
import ast
import re

DAU_VI = re.compile("[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
_TU = re.compile(r"[^\W\d_]{2,}")
_SQL = re.compile(r"\b(SELECT|FROM|WHERE|INSERT INTO|UPDATE|CREATE TABLE|ORDER BY|GROUP BY|LEFT JOIN|ALTER TABLE)\b")
_LOGGER = {"debug", "info", "warning", "warn", "error", "exception", "critical", "log", "print", "add_argument", "ArgumentParser",
           "add_parser", "echo"}


def khoa_khai_bao() -> set:
    """Khoa ky thuat lay tu NOI KHAI BAO ma: ma cua khung_tra_loi._CAU, khoa chi_so.SO, toan bo gia tri catalog."""
    from app.ai import khung_tra_loi as ktl
    kq = set(ktl._CAU.keys())
    for bo in ktl._CAU.values():
        kq.update(bo)
    try:
        from app.ai import chi_so
        kq.update(k for k in chi_so.SO if isinstance(k, str))
    except Exception:
        pass
    return kq


def _ten_goi(call: ast.Call) -> str:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return ""


def _la_cau_khong_dau(text: str, tu_toi_thieu: int) -> bool:
    if _SQL.search(text) or "\\" in text or "(?" in text or "://" in text:
        return False
    tu = _TU.findall(text)
    if len(tu) < tu_toi_thieu:
        return False
    # phai giong cau: co khoang trang va phan lon la chu thuong
    return " " in text.strip() and sum(1 for t in tu if t.islower()) >= max(2, len(tu) // 2)


def quet(nguon: str, ten: str, khoa: set = None) -> dict:
    khoa = khoa or set()
    t = ast.parse(nguon)
    cha = {}
    for n in ast.walk(t):
        for c in ast.iter_child_nodes(n):
            cha[c] = n
    doc = set()
    for n in ast.walk(t):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            b = n.body
            if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant):
                doc.add(id(b[0].value))

    # chu thich kieu (annotation) dang chuoi khong phai cau
    for n in ast.walk(t):
        gan = []
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            gan.append(n.returns)
        elif isinstance(n, ast.arg):
            gan.append(n.annotation)
        elif isinstance(n, ast.AnnAssign):
            gan.append(n.annotation)
        for g in gan:
            if g is not None:
                for m in ast.walk(g):
                    doc.add(id(m))

    def ham_cua(n):
        q = n
        while q in cha:
            q = cha[q]
            if isinstance(q, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return q.name
        return "<module>"

    def trong_log(n) -> bool:
        q = n
        while q in cha:
            p = cha[q]
            if isinstance(p, ast.Call) and q is not p.func and _ten_goi(p) in _LOGGER:
                return True
            if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                return False
            q = p
        return False

    def vi_tri_khoa(n) -> bool:
        p = cha.get(n)
        if isinstance(p, ast.Dict) and any(k is n for k in p.keys):
            return True
        if isinstance(p, ast.Subscript) and p.slice is n:
            return True
        if isinstance(p, ast.Compare):
            return True
        if isinstance(p, ast.Call) and isinstance(p.func, ast.Attribute) and p.func.attr in ("get", "pop", "setdefault") \
                and p.args and p.args[0] is n:
            return True
        return False

    def van_ban_chuoi(n):
        """Tra ve text neu n la chuoi/f-string/chuoi noi '+', nguoc lai None."""
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value, "C"
        if isinstance(n, ast.JoinedStr):
            return " ".join(v.value for v in n.values if isinstance(v, ast.Constant) and isinstance(v.value, str)), "J"
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            a, b = van_ban_chuoi(n.left), van_ban_chuoi(n.right)
            if (a or b) and (a or (None, ""))[0] is not None and (b or (None, ""))[0] is not None:
                return (a[0] + b[0]), "B"
            if a and b is None and isinstance(n.right, (ast.Name, ast.Call, ast.Attribute, ast.Subscript)):
                return a[0], "B"
            if b and a is None and isinstance(n.left, (ast.Name, ast.Call, ast.Attribute, ast.Subscript)):
                return b[0], "B"
        return None

    kq: dict = {}
    da_xet = set()

    def them(n):
        f = ham_cua(n)
        kq[(ten, f)] = kq.get((ten, f), 0) + 1

    def ung_vien(n, text, loai) -> bool:
        s = text.strip()
        if loai == "C" and len(s) >= 12 and DAU_VI.search(s):
            return True  # A: giu y vong 3, ke ca khoa tieng Viet
        if trong_log(n) or vi_tri_khoa(n):
            return False
        if s in khoa:
            return False
        if loai == "J":
            if DAU_VI.search(s) and len(re.findall(r"[^\W\d_]", s)) >= 3:
                return True
            return _la_cau_khong_dau(s, 4)
        if loai == "B":
            if DAU_VI.search(s) and len(re.findall(r"[^\W\d_]", s)) >= 3:
                return True
            return _la_cau_khong_dau(s, 4)
        return _la_cau_khong_dau(s, 5)

    # duyet tu goc de xu ly BinOp/JoinedStr truoc con cua chung
    def di(n):
        if id(n) in doc:
            return
        v = van_ban_chuoi(n)
        if v is not None and not (isinstance(n, ast.Constant) and False):
            text, loai = v
            if ung_vien(n, text, loai):
                them(n)
            # khong xuong con cua JoinedStr / BinOp chuoi (da xet gop), nhung van xet bieu thuc ben trong f-string
            if isinstance(n, ast.JoinedStr):
                for x in n.values:
                    if isinstance(x, ast.FormattedValue):
                        di(x.value)
                return
            if isinstance(n, ast.BinOp):
                for x in (n.left, n.right):
                    if not (isinstance(x, ast.Constant) or isinstance(x, ast.JoinedStr)
                            or (isinstance(x, ast.BinOp) and van_ban_chuoi(x) is not None)):
                        di(x)
                return
            return
        for c in ast.iter_child_nodes(n):
            di(c)

    di(t)
    return kq
