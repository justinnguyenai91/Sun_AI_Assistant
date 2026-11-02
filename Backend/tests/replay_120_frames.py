"""Replay recorded RAW time frames through the post-LLM steps of a given tree (no Groq call).

Usage: cd <tree>/Backend && <venv>/bin/python replay_120.py <records.json>
Steps per sentence: hieu_cau.kiem_khung_thoi_gian(raw, sentence) -> kieu_thoi_gian.doi_moc -> grade (same rules as nt_120).
Sentences without a recorded raw frame are counted as 'thieu_khung' and listed, never graded.
"""
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.getcwd())
os.environ.setdefault("HIEU_CAU_THOI_GIAN", "bat")
import yaml  # noqa: E402

from app.planner import kieu_thoi_gian as KT  # noqa: E402
from app.planner.hieu_cau import kiem_khung_thoi_gian  # noqa: E402

VN = timezone(timedelta(hours=7))
TODAY = date(2026, 10, 21)
NOW = "10:30"


def _utc(d, hhmm):
    return datetime(d.year, d.month, d.day, int(hhmm[:2]), int(hhmm[3:5]), tzinfo=VN).astimezone(timezone.utc)


def seg(line, code, name, start, end, d):
    a, b = _utc(d, start), _utc(d, end)
    if b <= a:
        b += timedelta(days=1)
    return {"workDate": d.isoformat(), "state": "RUNNING",
            "process": {"code": "P-" + line, "finalYn": "Y", "line": {"code": line}},
            "shift": {"code": code, "name": name},
            "startDateTime": a.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "endDateTime": b.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "startTime": a.strftime("%H:%M:%S"), "endTime": b.strftime("%H:%M:%S"),
            "workTime": (b - a).total_seconds() / 60}


def calendar_8h():
    from app.ai import lich_ca
    out, d = {}, date(2026, 10, 18)
    while d <= date(2026, 10, 22):
        out[d] = lich_ca.doan_tu_api([seg("CA01", "D001001", "SHIFT 1", "08:00", "17:00", d),
                                      seg("CA01", "D001002", "SHIFT 2", "20:00", "05:00", d)], d)
        d += timedelta(days=1)
    return out


CAL = {"LICH_8H": calendar_8h(), "LICH_TRONG": {TODAY: {"doan": [], "dau_ca_ngay_lich": [], "ghi_chu": []}},
       "LICH_LOI": {TODAY: {"_loi": "mes"}}}


def hm(d, t):
    return datetime(d.year, d.month, d.day, int(t[:2]), int(t[3:5]), tzinfo=VN)


def hhmm(x):
    s = str(x)
    return s[11:16] if len(s) > 8 and s[10] in "T " else s[:5]


def is_ask(r):
    return type(r).__name__ in ("HoiLai", "KhongThay")


def grade(case, r):
    exp = case.get("ket_qua")
    if "hoi_lai" in case:
        return "hoi_lai_dung" if is_ask(r) else "sai_lang"
    if is_ask(r):
        return "hoi_lai_thua"
    if not isinstance(r, dict):
        return "sai_lang"
    ok = str(r.get("from"))[:10] == exp["from"] and str(r.get("to"))[:10] == exp["to"]
    if "gio_tu" in exp:
        ok = ok and r.get("gio_tu") is not None and hhmm(r["gio_tu"]) == exp["gio_tu"]
    if "gio_den" in exp:
        ok = ok and r.get("gio_den") is not None and hhmm(r["gio_den"]) == exp["gio_den"]
    if exp.get("khong_gio_tu"):
        ok = ok and r.get("gio_tu") in (None, "")
    return "dung" if ok else "sai_lang"


def main():
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    recs = {r["i"]: r for r in data["records"]}
    cases = yaml.safe_load(open("tests/du_lieu/cau_kieu_thoi_gian.yaml", encoding="utf-8"))
    per, missing = {}, []
    for i, c in enumerate(cases, 1):
        rec = recs.get(i)
        lang = c["ngon_ngu"]
        if not rec or "raw" not in rec or rec.get("sentence") != c["cau"]:
            missing.append(i)
            per.setdefault(lang, {}).setdefault("thieu_khung", 0)
            per[lang]["thieu_khung"] += 1
            continue
        ctx = c.get("boi_canh") or {}
        today = date.fromisoformat(ctx["hom_nay"]) if ctx.get("hom_nay") else TODAY
        now = hm(today, ctx.get("bay_gio") or NOW)
        kw = {"lich": CAL[ctx["lich"]]} if ctx.get("lich") else {}
        frame = kiem_khung_thoi_gian(rec["raw"], c["cau"]) if rec["raw"] is not None else {"loi": "json_hong"}
        if frame.get("loi"):
            res, r = "loi_llm", frame
        else:
            r = KT.doi_moc(frame, today, now, ctx.get("loai_so", "san_xuat"), **kw)
            res = grade(c, r)
        per.setdefault(lang, {}).setdefault(res, 0)
        per[lang][res] += 1
        if res not in ("dung", "hoi_lai_dung"):
            got = getattr(r, "ly_do", None) or ({k: r.get(k) for k in ("from", "to", "gio_tu", "gio_den")}
                                                 if isinstance(r, dict) else r)
            print("%-12s %3d [%s] %s | khung=%s | duoc=%s | mong=%s" % (
                res, i, lang, c["cau"], frame.get("kieu"), got, c.get("ket_qua") or {"hoi_lai": c.get("hoi_lai")}))
    for lang, d in sorted(per.items()):
        n = sum(v for k, v in d.items() if k != "thieu_khung")
        good = d.get("dung", 0) + d.get("hoi_lai_dung", 0)
        print("NGON NGU %s: %d/%d dung = %.1f%% | %s" % (lang, good, n, 100.0 * good / n if n else 0.0, d))
    print("THIEU KHUNG: %d cau%s" % (len(missing), (" -> " + ",".join(map(str, missing))) if missing else ""))
    print("PROMPT SHA:", ",".join(data.get("prompt_sha") or []))


main()
