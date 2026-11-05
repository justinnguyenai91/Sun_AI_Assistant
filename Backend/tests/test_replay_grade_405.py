# -*- coding: utf-8 -*-
"""Acceptance tests for replay_grade_405 and replay_tool_table (MUSE-1B-B0).

All data is synthetic, written by hand below, in a temporary directory.
No real chat data, no network, no product code is touched, except the
clarify cross-check, which reads the product marker function only.

Run: python tests/test_replay_grade_405.py (from the Backend directory).
"""
import csv
import importlib.util
import io
import json
import os
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.dirname(TESTS_DIR)
for _p in (TESTS_DIR, BACKEND_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hoi_quy_chat_that as hq
import replay_grade_405 as rg
import replay_real_turns as rr
import replay_tool_table as rt

fails = 0
cases = 0


def check(name, cond, extra=""):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name, extra)
    else:
        print("DUNG", name)


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mutate(src_path, tmp, name, old, new):
    with open(src_path, encoding="utf-8") as fh:
        src = fh.read()
    assert old in src, "mutation anchor missing: %s" % old
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(src.replace(old, new, 1))
    return load_module(path, name)


def data_that(entity, frm, to, group_by, factory="FAC01", template=None, text="120", error_code=None):
    return {"loai": "du_lieu", "entity": entity,
            "ke_hoach": {"entity": entity, "template_id": template, "nha_may": factory,
                          "from": frm, "to": to, "group_by": group_by, "bo_loc_khac": None},
            "tra_loi": text, "error_code": error_code}


def simple_that(loai, text):
    return {"loai": loai, "entity": None, "ke_hoach": None, "tra_loi": text, "error_code": None}


def filter_factory_that(factory_code):
    that = data_that("production", "2026-11-04", "2026-11-04", ["line"], factory=None)
    that["ke_hoach"]["bo_loc_khac"] = {"factoryCode": factory_code} if factory_code is not None else None
    return that


def clarify_that():
    return {"loai": "du_lieu", "entity": None,
            "ke_hoach": {"entity": None, "template_id": None, "nha_may": None,
                          "from": None, "to": None, "group_by": None, "bo_loc_khac": None},
            "tra_loi": "which period?", "error_code": None}


def run_row(key, that, status="ok", http=200, ran="2026-11-04T02:00:00Z", decision_mode=None, needs_period=False, is_500=False, has_traceback=False):
    return {"key": key, "conversation_id": "", "session_id": "s", "label": "1B",
            "http_status": http, "status": status, "latency_ms": 1, "attempts": 1,
            "that": that, "needs_period": needs_period, "decision_mode": decision_mode,
            "block_types": [], "has_traceback": has_traceback, "is_500": is_500,
            "request_id": "req-" + key, "factory_code": "TMS", "ran_at": ran}


def turn(key, conv, question, created):
    return {"message_id": key, "conversation_id": conv, "factory_code": "TMS",
            "question": question, "created_at": created}


Q1 = "fake production today"
Q2 = "fake defect today"
Q3 = "fake oee today"
Q8 = "fake output eight"
Q9 = "fake output nine"

def main():
    tmp = tempfile.mkdtemp(prefix="grade405_")
    try:
        from app.ai import khung_tra_loi as ktl
        catalog_text = ktl.cau("kg_not_in_catalog", "vi")
    except Exception:
        catalog_text = None
    turns = [
        turn("m1", "C1", Q1, "2026-11-01T01:00:00Z"),
        turn("m2", "C1", Q2, "2026-11-01T01:05:00Z"),
        turn("m3", "C2", Q3, "2026-11-01T02:00:00Z"),
        turn("m8", "C2", Q8, "2026-11-01T02:05:00Z"),
        turn("m9", "C2", Q9, "2026-11-01T02:10:00Z"),
        turn("m4", "C3", "fake inventory today", "2026-11-01T03:00:00Z"),
        turn("m5", "C3", "fake hello", "2026-11-01T03:01:00Z"),
        turn("m6", "C3", "fake inventory today", "2026-11-01T03:02:00Z"),
        turn("m7", "C4", Q1, "2026-11-02T01:00:00Z"),
        turn("m10", "C5", "fake missing", "2026-11-01T04:00:00Z"),
        turn("m11", "C6", "fake busy", "2026-11-01T04:01:00Z"),
        turn("m12", "C7", "fake crash", "2026-11-01T04:02:00Z"),
        turn("m13", "C8", "fake mes", "2026-11-01T04:03:00Z"),
        turn("m14", "C9", "fake auth", "2026-11-01T04:04:00Z"),
        turn("m15", "C10", "fake catalog", "2026-11-01T04:05:00Z"),
        turn("m16", "C12", "fake sixteen", "2026-11-01T01:00:00Z"),
        turn("m17", "C13", "fake seventeen", "2026-11-01T01:00:00Z"),
        turn("m18", "C14", "fake thang 12 hoi", "2026-11-01T04:06:00Z"),
        turn("m19", "C15", "fake thang 12 hoi lai", "2026-11-01T04:07:00Z"),
        turn("m20", "C16", Q1, "2026-11-01T01:00:00Z"),
    ]
    rows_a = [
        run_row("m1", data_that("defect", "2026-11-04", "2026-11-04", ["line"])),
        run_row("m3", data_that("oee", "2026-11-04", "2026-11-04", ["line"])),
    ]
    rows_b = [
        run_row("m1", data_that("production", "2026-11-04", "2026-11-04", "line")),
        run_row("m2", data_that("defect", "2026-11-04", "2026-11-04", ["line"])),
        run_row("m8", data_that("defect", "2026-11-04", "2026-11-04", ["line"])),
        run_row("m9", data_that("defect", "2026-11-04", "2026-11-04", ["line"])),
        run_row("m4", data_that("inventory", "2026-11-04", "2026-11-04", ["line"])),
        run_row("m5", simple_that("chat", "Hello!")),
        run_row("m6", data_that("inventory", "2026-11-04", "2026-11-04", ["line"], factory="DJVN1")),
        run_row("m7", data_that("production", "2026-11-04", "2026-11-04", "line")),
        run_row("m11", simple_that(None, None), status="busy", http=429),
        run_row("m12", simple_that(None, None), status="error", http=500, is_500=True, has_traceback=True),
        run_row("m13", data_that("production", "2026-11-04", "2026-11-04", ["line"], error_code="mes_unreachable"), status="error", http=200),
        run_row("m14", simple_that(None, None), status="auth", http=None),
        run_row("m15", simple_that("tu_choi", catalog_text or "no catalog text")),
        run_row("m16", data_that("production", "2026-11-04", "2026-11-04", ["line"])),
        run_row("m17", simple_that("hoi_lai", "which period?")),
        run_row("m18", simple_that("hoi_lai", "which month?")),
        run_row("m19", data_that("production", "2026-11-04", "2026-11-04", ["line"]), decision_mode="clarify"),
        run_row("m20", data_that("production", "2026-11-03", "2026-11-03", ["line"])),
    ]
    real_path = os.path.join(tmp, "real.jsonl")
    with open(real_path, "w", encoding="utf-8") as fh:
        for t in turns:
            fh.write(json.dumps(t, ensure_ascii=False) + "\n")
    path_a = os.path.join(tmp, "runs_a.jsonl")
    path_b = os.path.join(tmp, "runs_b.jsonl")
    for path, rows in ((path_a, rows_a), (path_b, rows_b)):
        with open(path, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    approved_path = os.path.join(tmp, "approved.yaml")
    with open(approved_path, "w", encoding="utf-8") as fh:
        fh.write("luot:\n")
        fh.write("  - id: F1\n    cau: \"%s\"\n    hoi_thoai: C1\n    thoi_diem_vn: \"2026-11-01 08:00\"\n" % Q1)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: san_luong, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [line]}\n")
        fh.write("  - id: F2\n    cau: \"%s\"\n    hoi_thoai: C99\n    thoi_diem_vn: \"2026-10-20 08:00\"\n" % Q2)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: loi, nha_may: TMS, from: \"2026-10-20\", to: \"2026-10-20\", group_by: [line]}\n")
        fh.write("  - id: F3a\n    cau: \"%s\"\n    hoi_thoai: C2\n    thoi_diem_vn: \"2026-11-01 09:00\"\n" % Q3)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: oee, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [line]}\n")
        fh.write("  - id: F3b\n    cau: \"%s\"\n    hoi_thoai: C2\n    thoi_diem_vn: \"2026-11-01 09:00:21\"\n" % Q3)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: oee, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [model]}\n")
        fh.write("  - id: F8\n    cau: \"%s\"\n    hoi_thoai: C2\n    thoi_diem_vn: \"2026-11-01 09:05\"\n" % Q8)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: san_luong, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [line]}\n")
        fh.write("  - id: F9\n    cau: \"%s\"\n    hoi_thoai: C2\n    thoi_diem_vn: \"2026-11-01 09:10\"\n" % Q9)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: san_luong, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [line]}\n")
        fh.write("  - id: F16\n    cau: \"fake sixteen\"\n    hoi_thoai: C12\n    thoi_diem_vn: \"2026-11-01 08:00\"\n")
        fh.write("    trang_thai_ky_vong: {ma: 2}\n")
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: san_luong, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [line]}\n")
        fh.write("  - id: F17\n    cau: \"fake seventeen\"\n    hoi_thoai: C13\n    thoi_diem_vn: \"2026-11-01 08:00\"\n")
        fh.write("    trang_thai_ky_vong: {ma: 3}\n")
        fh.write("    ky_vong: {loai: hoi_lai, chap_nhan_hoi_lai: true}\n")
        fh.write("  - id: F20\n    cau: \"%s\"\n    hoi_thoai: C16\n    thoi_diem_vn: \"2026-11-01 08:00\"\n" % Q1)
        fh.write("    ky_vong: {loai: du_lieu, cong_cu: san_luong, nha_may: TMS, from: \"2026-11-01\", to: \"2026-11-01\", group_by: [line]}\n")
    loaded = rg.load_runs([path_a, path_b])
    check("loader later file wins", loaded["m1"]["that"]["entity"] == "production", loaded["m1"])
    approved = rg.load_approved(approved_path)
    result = rg.grade_all(rr.load_turns(real_path), loaded, approved)
    by_key = {r["key"]: r for r in result["rows"]}
    check("m1 DAT with string group_by and reanchored period", by_key["m1"]["status"] == "DAT", by_key["m1"])
    check("m2 wrong-turn text match is not used", by_key["m2"]["status"] == "CAN_NGUOI" and by_key["m2"]["code"] == "-", by_key["m2"])
    check("m3 nearest approved turn wins", by_key["m3"]["status"] == "DAT", by_key["m3"])
    check("m8 entity mismatch is LOI E8", by_key["m8"]["status"] == "LOI" and by_key["m8"]["code"] == "E8", by_key["m8"])
    check("m9 chained error notes its origin", by_key["m9"]["status"] == "LOI" and "he_qua #m8" in by_key["m9"]["origin"], by_key["m9"])
    check("m6 factory after greeting is N1", by_key["m6"]["status"] == "CAN_NGUOI" and by_key["m6"]["code"] == "N1", by_key["m6"])
    check("m7 duplicate first turn grouped", "nhu #m1" in by_key["m7"]["origin"], by_key["m7"])
    check("m10 missing record is KHONG_CHAM T4", by_key["m10"]["status"] == "KHONG_CHAM" and by_key["m10"]["code"] == "T4", by_key["m10"])
    check("m11 busy is KHONG_CHAM T3", by_key["m11"]["status"] == "KHONG_CHAM" and by_key["m11"]["code"] == "T3", by_key["m11"])
    check("m12 500 is LOI E12", by_key["m12"]["status"] == "LOI" and by_key["m12"]["code"] == "E12", by_key["m12"])
    check("m13 MES error is KHONG_CHAM T1", by_key["m13"]["status"] == "KHONG_CHAM" and by_key["m13"]["code"] == "T1", by_key["m13"])
    check("m14 auth is KHONG_CHAM T4", by_key["m14"]["status"] == "KHONG_CHAM" and by_key["m14"]["code"] == "T4", by_key["m14"])
    if catalog_text:
        check("m15 catalog text is only an E9 suggestion", by_key["m15"]["status"] == "CAN_NGUOI" and by_key["m15"]["code"] == "E9", by_key["m15"])
    check("m16 status 1-4 tool run is CAN_NGUOI E2", by_key["m16"]["status"] == "CAN_NGUOI" and by_key["m16"]["code"] == "E2", by_key["m16"])
    check("m17 status 1-4 with chap_nhan_hoi_lai follows ky_vong", by_key["m17"]["status"] == "DAT", by_key["m17"])
    check("m18 ask-back with month is E1 suggestion", by_key["m18"]["status"] == "CAN_NGUOI" and by_key["m18"]["code"] == "E1", by_key["m18"])
    check("m19 old clarify record reclassified", by_key["m19"]["status"] == "CAN_NGUOI" and by_key["m19"]["code"] == "E1", by_key["m19"])
    check("m20 wrong reanchored period is LOI E4", by_key["m20"]["status"] == "LOI" and by_key["m20"]["code"] == "E4", by_key["m20"])
    check("effective_kind maps old clarify record", rr.effective_kind(rows_b[-2]) == "hoi_lai")
    check("count (d) is 2 (m2 wrong turn, m7 other conversation)", result["counts"]["d_text_not_turn"] == 2, result["counts"])
    check("count (a) string group_by is 2", result["counts"]["a_string_group_by"] == 2, result["counts"])

    # MUSE-1B-B0c: the plan factory may live in the factoryCode filter when
    # nha_may is empty, and a clarify decision is graded as hoi_lai before
    # any other comparison. Synthetic records only, built by hand here.
    def b0c_turn(key, question, minute):
        return {"message_id": key, "conversation_id": "C20", "factory_code": "TMS",
                "question": question, "created_at": "2026-11-01T01:%02d:00Z" % minute}

    def b0c_fixture(fid, cau, minute, ky_vong):
        return {"id": fid, "cau": cau, "hoi_thoai": "C20",
                "thoi_diem_vn": "2026-11-01 08:%02d" % minute, "ky_vong": ky_vong}

    data_kv = {"loai": "du_lieu", "cong_cu": "san_luong", "nha_may": "TMS",
               "from": "2026-11-01", "to": "2026-11-01", "group_by": ["line"]}
    b0c_questions = ["fake b0c fac tms today", "fake b0c fac fac01 today", "fake b0c fac cloud today",
                     "fake b0c fac djvn today", "fake b0c fac empty today", "fake b0c clarify hoi",
                     "fake b0c clarify du today", "fake b0c clarify chat", "fake b0c plain data today"]
    b0c_turns = [b0c_turn("n%d" % (i + 1), q, i) for i, q in enumerate(b0c_questions)]
    b0c_approved = [b0c_fixture("G1", b0c_questions[0], 0, dict(data_kv)),
                    b0c_fixture("G2", b0c_questions[1], 1, dict(data_kv)),
                    b0c_fixture("G3", b0c_questions[2], 2, dict(data_kv)),
                    b0c_fixture("G4", b0c_questions[3], 3, dict(data_kv)),
                    b0c_fixture("G5", b0c_questions[4], 4, dict(data_kv)),
                    b0c_fixture("G6", b0c_questions[5], 5, {"loai": "hoi_lai", "chap_nhan_hoi_lai": True}),
                    b0c_fixture("G7", b0c_questions[6], 6, dict(data_kv)),
                    b0c_fixture("G8", b0c_questions[7], 7, {"loai": "chat"}),
                    b0c_fixture("G9", b0c_questions[8], 8, dict(data_kv))]
    b0c_rows = {
        "n1": run_row("n1", filter_factory_that("TMS")),
        "n2": run_row("n2", filter_factory_that("FAC01")),
        "n3": run_row("n3", filter_factory_that("TMS_CLOUD")),
        "n4": run_row("n4", filter_factory_that("DJVN1")),
        "n5": run_row("n5", filter_factory_that(None)),
        "n6": run_row("n6", clarify_that(), decision_mode="clarify"),
        "n7": run_row("n7", data_that("production", "2026-11-04", "2026-11-04", ["line"]), decision_mode="clarify"),
        "n8": run_row("n8", clarify_that(), decision_mode="clarify"),
        "n9": run_row("n9", data_that("production", "2026-11-04", "2026-11-04", ["line"])),
    }
    b0c_by_key = {r["key"]: r for r in rg.grade_all(b0c_turns, b0c_rows, b0c_approved)["rows"]}
    check("filter factoryCode TMS is not E7", b0c_by_key["n1"]["status"] == "DAT", b0c_by_key["n1"])
    check("filter factoryCode FAC01 reads as TMS", b0c_by_key["n2"]["status"] == "DAT", b0c_by_key["n2"])
    check("filter factoryCode TMS_CLOUD reads as TMS", b0c_by_key["n3"]["status"] == "DAT", b0c_by_key["n3"])
    check("filter factoryCode DJVN1 against TMS stays E7", b0c_by_key["n4"]["status"] == "LOI" and b0c_by_key["n4"]["code"] == "E7", b0c_by_key["n4"])
    check("plan factory empty in both places stays E7", b0c_by_key["n5"]["status"] == "LOI" and b0c_by_key["n5"]["code"] == "E7", b0c_by_key["n5"])
    check("clarify decision with hoi_lai expected is DAT", b0c_by_key["n6"]["status"] == "DAT", b0c_by_key["n6"])
    check("clarify decision with du_lieu expected is LOI E1", b0c_by_key["n7"]["status"] == "LOI" and b0c_by_key["n7"]["code"] == "E1" and "hoi_lai" in b0c_by_key["n7"]["rule"], b0c_by_key["n7"])
    check("clarify decision with chat expected is LOI E10", b0c_by_key["n8"]["status"] == "LOI" and b0c_by_key["n8"]["code"] == "E10" and "hoi_lai" in b0c_by_key["n8"]["rule"], b0c_by_key["n8"])
    check("no decision_mode keeps the data grade", b0c_by_key["n9"]["status"] == "DAT", b0c_by_key["n9"])
    check("plan factory normalizes FAC01", rg._plan_factory({"nha_may": None, "bo_loc_khac": {"factoryCode": "FAC01"}}) == "TMS")
    check("plan factory normalizes TMS_CLOUD", rg._plan_factory({"nha_may": None, "bo_loc_khac": {"factoryCode": "TMS_CLOUD"}}) == "TMS")
    check("plan factory normalizes FAC01_CLOUD", rg._plan_factory({"nha_may": "", "bo_loc_khac": {"factoryCode": "FAC01_CLOUD"}}) == "TMS")
    check("plan factory normalizes DJVN1", rg._plan_factory({"nha_may": None, "bo_loc_khac": {"factoryCode": "DJVN1"}}) == "DJVN")
    check("plan factory prefers a set nha_may", rg._plan_factory({"nha_may": "DJVN1", "bo_loc_khac": {"factoryCode": "FAC01"}}) == "DJVN1")
    check("plan factory empty in both places is None", rg._plan_factory({"nha_may": None, "bo_loc_khac": None}) is None)
    graded_src = data_that("production", "2026-11-04", "2026-11-04", ["line"])
    graded_out = rg._graded_that(run_row("x", graded_src, decision_mode="clarify"), graded_src)
    check("graded that maps a clarify decision to hoi_lai", graded_out["loai"] == "hoi_lai" and graded_src["loai"] == "du_lieu")
    graded_src2 = filter_factory_that("FAC01")
    graded_out2 = rg._graded_that(run_row("y", graded_src2), graded_src2)
    check("graded that fills the plan factory from the filter", graded_out2["ke_hoach"]["nha_may"] == "TMS" and graded_src2["ke_hoach"]["nha_may"] is None)

    def reanchored(kv, question, orig, ran, entity="production"):
        out, reason = hq.reanchor_expected(kv, {"cau": question, "thoi_diem_vn": orig}, ran, entity=entity)
        return out, reason
    base = {"loai": "du_lieu", "cong_cu": "san_luong"}
    out, _r = reanchored(dict(base, **{"from": "2026-10-20", "to": "2026-10-20"}), "fake hom nay", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor today", out and out["from"] == "2026-11-04" and out["to"] == "2026-11-04", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-20", "to": "2026-10-20"}), "fake hom nay", "2026-10-20 10:00", "2026-11-04T22:00:00Z")
    check("reanchor before 06:00 uses previous workday", out and out["from"] == "2026-11-04", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-19", "to": "2026-10-19"}), "fake hom qua", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor yesterday", out and out["from"] == "2026-11-03", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-19", "to": "2026-10-20"}), "fake tuan nay", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor week to today", out and out["from"] == "2026-11-02" and out["to"] == "2026-11-04", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-01", "to": "2026-10-20"}), "fake thang nay", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor month to today", out and out["from"] == "2026-11-01" and out["to"] == "2026-11-04", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-12", "to": "2026-10-18"}), "fake tuan truoc", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor last week", out and out["from"] == "2026-10-26" and out["to"] == "2026-11-01", out)
    out, _r = reanchored(dict(base, **{"from": "2026-09-01", "to": "2026-09-30"}), "fake thang truoc", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor last month", out and out["from"] == "2026-10-01" and out["to"] == "2026-10-31", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-18", "to": "2026-10-20"}), "fake 3 ngay qua", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor N days to today", out and out["from"] == "2026-11-02" and out["to"] == "2026-11-04", out)
    out, _r = reanchored({"loai": "du_lieu", "cong_cu": "lich_san_xuat", "from": "2026-10-01", "to": "2026-10-31"}, "fake thang nay", "2026-10-20 10:00", "2026-11-04T02:00:00Z", entity="production_schedule")
    check("reanchor full plan month keeps full month", out and out["from"] == "2026-11-01" and out["to"] == "2026-11-30", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-20 06:00", "to": "2026-10-20"}), "fake hom nay", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor keeps fixed shift start", out and out["from"] == "2026-11-04 06:00", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-12", "to": "2026-10-18"}), "fake tuan nay", "2026-10-14 10:00", "2026-11-04T02:00:00Z")
    check("reanchor cuts full week at replay day", out and out["from"] == "2026-11-02" and out["to"] == "2026-11-04", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-15", "to": "2026-10-15"}), "fake ngay 15 thang 10 nam 2026", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor absolute date kept", out and out["from"] == "2026-10-15", out)
    out, reason = reanchored(dict(base, **{"from": "2026-10-01", "to": "2026-10-20"}), "fake thang 10", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor open month now closed needs human", out is None and reason == "period_open_then_closed", reason)
    out, reason = reanchored(dict(base, **{"from": "2026-10-05", "to": "2026-10-17"}), "fake dot do", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor unknown shape needs human", out is None and reason == "cannot_rebuild_period", reason)
    out, _r = reanchored(dict(base, **{"from": "2026-10-20 19:04", "to": "2026-10-20 20:04"}), "fake 19h04-20h04", "2026-10-20 20:09", "2026-11-04T13:00:00Z")
    check("reanchor hour frame arrived today", out and out["from"] == "2026-11-04 19:04", out)
    out, _r = reanchored(dict(base, **{"from": "2026-10-19 19:04", "to": "2026-10-19 20:04"}), "fake 19h04-20h04", "2026-10-20 10:00", "2026-11-04T02:00:00Z")
    check("reanchor hour frame not yet arrived is yesterday", out and out["from"] == "2026-11-03 19:04", out)
    check("group_by string equals list", rr._gb_key("line") == rr._gb_key(["line"]) == ("line",))
    check("old string join mangles line", ",".join(sorted(map(str, "line"))) != "line")

    from app.response_blocks import _is_clarify_answer
    payloads = [
        {"decision": {"mode": "clarify", "entity": "production"}, "blocks": [], "chat_text": "which?"},
        {"needs_period": True, "decision": {"mode": "data", "entity": "production"}, "blocks": [], "chat_text": "which?"},
        {"decision": {"mode": "data", "entity": "production"}, "blocks": [{"type": "clarify"}], "chat_text": "which?"},
        {"needs_factory": True, "decision": {"mode": "chat", "entity": "production"}, "blocks": [], "chat_text": "which?"},
        {"decision": {"mode": "data", "entity": "production", "filters": {"from": "2026-11-04", "to": "2026-11-04"}}, "blocks": [{"type": "text"}], "chat_text": "120"},
        {"decision": {"mode": "chat", "entity": None}, "blocks": [], "chat_text": "Hello!"},
    ]
    for i, payload in enumerate(payloads):
        expected_clarify = _is_clarify_answer(payload, payload.get("blocks") or [])
        got = hq.phan_hoi_sang_that(payload)
        check("clarify cross-check payload %d" % i, (got["loai"] == "hoi_lai") == expected_clarify, (payload, got, expected_clarify))
    base_fields = {"loai": "du_lieu", "entity": "production", "from": "2026-11-04", "to": "2026-11-04", "group_by": ["line"], "factory": "FAC01", "template_id": "t1", "detail": False}
    other_template = dict(base_fields, template_id="t2")
    check("tool table same entity different template is A3", rt.label_pair(base_fields, other_template) == {"label": "same", "accept": "A3", "reason": "same"}, rt.label_pair(base_fields, other_template))
    detail_template = dict(base_fields, template_id="t2", detail=True)
    check("tool table template with detail is N3", rt.label_pair(base_fields, detail_template)["label"] == "tool_differs" and rt.label_pair(base_fields, detail_template)["accept"] == "N3")
    check("tool table string vs list group_by is A1", rt.label_pair(dict(base_fields, group_by="line"), base_fields)["accept"] == "A1")
    check("tool table chat both sides is A4", rt.label_pair({"loai": "chat", "entity": "production"}, {"loai": "chat", "entity": "defect"})["accept"] == "A4")
    row_a = run_row("k", data_that("production", "2026-11-04", "2026-11-04", ["line"], factory="FAC01"))
    row_a["factory_code"] = "DJVN1"
    row_b = run_row("k", data_that("production", "2026-11-04", "2026-11-04", ["line"], factory="FAC01"))
    check("tool table factory comes from plan not session", rt.label_rows(row_a, row_b)["label"] == "same")
    check("tool table entity differs is tool_differs", rt.label_pair(base_fields, dict(base_fields, entity="defect"))["label"] == "tool_differs")

    mut_threshold = mutate(os.path.join(TESTS_DIR, "replay_real_turns.py"), tmp, "mut_threshold.py", "if delta > 300:", "if delta > 1000000000:")
    far_turn = turn("x", "C99", Q2, "2026-11-01T01:05:00Z")
    check("mutation dropping the 300s threshold is caught", rr.match_approved(far_turn, approved) is None and mut_threshold.match_approved(far_turn, approved) is not None)
    mut_shift = mutate(os.path.join(TESTS_DIR, "replay_real_turns.py"), tmp, "mut_shift.py", "return dt.astimezone(timezone(timedelta(hours=7))).replace(tzinfo=None)", "return dt.replace(tzinfo=None)")
    check("mutation dropping the +7h shift is caught", rr.match_approved(turns[0], approved) is not None and mut_shift.match_approved(turns[0], approved) is None)
    mut_conv = mutate(os.path.join(TESTS_DIR, "replay_real_turns.py"), tmp, "mut_conv.py", "if fixture_conv is not None and str(fixture_conv) != conv:", "if False:")
    other_conv = turn("y", "C5", Q1, "2026-11-01T01:00:00Z")
    check("mutation dropping the conversation filter is caught", rr.match_approved(other_conv, approved) is None and mut_conv.match_approved(other_conv, approved) is not None)
    mut_nearest = mutate(os.path.join(TESTS_DIR, "replay_real_turns.py"), tmp, "mut_nearest.py", "return min(kept, key=lambda pair: pair[0])[1]", "return max(kept, key=lambda pair: pair[0])[1]")
    check("mutation dropping nearest wins is caught", rr.match_approved(turns[2], approved)["id"] == "F3a" and mut_nearest.match_approved(turns[2], approved)["id"] == "F3b")
    mut_template = mutate(os.path.join(TESTS_DIR, "replay_tool_table.py"), tmp, "mut_template.py", "if tool_key(fa) != tool_key(fb):", "if fa.get(\"template_id\") != fb.get(\"template_id\"):")
    check("mutation back to template comparison is caught", mut_template.label_pair(base_fields, other_template)["label"] == "tool_differs")
    mut_cut = mutate(os.path.join(TESTS_DIR, "hoi_quy_chat_that.py"), tmp, "mut_cut.py", "if kind and kind.get(\"cat_ky_mo\") and new_frm <= replay_ref < new_to:", "if kind and kind.get(\"cat_ky_mo\") and to_date == orig_ref and new_frm <= replay_ref < new_to:")
    mut_cut.ONTOLOGY_YAML = os.path.join(BACKEND_DIR, "app", "config", "ontology.yaml")
    mut_cut._ONTOLOGY_PERIOD_TABLE = None
    orig_out, _r = hq.reanchor_expected({"loai": "du_lieu", "cong_cu": "san_luong", "from": "2026-10-12", "to": "2026-10-18"}, {"cau": "fake tuan nay", "thoi_diem_vn": "2026-10-14 10:00"}, "2026-11-04T02:00:00Z", entity="production")
    mut_out, _r = mut_cut.reanchor_expected({"loai": "du_lieu", "cong_cu": "san_luong", "from": "2026-10-12", "to": "2026-10-18"}, {"cau": "fake tuan nay", "thoi_diem_vn": "2026-10-14 10:00"}, "2026-11-04T02:00:00Z", entity="production")
    check("mutation inferring the cut from L0 dates is caught", orig_out["to"] == "2026-11-04" and mut_out["to"] == "2026-11-08", (orig_out, mut_out))
    out_dir = os.path.join(tmp, "out")
    buf = io.StringIO()
    import contextlib
    with contextlib.redirect_stdout(buf):
        rc = rg.main(["--real", real_path, "--runs", path_a, path_b, "--approved", approved_path, "--out", out_dir])
    check("grade CLI ok and prints fix counts", rc == 0 and "(a)" in buf.getvalue() and "(e)" in buf.getvalue(), buf.getvalue())
    with open(os.path.join(out_dir, "grade.md"), encoding="utf-8") as fh:
        md_lines = [ln for ln in fh.read().splitlines() if ln.startswith("| m")]
    check("markdown grade has 4 columns and one status per row", all(ln.count("|") == 5 and ln.split("|")[2].strip() in ("DAT", "LOI", "CAN_NGUOI", "KHONG_CHAM") for ln in md_lines) and len(md_lines) == len(turns), md_lines)
    with open(os.path.join(out_dir, "grade.csv"), encoding="utf-8", newline="") as fh:
        csv_rows = list(csv.DictReader(fh))
    check("csv grade has 4 columns", csv_rows and list(csv_rows[0].keys()) == ["key", "status", "code_rule", "origin"] and len(csv_rows) == len(turns))
    print("%d/%d cases passed" % (cases - fails, cases))
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, cases))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

