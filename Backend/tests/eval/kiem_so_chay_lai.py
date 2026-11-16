# -*- coding: utf-8 -*-
"""B65-2a — cham lai tang 7 (kiem_so) tren file eval_*.json CO SAN, khong chay eval moi (0 Groq, 0 MES).

Vi sao can: sua bo tach so xong phai biet ty le bao nham giam bao nhieu ma khong ton quota. eval_*.json giu
raw.chat_text + raw.planner_result + raw.blocks cua tung cau -> du dung lai nguon va goi kiem_so.kiem().

Gioi han (ghi ro de khong doc nham so): nguon dung lai = planner_result.data (rows) + blocks + phan con lai cua
planner_result (nhan dinh) + cau hoi. KHONG co cac nguon chi nam trong contextvar luc chay that (data_notes, cau co
dinh ghi_nguon(van_ban=...), nhan_dinh cua synthesis) -> so cau bi co o day co the CAO hon log that; dung de so
TRUOC / SAU tren cung mot nguon, khong thay cho log [KiemSo] that.

Cach dung (tu Backend):
  python tests/eval/kiem_so_chay_lai.py <eval_*.json ...> [--goc duong/kiem_so_cu.py] [--chi-tiet]
  --goc: ban kiem_so.py cu (vd git show 5e95880:Backend/app/ai/kiem_so.py > /tmp/x.py) -> in them ty le TRUOC.

Chi stdlib + app.ai.kiem_so.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))


def doc_cau(duong_dan: List[str]) -> List[Dict[str, Any]]:
    """Moi cau co chat_text: {id, cau_hoi, text, nguon}. File / dong hong -> bo qua."""
    out = []
    phien: Dict[Any, Dict[str, List[Any]]] = {}
    for p in duong_dan:
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        for r in (d.get("results") or []) if isinstance(d, dict) else []:
            raw = r.get("raw") if isinstance(r, dict) else None
            if not isinstance(raw, dict) or not isinstance(raw.get("chat_text"), str):
                continue
            pr = raw.get("planner_result") if isinstance(raw.get("planner_result"), dict) else {}
            data = pr.get("data")
            con_lai = {k: v for k, v in pr.items() if k != "data"}
            # Bo block text (chinh la cau tra loi -> moi so tu khop) va suggestions (LLM viet, khong phai nguon)
            khoi = [b for b in (raw.get("blocks") or []) if isinstance(b, dict)
                    and b.get("type") not in ("text", "suggestions")]
            # Cau hoi noi tiep ("giam bao nhieu?", "tai sao?") doc bang cua luot truoc trong cung phien (about_result /
            # bang cu ghi_nguon luc chay that) -> nguon gom ca rows / blocks cac luot truoc cung session_id
            sid = r.get("session_id")
            truoc = phien.setdefault(sid, {"rows": [], "nhan_dinh": []}) if sid else {"rows": [], "nhan_dinh": []}
            rows = [data] if isinstance(data, list) and data else []
            out.append({"id": r.get("id"), "cau_hoi": r.get("question") or "", "text": raw["chat_text"],
                        "nguon": {"rows": list(truoc["rows"]) + rows,
                                  "nhan_dinh": list(truoc["nhan_dinh"]) + [khoi, con_lai], "van_ban": []}})
            truoc["rows"].extend(rows)
            truoc["nhan_dinh"].append(khoi)
    return out


def _ten_so(tok: Any) -> str:
    return "%s%s" % (tok[1][:20], "%" if tok[3] else "")


def _safe_form(text: Any) -> str:
    """Safe log form of a question: length plus the first 8 hex chars of its
    sha256, no content. Same format as time_expressions.safe_log_text (the
    eval tools stay stdlib-only, so the one-line formula is restated here)."""
    raw = str(text or "")
    return "len=%d sha256=%s" % (len(raw), hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:8])


def noi_log(goc: Any, cau: List[Dict[str, Any]], recs: List[Dict[str, Any]]) -> int:
    """Bu nguon con thieu bang log [KiemSo] that cua cung cau tra loi (ban kiem_so cu sinh ra log do).

    Moi so ban cu tach ra ma log that KHONG gan co -> luc chay that so do co nguon (data_notes, cau co dinh, bang
    luot truoc...) -> them gia tri vao nguon dung lai. Ghep cau <-> log theo cau hoi (80 ky tu) + so_cau bang nhau +
    moi so la cua log nam trong cac so ban cu tach ra; log bi cat (so_la_tong > so_la liet ke) -> khong bu (khong
    biet so nao la). Tra so cau ghep duoc."""
    con: Dict[str, List[Dict[str, Any]]] = {}
    for r in recs:
        con.setdefault(str(r.get("cau_hoi") or ""), []).append(r)
    ghep = 0
    for c in cau:
        toks = goc._token_so(c["text"])[0]
        # Match keys: old logs carry the cleaned question (first CAU_HOI_LOG
        # chars); new logs carry only its safe form (length + short hash, the
        # shared safe_log_text format), so the candidate key set holds both.
        # request_id cannot join here: eval files carry a case id, not the
        # per-request id that was logged.
        ds_ds = [con[k] for k in (goc._lam_sach(c["cau_hoi"])[:goc.CAU_HOI_LOG],
                                  _safe_form(c["cau_hoi"])) if con.get(k)]
        so_cau = goc.kiem(c["text"], c["cau_hoi"], c["nguon"])["so_cau"]
        ten = [_ten_so(t) for t in toks]
        _ghep_dau = ghep
        for ds in ds_ds:
          for i, r in enumerate(ds):
            la = [str(x.get("gia_tri")) for x in (r.get("so_la") or []) if isinstance(x, dict)]
            if r.get("so_cau") != so_cau or r.get("so_la_tong") != len(la):
                continue
            con_lai = list(ten)
            if any(x not in con_lai or con_lai.remove(x) for x in la):
                continue
            them = []
            bo = list(la)
            for t, tn in zip(toks, ten):
                if tn in bo:
                    bo.remove(tn)
                    continue
                for v, _d in t[2]:
                    them.append(v)
                    if t[4]:
                        them.append(v * t[4])
            c["nguon"]["nhan_dinh"].append(them)
            c["log"] = r
            ds.pop(i)
            ghep += 1
            break
          if ghep > _ghep_dau:
            break
    return ghep


def cham(mod: Any, cau: List[Dict[str, Any]]) -> Dict[str, Any]:
    co_so = co_la = 0
    chi_tiet = []
    for c in cau:
        kq = mod.kiem(c["text"], c["cau_hoi"], c["nguon"])
        if kq["so_cau"] > 0:
            co_so += 1
            if kq["so_la"]:
                co_la += 1
                chi_tiet.append((c["id"], c["cau_hoi"][:50], [x["gia_tri"] for x in kq["so_la"]][:8]))
    return {"tong": len(cau), "co_so": co_so, "co_la": co_la, "chi_tiet": chi_tiet}


def _nap(duong_dan: str) -> Any:
    spec = importlib.util.spec_from_file_location("kiem_so_goc_b65_2a", duong_dan)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def _in(ten: str, kq: Dict[str, Any], out: Any) -> None:
    tl = (100.0 * kq["co_la"] / kq["co_so"]) if kq["co_so"] else 0.0
    out.write("%s: %d cau co chat_text, %d cau co so, %d cau co so la -> %.1f%%\n"
              % (ten, kq["tong"], kq["co_so"], kq["co_la"], tl))


def main(argv: Optional[List[str]] = None, out: Any = None) -> int:
    out = out or sys.stdout
    ap = argparse.ArgumentParser(description="Cham lai tang 7 tren eval_*.json (B65-2a)")
    ap.add_argument("eval", nargs="+")
    ap.add_argument("--goc", help="kiem_so.py ban cu de so TRUOC / SAU")
    ap.add_argument("--log", nargs="*", default=[], help="log co dong [KiemSo] cua lan eval do (can --goc)")
    ap.add_argument("--chi-ghep", action="store_true", help="chi cham cac cau ghep duoc voi log")
    ap.add_argument("--chi-tiet", action="store_true", help="in cau con co so la (ban hien tai)")
    a = ap.parse_args(argv)
    import logging
    logging.disable(logging.WARNING)
    from app.ai import kiem_so
    cau = doc_cau(a.eval)
    goc = _nap(a.goc) if a.goc else None
    if goc is not None and a.log:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from kiem_so_tong_hop import doc_log
        dong: List[str] = []
        for p in a.log:
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    dong.extend(f)
            except OSError:
                continue
        recs = doc_log(dong)[0]
        out.write("ghep log: %d / %d cau (log co %d ban ghi)\n" % (noi_log(goc, cau, recs), len(cau), len(recs)))
        if a.chi_ghep:
            cau = [c for c in cau if "log" in c]
    if goc is not None:
        _in("TRUOC", cham(goc, cau), out)
    sau = cham(kiem_so, cau)
    _in("SAU  ", sau, out)
    if a.chi_tiet:
        for i, q, so in sau["chi_tiet"]:
            out.write("  %s | %s | %s\n" % (i, q, so))
    return 0


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    sys.exit(main())
