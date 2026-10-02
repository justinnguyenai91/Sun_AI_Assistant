# -*- coding: utf-8 -*-
"""B46 — giao dien khao sat Frontend/src/khaosat.

1. Logic thuan (logic.js) qua `node --test src/khaosat/logic.test.mjs` (v2 B50, docs/khao-sat-v2.md): mo rong
   repeat_for theo rank, rank lay lua chon tu pick_list, bo qua khi pick_list rong, xoa day chuyen giong server,
   tien do theo khoi A/B/C/D + "con ~N phut", kep so, chon san pham khi >= 2 active, doi ngon ngu giu dap an,
   hang doi gui lai khi mat mang (cau nguon truoc cau phu thuoc); v3 (§12): exclusive, show_if, rank.min, chu thich,
   {phut}, Ve man gui, bao cau bi server tu choi truoc khi nop. Khong co node -> SAI (khong lang im bo qua).
2. Kiem tinh ma nguon: chu.json du vi/en/ko cung khoa, cung bien {x}; khong goi /xuat, khong URL ngoai, API goi
   bang duong dan tuong doi; vite.khaosat.config.js base './' + outDir dist-khaosat; `npm run build` cua
   sun_frontend giu nguyen; dist-khaosat bi .gitignore.
3. Co Frontend/dist-khaosat (da chay `npm run build:khaosat`) -> kiem ban build: tai san duong dan tuong doi, co
   chu vi/en/ko, khong /xuat, URL tuyet doi chi la chuoi hang so cua React (namespace w3.org, react.dev/errors —
   khong phai tai nguyen tai ve). Chua co -> BO QUA phan nay, co ghi ly do.
KHONG chay npm (tang 1 khong keo mang / khong build). Chay: python tests/test_khaosat_ui.py (tu thu muc Backend).
"""
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(BACKEND)
FE = os.path.join(ROOT, "Frontend")
SRC = os.path.join(FE, "src", "khaosat")
DIST = os.path.join(FE, "dist-khaosat")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

LANGS = ("vi", "en", "ko")
# Chuoi hang so trong bundle React (namespace SVG/MathML/XML, link giai thich ma loi) — trinh duyet khong tai gi
URL_HANG_SO = ("http://www.w3.org/", "https://react.dev/errors/")
_URL_RX = re.compile(r"(?:https?:)?//[A-Za-z0-9.-]+\.[A-Za-z]{2,}[^\s\"'`)<>]*")
_URL_TUYET_DOI_RX = re.compile(r"https?://[^\s\"'`)<>\\]+")

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def doc(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


# ============================================================================ 1. node --test
node = shutil.which("node")
check("co node trong PATH (can cho node --test)", bool(node))
if node:
    try:
        r = subprocess.run([node, "--test", os.path.join("src", "khaosat", "logic.test.mjs")], cwd=FE,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        r, out = None, "qua 120 s"
    so = {k: int(v) for k, v in re.findall(r"^# (pass|fail|tests) (\d+)$", out, re.M)}
    if r is None or r.returncode != 0 or so.get("fail", 1):
        print(out[-3000:])
    check("node --test ma thoat 0 (%s)" % (r.returncode if r else "qua gio"), r is not None and r.returncode == 0)
    check("node --test 0 ca hong (%s)" % so, so.get("fail") == 0)
    check("node --test chay du 38 nhom (%s)" % so, so.get("pass", 0) >= 38 and so.get("tests") == so.get("pass"))

# ============================================================================ 2. kiem tinh ma nguon
CHU = json.loads(doc(os.path.join(SRC, "chu.json")))
check("chu.json co du vi/en/ko", all(isinstance(CHU.get(lg), dict) and CHU[lg] for lg in LANGS))
_khoa = {lg: set((CHU.get(lg) or {}).keys()) for lg in LANGS}
check("chu.json 3 ngon ngu cung bo khoa (thieu: %s)" % {lg: sorted(_khoa["vi"] ^ _khoa[lg]) for lg in LANGS},
      _khoa["vi"] == _khoa["en"] == _khoa["ko"])
_rong = [(lg, k) for lg in LANGS for k, v in (CHU.get(lg) or {}).items() if not isinstance(v, str) or not v.strip()]
check("chu.json khong chuoi rong (%s)" % _rong[:5], not _rong)
_bien = [k for k in _khoa["vi"] if len({tuple(sorted(re.findall(r"\{(\w+)\}", CHU[lg].get(k, "")))) for lg in LANGS}) > 1]
check("chu.json cung bien {x} o moi ngon ngu (%s)" % _bien, not _bien)
check("chu.json ko khac vi (khong de nguyen tieng Viet)", CHU["ko"]["cam_on"] != CHU["vi"]["cam_on"])

MA = {os.path.basename(p): doc(p) for p in glob.glob(os.path.join(SRC, "*")) if not p.endswith(".test.mjs")}
check("du file giao dien (%s)" % sorted(MA),
      {"index.html", "main.jsx", "App.jsx", "khaosat.css", "logic.js", "chu.json"} <= set(MA))
for _ten, _s in MA.items():
    check("%s: khong goi /xuat" % _ten, "xuat" not in _s)
    check("%s: khong URL ngoai (%s)" % (_ten, _URL_RX.findall(_s)[:3]), not _URL_RX.findall(_s))
_app = MA.get("App.jsx", "")
check("App.jsx: API goi bang duong dan tuong doi (khong goi('/...') / fetch('/...'))",
      not re.search(r"""(?:goi|fetch)\(\s*[`'"]/""", _app))
check("App.jsx: dung du 4 duong API", all(x in _app for x in ("danh-muc?", "cau-hoi?", "'nguoi-tra-loi'", "'tra-loi'")))
check("App.jsx: token khong dat len URL trang (khong history/location.href)",
      "history.replaceState" not in _app and "history.pushState" not in _app and "location.href" not in _app)
# B46b: loi than thien theo ma, khong hien `detail` tho cua server; state loi chi giu khoa chu.json
check("B46b: chu.json bo khoa dang_luu (khong dung)", all("dang_luu" not in CHU[lg] for lg in LANGS))
check("B46b: chu.json co loi_qua_nhanh (429) + loi_may_chu (5xx)",
      all({"loi_qua_nhanh", "loi_may_chu", "loi_link_sai", "loi_luu", "loi_bat_dau"} <= _khoa[lg] for lg in LANGS))
check("B46b: App.jsx khong doc detail cua server", "detail" not in _app)
check("B46b: App.jsx khong dat cau da dich vao state loi (setLoi(t(...)) / setLoiLuu(String(...)))",
      not re.search(r"setLoi(?:Luu)?\(\s*(?:t\(|String\()", _app))
check("B46b: loi / loiLuu dich luc hien (t(loi), t(loiLuu))", "{t(loi)}" in _app and "{t(loiLuu)}" in _app)
# B49b: link tron (khong ?k=), chon mot hoac ca hai nha may
_logic = MA.get("logic.js", "")
check("B49b: khong con loi_thieu_k (chu.json + ma nguon)",
      all("loi_thieu_k" not in CHU[lg] for lg in LANGS) and not any("loi_thieu_k" in s for s in MA.values()))
check("B49b: chu.json co loi_chua_mo_vong + chon_nha_may o ca vi/en/ko",
      all({"loi_chua_mo_vong", "chon_nha_may"} <= _khoa[lg] for lg in LANGS))
check("B49b: loi_chua_mo_vong ko/en khac vi", CHU["ko"]["loi_chua_mo_vong"] != CHU["vi"]["loi_chua_mo_vong"]
      and CHU["en"]["loi_chua_mo_vong"] != CHU["vi"]["loi_chua_mo_vong"])
check("B49b: App.jsx khong ghep k=${enc(k)} vo dieu kien", "k=${enc(k)}&job" not in _app
      and "danh-muc?k=${enc(k)}`" not in _app and "tra-loi?k=" not in _app)
check("B49b: App.jsx khoa localStorage theo vong (khoaVong + chuyenPhienCu)",
      "L.khoaVong(" in _app and "L.chuyenPhienCu(" in _app)
check("B49b: App.jsx gui factories (mang), bat/tat bang boNhaMay",
      "factories" in _app and "L.boNhaMay(" in _app and "setFactory(" not in _app)
check("B49b: logic.js co khoaVong / chuyenPhienCu / boNhaMay",
      all("export function %s(" % f in _logic for f in ("khoaVong", "chuyenPhienCu", "boNhaMay")))

# B50 (khao sat v2): du kieu cau §2, bo kieu v1, gui product, chu dam khong qua innerHTML, token mau bang bien CSS
_css = MA.get("khaosat.css", "")
check("B50: logic.js co ham v2 (moRong, sauKhiLuu, phuThuoc, luaChonRank, nhanMuc, tienDoKhoi, kepSo, buocSo, "
      "tachDam, thayItem, sanPhamMacDinh, canChonSanPham)",
      all("export function %s(" % f in _logic for f in ("moRong", "sauKhiLuu", "phuThuoc", "luaChonRank", "nhanMuc",
                                                         "tienDoKhoi", "kepSo", "buocSo", "tachDam", "thayItem",
                                                         "sanPhamMacDinh", "canChonSanPham")))
_kieu_v1 = [x for x in ("need3", "pick3", "scale5", "current_state", "need3_prompt", "sauKhiLuuTop3")
            if x in _app or x in _logic]
check("B50: App.jsx / logic.js khong con kieu cau v1 (%s)" % _kieu_v1, not _kieu_v1)
_kieu = [x for x in ("'number'", "'choice'", "'multi'", "'scale'", "'pick_list'", "'rank'", "'text'") if x not in _app]
check("B50: App.jsx ve du 7 kieu cau §2 (thieu %s)" % _kieu, not _kieu)
check("B50: App.jsx gui product (nguoi-tra-loi + cau-hoi) va co man chon san pham",
      "product: sanPham" in _app and "&product=" in _app and "'san-pham'" in _app
      # B50b: App chon man dau qua L.manMoDau (goi canChonSanPham trong logic.js)
      and ("L.canChonSanPham(" in _app or ("L.manMoDau(" in _app and "canChonSanPham(dm) ? 'san-pham'" in _logic)))
check("B50: App.jsx doc intro tu /danh-muc", "dm.intro" in _app)
check("B50: App.jsx khong dung dangerouslySetInnerHTML / innerHTML", "innerHTML" not in _app.replace("khong dung innerHTML", ""))
check("B50: App.jsx xoa day chuyen o giao dien + loc hang doi theo khoa bi xoa",
      "L.sauKhiLuu(" in _app and "L.locHangDoi(" in _app and "L.phuThuoc(" in _app)
check("B50: chu.json co chuoi v2 (xep hang, pick_list, so, san pham, tong ket) o ca vi/en/ko",
      all({"xep_hang_goi_y", "da_xep", "chon_danh_sach", "tiep_khong_chon", "khoang_so", "chon_san_pham",
           "da_tra_loi", "tu_luu", "cho_gui", "ho_so"} <= _khoa[lg] for lg in LANGS))
check("B50: chu.json bo khoa v1 khong dung (chon_toi_da_3, voi_cau)",
      all(not ({"chon_toi_da_3", "voi_cau"} & _khoa[lg]) for lg in LANGS))
check("B50: css dung bien mau (--ks-navy, --ks-nhan) + prefers-reduced-motion + focus-visible",
      "--ks-navy:" in _css and "--ks-nhan:" in _css and "prefers-reduced-motion" in _css and ":focus-visible" in _css)
check("B50: css khong font / anh ngoai, khong @import, khong gradient tim",
      "@import" not in _css and "@font-face" not in _css and "url(" not in _css and "gradient" not in _css)
_nho = [m for m in re.findall(r"min-height:\s*(\d+)px", _css) if int(m) < 48 and int(m) != 24]
check("B50: nut / o nhap >= 48 px (min-height nho hon: %s)" % _nho, not _nho)

# B50b (§10): nut Tiep khi xem lai, man Gioi thieu, man Xac nhan gui, da nop (409 / submitted_at)
check("B50b: logic.js co ham §10 (coNutTiep, buocSau, buocTruoc, phanTichGioiThieu, manMoDau, thieuBatBuoc, "
      "tomTatGui, laDaNop, gioNop, nopBai)",
      all("export function %s(" % f in _logic or "export async function %s(" % f in _logic
          for f in ("coNutTiep", "buocSau", "buocTruoc", "phanTichGioiThieu", "manMoDau", "thieuBatBuoc", "tomTatGui",
                    "laDaNop", "gioNop", "nopBai")))
check("B50b loi 1: App.jsx cau tu sang da co dap an co nut Tiep (L.coNutTiep + onTiep, khong gui lai)",
      "L.coNutTiep(" in _app and "onTiep={diTiep}" in _app and "L.buocSau(" in _app)
check("B50b loi 1: App.jsx khong con an nut Tiep vo dieu kien cho cau tu sang",
      re.search(r"\{!tuSang && <button type=\"submit\"[^\n]*\}\s*\n\s*</div>", _app) is None)
check("B50b loi 2: App.jsx co man gioi thieu dung intro qua L.phanTichGioiThieu (khong innerHTML), vao tu man chon "
      "san pham, nut xem lai o ho so",
      "'gioi-thieu'" in _app and "L.phanTichGioiThieu(" in _app and "onXemGioiThieu" in _app
      and "setMan('gioi-thieu')" in _app and "L.manMoDau(" in _app)
check("B50b loi 3: App.jsx co man xac nhan + POST 'nop' qua L.nopBai, 409 -> da nop, man cam-on khong nut sua",
      "'xac-nhan'" in _app and "goi('nop'" in _app and "L.nopBai(" in _app and "L.laDaNop" in _app
      and "'cam-on'" in _app and "man === 'xong'" not in _app)
_cam_on = _app[_app.find("man === 'cam-on'"):]
_cam_on = _cam_on[:_cam_on.find("} else {")]
check("B50b loi 3: man cam-on khong co nut sua / xem lai", "sua_lai" not in _cam_on and "<button" not in _cam_on)
_moi = {"gt_nhan", "gt_bon_phan", "khoi_a", "khoi_b", "khoi_c", "khoi_d", "xem_gioi_thieu", "gui_tieu_de", "gui_goi_y",
        "gui_phan", "gui_da_tra_loi", "gui_thieu", "gui_du", "gui_nut", "dang_gui", "chua_gui_duoc", "loi_nop",
        "da_gui_luc", "da_nop"}
check("B50b: chu.json co chuoi §10 o ca vi/en/ko (thieu %s)" % {lg: sorted(_moi - _khoa[lg]) for lg in LANGS},
      all(_moi <= _khoa[lg] for lg in LANGS))
check("B50b: chuoi §10 ko / en khac vi", all(CHU["ko"][x] != CHU["vi"][x] and CHU["en"][x] != CHU["vi"][x]
                                           for x in ("gui_tieu_de", "gui_nut", "chua_gui_duoc", "gt_bon_phan")))
check("B50b: css co man gioi thieu + xac nhan (ks-gt, ks-bang, ks-thieu)",
      all(x in _css for x in (".ks-gt-chip", ".ks-gt-ds", ".ks-bang", ".ks-thieu-nut")))

# B50c (§11): trang gioi thieu theo mau — gioi_thieu neu co, khong thi intro; icon SVG tu ve dung bo §11.2
sys.path.insert(0, ROOT)
from Khaosat import cau_hoi as _ch  # noqa: E402

_hinh = _app[_app.find("const HINH = {"):]
_hinh = _hinh[:_hinh.find("\n}\n")]
_ten_icon = set(re.findall(r"^  (\w+): <", _hinh, re.M))
check("B50c: App.jsx ve du bo icon §11.2 (thieu %s)" % sorted(set(_ch.GT_ICONS) - _ten_icon),
      set(_ch.GT_ICONS) <= _ten_icon)
check("B50c: icon noi bo cua giao dien bat dau '_' (khong trung ten YAML chon duoc) (%s)"
      % sorted(_ten_icon - set(_ch.GT_ICONS)), all(x.startswith("_") for x in _ten_icon - set(_ch.GT_ICONS)))
check("B50c: icon la <svg> inline aria-hidden, khong ky tu / emoji / anh",
      "<svg" in _app and 'aria-hidden="true" focusable="false"' in _app and "<img" not in _app
      and not re.search(r"[ϟ←-⇿⌀-⏿■-➿\U0001F300-\U0001FAFF]", _app))
check("B50c: App.jsx chon trang gioi thieu qua L.gioiThieuTrang, khong co thi ve intro cu",
      "L.gioiThieuTrang(dm, lang)" in _app and "<ManGioiThieuTrang" in _app and "<ManGioiThieuCu" in _app)
check("B50c: logic.js co gioiThieuTrang", "export function gioiThieuTrang(" in _logic)
check("B50c: man gioi thieu rong (ks-than-rong + thanh dau ks-dau-rong) chi khi man === 'gioi-thieu'",
      "const rong = man === 'gioi-thieu' && !!L.gioiThieuTrang(dm, lang)" in _app
      and "(rong ? ' ks-than-rong' : '')" in _app and "(rong ? ' ks-dau-rong' : '')" in _app)
check("B50c: khong alert() / confirm()", not re.search(r"\b(?:alert|confirm)\(", _app))
_gtm = _app[_app.find("function ManGioiThieuTrang"):_app.find("function ManGioiThieu(")]
check("B50c: trang gioi thieu dung moi khoa §11.2 (khong chu cung trong ma)",
      all("g.%s" % k in _gtm for k in _ch.GT_CHU)
      and all(k in _gtm for k in ("tinh_nang", "chu_de", "buoc", "cach_lam", "muc", "ket_qua", "ghi_chu_dam")))
check("B50c: nut CTA goi onBatDau (sang Ho so)", "onClick={onBatDau}>{g.cta_nut}" in _gtm)
_css_gtm = _css[_css.find(".ks-than.ks-than-rong"):]
check("B50c: css trang mau boc trong .ks-gtm (mau §11.1) + rong ~1100 px",
      "--gtm-navy: #123d6b" in _css_gtm and "#1769aa" in _css_gtm and "#2b86d3" in _css_gtm
      and "#f0f7fd" in _css_gtm and "#cfe1f1" in _css_gtm and re.search(r"max-width: 11\d\dpx", _css_gtm))
_m620 = _css_gtm[_css_gtm.find("@media (max-width: 620px)"):]
check("B50c: <= 620 px an the minh hoa, luoi 1 cot (tu <= 900 px)",
      re.search(r"\.ks-gtm-mock \{\s*display: none;", _m620) is not None
      and re.search(r"@media \(max-width: 900px\)[^@]*\.ks-gtm-luoi \{\s*grid-template-columns: 1fr;", _css_gtm))
check("B50c: thanh dau giu cot 632 px (khong doi theo man gioi thieu)",
      re.search(r"\.ks-dau-trong \{\s*max-width: 632px;", _css) is not None)

# B50c v3 (§12): exclusive, show_if, rank.min, chu thich, {phut}, Ve man gui, bao cau bi tu choi truoc khi nop
check("v3: logic.js co ham §12 (dieuKienDung, chonNhieu, canXep, tachChuThich, phutKhaoSat, thayPhut, themTuChoi, "
      "boTuChoi, tuChoiCon, coNutVeGui)",
      all("export function %s(" % f in _logic for f in ("dieuKienDung", "chonNhieu", "canXep", "tachChuThich",
                                                         "phutKhaoSat", "thayPhut", "themTuChoi", "boTuChoi",
                                                         "tuChoiCon", "coNutVeGui")))
check("v3: show_if trong moRong (boQuaCua) + sauKhiLuu + phuThuoc",
      "q.show_if && !dieuKienDung(q.show_if, answers)" in _logic and "hong = !dieuKienDung(q.show_if, moi)" in _logic
      and "q.show_if.question" in _logic[_logic.find("export function phuThuoc("):])
check("v3: App.jsx multi dung L.chonNhieu + duong ke ks-ke truoc lua chon exclusive",
      "L.chonNhieu(ds, nhap, o.id)" in _app and 'className="ks-ke"' in _app and "o.exclusive" in _app)
check("v3: App.jsx rank hien 'xep_du' tu L.canXep", "L.canXep(q, dsRank.length)" in _app and "t('xep_du'" in _app)
check("v3: App.jsx chu thich duoi cau qua L.tachChuThich (hint + text), khong con {q.hint} tho",
      "L.tachChuThich(q)" in _app and "ks-chuthich" in _app and "{q.hint}" not in _app)
check("v3: App.jsx nut Ve man gui (L.coNutVeGui + ve_man_gui), traLoi(value, veGui)",
      "L.coNutVeGui(xemLai, steps, answers)" in _app and "t('ve_man_gui')" in _app and "veGui = false" in _app)
check("v3: App.jsx bao cau bi tu choi truoc khi nop (L.themTuChoi o luu + xaHangDoi, nopBai nhan tuChoi/vanGui)",
      _app.count("L.themTuChoi(") >= 3 and "L.tuChoiCon(tuChoiRef.current, cur.steps), vanGui" in _app
      and "'loi_tu_choi'" in _app and "'gui_van'" in _app)
check("v3: App.jsx {phut} cua gioi thieu tu so_giay (L.phutKhaoSat(bo))",
      "phut={L.phutKhaoSat(bo)}" in _app and "L.gioiThieuTrang(dm, lang, phut)" in _app and "L.thayPhut(" in _app)
_v3 = {"ve_man_gui", "xep_du", "tu_choi_nhan", "loi_tu_choi", "gui_van"}
check("v3: chu.json co chuoi §12 o ca vi/en/ko (thieu %s)" % {lg: sorted(_v3 - _khoa[lg]) for lg in LANGS},
      all(_v3 <= _khoa[lg] for lg in LANGS))
check("v3: chuoi §12 ko / en khac vi", all(CHU["ko"][x] != CHU["vi"][x] and CHU["en"][x] != CHU["vi"][x] for x in _v3))
check("v3: css co .ks-ke, .ks-lua-rieng, .ks-chuthich, .ks-ve-gui, .ks-tuchoi",
      all(x in _css for x in (".ks-ke {", ".ks-lua-rieng", ".ks-chuthich {", ".ks-ve-gui {", ".ks-tuchoi")))

_vc = doc(os.path.join(FE, "vite.khaosat.config.js"))
check("vite.khaosat.config.js: base './'", re.search(r"base:\s*'\./'", _vc) is not None)
check("vite.khaosat.config.js: root src/khaosat, outDir dist-khaosat",
      "'src/khaosat'" in _vc and "'dist-khaosat'" in _vc)
check("vite.khaosat.config.js: dev proxy -> :18082", "localhost:18082" in _vc)
_pkg = json.loads(doc(os.path.join(FE, "package.json")))["scripts"]
check("package.json: build sun_frontend giu nguyen 'vite build'", _pkg.get("build") == "vite build")
check("package.json: build:khaosat", _pkg.get("build:khaosat") == "vite build --config vite.khaosat.config.js")
check("Frontend/.gitignore co dist-khaosat", "dist-khaosat" in doc(os.path.join(FE, ".gitignore")).split())

# ============================================================================ 3. ban build (neu co)
_html_p = os.path.join(DIST, "index.html")
if not os.path.isfile(_html_p):
    print("BO QUA kiem tinh ban build — chua co Frontend/dist-khaosat/index.html "
          "(chay `npm ci && npm run build:khaosat` trong Frontend/; tang 1 khong tu build)")
else:
    _html = doc(_html_p)
    _ref = re.findall(r"""(?:src|href)=["']([^"']+)["']""", _html)
    check("index.html co tai san (%s)" % _ref, len(_ref) >= 2)
    check("index.html: tai san duong dan tuong doi ./ (%s)" % _ref, _ref and all(x.startswith("./") for x in _ref))
    check("index.html: khong URL ngoai", not _URL_RX.findall(_html))
    _tai = [p for p in glob.glob(os.path.join(DIST, "**", "*"), recursive=True) if os.path.isfile(p)]
    _js = "".join(doc(p) for p in _tai if p.endswith(".js"))
    _css = "".join(doc(p) for p in _tai if p.endswith(".css"))
    check("ban build co js + css", bool(_js) and bool(_css))
    for _p in _tai:
        _s = doc(_p) if _p.endswith((".js", ".css", ".html")) else ""
        _ngoai = sorted({u for u in _URL_TUYET_DOI_RX.findall(_s) if not u.startswith(URL_HANG_SO)})
        check("%s: URL tuyet doi chi la hang so React (%s)" % (os.path.relpath(_p, FE), _ngoai[:3]), not _ngoai)
        check("%s: khong /xuat" % os.path.relpath(_p, FE), "xuat" not in _s)
    check("css: khong @import / url() ra ngoai", "@import" not in _css and not re.search(r"url\(\s*['\"]?(?:https?:)?//", _css))
    for lg in LANGS:
        check("ban build co chu %s (%s)" % (lg, CHU[lg]["cam_on_tieu_de"]),
              CHU[lg]["cam_on_tieu_de"] in _js and CHU[lg]["tieu_de"] in _js)
    check("ban build goi API tuong doi", "danh-muc?" in _js and "cau-hoi?" in _js and "nguoi-tra-loi" in _js)

# ============================================================================ 4. ca pha cua tester (tests/khaosat_pha.test.mjs)
if node:
    try:
        r = subprocess.run([node, "--test", os.path.join("tests", "khaosat_pha.test.mjs")], cwd=BACKEND,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        out = r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        r, out = None, "qua 120 s"
    for _dong in re.findall(r"^not ok \d+ - (.*)$", out, re.M):
        print("  hong:", _dong)
    so = {k: int(v) for k, v in re.findall(r"^# (pass|fail|tests) (\d+)$", out, re.M)}
    check("ca pha tester: node --test tests/khaosat_pha.test.mjs 0 ca hong (%s)" % so,
          r is not None and r.returncode == 0 and so.get("fail") == 0 and so.get("pass", 0) >= 48)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
