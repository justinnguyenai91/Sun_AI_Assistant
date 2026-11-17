# -*- coding: utf-8 -*-
"""E138-R5A — the warehouse-only topic no longer overrides the selector.

The post-selector block in app.py that read the raw question (warehouse-only
topic + period) and rewrote a chat / None / broken selector verdict into a
tra_kho plan (or answered with a fixed warehouse-only text when the
TRA_KHO_CHAT flag was off) is removed (1B.5). From now on:

  - a fake selector returning chat / None / a broken plan for a synthetic
    warehouse-only question (closed period in the question, or a closed
    period only in the saved context) gets NO warehouse treatment: no
    warehouse SQL, no warehouse number, no fixed warehouse-only text;
  - a fake selector returning a tra_kho data plan for the same period
    still runs the warehouse exactly once and returns its rows.

Restoring the removed block turns the chat / None cases red (warehouse SQL
or the fixed text comes back). Reuses the fake harness of
tests/test_b10s2b2g_luot_quet.py. Run: python tests/test_e138r5a_chi_kho.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_b10s2b2g_luot_quet as G  # noqa: E402
import _fake_selector as fs  # noqa: E402
import _ticket_plan as _tp  # noqa: E402

check, ask, nguon, text, sach = G.check, G.ask, G.nguon, G.text, G.sach
CHAT = G.CHAT


def _phieu(cau):
    """Gia.sel (plan legacy cua ca) -> JSON phieu cho cuoc goi LLM bo chon that.

    None -> chuoi rong (json_hong -> select None, nhu cu); plan hong giu
    nguyen de bo kiem that loai; chat -> phieu ngoai_pham_vi; tra_kho
    mang ky thang 9/2026 theo dung loi cau hoi (en/vi) vi phieu chi
    giu ky trong khung.thoi_gian, khong lay from/to tu args.
    """
    sel = G.Gia.sel
    if sel is None:
        # Khong tra None: None de fs goi fake trong (dem groq_calls).
        # Chuoi rong -> _extract_json khong doc duoc -> json_hong ->
        # select None, nhu cu, ma khong cham Groq that.
        return ""
    if isinstance(sel, dict) and sel.get("kind") == "hong":
        return dict(sel)
    if isinstance(sel, dict) and sel.get("kind") == "chat":
        return _tp.to_ticket({"kind": "chat", "khung": {"chu_the": "khong_ro"}})
    if isinstance(sel, dict) and sel.get("tool") == "tra_kho":
        ky = (fs.named("September 2026", month="September", year="2026")
              if "September" in cau else
              fs.named("tháng 9/2026", month="tháng 9", year="2026"))
        return _tp.to_ticket(fs.data("tra_kho", {"factory": "TMS"}, period=ky))
    return _tp.to_ticket(sel)

# Synthetic warehouse-only questions (hand-written for this suite): a scan
# count over a closed month, in English and in Vietnamese.
Q_EN = "How many label scans per shift were there in September 2026?"
Q_VI = "Cho tôi số lần quét tem theo ca trong tháng 9/2026"
SEP = {"last_time_from": "2026-09-01", "last_time_to": "2026-09-30", "factory_code": "TMS"}
TRA_KHO_PLAN = {"kind": "data", "tool": "tra_kho", "entity": "warehouse_query",
                "args": {"factory": "TMS", "from": "2026-09-01", "to": "2026-09-30"}}


def khong_bi_de(ten, **kw):
    code, body = ask(**kw)
    check("%s: HTTP 200 (%s)" % (ten, code), code == 200)
    check("%s: phieu dung nguyen, khong vao kho (%s)" % (ten, nguon(body)),
          nguon(body) not in ("chu_de_chi_kho", "tra_kho_ve_duong_cu")
          and not G.Gia.sinh_calls and G.SO_KHO not in json.dumps(body)
          and text(body) != G.CAU_CO_DINH)
    sach(ten)


def source_cases():
    # The block is unreachable through /analyze in the current tree (the
    # selector verdict already stands and selector failures answer busy
    # before it), so its absence is also pinned at source level, the same
    # way test_dinh_tuyen_chung pins call sites in app.py: restoring the
    # block turns these checks red even when no route reaches it.
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "app.py"),
               encoding="utf-8").read()
    check("nguon: khong con nhanh [ChuDeKho] de sang tra_kho", "[ChuDeKho]" not in src)
    check("nguon: khong con intent source chu_de_chi_kho",
          '"source": "chu_de_chi_kho"' not in src)
    check("nguon: app.py khong con goi cau cdk_co_tat", "cdk_co_tat" not in src)
    # The remaining chu_de_chi_kho use stays untouched (E158: the removed
    # [ChuDeKho] override took the _needs_period_question use with it):
    # only _chan_vi_ca (shift gate) still reads the registry topic.
    # HAM-CHET V4a (GS E516): the E3 context key in _dinh_tuyen_du_phong and
    # the dinh_tuyen call site were removed with the _chi_kho flag (assigned
    # once to False, no production caller set it), so the count drops 3 -> 1.
    check("nguon: 1 cho dung chu_de_chi_kho con lai giu nguyen (%d)" % src.count("chu_de_chi_kho"),
          src.count("chu_de_chi_kho") == 1)


def main():
    source_cases()
    G.install()
    # Di duong bo chon that: tra select that ve, gia cuoc goi LLM bo chon
    # tra phieu (_phieu); moi thu sau do (kiem khung, _validate, kho) la that.
    from app.planner import tool_selector as _ts
    _ts.select = G.REAL["select"]
    fs.install(_phieu)
    try:
        for cau in (Q_EN, Q_VI):
            for flag in ("1", None):
                khong_bi_de("chat co=%s %s" % (flag, cau[:18]), cau=cau, flag=flag, sel=CHAT)
            khong_bi_de("None co bat %s" % cau[:18], cau=cau, flag="1", sel=None)
            khong_bi_de("hong co bat %s" % cau[:18], cau=cau, flag="1", sel={"kind": "hong"})
            # The period lives only in the saved context: still no override.
            khong_bi_de("chat ngu canh %s" % cau[:18], cau=cau, flag="1", sel=CHAT, saved=SEP)
        # The selector itself choosing tra_kho still runs the warehouse.
        code, body = ask(Q_VI, flag="1", sel=TRA_KHO_PLAN)
        check("bo chon tra_kho: sinh SQL 1 lan (%s)" % G.Gia.sinh_calls, len(G.Gia.sinh_calls) == 1)
        check("bo chon tra_kho: so kho trong ket qua", G.SO_KHO in json.dumps(body, ensure_ascii=False))
        sach("bo chon tra_kho")
    finally:
        G.restore()
        G.co(None)
    print("%d/%d ca dung" % (G.total - G.fails, G.total))
    if G.fails:
        print("CO LOI — %d loi" % G.fails)
        sys.exit(1)
    print("DAT — 0 loi")


if __name__ == "__main__":
    main()
