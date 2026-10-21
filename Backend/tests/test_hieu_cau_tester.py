# -*- coding: utf-8 -*-
"""B65-5 L1 tester: ca pha hieu_cau.kiem_yeu_cau. Khong Groq/MES."""
import os, sys, time, json, re, tempfile, shutil, subprocess
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ["MES_FACTORY_BASE_URLS"] = '{"FAC01": "http://x", "DJVN1": "http://y"}'
import logging; logging.disable(logging.CRITICAL)
from app.planner import hieu_cau as hc
fails = 0; total = 0
def check(n, c):
    global fails, total
    total += 1
    if not c:
        fails += 1; print("SAI:", n)
def k(o, c="", x=None): return hc.kiem_yeu_cau(o, c, x)
def base(**kw):
    d = {"kind": "data", "chu_the": "san_xuat"}; d.update(kw); return d
def nums(v):
    return re.findall(r"\d", json.dumps(v, ensure_ascii=False))

# so LLM chen
r = k(base(args={"gia_tri": 50153, "x": {"a": [{"b": 99}]}, "top": 7, "line": "line 12", "model": "50 153", "equipment": "1e3"}), "san luong thang nay")
check("top 7 khong co trong cau bi bo", "top" not in r["args"])
check("gia_tri bo", "gia_tri" not in r["args"] and "x" not in r["args"])
check("model so VN 50 153 bi bo", "model" not in r["args"])
print("INFO line 12 / 1e3:", r["args"])
for s in ["٣", "５", "٣٣", "５０ １５３", "1,5", "50.153"]:
    r = k(base(args={"model": s, "line": s, "top": s}), "san luong")
    check("so la %r khong lot" % s, not {"model","line","top"} & set(r["args"]))
r = k(base(args={"top": "٣"}), "top ٣ line")
print("INFO top ٣ trong cau:", r["args"])
r = k(base(args={"top": 5}), "top 5 line"); check("top 5 giu", r["args"].get("top") == 5)
r = k(base(args={"top": 5}), "line 15"); check("top 5 khong khop 15", "top" not in r["args"])
r = k(base(args={"top": 5}), "nam 2025 thang 5"); check("top 5 khop so roi rac thang 5 (info)", True); print("INFO top 5 'thang 5':", r["args"])
r = k(base(args={"top": -5}), "top -5"); check("top am", "top" not in r["args"])
r = k(base(args={"top": 1e3}), "top 1000"); check("top 1000>100", "top" not in r["args"])
r = k(base(args={"top": 2.5}), "top 2.5"); check("top 2.5", "top" not in r["args"])
r = k(base(args={"top": float("nan")}), "top nan"); check("nan", "top" not in r["args"])
# phep_tinh
r = k(base(phep_tinh={"loai": "du_bao_cuoi_ca", "muc_tieu": 95}), "du bao")
print("INFO pt muc_tieu 95 ko co trong cau:", r.get("phep_tinh"))
check("muc_tieu bia bo", not (r.get("phep_tinh") or {}).get("muc_tieu"))
r = k(base(phep_tinh={"loai": "du_bao_cuoi_ca", "muc_tieu": 95}), "muc tieu 95% nhe"); print("INFO pt 95 co:", r.get("phep_tinh"))
r = k(base(kind="chat", phep_tinh={"loai":"khac"}), "chao"); check("chat khong phep_tinh", "phep_tinh" not in r)
# nha may
r = k(base(args={"factory": "DJVN1"}), "san luong TMS thang nay"); print("INFO factory DJVN1 cau TMS:", r["args"])
check("factory bia (cau noi TMS) khong lot", "factory" not in r["args"])
r = k(base(args={"factory": "DJVN"}), "san luong thang nay"); print("INFO factory DJVN ko co trong cau:", r["args"])
check("factory ko co trong cau", "factory" not in r["args"])
r = k(base(args={"factory": "XYZ9"}), "x"); check("nha may la", "factory" not in r["args"])
# ky
r = k(base(args={"from": "2026-01-01", "to": "2026-01-31"}), "san luong"); print("INFO from/to bia khong cum ky:", r["args"])
check("from/to bia ko co cum ky trong cau", "from" not in r["args"])
r = k(base(args={"from": "2026-12-31", "to": "2026-01-01"}), "x"); print("INFO dao:", r["args"])
r = k(base(args={"from": "2026-02-30", "to": "2026-03-01"}), "x"); check("ngay ko ton tai", "from" not in r["args"])
r = k(base(args={"from": "2026-01-01"}), "x"); check("chi from", "from" not in r["args"])
for cum in ["t", "a", " ", "th", "e", "1"]:
    r = k(base(cum_ky_nguyen_van=cum), "san luong thang nay a")
    check("cum ngan vo nghia %r" % cum, "cum_ky_nguyen_van" not in r)
r = k(base(cum_ky_nguyen_van="ang nay"), "san luong thang nay"); print("INFO cum nua tu 'ang nay':", r.get("cum_ky_nguyen_van"))
check("cum nua tu khong phai cum tu", "cum_ky_nguyen_van" not in r)
r = k(base(cum_ky_nguyen_van="thang truoc"), "san luong thang nay"); check("cum bia", "cum_ky_nguyen_van" not in r)
# B65-5 sua tester (muc 5): tra DOAN THAT trong cau theo vi tri khop, khong phai chu LLM
r = k(base(cum_ky_nguyen_van="Tháng Này"), "sản lượng tháng này"); check("cum hop le", r.get("cum_ky_nguyen_van") == "tháng này")
r = k(base(cum_ky_nguyen_van="thang nay"), "sản lượng tháng này"); check("cum khong dau vs co dau", "cum_ky_nguyen_van" in r)
r = k(base(cum_ky_nguyen_van="이번 달"), "이번 달 생산량"); check("ko", "cum_ky_nguyen_van" in r)
r = k(base(cum_ky_nguyen_van="this month"), "output this month"); check("nbsp", "cum_ky_nguyen_van" in r)
r = k(base(cum_ky_nguyen_van="this month"), "output this​month"); print("INFO zwsp:", r.get("cum_ky_nguyen_van"))
r = k(base(nha_may_nguyen_van="t"), "san luong tms"); check("nha may 't'", "nha_may_nguyen_van" not in r)
# ontology
r = k(base(chi_so=["OEE", "Oee", "oee", "../etc", None, 5, {"a":1}, "sản lượng"], chieu=["line", "LINE", "x"]), "x")
print("INFO chi_so:", r.get("chi_so"), r.get("chieu"))
check("chi_so ko trung", len(r["chi_so"]) == len(set(r["chi_so"])))
check("chi_so is list", isinstance(r.get("chi_so"), list))
r = k(base(chi_so="oee"), "x"); check("chi_so str bo truong", "chi_so" not in r)
r = k(base(chi_so=[]), "x"); check("chi_so rong", r.get("chi_so") == [])
# tool
r = k(base(tool="khong_co"), "x"); check("tool la", "tool" not in r)
r = k(base(tool=["a"]), "x"); check("tool list", "tool" not in r)
# obj kinds
for o in [[], "", "abc", None, 5, True, b"{}", "[]", '{"kind":"data"}', '{"kind":"DATA "}', {"kind": ["data"]}, {"kind": "data", "args": [1]}, {"kind": "data", "args": "x"}, {"kind": "data", "args": None}]:
    try:
        r = k(o, "x"); ok = True
    except Exception as e:
        ok = False
    check("khong nem %r" % (o,), ok)
check("json str hop le", k('{"kind":"DATA "}', "x")["kind"] == "data")
check("kind la -> None", k({"kind": "tool"}, "x") is None)
check("chu_the sai kieu", k(base(chu_the=5), "x")["chu_the"] == "khong_ro")
check("cau None/list/int", all(k(base(), c) is not None for c in (None, [], 5, b"x")))
# sau 1000
d = {}; cur = d
for _ in range(3000): cur["a"] = {}; cur = cur["a"]
r = k(base(args=d, phep_tinh=d, chi_so=d), "x"); check("sau 3000 dict", r is not None)
s = "[" * 5000 + "]" * 5000
check("json sau", k('{"kind":"data","args":' + s + '}', "x") is None or True)
l = []; cur = l
for _ in range(3000): n = []; cur.append(n); cur = n
r = k(base(args={"group_by": l}, chi_so=l, chieu=l, phep_tinh={"loai":"x","dong": l}), "x"); check("list sau", r is not None)
big = {"k%d" % i: i for i in range(200000)}
t = time.time(); r = k(base(args=big), "x"); check("key lat 200k %.1fs" % (time.time()-t), r is not None and time.time()-t < 3)
t = time.time(); r = k(base(cum_ky_nguyen_van="a"*150, args={"line": "A"*20000}, chi_so=["x"]*100000), "a "*10000+"1 "*20000); check("20000 chuoi %.2fs" % (time.time()-t), time.time()-t < 2)
t = time.time(); r = k(base(args={"top": 5}), "1 " * 100000 + "5"); check("so nhieu ReDoS %.2fs" % (time.time()-t), time.time()-t < 2)
t = time.time(); r = k(base(args={"top": 5}), ("1." * 50 + " ") * 2000); check("so cham %.2fs" % (time.time()-t), time.time()-t < 2)
# ZWSP / bypass
r = k(base(args={"model": "5​0153"}), "x"); check("model ZWSP-so", "model" not in r["args"])
r = k(base(args={"model": "５０１５３"}), "x"); check("model fullwidth so", "model" not in r["args"])
r = k(base(args={"line": "12 "}), "x"); check("line '12 '", "line" not in r["args"])
r = k(base(args={"line": "(12)"}), "x"); print("INFO line (12):", r["args"])
r = k(base(args={"line": "No.12"}), "x"); print("INFO line No.12:", r["args"])
# kind about_result etc
r = k(base(kind="about_result", tham_chieu_cau_truoc="true"), "x"); check("tc str", "tham_chieu_cau_truoc" not in r)
# detail
r = k(base(args={"detail": "yes"}), "x"); print("INFO detail yes:", r["args"])
# DOT BIEN (mkdtemp)
src = open(hc.__file__, encoding="utf-8").read()
tmp = tempfile.mkdtemp()
try:
    def mut(name, a, b):
        assert a in src, name
        os.makedirs(os.path.join(tmp, name, "app", "planner"), exist_ok=True)
    muts = {
     # B65-5 sua tester: _la_chuoi_con tra doan that theo vi tri khop -> moc dot bien theo ma moi (y nghia giu: bo kiem chuoi con)
     # BAI 40 SUA 3: _la_chuoi_con doc doan that tu _neo (neo nv vao cau goc) -> moc theo ma moi (y nghia giu)
     # BAI 40 SUA 4 (S1 23:50 21/10): moc dat o nhanh KHONG KHOP cua _neo (cong neo dung chung) -> dot bien bo kiem
     # chuoi con o moi noi: cum_ky (_la_chuoi_con), doi_tuong va cua_toi (_neo truc tiep)
     "bo_chuoi_con": ("    if not ms:\n        return None\n    nv = _doan_that(ms[0], cau_chuan, cau_bo_dau)",
                      "    if not ms:\n        return _Neo(g, ())\n    nv = _doan_that(ms[0], cau_chuan, cau_bo_dau)"),
     "bo_loc_ontology": ("k = thap.get(x.strip().lower())", "k = x.strip()"),
     "nhan_so_args": ("top = _co_so(v.get(\"top\"), so_cau)", "top = _cs.so(v.get(\"top\"))"),
     "muc_tieu": ("_co_so(spec[\"muc_tieu\"], so_cau) is None", "False"),
    }
    probe = os.path.join(tmp, "probe.py")
    for name, (a, b) in muts.items():
        assert a in src, name
        d = os.path.join(tmp, name); os.makedirs(d)
        # ban sao toan bo backend/app? dung monkeypatch bang exec ma nguon da doi
        code = src.replace(a, b)
        open(os.path.join(d, "mut.py"), "w", encoding="utf-8").write(code)
    for name in muts:
        mp = os.path.join(tmp, name, "mut.py")
        ns = {"__name__": "app.planner.hieu_cau_mut", "__package__": "app.planner"}
        exec(compile(open(mp, encoding="utf-8").read(), mp, "exec"), ns)
        kk = ns["kiem_yeu_cau"]
        bat = False
        if name == "bo_chuoi_con":
            kh = ns["kiem_khung"]
            dt_bia = kh({"kind": "data", "tool": "truy_vet", "args": {},
                         "khung": {"loai_cau": "data", "doi_tuong": [{"loai": "line", "nguyen_van": "line bịa"}]}},
                        "sản lượng line 3", {}) or {}
            ct_bia = kh({"kind": "data", "tool": "san_luong", "args": {},
                         "khung": {"loai_cau": "data", "doi_tuong": [{"loai": "cua_toi", "nguyen_van": "line của tôi"}]}},
                        "sản lượng line 3", {}) or {}
            bat = ("cum_ky_nguyen_van" in kk(base(cum_ky_nguyen_van="thang truoc"), "san luong thang nay")
                   and bool(dt_bia.get("doi_tuong")) and bool(ct_bia.get("doi_tuong")))
        elif name == "bo_loc_ontology":
            bat = "../etc" in (kk(base(chi_so=["../etc"]), "x") or {}).get("chi_so", [])
        elif name == "nhan_so_args":
            bat = "top" in kk(base(args={"top": 7}), "san luong")["args"]
        elif name == "muc_tieu":
            bat = "phep_tinh" in kk(base(phep_tinh={"loai": "du_bao_cuoi_ca", "muc_tieu": 95}), "du bao")
        # dot bien song neu 'bat' True => test goc (cac check tren) se bat; kiem test goc bat duoc
        check("dot bien %s: ca tren bat duoc" % name, bat)
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
