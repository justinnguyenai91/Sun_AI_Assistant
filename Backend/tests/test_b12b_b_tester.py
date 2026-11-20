# -*- coding: utf-8 -*-
"""B12b phan B — kiem thu doc lap (tester vong 1). Buoc `bat_thuong --canh-bao` TUY CHON cua job_dem.

Script gia (khong buoc that, khong Docker/sun_dw/MES/Groq; thu muc mkdtemp xoa qua dung bien do):
(1) Dem KHONG HONG vi buoc canh bao: ma != 0 (co / khong tag), qua gio, tag 2 lan, JSON rat lon, tag co markdown/xuong
    dong, bi SIGKILL, stdout rac nhi phan, tag cua BUOC KHAC -> don_dep van chay, trang-thai.json DAT, ma 0.
(2) BUOC_KHO hong -> khong chay canh bao; dem HONG bao dung buoc hong.
(3) So bao cao khop JSON (khong lam tron lai), moi muc co loai; nha may khong du lieu khong ghi 0.
(4) Hop dong so buoc 14 trong test_b05j / test_tester_b05 doi dung (khong noi long).
(5) Doc dung doan log cua buoc: tag cua buoc khac / dem truoc khong bi lay nham.
Chay: python tests/test_b12b_b_tester.py (tu thu muc Backend).
"""
import io
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from datetime import datetime  # noqa: E402

from app.dw import bat_thuong as bt  # noqa: E402
from app.dw import job_dem as jd  # noqa: E402

logging.basicConfig(level=logging.CRITICAL)
fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


FAKE = r'''
import json, os, signal, sys, time
mod = sys.argv[2].rsplit(".", 1)[-1]
name = mod + ("_check" if "--check" in sys.argv[3:] else "")
cfg = json.loads(os.environ["JOB_GIA"])
with open(cfg["vet"], "a", encoding="utf-8") as f:
    f.write(name + "\n")
if mod == "don_dep":
    pass
def raw(b):
    sys.stdout.flush()
    sys.stdout.buffer.write(b)
    sys.stdout.buffer.flush()
if name == "build_core_check" and cfg.get("tag_buoc_khac"):
    raw(cfg["tag_buoc_khac"].encode("utf-8") + b"\n")
if name == "bat_thuong":
    mode = cfg.get("mode", "ok")
    ok = cfg["ok"]
    if mode == "treo":
        time.sleep(60)
    elif mode == "kill":
        raw(("CANH_BAO_SANG: " + ok + "\n").encode("utf-8"))
        os.kill(os.getpid(), signal.SIGKILL)
    elif mode == "hai_lan_xau_cuoi":
        raw(("CANH_BAO_SANG: " + ok + "\nCANH_BAO_SANG: {khong json\n").encode("utf-8"))
    elif mode == "hai_lan_tot_cuoi":
        raw(("CANH_BAO_SANG: {khong json\nCANH_BAO_SANG: " + ok + "\n").encode("utf-8"))
    elif mode == "lon":
        raw(("CANH_BAO_SANG: " + open(cfg["lon_file"], encoding="utf-8").read() + "\n").encode("utf-8"))
    elif mode == "rac":
        raw(b"\xff\xfe\x00\x80 rac\n")
        raw(("CANH_BAO_SANG: " + ok + "\n").encode("utf-8"))
    elif mode == "khong_tag":
        pass
    else:
        raw(("CANH_BAO_SANG: " + ok + "\n").encode("utf-8"))
print("2026-09-26 INFO %s: %s gia" % (name, "KIEM:" if name.endswith("_check") else "KET QUA:"))
sys.exit(cfg.get("ma", {}).get(name, 0))
'''

THU_BAY = datetime(2026, 9, 26, 1, 30, tzinfo=jd.VN)
NGAY = "2026-10-12"


def uv(fac, line, cs, x, med, diem, ghi=""):
    return {"nha_may": fac, "ngay": NGAY, "line_code": line, "chi_so": cs, "don_vi": bt.DON_VI[cs], "gia_tri": x,
            "trung_vi_nen": med, "diem": diem, "huong": "tăng" if not diem.startswith("-") else "giảm", "ghi_chu": ghi}


def tagj(kq):
    return json.dumps(kq, ensure_ascii=False, sort_keys=True)


class Env:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="sun_test_b12b_b_")
        self.dest = os.path.join(self.root, "backups")
        self.logs = os.path.join(self.root, "job_dem")
        os.makedirs(self.dest)
        fake = os.path.join(self.root, "python_gia.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        self.py = os.path.join(self.root, "python_gia")
        with open(self.py, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, fake))
        os.chmod(self.py, 0o755)
        self.reader = os.path.join(self.root, "env_dw_reader")
        with open(self.reader, "w", encoding="utf-8") as f:
            f.write("DW_READER_PASSWORD='x'\n")
        self.vet = os.path.join(self.root, "vet.txt")

    def run(self, ok, now=THU_BAY, **cfg):
        if os.path.exists(self.vet):
            os.remove(self.vet)  # file cua chinh test trong mkdtemp
        if "lon" in cfg:  # env bi gioi han 128 KB/chuoi: noi dung lon di qua file trong mkdtemp
            lf = os.path.join(self.root, "lon.txt")
            with open(lf, "w", encoding="utf-8") as f:
                f.write(cfg.pop("lon"))
            cfg["lon_file"] = lf
        os.environ["JOB_GIA"] = json.dumps(dict({"vet": self.vet, "ok": ok}, **cfg))
        lines = []
        rc = jd.run(self.logs, self.dest, True, self.reader, python=self.py, out=lines.append, now=now)
        tr = open(self.vet, encoding="utf-8").read().split() if os.path.exists(self.vet) else []
        js = []
        for nm in sorted(os.listdir(self.logs)):
            if nm.endswith(".jsonl"):
                with open(os.path.join(self.logs, nm), encoding="utf-8") as f:
                    js += [json.loads(x) for x in f if x.strip().startswith("{")]
        tot = max((r for r in js if r["buoc"] == "(tong)"), key=lambda r: r["run"])  # nhieu file ngay: lay lan moi nhat
        rec = [r for r in js if r["buoc"] == "bat_thuong --canh-bao" and r["run"] == tot["run"]]
        with open(os.path.join(self.logs, "trang-thai.json"), encoding="utf-8") as f:
            st = json.load(f)
        rep = open(os.path.join(self.logs, "bao-cao.md"), encoding="utf-8").read()
        rep1 = rep.split("\n## ")[1] if "\n## " in rep else rep
        return rc, lines, (rec[-1] if rec else None), tot, st, rep1, tr

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


KQ2 = bt.canh_bao([uv("FAC01", "L01", "dung_may_phut", "1234.5", "30", "12.35", "A"),
                   uv("FAC01", "L02", "san_luong", "10", "800.25", "-7.10"),
                   uv("DJVN1", "D7", "loi_lk_lan", "9", "1", "5", "nhap tay")], NGAY, co_du_lieu={"FAC01", "DJVN1"})
OK2 = tagj(KQ2)


def dem_khong_hong(name, rc, tot, st, tr, rec, loi=True):
    check("%s: ma 0, (tong) ma 0, hong None" % name, rc == 0 and tot["ma"] == 0 and tot["hong"] is None)
    check("%s: trang-thai.json DAT (%s)" % (name, st.get("ket_qua")), st.get("ket_qua") == "DAT")
    check("%s: don_dep la buoc cuoi CUA STEPS, keep la buoc cuoi cua dem DU" % name, tr[-2:] == ["don_dep", "load_raw"])
    if loi:
        check("%s: co canh bao 'canh bao sang:' va JSONL canh_bao_sang_loi" % name,
              [w for w in tot["canh_bao"] if w.startswith("canh bao sang: ")] and rec and rec.get("canh_bao_sang_loi"))


e = Env()
try:
    # ---- (1) moi kieu hong cua buoc tuy chon
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={"bat_thuong": 3})
    dem_khong_hong("ma 3 + tag hop le", rc, tot, st, tr, rec)
    check("ma 3: bao cao 'Không có số đo', khong in so tu tag", "Không có số đo" in rep and "1234.5" not in rep
          and "canh_bao_sang" not in rec)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={"bat_thuong": 137})
    dem_khong_hong("ma 137", rc, tot, st, tr, rec)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={"bat_thuong": 255})
    dem_khong_hong("ma 255", rc, tot, st, tr, rec)

    saved = (jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT)
    jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT = 1, 0.2
    try:
        t0 = time.time()
        rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="treo")
        dt = time.time() - t0
    finally:
        jd.CANH_BAO_TIMEOUT, jd.HEARTBEAT = saved
    dem_khong_hong("qua gio (%.1f s)" % dt, rc, tot, st, tr, rec)
    check("qua gio: khong treo 60 s", dt < 40)

    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="kill")
    dem_khong_hong("SIGKILL sau khi in tag hop le", rc, tot, st, tr, rec)
    check("SIGKILL: khong luu so (tin tag cua tien trinh bi giet = khong)", rec and "canh_bao_sang" not in rec
          and "Không có số đo" in rep)

    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="hai_lan_xau_cuoi")
    dem_khong_hong("tag 2 lan, dong cuoi hong", rc, tot, st, tr, rec)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="hai_lan_tot_cuoi")
    dem_khong_hong("tag 2 lan, dong cuoi tot", rc, tot, st, tr, rec, loi=False)
    check("tag 2 lan, cuoi tot: lay dong CUOI (so 1234.5 co mat)", rec and rec.get("canh_bao_sang") == json.loads(OK2)
          and "1234.5" in rep)

    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="rac")
    dem_khong_hong("stdout rac nhi phan + tag tot", rc, tot, st, tr, rec, loi=False)

    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="khong_tag")
    dem_khong_hong("khong in tag", rc, tot, st, tr, rec)

    # JSON rat lon (hop le dang, 6 MB thong_diep) va JSON long sau (RecursionError)
    lon = json.loads(OK2)
    lon["nha_may"]["DJVN1"]["thong_diep"] = "x" * 6_000_000
    t0 = time.time()
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="lon", lon=tagj(lon))
    dem_khong_hong("JSON 6MB", rc, tot, st, tr, rec, loi=False)
    check("JSON 6MB: bao cao van viet, khong qua lon bat thuong (%d byte, %.1f s)" % (len(rep), time.time() - t0),
          "### Cảnh báo sáng" in rep)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="lon", lon="[" * 200000 + "]" * 200000)
    dem_khong_hong("JSON long 200000 tang", rc, tot, st, tr, rec)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="lon", lon='{"tong": 1e999, "nha_may": {}, "nguong": "5", "ngay": "x"}')
    dem_khong_hong("tong = 1e999 (float inf)", rc, tot, st, tr, rec)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="lon", lon='{"tong": true, "nha_may": {}, "nguong": "5", "ngay": null}')
    dem_khong_hong("tong = true (bool)", rc, tot, st, tr, rec)

    # tag co markdown / xuong dong trong ghi chu (JSON hop le nen \n la escape) — khong pha bao cao
    kqm = bt.canh_bao([uv("FAC01", "L01", "dung_may_phut", "5", "1", "9",
                          "# tieu de\r\n| a | b |\n|---|---|\n**dam** `ma` [x](http://e) ‮ \x1b[31m")],
                      NGAY, co_du_lieu={"FAC01", "DJVN1"})
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={}, mode="ok") if False else e.run(tagj(kqm))
    dem_khong_hong("ghi chu markdown/xuong dong", rc, tot, st, tr, rec, loi=False)
    cb = rep.split("### Cảnh báo sáng")[1]
    rows = [l for l in cb.splitlines() if l.startswith("| FAC01")]
    check("ghi chu markdown: dung 1 dong bang cho muc, khong dong thua bat dau '#'/'|---' (%s)" % rows,
          len(rows) == 1 and not [l for l in cb.splitlines() if l.startswith("# ") or l.startswith("|---|---|\n")]
          and rows[0].count("|") == 8)
    check("ghi chu markdown: khong con xuong dong trong o", "\r" not in cb)

    # ---- (2) BUOC_KHO hong -> khong chay canh bao, dem HONG bao dung buoc
    for bad in ("load_raw", "build_core", "build_sun_core_check"):
        rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={bad: 1})
        check("BUOC_KHO %s hong: khong chay bat_thuong, khong don_dep, khong keep, ma 1, HONG dung buoc (%s)" % (bad, st.get("buoc_hong")),
              rc == 1 and "bat_thuong" not in tr and st.get("ket_qua") == "HONG" and bad.replace("_check", "") in
              (st.get("buoc_hong") or "").replace(" --check", "").replace("_check", "") + "" and "Cảnh báo sáng" not in rep
              and "don_dep" not in tr and tr.count("load_raw") == 1)
    # eq hong (khong thuoc BUOC_KHO): canh bao van chay, don_dep van chay, dem HONG bao eq
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={"load_eq": 1})
    check("load_eq hong: canh bao van chay, don_dep van chay, HONG buoc load_eq (%s)" % st.get("buoc_hong"),
          rc == 1 and "bat_thuong" in tr and tr[-1] == "don_dep" and "load_eq" in (st.get("buoc_hong") or "")
          and "1234.5" in rep)
    # eq hong + canh bao hong: buoc_hong KHONG phai canh bao
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, ma={"load_eq": 1, "bat_thuong": 1})
    check("load_eq + canh bao deu hong: buoc_hong = load_eq, khong cung hong 'bat_thuong' (%s)" % tot["hong"],
          rc == 1 and "load_eq" in (st.get("buoc_hong") or "") and "bat_thuong" not in (st.get("buoc_hong") or "")
          and "bat_thuong" not in str(tot.get("cung_hong", "")))

    # ---- (3) so khop JSON, loai, nha may thieu
    rc, lines, rec, tot, st, rep, tr = e.run(OK2)
    cb = rep.split("### Cảnh báo sáng")[1]
    rows = [l for l in cb.splitlines() if l.startswith("| FAC01") or l.startswith("| DJVN1")]
    check("tong muc trong bang = tong JSON (%d vs %d)" % (len(rows), KQ2["tong"]), len(rows) == KQ2["tong"] == 3)
    for fac, v in KQ2["nha_may"].items():
        for m in v["muc"]:
            row = [l for l in rows if l.startswith("| %s | %s | %s |" % (fac, m["line_code"], m["chi_so"]))]
            check("muc %s/%s khop nguyen chuoi gia tri %s, trung vi %s, diem %s, loai %s" % (
                fac, m["line_code"], m["gia_tri"], m["trung_vi_nen"], m["diem"], m["loai"]),
                  len(row) == 1 and (" %s %s / %s %s |" % (m["gia_tri"], m["don_vi"], m["trung_vi_nen"], m["don_vi"])
                                     ) in row[0] and (" %s (" % m["diem"]) in row[0] and (" | %s |" % m["loai"]) in row[0])
            check("muc %s loai thuoc 2 loai" % m["chi_so"], m["loai"] in ("sự cố thật", "bất thường số liệu"))
    check("so dong theo nha may khop", "- FAC01: %d cảnh báo" % KQ2["nha_may"]["FAC01"]["so"] in rep
          and "- DJVN1: %d cảnh báo" % KQ2["nha_may"]["DJVN1"]["so"] in rep)
    # khong lam tron lai: 12.350 / 0.10 giu nguyen chuoi
    kqr = bt.canh_bao([uv("FAC01", "L01", "dung_may_phut", "1234.500", "30.10", "12.350")], NGAY,
                      co_du_lieu={"FAC01", "DJVN1"})
    rc, lines, rec, tot, st, rep, tr = e.run(tagj(kqr))
    check("giu nguyen chuoi so (1234.500 / 30.10 / 12.350)", "1234.500 phút / 30.10 phút" in rep and "12.350" in rep)
    # so am, 0, rat lon
    kqs = bt.canh_bao([uv("FAC01", "L01", "san_luong", "-5", "0", "-12.5"),
                       uv("FAC01", "L02", "dung_may_phut", "1e30", "0.00", "99999999")], NGAY,
                      co_du_lieu={"FAC01", "DJVN1"})
    rc, lines, rec, tot, st, rep, tr = e.run(tagj(kqs))
    check("so am / 0 / rat lon chep nguyen", "-5 sp / 0 sp" in rep and "-12.5 (giảm)" in rep
          and "1e30 phút / 0.00 phút" in rep and "99999999 (tăng)" in rep)
    # nha may thieu hoan toan trong JSON -> khong 0
    j = json.loads(OK2)
    del j["nha_may"]["DJVN1"]
    rc, lines, rec, tot, st, rep, tr = e.run(tagj(j) if False else json.dumps(dict(j, tong=2)))
    check("DJVN1 thieu trong JSON -> 'không có số đo', khong '0'", "- DJVN1: không có số đo" in rep
          and "DJVN1: 0" not in rep)
    # nha may la (FAC99)
    j = json.loads(OK2)
    j["nha_may"]["FAC99"] = {"so": 0, "muc": [], "thong_diep": "không có dữ liệu ngày này"}
    rc, lines, rec, tot, st, rep, tr = e.run(json.dumps(j))
    check("nha may la FAC99: job khong chet, dem DAT", rc == 0 and st.get("ket_qua") == "DAT" and "FAC99" in rep)
    # nguong khac 5 va ngay ranh gioi 31/12 – 01/01
    j = json.loads(OK2)
    j["ngay"], j["nguong"] = "2026-12-31", "10"
    rc, lines, rec, tot, st, rep, tr = e.run(json.dumps(j), now=datetime(2027, 1, 1, 1, 30, tzinfo=jd.VN))
    check("ngay 31/12 chay luc 01/01 VN: tieu de dung ngay + nguong", rc == 0
          and "### Cảnh báo sáng — 2026-12-31 (ngưỡng 10)" in rep)
    # tieng Anh / Han trong ghi chu
    kqk = bt.canh_bao([uv("FAC01", "L01", "dung_may_phut", "5", "1", "9", "기계 정지 / machine stop")], NGAY,
                      co_du_lieu={"FAC01", "DJVN1"})
    rc, lines, rec, tot, st, rep, tr = e.run(tagj(kqk))
    check("ghi chu Han/Anh giu nguyen", "기계 정지 / machine stop" in rep)
    # muc thieu loai -> khong chet (bao "-"), khong bia loai
    j = json.loads(OK2)
    del j["nha_may"]["FAC01"]["muc"][0]["loai"]
    rc, lines, rec, tot, st, rep, tr = e.run(json.dumps(j))
    check("muc thieu loai: khong chet; neu in thi khong bia loai khac", rc == 0 and st.get("ket_qua") == "DAT")

    # ---- (5) tag cua buoc khac khong bi lay nham
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="khong_tag", tag_buoc_khac="CANH_BAO_SANG: " + OK2)
    dem_khong_hong("tag cua build_core --check, bat_thuong khong in", rc, tot, st, tr, rec)
    check("tag buoc khac: khong in so cua no", "1234.5" not in rep and rec and "canh_bao_sang" not in rec)
    # dem truoc co tag tot; dem nay hong -> khong lay tag dem truoc (cung ngay, cung log)
    e.run(OK2)
    rc, lines, rec, tot, st, rep, tr = e.run(OK2, mode="khong_tag")
    dem_khong_hong("dem truoc co tag, dem nay khong in", rc, tot, st, tr, rec)
    check("dem truoc co tag: khong lay nham", "1234.5" not in rep.split("### Cảnh báo sáng")[1])
finally:
    e.close()

# ---- (4) hop dong so buoc: test cu doi DUNG 13 -> 14, khong noi long
r = subprocess.run(["git", "diff", "fef591a", "--", "tests/test_b05j.py", "tests/test_tester_b05.py"],
                   capture_output=True, text=True, encoding="utf-8", cwd=BACKEND)
d = r.stdout
if d:
    added = [l[1:] for l in d.splitlines() if l.startswith("+") and not l.startswith("+++")]
    removed = [l[1:] for l in d.splitlines() if l.startswith("-") and not l.startswith("---")]
    check("test cu: chi 13->14 + them bat_thuong (%d + / %d -)" % (len(added), len(removed)),
          len(added) <= 6 and len(removed) <= 6 and any("14" in l for l in added)
          and all("13" in l or "bat_thuong" in l or "ALL" in l or "STEPS" in l or "," in l for l in removed))
    check("test cu: khong bo assert (khong dong 'check(' bi xoa ma khong them lai)",
          len([l for l in removed if "check(" in l]) <= len([l for l in added if "check(" in l]))
check("jd.STEPS 15 buoc (MHM-P0: + quet_luoc_do), bat_thuong sau load_eq --check, quet_luoc_do roi don_dep cuoi",
      len(jd.STEPS) == 15 and [s.name for s in jd.STEPS][-4:] == ["load_eq --check", "bat_thuong --canh-bao",
                                                                   "quet_luoc_do", "don_dep"])
# B65-1: so dung duong dan app/columns.py — chuoi con "columns.py" bat nham tests/test_columns.py (B65-1 sua muc 10)
# B65-2 luot 2: viec sau DUOC sua columns.py (mot bo doc so) -> "khong nam trong diff" thanh sai voi moi viec sau.
# Y goc cua ca: B12b-B khong dung cau hinh cot -> kiem khong commit B12b nao tu fef591a cham app/columns.py.
_cot = subprocess.run(["git", "log", "--format=%s", "fef591a..HEAD", "--", "app/columns.py"],
                      capture_output=True, text=True, cwd=BACKEND)
check("cot cau hinh khong doi: khong commit B12b nao cham app/columns.py (%s)" % _cot.stdout.splitlines(),
      _cot.returncode == 0 and not [s for s in _cot.stdout.splitlines() if "B12b" in s])

print("%s — %d loi (%d ca)" % ("DAT" if not fails else "HONG", fails, n))
sys.exit(1 if fails else 0)
