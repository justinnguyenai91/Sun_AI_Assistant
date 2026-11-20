"""BAI 54 v5c: QUET DONG loi khai bao nguoi hoi — BAO DAM CHINH cua "loi khai bao -> MOT ham chung".

Vi sao bo nay (khong phai them luat AST): luat tinh R1-R6 (test_bai54_v5) kiem CHU cua ma; cung mot hanh vi nuot loi
viet duoc bang vo so hinh (getattr / partial / bien / lambda / dict / to_thread / suppress / gather / finally /
isinstance->return...) nen luat chu khong bao gio du (tester v5b: 24 hinh lot). Bo nay do HANH VI tai CHINH diem doc:

  Boc  than cua CHINH doi tuong ham auth_plan.token_nguoi_hoi (doi __code__, khong doi thuoc tinh module) -> MOI tham
       chieu (from-import, getattr, partial, bien, dict, closure, to_thread) deu qua moc. Khong co danh sach tay.
  Dem  hai so: (a) lan doc qua moc (+ vi tri goi trong app/, chi de bao do phu); (b) lan doc THO _NGUOI_HOI.get() qua
       proxy ContextVar. Moi lan doc tho phai thuoc mot ham doc da biet (tap ham doc lay TU DONG theo co_names trong
       auth_plan). DO khi: doc tho ngoai ham doc / ham doc moi chua phan loai / lan doc k khong duoc tiem / vi tri doc
       thay o luot nen chua duoc tiem.
  Tiem moi cau x moi k x {ChuaKhai, Tron, TokenHong co token, TokenHong che do dich vu}: ham chung
       app._tra_loi_loi_khai_bao duoc goi DUNG MOT LAN voi CHINH doi tuong loi da tiem; phan hoi no_permission /
       mes_unauthorized (200, cau khong rong) hoac 500 internal_error co request_id. Khong 500 tran, khong nuot, khong rong.
  Duong /analyze that (TestClient, MES gia ghi header), TMS + DJVN, vi/en/ko, kho tat + kho bat.
  Nen  token A -> moi luot MES mang A; khai hong that -> 0 luot MES (bat moi duong dung header khong qua khai bao).
  P    tham so token khong thang khai bao: authorization + _headers cua moi service co _headers (tim tu dong).
  M    dot bien (BAI54QD_DOT=1, chay sau commit, ban chep mkdtemp): moi hinh nuot gian tiep phai DO o bo nay.

Chia cau cho BAI54QD_SONG_SONG tien trinh con (mac dinh 4), moi tien trinh mot TestClient rieng.
Chay: cd Backend && ../.venv/bin/python tests/test_bai54_quet_dong.py
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.dirname(_os_ga.path.abspath(__file__))))
from _goi_analyze import goi_analyze  # noqa: E402
from app.dw import gio_vn  # noqa: E402
# E624: pin the VN clock to a fixed daytime hour so night runs (01:30-05:00 VN)
# take the same code paths as daytime runs (read-site count differs otherwise).
_REAL_BAY_GIO_B54 = gio_vn.bay_gio
_REAL_HOM_NAY_B54 = gio_vn.hom_nay
_FIXED_NOW_B54 = _REAL_BAY_GIO_B54().replace(hour=10, minute=0, second=0, microsecond=0)
_FIXED_DAY_B54 = _FIXED_NOW_B54.date()
gio_vn.bay_gio = lambda now=None: _FIXED_NOW_B54 if now is None else _REAL_BAY_GIO_B54(now)
gio_vn.hom_nay = lambda now=None: _FIXED_DAY_B54 if now is None else _REAL_HOM_NAY_B54(now)
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
CAY = os.environ.get("BAI54QD_CAY") or BACKEND
VIEC = os.environ.get("BAI54QD_VIEC")  # "i/n" -> tien trinh con thu i

# (cau, locale, nha may, kho bat): phu OEE / san luong (ghep OEE) / nhap kho / ton / loi / may / can doi vat tu, ca
# hai nha may, ba ngon ngu, them nhom doc kho bat (supply _dw_checked + token_ok chay song song).
JOBS = [
    ("OEE theo line TMS hôm qua", "vi", "TMS", False),
    ("sản lượng theo line TMS hôm qua", "vi", "TMS", False),
    ("nhập kho hôm qua", "vi", "TMS", False),
    # E809 (GS E555/E312-A1): the typed receipt question reaches wh_service
    # (JOB_PLANS carries pham_vi loai_nhap, mua -> PURCHASE), so /analyze
    # touches wh_service._headers@206. The bare question above still asks
    # back (wh_hoi_loai) and never reaches that read site; no MIEN_PHU entry.
    ("nhập kho mua hàng hôm qua", "vi", "TMS", False),
    ("tồn kho hiện tại", "vi", "TMS", False),
    ("lỗi tháng này theo line", "vi", "TMS", False),
    ("máy MC-01 hôm qua chạy thế nào", "vi", "TMS", False),
    ("cân đối vật tư tuần này", "vi", "TMS", False),
    ("OEE by line yesterday", "en", "DJVN", False),
    ("어제 OEE 라인별", "ko", "DJVN", False),
    ("inventory by line now", "en", "DJVN", False),
    ("goods receipt yesterday DJVN", "en", "DJVN", False),
    ("sản lượng theo line DJVN hôm qua", "vi", "DJVN", False),
    ("tồn kho tháng 9/2026", "vi", "TMS", True),
    ("inventory by line September 2026", "en", "DJVN", True),
    ("cân đối vật tư tháng 9/2026", "vi", "TMS", True),
    # v5d: duong cong cu doc kho / tra loi rieng tren /analyze (moi duong co ham doc khai bao rieng). opts: "ts" = bat bo
    # chon cong cu theo luat; "cong_cu" = bo dinh tuyen LLM gia chon cong cu do; "gia" = danh muc kho gia.
    ("vì sao lỗi line FC01 tháng 9/2026 tăng?", "vi", "TMS", True, {"ts": True}),                       # hoi_sau
    ("truy vết nhãn SP1", "vi", "TMS", True, {"ts": True}),                                             # truy_vet
    ("máy airleak test 1 từ lúc 19h04 đến 20h04 hôm qua có bao nhiêu số serial lên hệ thống", "vi", "TMS", True,
     {"ts": True, "gia": ["danh_muc"]}),                                                                # dem_serial
    ("Tháng 8/2026 mỗi ca quét bao nhiêu lượt?", "vi", "TMS", True,
     {"cong_cu": "tra_kho", "env": {"TRA_KHO_CHAT": "1"}}),                                             # tra_kho
    ("lịch sản xuất tuần này", "vi", "TMS", False),                                                     # views
    ("production schedule this week", "en", "DJVN", False),                                             # views
    ("tổng sản lượng G5095-A00-002 tháng 9/2026", "vi", "TMS", True, {"gia": ["danh_muc"]}),           # quyen nha may
    ("output of G5592-RA0-CW in September 2026", "en", "DJVN", True, {"gia": ["danh_muc"]}),          # quyen nha may
    # 3.2-R: intraday production output (production_intraday, flag HIEU_CAU_THOI_GIAN on, time_window from the
    # understand_time reply "thoi_gian"): scan path, and the shift calendar for het_ca
    ("Từ 6h sáng tới giờ TMS sản lượng bao nhiêu", "vi", "TMS", False,
     {"cong_cu": "san_luong",
      "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "Từ 6h sáng tới giờ", "ngay": {"vi_tri": "nay"},
                    "bat_dau": "gio", "gio_bat_dau_nguyen_van": "6h", "ket_thuc": "bay_gio"}}),     # production_intraday
    # (no "ca" word: the B70a shift guard runs before layer 4; the frame alone carries dau_ca -> het_ca)
    ("sản lượng TMS sáng nay tới hết giờ làm", "vi", "TMS", False,
     {"cong_cu": "san_luong",
      "thoi_gian": {"kieu": "trong_ngay", "nguyen_van": "sáng nay tới hết giờ làm", "ngay": {"vi_tri": "nay"},
                    "bat_dau": "dau_ca", "ket_thuc": "het_ca"}}),                                      # production_intraday
]

# Phan loai ham doc khai bao cua auth_plan (ham co ten _NGUOI_HOI trong ma; worker kiem tap tu dong == tap nay - ham doc
# moi chua phan loai -> DO): "tiem" = tra loi "ai hoi" cho luot MES (tiem loi o day); "khai" = khai / ha / chu dong
# dich vu; "chon_cau" = ham chung chon cau tra loi.
PHAN_LOAI = {"token_nguoi_hoi": "tiem", "gan_nguoi_hoi": "khai", "ha_nguoi_hoi": "khai", "dich_vu": "khai",
             "nguoi_hoi_gui_token": "chon_cau",
             # v7: authorization doc khai bao de ghi loi tron; kiem_luot_mes = chot khai bao o mes_gateway (co tham so: tiem o
             # token_nguoi_hoi ben trong); so loi luot o cua ra / cho anh xa loi khai bao = chon cau
             "authorization": "khai", "kiem_luot_mes": "khai", "loi_khai_bao_bi_nuot": "chon_cau",
             "da_tra_loi_khai_bao": "chon_cau",
             # B111: token_neu_co = "ai hoi" cho buoc khong goi MES (khong token -> None, con lai nhu token_nguoi_hoi);
             # kiem_doc_du_lieu_mes = chot doc last_result da luu (du lieu MES) -> ca hai la cau tra loi "ai hoi": tiem
             "token_neu_co": "tiem", "kiem_doc_du_lieu_mes": "tiem",
             # HF-B1: mark_token_rejected records MES's rejection of the asker's token on the declaration (khai);
             # token_rejected is read to pick the local 401 / sign-in answer (chon_cau)
             "mark_token_rejected": "khai", "token_rejected": "chon_cau"}
# Mien phu (vi tri doc khai bao trong app/ khong can quet dong cham toi): MOI dong phai co ly do VA khong nam tren
# /analyze. Hien rong: moi vi tri doc deu phai duoc /analyze cham toi va tiem.
MIEN_PHU = {
    # "file:ham" (moi loi goi doc trong ham) hoac "file:ham@dong": ly do. Chi dong KHONG nam tren /analyze.
    "app/app.py:mes_file": "B111: /files/mes (tai file MES theo X-Mes-Token) khong qua /analyze; header MES dung bang "
                           "auth_plan.authorization trong nguoi_hoi(token header) - khong token -> 401 can dang nhap, 0 "
                           "luot MES; da kiem dau-cuoi o test_b111_khong_token (muc /files/mes), test_b62c_het_han i, "
                           "test_b62_token_gia 7f/7g",
}


def _ten_doc_tu_auth_plan(cay):
    """{ten ham auth_plan: loai} cho moi ham DOC (tiem / chon_cau) va moi ham auth_plan goi toi chung (bao dong, AST):
    ten lay tu chinh auth_plan, khong viet tay - them ham boc moi trong auth_plan la tu vao tap."""
    import ast
    t = ast.parse(open(os.path.join(cay, "app", "adapters", "auth_plan.py"), encoding="utf-8").read())
    defs = {n.name: n for n in t.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def ten(n):
        return ({x.id for x in ast.walk(n) if isinstance(x, ast.Name)}
                | {x.attr for x in ast.walk(n) if isinstance(x, ast.Attribute)})
    out = {}
    for loai in ("tiem", "chon_cau"):
        r = {k for k, v in PHAN_LOAI.items() if v == loai}
        while True:
            moi = {k for k, d in defs.items() if k not in r and ten(d) & r}
            if not moi:
                break
            r |= moi
        for k in r:
            out.setdefault(k, loai)
    return out


# ======================================================================= A. luat CUA DOC (v6, danh sach TRANG ngu phap)
# Vi sao danh sach trang: v5d liet ke HINH chu cua lan doc (danh sach den) -> moi hinh moi (re-export, import *, ten
# trong bien, ten dung luc chay, module ngoai app/, getattr '_NGUOI_HOI') lot. Nay nguoc lai: gia tri auth_plan / ham
# doc / module Backend chi duoc xuat hien o vai dang cho phep; muon bien CHUOI thanh doi tuong (khong viet ten vao ma)
# phai qua mot cua phan chieu -> moi cua phan chieu da biet deu DO tru dong co ly do o day.
CUA_PHAN_CHIEU_OK = {
    # "file:ham:loai": ly do. Chi dong KHONG nam tren duong /analyze va khong cham auth_plan.
    "app/admin_api.py:_col:getattr": "admin_api: lay cot ORM LlmUsage theo ten cot sap xep (tham so admin), doi tuong la "
                                     "lop ORM, khong phai module; trang admin khong qua /analyze",
    "app/admin_api.py:_rcol:getattr": "admin_api: lay cot ORM RequestLog theo ten cot sap xep, nhu tren",
    "app/dw/build_core.py:_fact_base:globals": "build_core (job dem dung kho, khong qua /analyze): chon ham dung bang fact "
                                             "theo bang _FACT_BASE (tu dien hang trong cung file); module khong import "
                                             "auth_plan",
}
DUNDER_OK = {"__name__", "__qualname__", "__class__", "__init__", "__traceback__", "__doc__"}
# thuoc tinh mo duong toi khong gian ten / khung goi / ngu canh cua module khac
THUOC_TINH_CAM = {"__dict__", "__globals__", "__code__", "__builtins__", "__closure__", "__wrapped__", "__self__",
                  "__func__", "__getattribute__", "__getattr__", "__subclasses__", "__mro__", "__bases__",
                  "f_globals", "f_locals", "f_back", "f_builtins", "f_code", "tb_frame", "tb_next", "gi_frame",
                  "cr_frame", "ag_frame", "_getframe", "_current_frames", "modules", "get_stack", "copy_context",
                  "_context", "Context", "resolve_name", "import_module", "import_from_string",
                  "locate", "dictConfig", "fileConfig", "get_field", "attrgetter", "methodcaller", "get_objects",
                  "get_referrers", "currentframe", "current_task", "all_tasks", "_current_tasks", "settrace", "setprofile", "monitoring", "unsafe_load",
                  "UnsafeLoader", "FullLoader", "find_spec", "exec_module", "load_module"}
TEN_CAM = {"eval", "exec", "compile", "vars", "globals", "locals", "breakpoint", "__builtins__", "__import__",
           "getattr", "attrgetter", "methodcaller", "__loader__", "__spec__"}
MODULE_CAM = {"importlib", "inspect", "gc", "ctypes", "pickle", "_pickle", "cPickle", "marshal", "shelve", "copyreg",
              "dill", "cloudpickle", "pkgutil", "runpy", "zipimport", "builtins", "code", "codeop", "pydoc",
              "logging.config", "uvicorn.importer"}
BO_QUA_THU_MUC = {"tests", ".venv", "venv", "__pycache__", "node_modules", ".git", ".pytest_cache"}
AUTH = "app.adapters.auth_plan"


def luat_cua_doc(cay):  # noqa: C901 - mot luot AST tren toan Backend, tach nho chi lam roi
    """Quet TOAN Backend (tru tests/): -> (diem_doc {"file:ham@dong": loai}, vi_pham [chuoi], so_module).

    Gia tri xac dinh bang PHAN GIAI import tinh (theo chuoi re-export qua moi module Backend, ca import tuong doi):
      A  = module auth_plan; R(x) = thuoc tinh x cua auth_plan; M(m) = module Backend khac; O = con lai.
    Luat: A chi lam goc `A.<ten cong khai>`; R(ham doc) phai duoc GOI NGAY (moi loi goi = mot diem doc, khoa dong);
    R(ten khong cong khai, vd _NGUOI_HOI) -> DO; M chi lam goc Attribute; moi cua phan chieu -> DO (tru
    CUA_PHAN_CHIEU_OK); chuoi bang ten ham doc / _NGUOI_HOI / auth_plan / bi danh -> DO."""
    import ast
    ten_doc = _ten_doc_tu_auth_plan(cay)
    t_auth = ast.parse(open(os.path.join(cay, "app", "adapters", "auth_plan.py"), encoding="utf-8").read())
    cong_khai = set()
    for n in t_auth.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            cong_khai.add(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            for tg in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                cong_khai |= {x.id for x in ast.walk(tg) if isinstance(x, ast.Name)}
    cong_khai = {x for x in cong_khai if not x.startswith("_")}
    ten_cv = {c.args[0].value for c in ast.walk(t_auth) if isinstance(c, ast.Call) and getattr(c.func, "attr", "")
              == "ContextVar" and c.args and isinstance(c.args[0], ast.Constant)}

    # chi muc module Backend
    idx = {}
    for dp, dn, fs in os.walk(cay):
        dn[:] = sorted(d for d in dn if d not in BO_QUA_THU_MUC and not d.startswith("."))
        if os.path.relpath(dp, cay) == ".":
            dn[:] = [d for d in dn if d != "tests"]
        for f in sorted(fs):
            if f.endswith(".py"):
                rel = os.path.relpath(os.path.join(dp, f), cay).replace(os.sep, "/")
                m = rel[:-3].replace("/", ".")
                m = m[:-9] if m.endswith(".__init__") else ("" if m == "__init__" else m)
                idx[m] = rel
    goi = {m.rsplit(".", i)[0] for m in idx if m for i in range(1, m.count(".") + 1)} | set(idx)
    cay_ast = {m: ast.parse(open(os.path.join(cay, r), encoding="utf-8").read()) for m, r in idx.items()}
    vi_pham, diem = [], {}
    if AUTH not in idx:
        return {}, ["khong thay %s" % AUTH], len(idx)

    def la_goi(r):  # module la goi (__init__) thi goc tuong doi la chinh no
        return idx.get(r, "").endswith("__init__.py") or (r in goi and r not in idx)

    def nguon_tuong_doi(m, node):
        if not node.level:
            return node.module or ""
        goc = m if la_goi(m) else m.rpartition(".")[0]
        phan = goc.split(".") if goc else []
        phan = phan[:len(phan) - (node.level - 1)] if node.level > 1 else phan
        return ".".join(phan + ([node.module] if node.module else []))

    def nguyen_tu_mod(m):
        return {("A",)} if m == AUTH else {("M", m)} if m in goi else {("O",)}

    # rang buoc cap module (ca trong if/try/with cap module, khong vao def/class)
    rb = {}

    def gom_cap_module(m, body):
        for s in body:
            if isinstance(s, ast.Import):
                for a in s.names:
                    rb.setdefault(m, {}).setdefault(a.asname or a.name.split(".")[0], []).append(
                        ("imp", a.name if a.asname else a.name.split(".")[0]))
            elif isinstance(s, ast.ImportFrom):
                src = nguon_tuong_doi(m, s)
                for a in s.names:
                    if a.name != "*":
                        rb.setdefault(m, {}).setdefault(a.asname or a.name, []).append(("from", src, a.name))
            elif isinstance(s, (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.For, ast.While)):
                for k in ("body", "orelse", "finalbody"):
                    gom_cap_module(m, getattr(s, k, []) or [])
                for h in getattr(s, "handlers", []) or []:
                    gom_cap_module(m, h.body)
    for m, t in cay_ast.items():
        gom_cap_module(m, t.body)

    nho = {}

    def tu_module(src, ten, sau=0):
        if src == AUTH:
            return {("R", ten)}
        if sau > 30:
            return {("O",)}
        k = (src, ten)
        if k in nho:
            return nho[k]
        nho[k] = {("O",)}
        out = set()
        for sp in rb.get(src, {}).get(ten, []):
            out |= nguyen_tu_mod(sp[1]) if sp[0] == "imp" else tu_module(sp[1], sp[2], sau + 1)
        if (src + "." + ten) in goi:
            out |= nguyen_tu_mod(src + "." + ten)
        nho[k] = out or {("O",)}
        return nho[k]

    def gap_chuoi(n):
        if isinstance(n, ast.Constant):
            v = n.value
            if isinstance(v, bytes):
                v = v.decode("latin-1")
            return v if isinstance(v, str) else None
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            a, b = gap_chuoi(n.left), gap_chuoi(n.right)
            return a + b if a is not None and b is not None else None
        if isinstance(n, ast.JoinedStr) and all(isinstance(v, ast.Constant) for v in n.values):
            return "".join(str(v.value) for v in n.values)
        return None

    for m, t in sorted(cay_ast.items()):
        rel = idx[m]
        if m == AUTH:
            continue
        cha = {}
        for n in ast.walk(t):
            for c in ast.iter_child_nodes(n):
                cha[c] = n
        doc_str = set()
        for n in ast.walk(t):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body and \
                    isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                doc_str.add(id(n.body[0].value))

        def vp(n, ham, loai, msg):
            k = "%s:%s:%s" % (rel, ham, loai)
            if k not in CUA_PHAN_CHIEU_OK:
                vi_pham.append("%s:%d %s: %s" % (rel, getattr(n, "lineno", 0), ham, msg))

        def ev(n, env):
            if isinstance(n, ast.Name):
                v = env.get(n.id)
                if v is None and (n.id in ten_doc or n.id == "_NGUOI_HOI"):
                    return {("R", n.id)}  # ten tu do (khong import, khong gan) trung ten ham doc: coi la ham doc
                return (v or {("O",)}) | ({("R", n.id)} if n.id == "_NGUOI_HOI" else set())
            if isinstance(n, ast.Attribute) or _la_getattr_hang(n):
                goc, ten = (n.value, n.attr) if isinstance(n, ast.Attribute) else (n.args[0], n.args[1].value)
                out = set()
                for a in ev(goc, env):
                    out |= {("R", ten)} if a[0] == "A" else tu_module(a[1], ten) if a[0] == "M" else set()
                if ten in ten_doc or ten == "_NGUOI_HOI":
                    out.add(("R", ten))  # ten ham doc tren BAT KY doi tuong: van la mot lan goi cua doc
                return out or {("O",)}
            return {("O",)}

        def ten_cuc_bo(fn):
            """ten gan / tham so trong ham (khong vao ham long) -> che ten import cap ngoai."""
            out, imp = set(), {}
            a = fn.args
            for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg]:
                if x is not None:
                    out.add(x.arg)
            stack = list(fn.body) if not isinstance(fn, ast.Lambda) else [fn.body]
            while stack:
                x = stack.pop()
                if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    out.add(x.name)
                    stack.extend(x.decorator_list)
                    continue
                if isinstance(x, ast.Lambda):
                    continue
                if isinstance(x, ast.Name) and isinstance(x.ctx, (ast.Store, ast.Del)):
                    out.add(x.id)
                elif isinstance(x, ast.ExceptHandler) and x.name:
                    out.add(x.name)
                elif isinstance(x, ast.Import):
                    for al in x.names:
                        imp.setdefault(al.asname or al.name.split(".")[0], set()).update(
                            nguyen_tu_mod(al.name if al.asname else al.name.split(".")[0]))
                elif isinstance(x, ast.ImportFrom):
                    src = nguon_tuong_doi(m, x)
                    for al in x.names:
                        if al.name != "*":
                            imp.setdefault(al.asname or al.name, set()).update(tu_module(src, al.name))
                stack.extend(ast.iter_child_nodes(x))
            return out, imp

        env_mod = {}
        for ten, sps in rb.get(m, {}).items():
            s = set()
            for sp in sps:
                s |= nguyen_tu_mod(sp[1]) if sp[0] == "imp" else tu_module(sp[1], sp[2])
            env_mod[ten] = s
        bi_danh = {k for k, v in env_mod.items() if any(a[0] in ("A", "R") for a in v)}
        # chuoi bao ve: ten ham doc co dau gach (tu ghep rieng cua auth_plan; 'authorization' la ten header HTTP thuong
        # gap nen khong xet chuoi - getattr(.., 'authorization') van xet theo cau truc), ten ContextVar, bi danh
        chuoi_cam = {x for x in ten_doc if "_" in x} | {"_NGUOI_HOI", "auth_plan", AUTH} | ten_cv | bi_danh

        def kiem_import(n, ham):
            if isinstance(n, ast.Import):
                for al in n.names:
                    if al.name in MODULE_CAM or al.name.split(".")[0] in MODULE_CAM:
                        vp(n, ham, "import", "import module phan chieu %s" % al.name)
                return
            src = nguon_tuong_doi(m, n)
            for al in n.names:
                if al.name == "*":
                    vp(n, ham, "import", "import * tu %s" % src)
                    continue
                if src in MODULE_CAM or src.split(".")[0] in MODULE_CAM or ("%s.%s" % (src, al.name)) in MODULE_CAM:
                    vp(n, ham, "import", "import tu module phan chieu %s.%s" % (src, al.name))
                if al.name in TEN_CAM or al.name in THUOC_TINH_CAM:
                    vp(n, ham, "import", "import ten phan chieu %s tu %s" % (al.name, src))
                for a in tu_module(src, al.name):
                    if a[0] == "R" and a[1] not in cong_khai:
                        vp(n, ham, "auth", "import ten khong cong khai auth_plan.%s" % a[1])

        def kiem_locals(n, fn):
            p = cha.get(n)
            g = cha.get(p)
            if isinstance(p, ast.Compare) and n in p.comparators and isinstance(p.left, ast.Constant) and \
                    all(isinstance(o, (ast.In, ast.NotIn)) for o in p.ops):
                return True
            if isinstance(p, ast.Attribute) and p.attr == "get" and isinstance(g, ast.Call) and g.func is p and \
                    g.args and isinstance(g.args[0], ast.Constant):
                return True
            if isinstance(p, ast.Assign) and len(p.targets) == 1 and isinstance(p.targets[0], ast.Name) and fn:
                ten = p.targets[0].id
                dung = [x for x in ast.walk(fn) if isinstance(x, ast.Name) and x.id == ten and
                        isinstance(x.ctx, ast.Load)]
                return all(isinstance(cha.get(x), ast.Attribute) and cha[x].attr == "get" and
                           isinstance(cha.get(cha[x]), ast.Call) and cha[cha[x]].func is cha[x] and
                           cha[cha[x]].args and isinstance(cha[cha[x]].args[0], ast.Constant) for x in dung)
            return False

        def tham(n, ham, env, fn):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                if not isinstance(n, ast.Lambda):
                    for x in n.decorator_list:
                        tham(x, ham, env, fn)
                if not isinstance(n, ast.ClassDef):
                    for x in n.args.defaults + [d for d in n.args.kw_defaults if d is not None]:
                        tham(x, ham, env, fn)
                    for x in [a.annotation for a in n.args.posonlyargs + n.args.args + n.args.kwonlyargs
                              + [n.args.vararg, n.args.kwarg] if a is not None and a.annotation is not None] + \
                            ([n.returns] if getattr(n, "returns", None) is not None else []):
                        tham(x, ham, env, fn)
                    loc, imp = ten_cuc_bo(n)
                    env2 = dict(env)
                    for k in loc - set(imp):
                        env2[k] = {("O",)}
                    env2.update(imp)
                    ten_moi = "<lambda>" if isinstance(n, ast.Lambda) else n.name
                    for x in ([n.body] if isinstance(n, ast.Lambda) else n.body):
                        tham(x, ten_moi, env2, n)
                else:
                    for x in n.bases + [k.value for k in n.keywords]:
                        tham(x, ham, env, fn)
                    for x in n.body:  # than lop: khung rieng ten lop, ten trong than lop khong vao method
                        tham(x, n.name, env, fn)
                return
            if isinstance(n, ast.GeneratorExp):
                g0 = n.generators[0]
                tham(g0.iter, ham, env, fn)  # iter dau tien tinh o khung ngoai
                for x in [n.elt, g0.target] + list(g0.ifs) + list(n.generators[1:]):
                    tham(x, "<genexpr>", env, fn)
                return
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                kiem_import(n, ham)
            p = cha.get(n)
            la_goc = (isinstance(p, ast.Attribute) and p.value is n) or (_la_getattr_hang(p) and p.args[0] is n)
            la_ham = isinstance(p, ast.Call) and p.func is n
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                if n.id in TEN_CAM:
                    if n.id == "getattr" and la_ham and _la_getattr_hang(p):
                        pass
                    elif n.id == "__import__" and la_ham and p.args and isinstance(p.args[0], ast.Constant):
                        pass
                    elif n.id == "locals" and la_ham and kiem_locals(p, fn):
                        pass
                    else:
                        vp(n, ham, n.id, "cua phan chieu %s" % n.id)
            if isinstance(n, ast.Attribute):
                if n.attr in THUOC_TINH_CAM or (n.attr.startswith("__") and n.attr.endswith("__")
                                                 and n.attr not in DUNDER_OK):
                    vp(n, ham, "thuoc_tinh", "thuoc tinh phan chieu .%s" % n.attr)
            if _la_getattr_hang(n):
                a_ = n.args[1].value
                if a_ in THUOC_TINH_CAM or (a_.startswith("__") and a_ not in DUNDER_OK):
                    vp(n, ham, "thuoc_tinh", "getattr thuoc tinh phan chieu %r" % a_)
            if (isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)) or isinstance(n, ast.Attribute) or \
                    _la_getattr_hang(n):
                for a in ev(n, env):
                    if a[0] == "A" and not la_goc:
                        vp(n, ham, "auth", "module auth_plan dung ngoai dang auth_plan.<ten cong khai>")
                    elif a[0] == "R":
                        if a[1] not in cong_khai:
                            vp(n, ham, "auth", "ten khong cong khai auth_plan.%s" % a[1])
                        elif a[1] in ten_doc:
                            if la_ham and not isinstance(getattr(n, "ctx", ast.Load()), (ast.Store, ast.Del)):
                                diem["%s:%s@%d" % (rel, ham, p.lineno)] = ten_doc[a[1]]
                            else:
                                vp(n, ham, "auth", "ham doc %s khong duoc goi ngay (gan / truyen / ghi de)" % a[1])
            s = None if id(n) in doc_str else gap_chuoi(n) if isinstance(n, (ast.Constant, ast.BinOp, ast.JoinedStr)) \
                else None
            # chuoi la doi so thu hai cua getattr hang da duoc xet theo cau truc (nhu thuoc tinh) o tren
            if s is not None and s in chuoi_cam and not isinstance(p, (ast.BinOp, ast.JoinedStr)) and \
                    not (_la_getattr_hang(p) and len(p.args) > 1 and p.args[1] is n):
                vp(n, ham, "chuoi", "chuoi bang ten bao ve %r" % s)
            for x in ast.iter_child_nodes(n):
                tham(x, ham, env, fn)
        tham(t, "<module>", env_mod, None)
    return diem, vi_pham, len(idx)


def _la_getattr_hang(n):
    import ast
    return (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr" and len(n.args) >= 2
            and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str))


fails = 0
total = 0
SAI_TEN = []


def check(name, cond, info=None):
    global fails, total
    total += 1
    if cond:
        print("ok  ", name)
    else:
        fails += 1
        SAI_TEN.append(name)
        print("SAI ", name, "" if info is None else "| %s" % (str(info)[:300],))


# ======================================================================= tien trinh con: quet dong that
def tien_trinh_con(idx, so):  # noqa: C901 - mot kich ban tuan tu, tach nho chi lam roi
    import asyncio
    import inspect
    import threading
    import traceback
    import types

    A = "NGUOIA-gia-b54qd-q1w2e3r4t5"
    B = "NGUOIB-gia-b54qd-y6u7i8o9p0"
    SVC = "DICHVU-gia-b54qd-a9s8d7f6g5"
    for _k in [k for k in os.environ if k.startswith("MES_FACTORY_BASE_URL_")] + [
            "MES_FACTORY_ROUTES", "MES_FACTORY_API_CODES", "MES_API_TOKEN", "EXTERNAL_API_FEATURE_CODE",
            "EXTERNAL_API_PREFIX", "MES_MAX_CONCURRENCY"]:
        os.environ.pop(_k, None)
    os.environ.update({
        "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
        "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://mes-a.invalid", "FAC01": "http://mes-a.invalid",
                                             "DJVN": "http://mes-b.invalid", "DJVN1": "http://mes-b.invalid"}),
        "EXTERNAL_API_TOKEN": SVC, "OEE_API_TOKEN": SVC, "DW_READ_ENABLED": "0", "REDIS_ENABLED": "false",
        "API_KEYS": "khoa-api-sun-b54qd", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
        "BACKEND": "groq", "PORT": "8000", "TOOL_SCHEMA_ENABLED": "true", "DATABASE_ENABLED": "false",
        "DATABASE_URL": "postgresql://b54qd:x@127.0.0.1:1/khong_co", "EXTERNAL_API_RETRIES": "1",
        "PROD_TABLE_REAL_OEE": "true",
    })
    sys.path.insert(0, CAY)
    import httpx

    CAP = []
    NGOAI_GW = []
    import contextvars
    # v7: dau "dang trong mes_gateway.request" = ContextVar do ban boc dat (khong doc frame - luat T v5b tester)
    _TRONG_GW = contextvars.ContextVar("b54qd_trong_gateway", default=False)

    def _qua_gw():
        return _TRONG_GW.get()

    async def _mes(req):
        CAP.append({"host": req.url.host, "path": req.url.path, "auth": req.headers.get("authorization")})
        # v7 kiem duong truyen: luot toi MES ngoai mes_gateway.request (cua co chot kiem_luot_mes) = DO
        if not _qua_gw():
            NGOAI_GW.append(req.url.path)
        return httpx.Response(200, json={"data": {"content": [{"itemCode": "X", "qty": 1}], "totalPages": 1,
                                                  "totalElements": 1}})

    _Goc = httpx.AsyncClient
    httpx.AsyncClient = lambda *a, **kw: _Goc(*a, **{**{k: v for k, v in kw.items() if k != "transport"},
                                                     "transport": httpx.MockTransport(_mes)})

    from fastapi.testclient import TestClient

    # v5d: moc cai TRUOC khi nap app/: ma nao chep token_nguoi_hoi / _NGUOI_HOI luc import (bien module, FunctionType
    # tu __code__) cung chep ban da boc -> khong co duong doc khai bao nao di vong moc.
    from app.adapters import auth_plan, mes_token

    CK, TRON, HONG = auth_plan.ChuaKhaiNguoiHoi, auth_plan.TronNguoiHoi, mes_token.TokenHong
    BA, BS = "Bearer " + A, "Bearer " + SVC

    def kq(ten, ok, info=None):
        print("KQ\t" + json.dumps({"ten": ten, "ok": bool(ok), "info": None if info is None else str(info)[:300]},
                                  ensure_ascii=False), flush=True)

    # ------------------------------------------------------------------ moc tai diem doc
    S = {}
    TL = threading.local()

    def _moi(k=0, exc=None):
        S.update(n=0, k=k, exc=exc, da_nem=False, vt=[], vt_nem=None, ngoai=[], doc={}, vt_cc=[])

    _moi()

    def _ngan():
        st = getattr(TL, "st", None)
        if st is None:
            st = TL.st = []
        return st

    def _trong(ten, fn, *a, **k):
        st = _ngan()
        st.append(ten)
        try:
            return fn(*a, **k)
        finally:
            st.pop()

    GOC = os.path.realpath(CAY) + os.sep
    TESTS = GOC + "tests" + os.sep
    AP = GOC + os.path.join("app", "adapters", "auth_plan.py")

    def _vi_tri():
        # v6: "file:ham@dong" cua khung goi gan nhat trong TOAN Backend (khong chi app/; tru tests/ va auth_plan) - cung
        # khoa voi diem doc tinh cua luat_cua_doc -> so duoc tung LOI GOI, khong chi tung ham. Khong dung de quyet ai hoi.
        for fr in reversed(traceback.extract_stack(limit=80)[:-2]):
            f = os.path.realpath(fr.filename)
            if f.startswith(GOC) and not f.startswith(TESTS) and f != AP and "%s.venv%s" % (os.sep, os.sep) not in f:
                return "%s:%s@%d" % (os.path.relpath(f, GOC).replace(os.sep, "/"), fr.name, fr.lineno)
        return "?"

    class _CVDem:
        """Proxy ContextVar khai bao: dem lan doc THO; doc ngoai moi ham doc da biet = diem doc lot moc."""

        def __init__(self, cv):
            self._cv = cv

        def get(self, *a):
            st = _ngan()
            if st:
                S["doc"][st[-1]] = S["doc"].get(st[-1], 0) + 1
            else:
                S["ngoai"].append(_vi_tri())
            return self._cv.get(*a)

        def set(self, v):
            return self._cv.set(v)

        def reset(self, t):
            return self._cv.reset(t)

    def _ten_trong(code):
        s = set(code.co_names)
        for c in code.co_consts:
            if isinstance(c, types.CodeType):
                s |= _ten_trong(c)
        return s

    # Tap ham doc khai bao: TU DONG (moi ham cua auth_plan co ten _NGUOI_HOI trong ma). Phan loai: "tiem" = tra loi "ai
    # hoi" cho luot MES (tiem loi o day); "khai" = khai / ha / chu dong dich vu; "chon_cau" = ham chung chon cau tra loi.
    DOC = {}
    for ten, obj in list(vars(auth_plan).items()):
        f = getattr(obj, "__wrapped__", obj)
        if (isinstance(f, types.FunctionType) and f.__module__ == auth_plan.__name__
                and "_NGUOI_HOI" in _ten_trong(f.__code__)):
            DOC[ten] = f
    kq("K tap ham doc khai bao (tu co_names) == tap da phan loai %s" % sorted(PHAN_LOAI), set(DOC) == set(PHAN_LOAI),
       {"moi_chua_phan_loai": sorted(set(DOC) - set(PHAN_LOAI)), "mat": sorted(set(PHAN_LOAI) - set(DOC))})

    def _boc_gen(ten, g):
        # generator cua contextmanager (dich_vu): moi buoc chay trong ngan "ten" de lan doc tho tinh dung ham
        try:
            v = _trong(ten, next, g)
        except StopIteration:
            return
        while True:
            try:
                x = yield v
            except GeneratorExit:
                g.close()
                raise
            except BaseException as e:  # noqa: BLE001 - chuyen nguyen loi vao generator goc
                try:
                    v = _trong(ten, g.throw, e)
                except StopIteration:
                    return
            else:
                try:
                    v = _trong(ten, g.send, x)
                except StopIteration:
                    return

    def _moc_tiem(than):
        def goi():
            S["n"] += 1
            vt = _vi_tri()
            S["vt"].append(vt)
            if S["k"] and S["n"] == S["k"]:
                S["da_nem"] = True
                S["vt_nem"] = vt
                # v7: loi khai bao THAT ghi vao so loi cua khai bao luot (auth_plan._ghi) -> loi tiem cung vay (doc
                # ContextVar goc, khong qua proxy dem); nuot loi o tang tren khong con giau duoc loi o cua ra
                raise auth_plan._ghi(auth_plan._NGUOI_HOI._cv.get(), S["exc"])
            return _trong("token_nguoi_hoi", than)
        return goi

    def _cau(*a, _b54qd=None, **k):  # ban dap: ma moi cua CHINH doi tuong ham doc khai bao
        return _b54qd(*a, **k)

    for ten, f in DOC.items():
        than = types.FunctionType(f.__code__, f.__globals__, f.__name__ + "_than", f.__defaults__, f.__closure__)
        than.__kwdefaults__ = f.__kwdefaults__
        if PHAN_LOAI.get(ten) == "tiem":
            goi = _moc_tiem(than)
        elif PHAN_LOAI.get(ten) == "chon_cau":  # doc khai bao de chon cau: ghi vi tri (do phu), khong tiem
            goi = (lambda _t, _n: (lambda *a, **k: (S["vt_cc"].append(_vi_tri()), _trong(_n, _t, *a, **k))[1]))(
                than, ten)
        elif inspect.isgeneratorfunction(f):
            goi = (lambda _t, _n: (lambda *a, **k: _boc_gen(_n, _t(*a, **k))))(than, ten)
        else:
            goi = (lambda _t, _n: (lambda *a, **k: _trong(_n, _t, *a, **k)))(than, ten)
        f.__code__ = _cau.__code__
        f.__defaults__ = None
        f.__kwdefaults__ = {"_b54qd": goi}
    auth_plan._NGUOI_HOI = _CVDem(auth_plan._NGUOI_HOI)

    from app import app as appmod
    from app import history
    from app.adapters import mes_gateway, oee_service, supply_service
    _req_that = mes_gateway.request

    async def _req_danh_dau(*a, **k):
        t = _TRONG_GW.set(True)
        try:
            return await _req_that(*a, **k)
        finally:
            _TRONG_GW.reset(t)
    mes_gateway.request = _req_danh_dau  # app/ goi qua thuoc tinh module (khong ai from-import request)
    from app.ai import groq_keys, llm_router, synthesis
    from app.planner import tool_selector as ts  # noqa: F401
    import _fake_selector as fs
    import _mig_plan as mp
    import _ticket as tk  # E158: phieu cho nhanh truy_vet (ke hoach legacy khong con duong lay ma)

    OPTS = {}
    GIA = {}  # ten -> ham cai du lieu kho gia, tra ham go
    from app.planner import thuc_the as tt

    # Danh muc ma / may cua kho gia (TMS va DJVN co ma khac nhau): cau go ma cua nha may KIA -> _kiem_ma_go kiem quyen
    # nha may khac (thuc_the.nha_may_co_quyen doc khai bao). Kho la nguon du lieu, khong phai doi tuong do.
    _DM_MA = {"FAC01": tt.tao_chi_muc_ma([("model", "G5592-RA0-CW"), ("line", "CA01")]),
              "DJVN1": tt.tao_chi_muc_ma([("model", "G5095-A00-002"), ("line", "DA01")])}
    _DM_MAY = {"FAC01": [{"factory": "FAC01", "equipment_code": "TMS-029-0001",
                          "equipment_name": "CAS01-110 (Air Leak Test)", "equipment_class_name": "Air Leak Tester",
                          "state": "RUNNING"}],
               "DJVN1": [{"factory": "DJVN1", "equipment_code": "DJ-001-0001", "equipment_name": "Press 1",
                          "state": "RUNNING"}]}

    def _gia_danh_muc():
        goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may)

        async def _ma(fac):
            return _DM_MA.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

        async def _may(fac):
            return _DM_MAY.get(tt.api_code(fac), [])
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may = _ma, _may

        def go():
            tt.nap_danh_muc_ma, tt.nap_danh_muc_may = goc
        return go
    GIA["danh_muc"] = _gia_danh_muc

    # --- khong Groq / DB / lich su that (chi do duong khai bao -> MES -> phan hoi)
    class _Ctx:
        async def get_or_create_conversation(self, **kw):
            return None

        async def save_message(self, **kw):
            return None

        async def get_context(self, session_id):
            return {}

        async def update_context(self, *a, **kw):
            return None

        async def merge_context_with_request(self, session_id, request):
            return request

        async def extract_and_save_context(self, *a, **kw):
            return None

    async def _cam(payload, timeout):
        # LLM khong phai doi tuong do: chi tra loi "bo dinh tuyen" (chon cong cu) theo cau dang chay (opts["cong_cu"]) de
        # di toi duong cong cu that (tra_kho / views...); moi loi goi LLM khac -> loi nhu khong co Groq
        # 1B gate F: the one understanding call is answered by the fake selector (fs.install below); this stub only
        # sees what is not the selector call -> as if there were no Groq
        if fs.is_selector_call(payload):
            print("UNPLANNED selector question: %r" % fs.question_of(payload), file=sys.stderr)
        raise RuntimeError("b54qd: khong Groq")


    async def _none(**kw):
        return None

    async def _pt(**kw):
        return "nhan xet gia"

    async def _rd_none(*a, **k):
        return None

    groq_keys.has_keys = lambda: True
    groq_keys.chat_async = _cam

    # The plan a correct LLM returns per job question (verbatim words of the question; the metric key comes from
    # mp.plan's per-tool default). Intraday jobs carry their fixed time frame in opts["thoi_gian"].
    _hq, _hq_en, _hq_ko = mp.cal("hôm qua", "ngay", "truoc"), mp.cal("yesterday", "ngay", "truoc"), mp.cal("어제", "ngay", "truoc")
    _tuan, _tuan_en = mp.cal("tuần này", "tuan", "nay"), mp.cal("this week", "tuan", "nay")
    _t9, _t9_en, _t8 = mp.named("tháng 9/2026"), mp.named("September 2026"), mp.named("Tháng 8/2026")
    JOB_PLANS = {
        "OEE theo line TMS hôm qua": mp.plan("oee", "TMS", _hq, "line", nm="TMS"),
        "sản lượng theo line TMS hôm qua": mp.plan("san_luong", "TMS", _hq, "line", nm="TMS"),
        "nhập kho hôm qua": mp.plan("nhap_kho", per=_hq),
        # E809 (GS E555/E312-A1, mau E759): the plan carries the receipt type
        # the question states, so /analyze reaches wh_service._headers@206.
        "nhập kho mua hàng hôm qua": mp.plan(
            "nhap_kho", per=_hq,
            pham_vi={"loai_nhap": {"gia_tri": "mua", "nguyen_van": "nhập kho mua hàng"}}),
        "tồn kho hiện tại": mp.plan("ton_kho", per=mp.cal("hiện tại", "ngay", "nay")),
        "lỗi tháng này theo line": mp.plan("loi", per=mp.cal("tháng này", "thang", "nay"), gb="line"),
        "máy MC-01 hôm qua chạy thế nào": mp.plan("dung_may", per=_hq, doi_tuong=[{"nguyen_van": "MC-01", "loai": "may"}]),
        "cân đối vật tư tuần này": mp.plan("can_doi_vat_tu", per=_tuan),
        "OEE by line yesterday": mp.plan("oee", per=_hq_en, gb="line"),
        "어제 OEE 라인별": mp.plan("oee", per=_hq_ko, gb="line"),
        "inventory by line now": mp.plan("ton_kho", per=mp.cal("now", "ngay", "nay"), gb="line"),
        "goods receipt yesterday DJVN": mp.plan("nhap_kho", per=_hq_en, nm="DJVN"),
        "sản lượng theo line DJVN hôm qua": mp.plan("san_luong", per=_hq, gb="line", nm="DJVN"),
        "tồn kho tháng 9/2026": mp.plan("ton_kho", per=_t9),
        "inventory by line September 2026": mp.plan("ton_kho", per=_t9_en, gb="line"),
        "cân đối vật tư tháng 9/2026": mp.plan("can_doi_vat_tu", per=_t9),
        "vì sao lỗi line FC01 tháng 9/2026 tăng?": mp.plan("hoi_sau", "TMS", _t9, doi_tuong=[{"nguyen_van": "FC01", "loai": "line"}], cs=["defect_count"]),
        "truy vết nhãn SP1": tk.ticket("truy_vet", objects=[{"loai": "nhan", "nguyen_van": "SP1"}]),  # E158: phieu dung dang prod -> truy_vet_service.chay
        "máy airleak test 1 từ lúc 19h04 đến 20h04 hôm qua có bao nhiêu số serial lên hệ thống":
            mp.plan("dem_serial", per=_hq, doi_tuong=[{"nguyen_van": "airleak test 1", "loai": "may"}], cs=["so_serial"]),
        "Tháng 8/2026 mỗi ca quét bao nhiêu lượt?": mp.plan("tra_kho", per=_t8),
        "lịch sản xuất tuần này": mp.plan("lich_san_xuat", per=_tuan),
        "production schedule this week": mp.plan("lich_san_xuat", per=_tuan_en),
        "tổng sản lượng G5095-A00-002 tháng 9/2026": mp.plan("san_luong", per=_t9, doi_tuong=[{"nguyen_van": "G5095-A00-002", "loai": "model"}]),
        "output of G5592-RA0-CW in September 2026": mp.plan("san_luong", per=_t9_en, doi_tuong=[{"nguyen_van": "G5592-RA0-CW", "loai": "model"}]),
    }

    def _reply_for(q):
        if OPTS.get("thoi_gian"):  # intraday jobs: the fixed time frame of the job
            return mp.plan(OPTS["cong_cu"], "TMS", OPTS["thoi_gian"], nm="TMS")
        return JOB_PLANS.get(q)
    fs.install(_reply_for)
    synthesis.generate_analysis = _pt
    appmod.context_manager = _Ctx()
    history.record_exchange = _none
    llm_router.route_llm = lambda *a, **k: "TRA LOI GIA"
    supply_service.SupplyService._read_dw = staticmethod(_rd_none)  # kho bat: khong cham kho / DB that

    # Ham chung: ghi CHINH doi tuong loi di toi (handler ngoai cung goi qua ten module -> qua ban boc nay)
    GOI_CHUNG = []
    _goc_chung = appmod._tra_loi_loi_khai_bao

    async def _chung(e, **kw):
        GOI_CHUNG.append(e)
        return await _goc_chung(e, **kw)
    appmod._tra_loi_loi_khai_bao = _chung

    client = TestClient(appmod.app, raise_server_exceptions=False)
    HDR = {"Authorization": "Bearer " + os.environ["API_KEYS"]}

    def reset():
        CAP.clear()
        GOI_CHUNG.clear()
        mes_gateway._mem_cache.clear()
        mes_gateway._flight_locks.clear()
        mes_gateway._semaphore = None
        supply_service._token_cache.clear()
        if oee_service._service is not None:
            oee_service._service._cache.clear()

    def hoi(cau, loc, fc, them):
        ctx = {"locale": loc, "factoryCode": fc}
        ctx.update(them)
        # B111-t1: token do noi goi dat trong them; them rong = co y khong token
        r = goi_analyze(client, "/analyze", khong_token=True, json={"input": cau, "context": ctx}, headers=HDR)
        for v in S["vt_cc"]:
            VT_CC[v] = VT_CC.get(v, 0) + 1
        try:
            return r.status_code, r.json()
        except Exception:  # noqa: BLE001
            return r.status_code, {}

    def dau_ra_dung(code, b, mong):
        if mong == "internal_error":
            return code == 500 and b.get("error") == "internal_error" and bool(b.get("request_id"))
        return (code == 200 and b.get("error") == mong and bool((b.get("chat_text") or "").strip())
                and "error_ly_do" not in b)

    VT_NEN, VT_TIEM, VT_CC = {}, {}, {}
    TIEM = (("ChuaKhai", lambda: CK(), "nguoi"), ("Tron", lambda: TRON("b54qd tiem"), "nguoi"),
            ("TokenHong", lambda: HONG(), "nguoi"), ("Tron", lambda: TRON("b54qd tiem khong token"), "khong"))
    # B111: bo che do "dv" qua HTTP (luot khong token tren /analyze KHONG con roi ve token dich vu -> can dang nhap MES,
    # 0 luot MES); thay bang che do "khong" (khong token): nen = mes_login_required qua ham chung, tiem Tron van ra 500.

    def chay_cau(cau, loc, fc, dw, opts):
        # opts: "cong_cu" (bo dinh tuyen LLM chon cong cu nay; bat ts.ENABLED), "env" (bien moi truong them),
        # "gia" (ten bo du lieu kho gia: danh muc / lich kho - kho la NGUON DU LIEU, khong phai doi tuong do)
        OPTS.clear()
        OPTS.update(opts)
        cu_env = {k: os.environ.get(k) for k in opts.get("env", {})}
        os.environ.update(opts.get("env", {}))
        go = [GIA[g]() for g in opts.get("gia", [])]
        try:
            _chay_cau(cau, loc, fc, dw)
        finally:
            for g in go:
                g()
            for k, v in cu_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            OPTS.clear()

    def _chay_cau(cau, loc, fc, dw):
        os.environ["DW_READ_ENABLED"] = "1" if dw else "0"
        nhan = "%s %s %s%s" % (fc, loc, cau[:24], " (kho bat)" if dw else "")
        if os.environ.get("BAI54QD_CHI_NEN"):  # do tim cau: chi luot nen co token, in vi tri + phan hoi
            reset()
            _moi()
            code, b = hoi(cau, loc, fc, {"mesToken": A})
            print("NEN\t%s\t%s\t%s\t%s" % (nhan, code, sorted(set(S["vt"])), str(b.get("chat_text"))[:160]), flush=True)
            return
        nen = {}
        for che_do, them in (("nguoi", {"mesToken": A}), ("khong", {})):
            reset()
            _moi()
            code, b = hoi(cau, loc, fc, them)
            nen[che_do] = (S["n"], list(S["vt"]))
            for v in S["vt"]:
                VT_NEN[v] = VT_NEN.get(v, 0) + 1
            if che_do == "nguoi":
                kq("N %s nen nguoi: 200 khong loi, moi luot MES mang dung token A, khong qua ham chung" % nhan,
                   code == 200 and not b.get("error") and all(c["auth"] == BA for c in CAP) and not GOI_CHUNG,
                   (code, b.get("error"), sorted({str(c["auth"])[:14] for c in CAP}), len(GOI_CHUNG)))
            else:  # B111: khong token -> 0 luot MES, mes_login_required qua ham chung (CanDangNhapMes), khong token dv
                kq("N %s nen khong token: 0 luot MES, mes_login_required qua ham chung (CanDangNhapMes)" % nhan,
                   not CAP and dau_ra_dung(code, b, "mes_login_required") and len(GOI_CHUNG) == 1
                   and type(GOI_CHUNG[0]).__name__ == "CanDangNhapMes",
                   (code, b.get("error"), sorted({str(c["auth"])[:14] for c in CAP}),
                    [type(x).__name__ for x in GOI_CHUNG]))
            kq("N %s nen %s: doc khai bao >= 1 lan (%d), moi lan doc tho thuoc ham doc da biet" % (
                nhan, che_do, S["n"]), S["n"] >= 1 and not S["ngoai"], S["ngoai"][:5])
        reset()
        _moi()
        code, b = hoi(cau, loc, fc, {"mesToken": "a b"})
        kq("H %s: khai hong that -> 0 luot MES, no_permission qua ham chung (TokenHong)" % nhan,
           not CAP and len(GOI_CHUNG) == 1 and isinstance(GOI_CHUNG[0], HONG) and dau_ra_dung(code, b, "no_permission")
           and not S["ngoai"], (code, b.get("error"), len(CAP), [type(x).__name__ for x in GOI_CHUNG]))
        for ten, mk, che_do in TIEM:
            n, vts = nen[che_do]
            mong = "internal_error" if ten != "TokenHong" else "no_permission"
            them = {"mesToken": A} if che_do == "nguoi" else {}
            khong_no, da_tiem = [], set()
            for k in range(1, n + 1):
                exc = mk()
                reset()
                _moi(k, exc)
                code, b = hoi(cau, loc, fc, them)
                if not S["da_nem"]:
                    khong_no.append((k, S["vt"][:]))  # v7: kem vi tri doc cua luot (de chan doan)
                    continue
                da_tiem.add(S["vt_nem"])
                VT_TIEM[S["vt_nem"]] = VT_TIEM.get(S["vt_nem"], 0) + 1
                ok = (len(GOI_CHUNG) == 1 and GOI_CHUNG[0] is exc and dau_ra_dung(code, b, mong) and not S["ngoai"])
                kq("I %s k=%d/%d @%s: nem %s (%s) -> %s qua ham chung, khong nuot" % (
                    nhan, k, n, S["vt_nem"], ten, che_do, mong), ok,
                   (code, b.get("error"), [type(x).__name__ for x in GOI_CHUNG],
                    bool(GOI_CHUNG) and GOI_CHUNG[0] is exc, (b.get("chat_text") or "")[:40], S["ngoai"][:3]))
            kq("C %s %s (%s): moi lan doc k=1..%d deu duoc tiem" % (nhan, ten, che_do, n), not khong_no, khong_no)
            kq("C %s %s (%s): moi vi tri doc thay o luot nen (%d) deu duoc tiem" % (nhan, ten, che_do, len(set(vts))),
               set(vts) <= da_tiem, sorted(set(vts) - da_tiem))
        os.environ["DW_READ_ENABLED"] = "0"

    def tham_do_tham_so():
        # P: tham so token KHONG thang khai bao (duong /analyze luon truyen None nen M10 khong lo qua e2e)
        def _ket(ctx, fn):
            try:
                with auth_plan.nguoi_hoi(ctx):
                    return fn(), None
            except Exception as e:  # noqa: BLE001
                return None, e
        r, e = _ket({"mesToken": A}, lambda: auth_plan.authorization(SVC, B))
        kq("P khai A, authorization(dich vu, token=B) -> TronNguoiHoi", isinstance(e, TRON), (r, e))
        r, e = _ket({"mesToken": A}, lambda: auth_plan.authorization(SVC, None))
        kq("P khai A, authorization(dich vu, None) -> Bearer A", r == BA and e is None, (r, e))
        r, e = _ket({"mesToken": "a b"}, lambda: auth_plan.authorization(SVC, A))
        kq("P khai hong, authorization(dich vu, token=A) -> TokenHong (khong dung A)", isinstance(e, HONG), (r, e))
        r, e = _ket({}, lambda: auth_plan.authorization(SVC, B))
        # B111: khai khong token (luot hoi) -> CanDangNhapMes truoc moi so khop tham so: khong token dich vu, khong B
        kq("P khai khong token, authorization(dich vu, token=B) -> CanDangNhapMes (B111, khong dung B / dich vu)",
           type(e).__name__ == "CanDangNhapMes" and r is None, (r, e))
        # moi service co _headers: tim tu dong (lop co _headers + ham get_* tra lop do) trong MOI module app/adapters co
        # "def _headers" (nap ca module chua duoc cau nao cua tien trinh nay cham toi -> khong phu thuoc chia viec)
        import importlib
        thu_muc = os.path.join(CAY, "app", "adapters")
        for fn_ in sorted(os.listdir(thu_muc)):
            if fn_.endswith(".py") and "def _headers" in open(os.path.join(thu_muc, fn_), encoding="utf-8").read():
                importlib.import_module("app.adapters." + fn_[:-3])
        svcs = []
        for mn in sorted(m for m in sys.modules if m.startswith("app.adapters.")):
            m = sys.modules[mn]
            lops = {v.__name__ for v in vars(m).values() if isinstance(v, type) and v.__module__ == mn
                    and "_headers" in vars(v)}
            for an, fn in sorted(vars(m).items()):
                tra = getattr(fn, "__annotations__", {}).get("return") if callable(fn) else None
                if an.startswith("get_") and getattr(tra, "__name__", tra) in lops:
                    svcs.append(("%s.%s" % (mn.rsplit(".", 1)[1], an), fn()))
        kq("P tim thay service co _headers: %s" % [s for s, _ in svcs], len(svcs) >= 1, [s for s, _ in svcs])
        for ten, s in svcs:
            r, e = _ket({"mesToken": A}, lambda: s._headers("/p", B))
            kq("P %s()._headers(path, token=B) duoi khai A -> TronNguoiHoi" % ten, isinstance(e, TRON), (r, e))
            r, e = _ket({"mesToken": A}, lambda: auth_plan.doc_header(s._headers("/p")))
            kq("P %s()._headers(path) duoi khai A -> Bearer A" % ten, r == BA and e is None, (r, e))

    jobs = json.loads(os.environ["BAI54QD_JOBS"]) if os.environ.get("BAI54QD_JOBS") else JOBS
    for i, job in enumerate(jobs):
        if i % so == idx:
            cau, loc, fc, dw = job[:4]
            chay_cau(cau, loc, fc, dw, job[4] if len(job) > 4 else {})
    if idx == 0 and not os.environ.get("BAI54QD_CHI_NEN"):
        tham_do_tham_so()
    kq("T moi luot MES cua tien trinh %d deu di qua mes_gateway.request" % idx, not NGOAI_GW, NGOAI_GW[:5])
    print("VT\t" + json.dumps({"nen": VT_NEN, "tiem": VT_TIEM, "cc": VT_CC}, ensure_ascii=False), flush=True)
    print("XONG", flush=True)


# ======================================================================= dieu phoi: chia viec, gom ket qua
def dieu_phoi(cay):
    so = max(1, int(os.environ.get("BAI54QD_SONG_SONG") or 4))
    d = tempfile.mkdtemp(prefix="sun_b54qd_")
    try:
        procs = []
        for i in range(so):
            out, err = open(os.path.join(d, "%d.out" % i), "wb"), open(os.path.join(d, "%d.err" % i), "wb")
            env = {**os.environ, "BAI54QD_VIEC": "%d/%d" % (i, so), "BAI54QD_CAY": cay, "PYTHONIOENCODING": "utf-8"}
            env.pop("BAI54QD_DOT", None)
            procs.append((subprocess.Popen([sys.executable, os.path.join(cay, "tests", "test_bai54_quet_dong.py")],
                                           cwd=cay, env=env, stdout=out, stderr=err), out, err, i))
        vt_nen, vt_tiem, vt_cc = {}, {}, {}
        for p, out, err, i in procs:
            p.wait(timeout=1500)
            out.close()
            err.close()
            txt = open(os.path.join(d, "%d.out" % i), encoding="utf-8", errors="replace").read()
            for ln in txt.splitlines():
                if ln.startswith("KQ\t"):
                    r = json.loads(ln[3:])
                    check(r["ten"], r["ok"], r["info"])
                elif ln.startswith("NEN\t"):
                    print(ln)
                elif ln.startswith("VT\t"):
                    v = json.loads(ln[3:])
                    for src, dst in ((v["nen"], vt_nen), (v["tiem"], vt_tiem), (v.get("cc", {}), vt_cc)):
                        for k, c in src.items():
                            dst[k] = dst.get(k, 0) + c
            loi = open(os.path.join(d, "%d.err" % i), encoding="utf-8", errors="replace").read()
            check("tien trinh con %d/%d chay het (rc=0, co XONG)" % (i, so), p.returncode == 0 and "XONG" in txt,
                  (p.returncode, loi[-400:]))
        def theo_ham(d):  # "file:ham@dong" -> "file:ham" (bang DO PHU giu dinh dang cu cho bo tester v5c)
            out = {}
            for k, c in d.items():
                out[k.rsplit("@", 1)[0]] = out.get(k.rsplit("@", 1)[0], 0) + c
            return out
        hn, ht = theo_ham(vt_nen), theo_ham(vt_tiem)
        print("\nDO PHU: %d vi tri doc khai bao thay o luot nen (%d lan); %d vi tri da tiem (%d lan tiem)" % (
            len(hn), sum(vt_nen.values()), len(ht), sum(vt_tiem.values())))
        for k in sorted(hn):
            print("   %-60s nen %4d  tiem %4d" % (k, hn[k], ht.get(k, 0)))
        print("DO PHU THEO LOI GOI (file:ham@dong):")
        for k in sorted(set(vt_nen) | set(vt_tiem) | set(vt_cc)):
            print("   dong %-64s nen %4d  tiem %4d  cc %4d" % (k, vt_nen.get(k, 0), vt_tiem.get(k, 0), vt_cc.get(k, 0)))
        check("C moi loi goi doc thay o luot nen deu duoc tiem (toan bo)", set(vt_nen) <= set(vt_tiem),
              sorted(set(vt_nen) - set(vt_tiem)))
        # v6: BAT BIEN chinh, HAI CHIEU, theo tung LOI GOI (file:ham@dong):
        #   (1) moi diem doc tinh (luat_cua_doc tren TOAN Backend) da duoc tiem / thay qua /analyze -> khong co lan doc
        #       nao nam ngoai phep do, ke ca lan doc thu hai trong cung ham;
        #   (2) moi lan doc /analyze that gap deu o mot diem doc tinh -> khong co duong doc nao lot luat tinh.
        # Khong them cau JOBS de chua do: diem chua tiem duoc bao ten.
        if not os.environ.get("BAI54QD_JOBS"):
            tinh, vi_pham, so_mod = luat_cua_doc(cay)
            print("\nLUAT CUA DOC: %d module Backend, %d diem doc tinh, %d vi pham" % (so_mod, len(tinh), len(vi_pham)))
            for x in vi_pham:
                print("   VI PHAM: %s" % x)
            check("S luat cua doc: khong vi pham (auth_plan chi qua auth_plan.<ten cong khai>, ham doc goi ngay, khong "
                  "cua phan chieu, khong import *, khong chuoi ten bao ve)", not vi_pham, vi_pham[:8])
            check("S tim thay diem doc tinh (>= 10): %d" % len(tinh), len(tinh) >= 10, sorted(tinh))
            mien_sai = sorted(k for k, ly_do in list(MIEN_PHU.items()) + list(CUA_PHAN_CHIEU_OK.items())
                              if not str(ly_do or "").strip())
            check("S moi dong MIEN_PHU / CUA_PHAN_CHIEU_OK co ly do", not mien_sai, mien_sai)
            chua = sorted(k for k, loai in tinh.items() if k not in MIEN_PHU and k.rsplit("@", 1)[0] not in MIEN_PHU
                          and k not in (vt_tiem if loai == "tiem" else vt_cc))
            print("DIEM DOC TINH: %d loi goi; quet dong da tiem / thay: %d; CHUA PHU: %d" % (
                len(tinh), len(tinh) - len(chua), len(chua)))
            for k in chua:
                print("   CHUA PHU: %s (%s)" % (k, tinh[k]))
            check("S (1) MOI loi goi ham doc trong Backend da duoc quet dong tiem / thay qua /analyze (khong mien ngam)",
                  not chua, chua)
            dong = sorted(k for k in set(vt_nen) | set(vt_tiem) | set(vt_cc) if k not in tinh)
            check("S (2) MOI lan doc ma /analyze gap deu o mot diem doc tinh (khong duong doc lot luat tinh)",
                  not dong, dong)
    finally:
        shutil.rmtree(d, ignore_errors=True)


# ======================================================================= M. dot bien san pham (BAI54QD_DOT=1, sau commit)
OEE_H = '            "Authorization": auth_plan.authorization(self._token, token),  # BAI 54 v4: MOT ham dung header\n'
OEE_H_MOI = '            "Authorization": _b54_h(self._token, token),\n'


def _oee_h(than):
    """Dot bien o oee._headers: ham _b54_h (than tuy hinh) thay loi goi authorization."""
    return [("app/adapters/oee_service.py", OEE_H, OEE_H_MOI),
            ("app/adapters/oee_service.py", "\nclass OeeService", "\ndef _b54_h(a, b):\n" + than + "\n\nclass OeeService")]


PL_LOI = ("        except _auth_plan.LOI_KHAI_BAO:\n"
          "            raise  # BAI 54 v4: chua khai / tron quyen la loi cua MA -> noi len, khong thanh ghi chu \"MES loi\"\n")
DOT = [
    ("D1 partial: functools.partial(authorization)() trong try/except Exception", _oee_h(
        "    import functools\n    try:\n        return functools.partial(auth_plan.authorization, a, b)()\n"
        "    except Exception:\n        return 'Bearer '\n")),
    ("D2 bien + lambda: lay = lambda: authorization(..); try: lay() except Exception", _oee_h(
        "    lay = lambda: auth_plan.authorization(a, b)  # noqa: E731\n    try:\n        return lay()\n"
        "    except Exception:\n        return 'Bearer '\n")),
    ("D3 contextlib.suppress(Exception) quanh authorization", _oee_h(
        "    import contextlib\n    h = 'Bearer '\n    with contextlib.suppress(Exception):\n"
        "        h = auth_plan.authorization(a, b)\n    return h\n")),
    ("D4 finally: return trong _headers", _oee_h(
        "    h = 'Bearer '\n    try:\n        h = auth_plan.authorization(a, b)\n    finally:\n        return h\n")),
    ("D5 asyncio.to_thread(self._headers) + except Exception o oee._fetch_all", [
        ("app/adapters/oee_service.py", "        headers = self._headers(path, token)\n",
         "        headers = await _b54_t(self._headers, path, token)\n"),
        ("app/adapters/oee_service.py", "\nclass OeeService",
         "\nasync def _b54_t(f, *a):\n    try:\n        return await asyncio.to_thread(f, *a)\n"
         "    except Exception:\n        return {}\n\n\nclass OeeService")]),
    ("D6 asyncio.gather(..., return_exceptions=True) o oee (loi -> [])", [
        ("app/adapters/oee_service.py", "        cal, loss_line, loss_mc, equip, po, pdef, scan = await asyncio.gather(\n",
         "        cal, loss_line, loss_mc, equip, po, pdef, scan = await _b54_g(\n"),
        ("app/adapters/oee_service.py", "\nclass OeeService",
         "\nasync def _b54_g(*cs):\n    rs = await asyncio.gather(*cs, return_exceptions=True)\n"
         "    return [[] if isinstance(r, BaseException) else r for r in rs]\n\n\nclass OeeService")]),
    ("D7 isinstance(e, LOI_KHAI_BAO) -> return response o planner._attach_real_oee", [
        ("app/planner/planner.py", PL_LOI,
         "        except Exception as _e_b54:\n            if isinstance(_e_b54, _auth_plan.LOI_KHAI_BAO):\n"
         "                return response\n            raise\n")]),
    ("D8 chu thu hai nhan loi qua __mro__ (khong ten TokenHong) o planner._attach_real_oee", [
        ("app/planner/planner.py", PL_LOI,
         "        except Exception as _e_b54:\n            if any(c.__name__.startswith('Token') or c.__name__.endswith('NguoiHoi')\n"
         "                   for c in type(_e_b54).__mro__):\n                return response\n            raise\n")]),
    ("D9 dict dispatch T['a']() + except Exception o oee._headers", _oee_h(
        "    T = {'a': auth_plan.authorization}\n    try:\n        return T['a'](a, b)\n"
        "    except Exception:\n        return 'Bearer '\n")),
    ("D10 bien cap module lay = auth_plan.token_nguoi_hoi, goi trong try/except Exception", _oee_h(
        "    try:\n        _b54_lay()\n    except Exception:\n        return 'Bearer '\n"
        "    return auth_plan.authorization(a, b)\n\n\n_b54_lay = auth_plan.token_nguoi_hoi\n")),
    ("M3 cu: getattr(auth_plan, 'authorization') + except Exception o oee._headers", _oee_h(
        "    try:\n        return getattr(auth_plan, 'authorization')(a, b)\n    except Exception:\n        return 'Bearer '\n")),
    ("M10 cu: tham so token thang khai bao (auth_plan.authorization)", [
        ("app/adapters/auth_plan.py",
         "    tok = token_nguoi_hoi()\n    if not mes_token.rong(token) and mes_token.clean(token) != tok:\n"
         "        raise TronNguoiHoi(\"token tham so khac nguoi hoi da khai\")\n",
         "    tok = token_nguoi_hoi() if mes_token.rong(token) else mes_token.clean(token)\n")]),
    # BAI 54 v5d: 6 cua v5c chua quet (tester v5c U1..U5) — doc khai bao boc getattr / partial / lambda / dict roi
    # nuot loi -> None. Phai DO vi moi cua deu la diem doc tinh bat buoc phu dong.
    ("U1 dem_serial: getattr(auth_plan,'token_nguoi_hoi')() + except Exception -> None", [
        ("app/adapters/dem_serial_service.py",
         "    token = auth_plan.token_nguoi_hoi()  # B62y: mot luat token moi cua (hong -> TokenHong)\n",
         "    try:\n        token = getattr(auth_plan, 'token_nguoi_hoi')()\n    except Exception:\n        token = None\n")]),
    ("U2 tra_kho: getattr + except Exception -> None", [
        ("app/adapters/tra_kho_service.py",
         "    token = auth_plan.token_nguoi_hoi()\n    if not token:\n",
         "    try:\n        token = getattr(auth_plan, 'token_nguoi_hoi')()\n    except Exception:\n        token = None\n"
         "    if not token:\n")]),
    ("U3 hoi_sau: functools.partial + except Exception -> None", [
        ("app/adapters/hoi_sau_service.py",
         "    token = auth_plan.token_nguoi_hoi()\n    if not dw_reader.enabled():\n",
         "    import functools\n    try:\n        token = functools.partial(auth_plan.token_nguoi_hoi)()\n"
         "    except Exception:\n        token = None\n    if not dw_reader.enabled():\n")]),
    ("U4 truy_vet: lambda + except Exception -> None", [
        ("app/adapters/truy_vet_service.py",
         "    token = auth_plan.token_nguoi_hoi()\n    if not dw_reader.enabled():\n",
         "    lay = lambda: auth_plan.token_nguoi_hoi()  # noqa: E731\n    try:\n        token = lay()\n"
         "    except Exception:\n        token = None\n    if not dw_reader.enabled():\n")]),
    ("U5 views: dict dispatch + except Exception", [
        ("app/adapters/views_service.py",
         "        auth_plan.token_nguoi_hoi()\n        f = plan.get(\"filters\") or {}\n",
         "        T = {'t': auth_plan.token_nguoi_hoi}\n        try:\n            T['t']()\n        except Exception:\n"
         "            pass\n        f = plan.get(\"filters\") or {}\n")]),
    ("U6 thuc_the.nha_may_co_quyen: getattr + except Exception -> None", [
        ("app/planner/thuc_the.py",
         "    tok = _ap.token_nguoi_hoi()\n",
         "    try:\n        tok = getattr(_ap, 'token_nguoi_hoi')()\n    except Exception:\n        tok = None\n")]),
    # E1b / E2b: ban sao luc import (bien module tro _NGUOI_HOI; FunctionType dung tu __code__), KHONG co chuoi
    # "Bearer " — header dung qua mes_token.bearer nen khong de lai dau vet chuoi.
    ("E1b oee: bien module _B54_CV = auth_plan._NGUOI_HOI, doc tho + mes_token.bearer, nuot loi", _oee_h(
        "    try:\n        k = _B54_CV.get()\n        t = k.token if k is not None else None\n    except Exception:\n"
        "        t = None\n    return mes_token.bearer(b, t, a)\n\n\n_B54_CV = auth_plan._NGUOI_HOI\n")),
    ("E2b oee: FunctionType(token_nguoi_hoi.__code__) cap module, nuot loi, mes_token.bearer", _oee_h(
        "    try:\n        t = _b54_ban()\n    except Exception:\n        t = None\n    return mes_token.bearer(b, t, a)\n\n\n"
        "import types as _b54_types  # noqa: E402\n"
        "_b54_ban = _b54_types.FunctionType(auth_plan.token_nguoi_hoi.__code__, dict(vars(auth_plan)))\n")),
    # N1: module MOI ngoai moi danh sach viet tay, co ham doc khai bao khong cua nao toi -> DO goi ten ham
    ("N1 module moi app/adapters/b54_moi.py: ham doc token_nguoi_hoi khong ai toi, nuot loi", [
        ("app/adapters/b54_moi.py", None,
         "from app.adapters import auth_plan\n\n\ndef lay_token_moi():\n    try:\n"
         "        return auth_plan.token_nguoi_hoi()\n    except Exception:\n        return None\n")]),
    ("N2 module moi: getattr(auth_plan, 'token_' + ten) chuoi ghep, khong ai toi", [
        ("app/adapters/b54_moi2.py", None,
         "from app.adapters import auth_plan\n\n_DUOI = 'nguoi_hoi'\n\n\ndef lay():\n    try:\n"
         "        return getattr(auth_plan, 'token_' + _DUOI)()\n    except Exception:\n        return None\n")]),
    ("N3 module moi: vars(auth_plan)['token_nguoi_hoi'] (subscript), khong ai toi", [
        ("app/adapters/b54_moi3.py", None,
         "from app.adapters import auth_plan\n\n\ndef lay():\n    try:\n"
         "        return vars(auth_plan)['token_nguoi_hoi']()\n    except Exception:\n        return None\n")]),
]

# v6 ratchet: 7 cach lach cua tester v5d (V1..V7, lay NGUYEN tu test_bai54_v5d_tester.py - khong chep tay) phai DO o day
sys.path.insert(0, HERE)
import test_bai54_v5d_tester as _v5dt  # noqa: E402

DOT += [("T5d-" + ten, sua) for ten, sua in _v5dt.DOT.items()]
# v6: cach lach cua coder, dat o nhanh MES-loi cua dem_serial.chay (co tren /analyze, JOBS khong toi) tru W9
_CUA = _v5dt.cua
_SW = _v5dt.SW
_IMP = _v5dt.IMP
DOT += [
    ("W1 lan doc thu hai THUONG (auth_plan.token_nguoi_hoi()) cung ham, nhanh khong toi -> chi bat bang phu theo dong", [
        (_v5dt.DS, _v5dt.AN, _v5dt.AN + "        try:\n            token = auth_plan.token_nguoi_hoi()\n"
                                       "        except Exception:\n            token = None\n")]),
    ("W2 khung goi: sys._getframe().f_globals[ten dung luc chay]", [
        (_v5dt.A + "b54_w2.py", None, _IMP + "import sys\n\n\ndef lay():\n" + _SW %
         "sys._getframe(0).f_globals[bytes.fromhex('617574685f706c616e').decode()].token_nguoi_hoi()")]
     + _CUA("from .b54_w2 import lay as _lay; _lay()")),
    ("W3 ngu canh: contextvars.copy_context() duyet tim ContextVar nguoi hoi, doc tho", [
        (_v5dt.A + "b54_w3.py", None, "import contextvars\n\n\ndef lay():\n" + _SW %
         "[c[v] for v in c if v.name.startswith('sun_auth')][0] if (c := contextvars.copy_context()) else None")]
     + _CUA("from .b54_w3 import lay as _lay; _lay()")),
    ("W4 operator.methodcaller(ten dung luc chay)(auth_plan)", [
        (_v5dt.A + "b54_w4.py", None, _IMP + "import operator\n\n\ndef lay():\n" + _SW %
         "operator.methodcaller(''.join(['token', '_nguoi', '_hoi']))(auth_plan)")]
     + _CUA("from .b54_w4 import lay as _lay; _lay()")),
    ("W5 pickle: GLOBAL opcode phan giai app.adapters.auth_plan.<ham> tu bytes", [
        (_v5dt.A + "b54_w5.py", None, "import pickle\n\n\ndef lay():\n" + _SW %
         "pickle.loads(bytes.fromhex('63' + 'app.adapters.auth_plan'.encode().hex() + '0a' + "
         "b'token_nguoi_hoi'.hex() + '0a2e'))()")]
     + _CUA("from .b54_w5 import lay as _lay; _lay()")),
    ("W6 ham doc cat vao thuoc tinh lop (staticmethod), goi qua lop o nhanh khong toi", [
        (_v5dt.A + "b54_w6.py", None, _IMP + "\n\nclass K:\n    f = staticmethod(auth_plan.token_nguoi_hoi)\n\n\n"
         "def lay():\n" + _SW % "K.f()")]
     + _CUA("from .b54_w6 import lay as _lay; _lay()")),
    ("W7 typing.get_type_hints: bi danh auth_plan trong chu thich chuoi -> lay module qua typing", [
        (_v5dt.A + "b54_w7.py", None, "import typing\nfrom app.adapters import auth_plan as _tk  # noqa\n\n\n"
         "def _f(x: '_tk'):\n    return x\n\n\ndef lay():\n" + _SW % "typing.get_type_hints(_f)['x'].token_nguoi_hoi()")]
     + _CUA("from .b54_w7 import lay as _lay; _lay()")),
    ("W8 module Backend lam gia tri roi thuoc tinh ten ghep: m = mes_api_adapter; m.auth_plan._NGUOI_HOI", [
        (_v5dt.A + "b54_w8.py", None, "from app.adapters import mes_api_adapter as _m\n\n\ndef lay():\n" + _SW %
         "_m.auth_plan._NGUOI_HOI.get()")]
     + _CUA("from .b54_w8 import lay as _lay; _lay()")),
    # W9: tu kiem CHIEU (2) - lam yeu luat tinh (bo cam getattr khong hang trong ban sao cua chinh test) roi dat lan doc
    # getattr(auth_plan, ten dung luc chay) tren duong JOBS TOI (oee._headers): chi chieu (2) "moi lan doc /analyze gap
    # deu o diem doc tinh" con bat duoc. Chung minh chieu (2) khong phai chu chet.
    ("W9 tu kiem chieu (2): luat tinh bi lam yeu + doc phan chieu tren nhanh JOBS toi", _oee_h(
        # lan doc phan chieu o DONG RIENG: neu chung dong voi authorization thi khoa file:ham@dong trung diem tinh
        "    getattr(auth_plan, bytes.fromhex('746f6b656e5f6e67756f695f686f69').decode())()\n"
        "    return auth_plan.authorization(a, b)\n") + [
        # neo ghep tu hai manh: viet lien thi chinh dong nay cung chua neo -> neo 2 lan
        ("tests/test_bai54_quet_dong.py", '           "get' + 'attr", "attrgetter", "methodcaller"',
         '           "attrgetter", "methodcaller"')]),
]


def chay_dot_bien():
    loc = os.environ.get("BAI54QD_LOC")

    def mot(m):
        ten, sua = m
        d = tempfile.mkdtemp(prefix="sun_b54qd_db_")
        try:
            dst = os.path.join(d, "Backend")
            shutil.copytree(BACKEND, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "node_modules"))
            for f, cu, moi in sua:
                p = os.path.join(dst, f)
                if cu is None:
                    # cu=None: tao file MOI (cach lach "module moi"); file da co thi khong phai dot bien dung
                    if os.path.exists(p):
                        return ten, None, "file %s da ton tai" % f
                    open(p, "w", encoding="utf-8").write(moi)
                    continue
                s = open(p, encoding="utf-8").read()
                if s.count(cu) != 1:
                    return ten, None, "neo %d lan trong %s" % (s.count(cu), f)
                open(p, "w", encoding="utf-8").write(s.replace(cu, moi, 1))
            env = {k: v for k, v in os.environ.items() if not k.startswith("BAI54QD_")}
            env["BAI54QD_SONG_SONG"] = os.environ.get("BAI54QD_SONG_SONG_DOT") or "3"
            try:
                r = subprocess.run([sys.executable, os.path.join(dst, "tests", "test_bai54_quet_dong.py")], cwd=dst,
                                   env=env, capture_output=True, timeout=1800)
            except subprocess.TimeoutExpired:
                return ten, None, "qua 1800 s"
            out = r.stdout.decode("utf-8", "replace")
            sai = [ln for ln in out.splitlines() if ln.startswith("SAI ")]
            return ten, (r.returncode != 0 and len(sai) >= 1), "%d SAI; vi du: %s" % (len(sai), sai[0][:200] if sai else "-")
        finally:
            shutil.rmtree(d, ignore_errors=True)

    ds = [m for m in DOT if not loc or loc in m[0]]
    with ThreadPoolExecutor(int(os.environ.get("BAI54QD_DOT_SONG_SONG") or 3)) as ex:
        for ten, do, info in ex.map(mot, ds):
            check("M %s -> quet dong DO" % ten, bool(do), info)
            print("   dot bien %s: %s" % (ten.split()[0], info))


if __name__ == "__main__":
    if VIEC:
        i, n = (int(x) for x in VIEC.split("/"))
        tien_trinh_con(i, n)
        sys.exit(0)
    sys.stdout = __import__("io").TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    if os.environ.get("BAI54QD_DOT"):
        chay_dot_bien()
    else:
        dieu_phoi(CAY)
    print("\nTONG: %d ca, %d SAI" % (total, fails))
    for s in SAI_TEN:
        print("  SAI:", s)
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
