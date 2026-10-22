# -*- coding: utf-8 -*-
"""B93d — quet cau hinh: moi lenh logger.* trong cac module MES khong dua chuoi THO cua MES vao log.

Chuoi tho = URL (base URL / env / URL dung ra — co the mang ?access_token=), params / payload / headers, tra loi MES
(resp / r, .text, .json()), va exception (str(e) cua loi MES / httpx mang URL, than). Phan tich "nhiem" tinh trong
tung ham: bien gan tu nguon tho (hoac tu bien nhiem) cung nhiem. Doi so log chi duoc dung bien nhiem qua MOT cua:
mes_gateway.log_an_toan(...) (url / than / ten khoa tham so), type(x).__name__, len(...), sorted(...) (ten khoa),
x.status_code. Khong dung regex, khong che chuoi: chi kiem MA NGUON dung cua an toan.

Dung: vi_pham(duong_dan_file) -> [(dong, mo_ta)]. Chay truc tiep: in vi pham cua MODULES.
"""
import ast
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
MODULES = ["app/adapters/mes_gateway.py", "app/adapters/mes_api_adapter.py", "app/adapters/wh_service.py",
           "app/adapters/oee_service.py", "app/adapters/supply_service.py", "app/adapters/dem_serial_service.py",
           "app/adapters/hoi_sau_service.py", "app/adapters/truy_vet_service.py", "app/adapters/tra_kho_service.py"]

LEVELS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
# Ten tham so ham mang chuoi tho cua MES
THAM_SO_THO = {"url", "base_url", "params", "payload", "headers", "resp", "json_body", "body", "response"}
# Goi ham tra chuoi / doi tuong tho (ten cuoi cua ham)
GOI_THO = {"getenv", "request", "get", "post", "_resolve_base_url", "_url", "_build_endpoint_url",
           "_build_po_search_url", "json", "loads", "doc_json", "_headers"}
# Thuoc tinh tho
THUOC_TINH_THO = {"_factory_base_urls", "_base_urls", "base_url", "environ", "text", "content", "url"}
# Cua an toan: ket qua cua cac ham nay khong nhiem du doi so nhiem
# dw_reader._scrub: chuoi loi KHO (sun_dw, khong phai MES) da co hop dong che rieng (B54s2) — khong thuoc pham vi nay.
CUA_AN_TOAN = {"log_an_toan", "len", "sorted", "bool", "isinstance", "type", "_scrub"}
# Ten bien luon coi la tho du gan tu dau (dict tham so / payload / header gui MES: gia tri co the la token)
TEN_THO = THAM_SO_THO | {"po_params", "po_url", "safe_headers", "q", "p", "json_body"}


def _ten_goi(call):
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


class _Ham:
    def __init__(self, fn):
        self.nhiem = set()
        a = fn.args
        for x in a.args + a.kwonlyargs + a.posonlyargs:
            if x.arg in THAM_SO_THO:
                self.nhiem.add(x.arg)
        self.fn = fn
        self.truc_tiep = False

    @classmethod
    def rong(cls):
        h = cls.__new__(cls)
        h.nhiem, h.fn, h.truc_tiep = set(), None, False
        return h

    def tho(self, x):
        """Bieu thuc x co mang chuoi tho (ngoai cua an toan) khong."""
        if isinstance(x, ast.Constant):
            return False
        if isinstance(x, ast.Call):
            ten = _ten_goi(x)
            if ten in CUA_AN_TOAN:
                return False
            if ten in GOI_THO:
                # dict.get(...) cua bien sach la sach; .get cua self._base_urls / env / resp la tho
                if ten == "get" and isinstance(x.func, ast.Attribute) and not self.tho(x.func.value) \
                        and not (isinstance(x.func.value, ast.Attribute) and x.func.value.attr in THUOC_TINH_THO):
                    return any(self.tho(a) for a in x.args)
                return True
            return any(self.tho(c) for c in [x.func] + x.args + [k.value for k in x.keywords])
        if isinstance(x, ast.Attribute):
            if x.attr == "__name__" and isinstance(x.value, ast.Call) and _ten_goi(x.value) == "type":
                return False
            if x.attr == "status_code":
                return False
            if x.attr in THUOC_TINH_THO:
                return True
            return self.tho(x.value)
        if isinstance(x, ast.Name):
            return x.id in self.nhiem or (self.truc_tiep and x.id in TEN_THO)
        if isinstance(x, ast.IfExp):  # dieu kien chi chon nhanh, gia tri la body / orelse
            return self.tho(x.body) or self.tho(x.orelse)
        if isinstance(x, ast.Compare) or (isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.Not)):
            return False  # ket qua la bool
        if isinstance(x, ast.JoinedStr):
            return any(self.tho(v.value) for v in x.values if isinstance(v, ast.FormattedValue))
        return any(self.tho(c) for c in ast.iter_child_nodes(x))

    def lan_truyen(self):
        doi = True
        while doi:
            doi = False
            for n in ast.walk(self.fn):
                dich, nguon = [], None
                if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and n.value is not None:
                    dich = n.targets if isinstance(n, ast.Assign) else [n.target]
                    nguon = n.value
                elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
                    dich, nguon = [n.target], n.iter
                elif isinstance(n, (ast.With, ast.AsyncWith)):
                    for it in n.items:
                        if it.optional_vars is not None and self.tho(it.context_expr):
                            for t in ast.walk(it.optional_vars):
                                if isinstance(t, ast.Name) and t.id not in self.nhiem:
                                    self.nhiem.add(t.id)
                                    doi = True
                    continue
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    if n.name not in self.nhiem:  # str(e) cua loi MES / httpx mang URL, than
                        self.nhiem.add(n.name)
                        doi = True
                    continue
                elif isinstance(n, ast.NamedExpr):
                    dich, nguon = [n.target], n.value
                if nguon is None or not self.tho(nguon):
                    continue
                for d in dich:
                    for t in ast.walk(d):
                        if isinstance(t, ast.Name) and t.id not in self.nhiem:
                            self.nhiem.add(t.id)
                            doi = True


def _con_truc_tiep(node):
    """Cac nut thuoc than ham `node`, KHONG di vao ham / lop long ben trong (ham long kiem rieng, ke thua nhiem)."""
    for c in ast.iter_child_nodes(node):
        yield c
        if not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            yield from _con_truc_tiep(c)


def _vi_tri_so(n):
    """Vi tri doi so ung voi %d / %i / %f / %x ... trong chuoi dinh dang hang (logging ep kieu so luc chay -> doi so
    chuoi se nem loi chu khong in ra) -> khong the mang token."""
    if not n.args or not isinstance(n.args[0], ast.Constant) or not isinstance(n.args[0].value, str):
        return set()
    fmt, out, i, k = n.args[0].value, set(), 0, 1
    while i < len(fmt):
        if fmt[i] == "%":
            j = i + 1
            if j < len(fmt) and fmt[j] == "%":
                i = j + 1
                continue
            while j < len(fmt) and fmt[j] in "-+ #0.123456789":
                j += 1
            if j < len(fmt):
                if fmt[j] in "diouxXeEfFgG":
                    out.add(k)
                k += 1
            i = j + 1
        else:
            i += 1
    return out


def _la_log(n):
    return (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in LEVELS
            and isinstance(n.func.value, ast.Name) and n.func.value.id == "logger")


def _kiem(node, h, out):
    for n in _con_truc_tiep(node):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            con = _Ham(n)
            con.nhiem |= h.nhiem  # bien dong (closure) nhiem van nhiem trong ham long
            con.lan_truyen()
            _kiem(n, con, out)
        elif isinstance(n, ast.ClassDef):
            _kiem(n, _Ham.rong(), out)
        elif _la_log(n):
            so = _vi_tri_so(n)
            h.truc_tiep = True  # dict tham so / payload / header: cam dua THANG vao log (lan truyen thi khong)
            xau = [ast.unparse(a)[:80] for i, a in enumerate(n.args) if i not in so and h.tho(a)]
            xau += ["%s=%s" % (k.arg, ast.unparse(k.value)[:60]) for k in n.keywords
                    if k.arg != "exc_info" and h.tho(k.value)]
            h.truc_tiep = False
            if xau:
                out.append((n.lineno, xau))


def vi_pham(path):
    cay = ast.parse(open(path, encoding="utf-8").read())
    out = []
    _kiem(cay, _Ham.rong(), out)
    return sorted(out)


if __name__ == "__main__":
    goc = sys.argv[1] if len(sys.argv) > 1 else BACKEND
    for m in MODULES:
        for dong, xau in vi_pham(os.path.join(goc, m)):
            print("%s:%d %s" % (m, dong, xau))
