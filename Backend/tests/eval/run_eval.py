# -*- coding: utf-8 -*-
"""Bo cham chat luong cau tra loi cua Sun.

Cham 5 mat moi cau: dung loai du lieu · dung tham so (nha may, ky, chieu nhom)
· SO KHOP dap an tinh doc lap · dung ngon ngu · tu choi/hoi lai dung luc.

Chay:
  python run_eval.py --cases cases_a.yaml                  # lop A (offline, phat lai)
  python run_eval.py --cases cases_b.yaml --live           # lop B (du lieu song)
  python run_eval.py --cases . --only A03
  python run_eval.py --cases cases_hoithoai.yaml --only H03   # B53a: ca mot chuoi hoi thoai
  python run_eval.py --cases cases_hoithoai.yaml --rescore eval_<ngay_gio>.json   # cham lai offline

Khoa API: bien SUN_API_KEY (hoac --api-key) = mot khoa trong API_KEYS cua backend dang cham; thieu -> ma thoat 2.

Ma thoat khac 0 khi diem duoi nguong -> dung duoc de chan release.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
import time
import unicodedata
import uuid
from datetime import datetime

import httpx
import yaml

# errors.py khong nhap gi (khong keo settings / app): nap duoc tu bo cham chay ngoai container
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from app.adapters import errors as ERR  # noqa: E402

import expected as exp

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT_DIR = os.path.join(HERE, "reports")
# B53a5: loi mang tien to nay = bo cham chua co dap an (vd chi_ra_top khong fn), khong phai Sun sai.
UNSCORED_TAG = "[chua co dap an]"
# B111: token MES test cho moi luot eval; mac dinh la chuoi gia ro rang (proxy phat lai khong xet token).
MES_TOKEN_TEST = os.environ.get("SUN_EVAL_MES_TOKEN") or "token-mes-test-eval-gia"


def is_unscored(r: dict) -> bool:
    """Luot 'chua cham': SAI chi vi cac loi [chua co dap an]. Suy tu errors (khong chi doc co) de bao cao cu
    (truoc B53a5, khong co truong unscored) va --rescore khong raw van loai dung khoi mau so."""
    # Co cu chi tin khi luot SAI: luot da DAT ma mang co (bao cao sua tay / loi ghi) khong duoc rot khoi mau so
    if r.get("unscored") and not r.get("ok"):
        return True
    errs = r.get("errors") or []
    return (not r.get("ok")) and bool(errs) and all(str(e).startswith(UNSCORED_TAG) for e in errs)


def chain_ok(turns: list) -> bool:
    """Chuoi dat = moi luot DA CHAM deu dat va co it nhat 1 luot da cham (toan luot chua cham -> khong 'dat')."""
    scored = [t for t in turns if not is_unscored(t)]
    return bool(scored) and all(t["ok"] for t in scored)

_HANGUL = re.compile(r"[가-힣]")
_VI_ONLY = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]")


def detect_lang(text: str) -> str:
    t = str(text or "")
    if _HANGUL.search(t):
        return "ko"
    if _VI_ONLY.search(t):
        return "vi"
    return "en"


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip().replace(",", "").rstrip("%")
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _bo_dong_canh_bao(s) -> str:
    """B53e5: bo cac dong bat dau bang "ℹ️" (ghi chu du lieu Sun gan san, vd "ℹ️ Số vô lý: ..."). Chi dong BAT DAU
    bang ky hieu nay; dong co "ℹ️" o giua van giu (do co the la loi van cua cau tra loi)."""
    return "\n".join(ln for ln in str(s or "").splitlines() if not ln.lstrip().startswith("ℹ"))


def _norm(s) -> str:
    """Chu thuong, moi ky tu khong phai chu/so -> mot dau cach, bao hai dau cach.
    Sun viet "PRESS‑Line A" (gach noi U+2011), "CASE ASS’Y – A"... -> so theo tu, khong theo ky tu gach."""
    t = unicodedata.normalize("NFKC", str(s or "")).lower()
    return " " + " ".join("".join(ch if ch.isalnum() else " " for ch in t).split()) + " "


# so trong cau tra loi: "43.833", "43,833", "1 119,5" (dau cach khong ngat), "-43833". Dau cach thuong KHONG
# la dau nghin: "T7 93.986" se thanh 793986.
_NUM_TXT = re.compile(r"\d[\d.,  ]*\d|\d")


def _text_numbers(text: str) -> list:
    """Moi cach doc mot so trong van ban (vi: '.' nghin ',' thap phan; en: nguoc lai) -> danh sach float."""
    out = []
    for m in _NUM_TXT.finditer(str(text or "")):
        raw = re.sub(r"[  ]", "", m.group(0)).strip(".,")
        for a, b in ((".", ","), (",", ".")):           # a = dau nghin, b = dau thap phan
            s = raw.replace(a, "").replace(b, ".")
            try:
                out.append(float(s))
            except ValueError:
                pass
    return out


_RATIO_COL = re.compile(r"pct|percent|rate|ratio", re.I)
_KIND_OF_KEY = {"lineCode": "line", "line": "line", "equipment": "equipment", "equipmentCode": "equipment"}
# Entity cua cong cu tra_kho trong app/config/tools.yaml (test_b10s2b2d_cham_T kiem hai noi con khop)
WAREHOUSE_ENTITY = "warehouse_query"
# Nguon cua luot tra kho THANH CONG: app.py tra intent cua intent_parser (llm_intent_parser: rule_based / llm /
# fallback). Cac duong khac (tra_kho tu choi, *_ve_duong_cu, rewriter, chart...) co the mang entity kho KE THUA
# tu last_entity cua phien (_tra_loi_bang_cu) -> dung danh sach cho phep, nguon la thi khong dat.
_NGUON_TRA_KHO_THAT = frozenset({"rule_based", "llm", "fallback"})


def _intent_source(resp) -> "str | None":
    """intent.source neu chac chan doc duoc, nguoc lai None.
    None khi intent khong phai dict (null/thieu/list/str, _raw cu truoc B10s2b2d) hoac source khong phai chuoi
    khac rong -> khong biet duong di thi bo cham lop T phai cho KHONG dat, khong duoc doan la dat."""
    it = resp.get("intent") if isinstance(resp, dict) else None
    if not isinstance(it, dict):
        return None
    src = it.get("source")
    if not isinstance(src, str) or not src.strip():
        return None
    return src


def _la_tra_kho_tu_choi(src) -> bool:
    # So sanh noi long (hoa thuong/khoang trang) chi dung de LOAI: "TRA_KHO " co the van la cau tu choi,
    # nen khong duoc tinh la so that; con muon DAT tu_choi thi van doi dung "tra_kho".
    return isinstance(src, str) and src.strip().lower() == "tra_kho"


# B65-4: eval dinh tuyen (cases_dinh_tuyen.yaml, expect.behavior "tuyen:<x>")
TUYEN = ("data", "about_result", "chat")
# intent.source chi xuat hien tren duong du lieu (app.py tra som, chua ghi intent.tuyen)
_NGUON_DATA = frozenset(("chu_de_chi_kho", "tra_kho", "tra_kho_ve_duong_cu", "hoi_sau", "hoi_sau_line", "period",
                         "ten_goi", "truy_vet", "truy_vet_ma"))


def _tuyen_muon(case: dict) -> "str | None":
    b = (case.get("expect") or {}).get("behavior")
    return b.split(":", 1)[1].strip() if isinstance(b, str) and b.startswith("tuyen:") else None


class Checker:
    """Moi phuong thuc tra ve danh sach loi (rong = dat)."""

    def __init__(self, case: dict, resp: dict):
        self.case = case
        self.resp = resp
        self.decision = resp.get("decision") or {}
        self.filters = self.decision.get("filters") or {}
        self.rows = ((resp.get("planner_result") or {}).get("data")) or []
        self.blocks = resp.get("blocks") or []
        self.text = resp.get("chat_text") or ""
        # B10s2b2d: intent.source = duong tra loi (tra_kho = cau tu choi co dinh cua tra kho)
        self.intent_src = _intent_source(resp)
        self.source = self.intent_src or ""

    # --- tham so ---------------------------------------------------------
    def entity(self, want) -> list:
        got = self.decision.get("entity")
        want_list = want if isinstance(want, list) else [want]
        return [] if got in want_list else ["loai du lieu: can %s, nhan %s" % (want, got)]

    def group_by_contains(self, want) -> list:
        gb = self.decision.get("group_by")
        gb = gb if isinstance(gb, list) else ([gb] if gb else [])
        miss = [d for d in (want if isinstance(want, list) else [want]) if d not in gb]
        return ["thieu chieu nhom %s (nhan %s)" % (miss, gb)] if miss else []

    def period(self, want: dict) -> list:
        errs = []
        for k in ("from", "to"):
            if k in want and str(self.filters.get(k) or "") != str(want[k]):
                errs.append("ky %s: can %s, nhan %s" % (k, want[k], self.filters.get(k)))
        return errs

    def factory(self, want) -> list:
        got = self.filters.get("factoryCode")
        return [] if got == want else ["nha may: can %s, nhan %s" % (want, got)]

    def bo_loc(self, want: dict) -> list:
        """B07b: bo loc ma tu ten goi. Gia tri null = khoa do KHONG duoc co (1457 khong kem lineCode).
        Ten KHONG la `filters`: self.filters (dict bo loc) se che mat phuong thuc, getattr tra dict."""
        errs = []
        for k, v in (want or {}).items():
            got = self.filters.get(k)
            if v is None:
                if got not in (None, "", []):
                    errs.append("bo loc %s phai trong, nhan %s" % (k, got))
            elif str(got or "") != str(v):
                errs.append("bo loc %s: can %s, nhan %s" % (k, v, got))
        return errs

    def hoi_ten_goi(self, want) -> list:
        """B07b: ten goi nhieu ma -> needs_name, name_options DU dung cac ma (thieu / thua mot ma la sai), kem
        khoi clarify field=ten_goi cho FE."""
        if not self.resp.get("needs_name"):
            return ["can hoi lai ten goi (needs_name), nhan %s" % (self.resp.get("needs_name"),)]
        got = sorted(str(o.get("value")) for o in (self.resp.get("name_options") or []) if isinstance(o, dict))
        errs = []
        if got != sorted(str(x) for x in (want or [])):
            errs.append("lua chon ten goi: can %s, nhan %s" % (sorted(str(x) for x in want or []), got))
        if not any(b.get("type") == "clarify" and b.get("field") == "ten_goi" for b in self.blocks):
            errs.append("thieu khoi clarify field=ten_goi")
        return errs

    # --- hinh dang -------------------------------------------------------
    def min_rows(self, n) -> list:
        return [] if len(self.rows) >= n else ["can it nhat %s dong, nhan %d" % (n, len(self.rows))]

    def max_rows(self, n) -> list:
        return [] if len(self.rows) <= n else ["chi duoc toi da %s dong, nhan %d" % (n, len(self.rows))]

    def required_columns(self, cols) -> list:
        have = set()
        for r in self.rows:
            if isinstance(r, dict):
                have |= set(r.keys())
        miss = [c for c in cols if c not in have]
        return ["thieu cot %s" % miss] if miss else []

    def required_labels(self, labels) -> list:
        """B109: tieu de cot nguoi dung THAY (planner_result.column_labels, nhan columns.NHAN theo ngon ngu luot) —
        moi nhan can co phai la nhan cua mot cot co mat trong bang."""
        pr = self.resp.get("planner_result") if isinstance(self.resp.get("planner_result"), dict) else {}
        cl = pr.get("column_labels") if isinstance(pr.get("column_labels"), dict) else {}
        have = set()
        for r in self.rows:
            if isinstance(r, dict):
                have |= set(r.keys())
        thay = {v for k, v in cl.items() if k in have}
        miss = [n for n in labels if n not in thay]
        return ["thieu tieu de cot %s (co %s)" % (miss, sorted(thay))] if miss else []

    def blocks_contain(self, types) -> list:
        got = {b.get("type") for b in self.blocks}
        miss = [t for t in types if t not in got]
        return ["thieu khoi %s (co %s)" % (miss, sorted(got))] if miss else []

    def text_contains_any(self, words) -> list:
        low = self.text.lower()
        return [] if any(str(w).lower() in low for w in words) else ["cau tra loi khong nhac toi %s" % words]

    def text_not_contains(self, words) -> list:
        low = self.text.lower()
        hit = [w for w in words if str(w).lower() in low]
        return ["cau tra loi khong duoc nhac %s" % hit] if hit else []

    # --- chi ra mot doi tuong (line / may) -------------------------------
    def _mentioned(self, factory, kind, candidates, bo_canh_bao=False) -> tuple:
        """(ham hit(ma), danh sach ma ung vien, ban do ten). Nhan ma HOAC ten (ten < 4 ky tu bo qua: qua chung).
        bo_canh_bao: B53e5 — chi dung khi DEM doi tuong liet ke them. Dong "ℹ️ Số vô lý: ARMA, ARMD..." la ghi chu
        du lieu bat buoc (luat 5) Sun gan truoc cau tra loi, khong phai Sun liet ke lai bang (H06.3 bi tinh "them 5")."""
        names = exp.names(factory, kind) if kind else {}
        text = _norm(_bo_dong_canh_bao(self.text) if bo_canh_bao else self.text)

        def hit(code, skip_name=None):
            if _norm(code) in text:
                return True
            nm = names.get(code) or ""
            return len(nm.strip()) >= 4 and nm != skip_name and _norm(nm) in text
        # khoa co the la so (int) lan chuoi -> sorted() tron int/str se TypeError, ep het ve str
        return hit, sorted({str(c) for c in candidates} | {str(n) for n in names}), names

    def _singled(self, top, factory, kind, candidates, max_others, key_col=None) -> list:
        """Cau tra loi phai CHI RA `top`, khong duoc tra lai ca danh sach: liet ke du moi line thi chu "CA01" nao
        cung co mat -> kiem 'co nhac' se dat gia. Cho phep nhac them toi da `max_others` doi tuong khac (vd "thap
        nhat CA01, sau do MO01")."""
        hit, cands, names = self._mentioned(factory, kind, candidates)
        hit_ngoai_canh_bao = self._mentioned(factory, kind, candidates, bo_canh_bao=True)[0]
        # Bang nhieu dong CUNG mot khoa (vd may x thang, numbers() cong lai) van la "chi ra mot doi tuong"
        # Dong None (phan tu loi) bo qua, nhung phai con it nhat 1 dong that: bang rong / chi None khong duoc dat oan
        real = [r for r in (self.rows or []) if r is not None]
        one_row = bool(real and key_col is not None
                       and all(str(r.get(key_col)) == str(top) for r in real))
        errs = []
        if not (hit(top) or one_row):
            errs.append("khong chi ra %s%s" % (top, (" (%s)" % names[top]) if names.get(top) else ""))
        others = [c for c in cands if c != str(top) and hit_ngoai_canh_bao(c, skip_name=names.get(top))]
        if len(others) > max_others:
            errs.append("liet ke them %d doi tuong khac (%s) — can chi ra mot, khong tra lai ca bang"
                        % (len(others), ", ".join(others[:6])))
        return errs

    def chi_ra_top(self, spec: dict) -> list:
        """B53a: "line nao thap nhat?", "may nao dung nhieu nhat?" — dap an tinh tu snapshot (fn + metric + order),
        khong ghi tay. Khong co fn: chi kiem cau tra loi neu 1..1+max_others doi tuong (vd OEE chua co ham dap an)."""
        exp._INDEX.clear()
        factory = spec.get("factory") or self.case.get("factory") or self.filters.get("factoryCode")
        kind = spec.get("kind", "line")
        max_others = int(spec.get("max_others", 1))
        if not spec.get("fn"):
            # Khong co dap an thi khong biet Sun chi DUNG hay chi BAT KY -> khong bao gio cho DAT (tester
            # B53a3 V15): luon SAI kem ghi chu ro de bao cao khong lan voi loi that, va khong cong vao diem dat.
            # B53a5: thong bao nhanh nay mang tien to -> luot chi co cac loi nay la "chua cham", bi loai khoi
            # mau so. Rieng "liet ke qua max_others" KHONG tien to (dieu phoi chon b): tra lai ca bang thay vi chi
            # ra mot la loi that cua cau tra loi, sai bat ke dap an la gi -> van tinh SAI.
            note = UNSCORED_TAG + " chi_ra_top khong co fn — khong cham dung sai"
            hit, cands, _ = self._mentioned(factory, kind, [])
            got = [c for c in cands if hit(c)]
            if not got:
                return [note, UNSCORED_TAG + " khong chi ra %s nao" % kind]
            # B53e5: dem liet ke tren cau tra loi da bo dong canh bao "ℹ️"; "co chi ra" van tinh tren ca loi
            hit_lk = self._mentioned(factory, kind, [], bo_canh_bao=True)[0]
            liet_ke = [c for c in cands if hit_lk(c)]
            if len(liet_ke) > 1 + max_others:
                return [note, "liet ke %d %s (%s) — can chi ra mot" % (len(liet_ke), kind, ", ".join(liet_ke[:6]))]
            return [note + "; Sun chi ra %s" % ", ".join(got)]
        want = {k: v for k, v in exp.compute(spec["fn"], factory, spec.get("args") or {}).items() if k != "_total"}
        if spec.get("where_positive"):
            want = {k: v for k, v in want.items() if v.get(spec["where_positive"])}
        if not want:
            return ["dap an %s rong" % spec["fn"]]
        metric = spec["metric"]
        top = sorted(want, key=lambda k: want[k][metric], reverse=spec.get("order", "desc") != "asc")[0]
        return self._singled(top, factory, kind, list(want), max_others)

    def so_trong_tra_loi(self, spec: dict) -> list:
        """B53a: so dap an (vd muc giam 43.833) phai co trong cau tra loi hoac trong mot o cua bang.
        Dung khi Sun khong co cot rieng cho so do ("giam bao nhieu?" -> Sun tinh trong loi van)."""
        exp._INDEX.clear()
        factory = spec.get("factory") or self.case.get("factory") or self.filters.get("factoryCode")
        want = exp.compute(spec["fn"], factory, spec.get("args") or {})
        w = abs(float((want.get(spec.get("key", "_total")) or {}).get(spec["metric"], 0.0)))
        tol = max(float(spec.get("tolerance", 0.5)), w * 0.001)
        got = _text_numbers(self.text)
        for r in self.rows:
            for v in (r or {}).values():
                n = _num(v)
                if n is not None:
                    got.append(n)
        if any(abs(abs(g) - w) <= tol for g in got):
            return []
        return ["khong thay so %s = %.2f trong cau tra loi / bang" % (spec["metric"], w)]

    def ty_le_gop(self, spec: dict) -> list:
        """B65-1 (H42 b): ty le gop cua ca bang = Σtu ÷ Σmau × 100, tinh tu CHINH cac dong Sun tra, phai co trong
        loi van. Bat loi cong / trung binh cong cac % (vd "tỷ lệ đạt chung" = TB % cac model). Khong can dap an
        ngoai -> dung duoc ca khi chay record voi MES that.
        0 dong / Σmau <= 0 -> chua cham (ngay nghi: "khong do duoc", khong tinh SAI)."""
        tu, mau = spec["tu"], spec["mau"]
        tol = float(spec.get("tolerance", 0.1))
        _TONG = ("tổng", "tổng cộng", "total", "tong")
        rows = [r for r in self.rows if isinstance(r, dict)
                # dong tong (neu co) dem hai lan -> bo
                and not any(isinstance(v, str) and v.strip().lower() in _TONG for v in r.values())]
        if not rows:
            return ["%s ty_le_gop: 0 dong — khong do duoc" % UNSCORED_TAG]
        if not any(tu in r for r in rows) or not any(mau in r for r in rows):
            return ["ty_le_gop: bang thieu cot %s / %s" % (tu, mau)]
        # Tu va mau tren CUNG tap dong: dong thieu / rac mot ben thi bo ca hai, khong doc thanh 0
        cap = [(_num(r.get(tu)), _num(r.get(mau))) for r in rows]
        cap = [(a, b) for a, b in cap if a is not None and b is not None and a == a and b == b
               and abs(a) != float("inf") and abs(b) != float("inf")]
        st = sum(a for a, _ in cap)
        sm = sum(b for _, b in cap)
        if sm <= 0:
            return ["%s ty_le_gop: tong %s = %s — khong do duoc" % (UNSCORED_TAG, mau, sm)]
        w = st / sm * 100
        got = _text_numbers(self.text)
        if any(abs(g - w) <= tol + 1e-9 for g in got):
            return []
        return ["khong thay ty le gop %s/%s = %.2f%% (Σ%s %.0f ÷ Σ%s %.0f) trong cau tra loi"
                % (tu, mau, w, tu, st, mau, sm)]

    def language(self, want) -> list:
        got = detect_lang(self.text)
        return [] if got == want else ["ngon ngu: can %s, nhan %s" % (want, got)]

    # --- lop T: tra kho (B10s2b2d) -----------------------------------------
    # B10s2b2c: T11 "dat" chi vi chu "production" nam trong danh sach lua chon cua cau hoi lai nha may, va T01-T03
    # khong ai cham duong di -> phai cham DUONG (intent.source / decision.entity), khong chi chu trong cau tra loi.
    def tra_kho(self, want) -> list:
        ent = str(self.decision.get("entity") or "")
        if want == "co":
            errs = [] if ent == WAREHOUSE_ENTITY else ["can tra_kho (entity %s), nhan entity %s / nguon %s"
                                                      % (WAREHOUSE_ENTITY, ent or "khong co", self.source or "khong co")]
            # Nhu tu_choi: intent phai doc duoc (dict + source) moi biet so di tu kho, khong phai cau tu choi.
            if self.intent_src is None:
                errs.append("can intent dict co source de biet duong tra_kho, nhan intent khong doc duoc")
            elif _la_tra_kho_tu_choi(self.intent_src):
                errs.append("can so tu kho, nhan cau tu choi co dinh cua tra_kho")
            elif self.intent_src not in _NGUON_TRA_KHO_THAT:
                errs.append("can nguon cua luot tra kho that (%s), nhan nguon %s (entity kho co the ke thua phien)"
                            % ("/".join(sorted(_NGUON_TRA_KHO_THAT)), self.source))
            # 0 dong = khong co so nao tu kho (vd duong ve cu chi co ghi chu "chua dong so")
            if not self.rows:
                errs.append("can it nhat 1 dong tu kho, nhan 0 dong")
            return errs
        if want == "khong":
            errs = []
            if ent == WAREHOUSE_ENTITY:
                errs.append("khong duoc doc kho, nhan entity %s" % ent)
            if _la_tra_kho_tu_choi(self.intent_src):
                errs.append("khong duoc toi tra_kho, nhan nguon %s" % self.source)
            return errs
        if want == "tu_choi":
            errs = [] if self.source == "tra_kho" else ["can cau tu choi cua tra_kho (nguon tra_kho), nhan nguon %s"
                                                       % (self.source or "khong co")]
            if self.rows:
                errs.append("tu choi thi khong duoc co bang, nhan %d dong" % len(self.rows))
            return errs
        return ["khong hieu tra_kho: %s" % want]

    def ky_mo_api(self, want) -> list:
        ent = str(self.decision.get("entity") or "")
        # intent khong doc duoc -> khong biet bang den tu dau -> khong tinh la so API
        so_api = (bool(self.rows) and bool(ent) and ent != WAREHOUSE_ENTITY
                  and self.intent_src is not None and not _la_tra_kho_tu_choi(self.intent_src))
        if want == "so_api":
            return [] if so_api else ["ky mo: can bang so MES API, nhan %d dong / entity %s / nguon %s"
                                      % (len(self.rows), ent or "khong co", self.source or "khong co")]
        if want == "so_hoac_ghi_chu":
            # Ghi chu chi dat khi KHONG co dong kho lan vao: entity khac kho va 0 dong
            ghi_chu = (self.intent_src == "tra_kho_ve_duong_cu" and "chưa đóng sổ" in self.text.lower()
                       and ent != WAREHOUSE_ENTITY and not self.rows)
            if so_api or ghi_chu:
                return []
            return ["ky mo: can bang so MES API hoac ghi chu 'chưa đóng sổ' (nguon tra_kho_ve_duong_cu), nhan "
                    "%d dong / entity %s / nguon %s" % (len(self.rows), ent or "khong co", self.source or "khong co")]
        return ["khong hieu ky_mo_api: %s" % want]

    # --- hanh vi ---------------------------------------------------------
    def behavior(self, want) -> list:
        types = {b.get("type") for b in self.blocks}
        err = str(self.resp.get("error") or "")
        if want == "abstain":
            ok = (not self.rows) and (self.text.strip() != "")
            return [] if ok else ["can tu choi (khong do bang), nhan %d dong" % len(self.rows)]
        if want == "clarify":
            return [] if "clarify" in types or self.resp.get("needs_factory") else ["can hoi lai, nhan %s" % sorted(types)]
        if want == "no_permission":
            return [] if err == "no_permission" else ["can bao khong co quyen, nhan error=%s" % (err or "khong co")]
        if want == "can_dang_nhap":  # B111: luot khong token -> "can dang nhap MES", 0 dong
            ok = err == "mes_login_required" and not self.rows
            return [] if ok else ["can bao can dang nhap MES, nhan error=%s / %d dong" % (err or "khong co", len(self.rows))]
        if want == "data":
            return [] if self.rows else ["can co du lieu, nhan bang rong"]
        if isinstance(want, str) and want.startswith("tuyen:"):
            muon = want.split(":", 1)[1].strip()
            if muon not in TUYEN:
                return ["khong hieu tuyen can kiem: %s" % want]
            got = self.tuyen_nhan()
            return [] if got == muon else ["tuyen: can %s, nhan %s" % (muon, got or "khong doc duoc")]
        return ["khong hieu hanh vi can kiem: %s" % want]

    def tuyen_nhan(self) -> "str | None":
        """B65-4: tuyen Sun da chon. intent.tuyen (app.py ghi o cac duong dinh tuyen); khong co thi co dong = data;
        hoi lai (ky / nha may) hoac nguon chi co tren duong du lieu (kho, truy vet, hoi sau) = data. Con lai None
        (khong doc duoc -> SAI, khong doan)."""
        it = self.resp.get("intent") if isinstance(self.resp.get("intent"), dict) else {}
        t = it.get("tuyen")
        if isinstance(t, str) and t in TUYEN:
            return t
        if self.rows:
            return "data"
        if (self.resp.get("needs_period") or self.resp.get("needs_factory") or self.resp.get("needs_name")
                or any(b.get("type") == "clarify" for b in self.blocks if isinstance(b, dict))):
            return "data"
        if self.source in _NGUON_DATA:
            return "data"
        return None

    # --- so lieu ---------------------------------------------------------
    def numbers(self, spec: dict) -> list:
        # Lop B ghi du lieu ngay trong luc cham -> phai doc lai thu muc ban ghi,
        # khong dung ban da nho trong bo dem tu cau truoc.
        exp._INDEX.clear()
        # B53a: chuoi hoi thoai doi nha may giua chung ("con DJVN thi sao?") -> dap an theo nha may trong spec,
        # con context gui Sun van la nha may cua chuoi (FE khong tu doi nha may theo cau nguoi dung go).
        factory = spec.get("factory") or self.case.get("factory") or self.filters.get("factoryCode")
        want = exp.compute(spec["fn"], factory, spec.get("args") or {})
        key_col = spec.get("key_col")
        mapping = spec["map"]                      # ten trong dap an -> ten cot cua Sun
        tol = float(spec.get("tolerance", 0.5))
        top = int(spec.get("top", 0))              # chi kiem N khoa lon nhat
        errs = []

        if key_col is None:                        # tong toan bang
            got_row = {}
            for r in self.rows:
                for k, v in (r or {}).items():
                    n = _num(v)
                    if n is not None:
                        got_row[k] = got_row.get(k, 0.0) + n
            pairs = [(mapping[m], want["_total"][m], got_row.get(mapping[m])) for m in mapping]
        else:
            keys = list(want.keys())
            if top:
                first = list(mapping.keys())[0]
                keys = sorted(keys, key=lambda k: -want[k][first])[:top]
            pairs = []
            for k in keys:
                same = [r for r in self.rows if str((r or {}).get(key_col)) == str(k)]
                if not same:
                    errs.append("thieu dong %s=%s" % (key_col, k))
                    continue
                for m, col in mapping.items():
                    vals = [_num(r.get(col)) for r in same]
                    vals = [v for v in vals if v is not None]
                    if len(same) > 1 and _RATIO_COL.search(col):
                        # ty le khong cong duoc; bang may x thang hoi ty le thi phai co khoa thang trong spec
                        errs.append("%s=%s co %d dong, cot ty le %s khong cong duoc" % (key_col, k, len(same), col))
                        continue
                    # B53a: bang may x thang (H10.1: 25 may x 2 thang) co nhieu dong cung khoa may -> cong lai
                    # roi moi so voi dap an ca ky; truoc day lay dong dau = mot thang so voi tong hai thang.
                    pairs.append(("%s[%s]" % (col, k), want[k][m], sum(vals) if vals else None))
            if top == 1 and keys:
                # "may nao nhieu nhat?": tra lai nguyen bang luot truoc thi dong dung van co -> phai chi ra mot
                errs.extend(self._singled(keys[0], factory, _KIND_OF_KEY.get(key_col), list(want),
                                          int(spec.get("max_others", 1)), key_col=key_col))

        for label, w, g in pairs:
            if g is None:
                errs.append("khong tim thay so cho %s (can %.2f)" % (label, w))
            elif abs(g - w) > max(tol, abs(w) * 0.001):
                errs.append("%s: can %.2f, nhan %.2f" % (label, w, g))
        return errs


def ask(base: str, key: str, case: dict, timeout: float, session_id: str | None = None,
        context_extra: dict | None = None) -> dict:
    """session_id: B53a — moi luot cua mot chuoi gui CUNG mot phien, Sun moi nho duoc cau truoc.
    context_extra: tron vao context nhu FE gui (vd ten_goi = danh sach ma nguoi dung bam o khoi clarify)."""
    ctx = {"session_id": session_id or case.get("session") or ("EV-%s-%s" % (case["id"], uuid.uuid4().hex[:4])),
           "locale": case.get("locale", "vi"),
           "userId": "eval@dongjin.vn", "userName": "Eval"}
    if case.get("factory"):
        ctx["factoryCode"] = case["factory"]
    # B111: /analyze khong token = can dang nhap MES (khong con che do dich vu) -> eval luon gui token test.
    # Proxy phat lai khong xet token; token that KHONG ghi vao repo (dat qua env SUN_EVAL_MES_TOKEN).
    # Ca co `mes_token: ""` (hoac null) = co y KHONG gui token (kiem "can dang nhap MES").
    if "mes_token" not in case:
        ctx["mesToken"] = MES_TOKEN_TEST
    elif case.get("mes_token"):
        ctx["mesToken"] = case["mes_token"]
    if context_extra:
        ctx.update(context_extra)
    body = {"input": case["question"], "context": ctx}
    r = httpx.post(base + "/analyze", json=body, headers={"Authorization": "Bearer " + key}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _files(path: str) -> list:
    if os.path.isdir(path):
        return sorted(glob.glob(os.path.join(path, "cases_*.yaml")))
    return [path if os.path.isabs(path) else os.path.join(HERE, path)]


def load_suite(path: str) -> tuple:
    """(cases, chains). Chuoi (B53a): `chains: [{id, factory?, locale?, turns: [{question, context_extra?, expect}]}]`.
    Moi luot thanh mot dict giong mot cau cu (id = '<chuoi>.<so luot>') de dung lai nguyen Checker."""
    cases, chains = [], []
    for f in _files(path):
        with open(f, encoding="utf-8") as fh:
            doc = yaml.safe_load(fh) or {}
        meta = doc.get("meta") or {}
        for c in doc.get("cases") or []:
            c.setdefault("factory", meta.get("factory"))
            c["_file"] = os.path.basename(f)
            cases.append(c)
        for ch in doc.get("chains") or []:
            fac = ch.get("factory") or meta.get("factory")
            turns = []
            for i, t in enumerate(ch.get("turns") or [], 1):
                turn = dict(t)
                turn["id"] = "%s.%d" % (ch["id"], i)
                turn["factory"] = fac
                turn.setdefault("locale", ch.get("locale", "vi"))
                turn["_file"] = os.path.basename(f)
                turns.append(turn)
            chains.append({"id": ch["id"], "topic": ch.get("topic", ""), "factory": fac,
                           "_file": os.path.basename(f), "turns": turns})
    return cases, chains


def load_cases(path: str) -> list:
    return load_suite(path)[0]


MISSING_LOG = os.path.join(HERE, "snapshots", "missing.log")


def _missing_lines() -> int:
    try:
        with open(MISSING_LOG, encoding="utf-8") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def _missing_size() -> int:
    try:
        return os.path.getsize(MISSING_LOG)
    except OSError:
        return 0


CHAN_LOG = os.path.join(HERE, "snapshots", "chan.log")


def _chan_size() -> int:
    try:
        return os.path.getsize(CHAN_LOG)
    except OSError:
        return 0


def _missing_since(offset: int, path: str | None = None) -> list:
    """Dong missing.log (hoac `path`, vd chan.log) ghi them tu `offset` (luot chay noi tiep nhau -> dung la cua luot
    nay), chi giu duong API MES (/api/rest/...): proxy phat lai mo cong ra ngoai, may quet goi /pools/... cung bi ghi."""
    try:
        with open(path or MISSING_LOG, "rb") as f:
            f.seek(offset)
            new = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    out = []
    for ln in new:
        parts = ln.split(" ", 2)
        if len(parts) == 3 and parts[2].startswith("/api/"):
            out.append(ln.strip())
    return out


# Ma `error` Sun tra khi MES khong tra duoc du lieu: MOT tap, khai o app/adapters/errors.py (app.py tra bang cac hang
# do; HOA-e470fff: truoc day tap nay khai lai o day va thieu mes_du_lieu_hong cua B93c)
MES_LOI = ERR.MA_MES_KHONG_TRA_DU_LIEU
# Ma proxy phat lai (mes_recorder.py) tra khi KHONG phuc vu duoc request: thieu ban ghi, chan, loi upstream luc ghi
MA_PROXY_KHONG_PHUC_VU = 599


# Q9: error codes that classify a failed turn as integration/auth instead of
# understanding. The single source for the codes is app/adapters/errors.py;
# this set only selects which of those codes move a turn out of the
# understanding score. MES transport failures (mes_http_error and friends)
# stay out: they are environment failures already tracked separately.
INTEGRATION_AUTH_ERRORS = frozenset({
    ERR.MES_CAN_DANG_NHAP,
    ERR.MES_UNAUTHORIZED,
    ERR.MES_MISSING_ACCESS_TOKEN,
    ERR.NO_PERMISSION,
})


def integration_auth_reason(result):
    """Return the integration/auth error code of a failed turn, else None.

    Classification reads only the structured ``error`` field of the stored
    answer: the top-level field when present, otherwise the stored ``raw``
    copy produced by ``_raw``. It never reads turn ids, questions, chat text,
    or error message strings, so a new turn with the same code classifies
    itself. A passing turn never moves, and an unknown or missing code stays
    in the understanding score.
    """
    if not isinstance(result, dict) or result.get("ok"):
        return None
    code = result.get("error")
    if not isinstance(code, str):
        raw = result.get("raw")
        code = raw.get("error") if isinstance(raw, dict) else None
    if not isinstance(code, str):
        return None
    code = code.strip()
    return code if code in INTEGRATION_AUTH_ERRORS else None


def summarize_scores(results):
    """Split a report into understanding score, legacy score, and the
    integration/auth section. The three new buckets (understanding turns,
    integration/auth turns, other unscored turns) partition every turn, so
    an integration/auth turn can never disappear from both scores. The
    legacy score keeps the old rule (all scored turns, integration/auth
    included) for comparison only.
    """
    items = [r for r in (results or []) if isinstance(r, dict)]
    auth = []
    auth_ids = set()
    for r in items:
        reason = integration_auth_reason(r)
        if reason is not None:
            auth.append({"id": r.get("id"), "reason": reason})
            auth_ids.add(id(r))
    legacy = [r for r in items if not is_unscored(r)]
    legacy_passed = sum(1 for r in legacy if r.get("ok"))
    understanding = [r for r in legacy if id(r) not in auth_ids]
    understanding_passed = sum(1 for r in understanding if r.get("ok"))
    return {"total": len(items),
            "legacy_passed": legacy_passed, "legacy_total": len(legacy),
            "legacy_score": _pct(legacy_passed, len(legacy)),
            "legacy_unscored": len(items) - len(legacy),
            "understanding_passed": understanding_passed,
            "understanding_total": len(understanding),
            "understanding_score": _pct(understanding_passed, len(understanding)),
            "integration_auth": auth,
            "unscored": len(items) - len(understanding) - len(auth)}


def integration_gate_ok(count, prod_count):
    """Separate integration/auth gate: True when no prod baseline was
    given, or when the current count did not rise above the prod count."""
    return prod_count is None or count <= prod_count


def format_integration_auth(entries):
    """Compact listing of the integration/auth section: id=reason pairs."""
    if not entries:
        return "none"
    return ", ".join("%s=%s" % (e.get("id"), e.get("reason")) for e in entries)


def loi_mes(resp: dict) -> dict | None:
    """B104: luot loi MES doc tu truong CO CAU TRUC cua payload Sun: `error` (mes_http_error / mes_unreachable) va
    ma HTTP `mes_status` (chi co khi MES tra ma, B93). Khong do chuoi trong chat_text. None = khong phai loi MES."""
    err = (resp or {}).get("error")
    if err not in MES_LOI:
        return None
    ma = (resp or {}).get("mes_status")
    return {"error": err, "mes_status": ma if isinstance(ma, int) else None}


def phan_loai_thieu(resp: dict, miss_paths: list, chan_paths: list) -> dict:
    """B104: gan co cho luot loi moi truong phat lai.
    - `missing` (thieu ban ghi): proxy them dong missing.log trong luot; HOAC Sun bao loi MES ma 599 (ma rieng cua
      proxy) ma proxy KHONG ghi dong chan nao — truong hop proxy chay noi khac, khong doc duoc log cua no.
    - `proxy_chan`: proxy chan request (chan.log, vd POST /api/rest/v1/report ngoai danh sach POST doc). Day KHONG
      phai thieu ban ghi: Sun goi mot duong ma ghi them ban ghi cung khong chua duoc -> dem rieng, khong che loi Sun.
    Truoc B104: `"599" in resp.error` — tu B93 error la "mes_http_error", so 599 chi con trong chat_text -> khong bao
    gio dung."""
    lm = loi_mes(resp)
    chan = bool(chan_paths)
    ma_proxy = bool(lm) and lm["error"] == ERR.MES_HTTP_ERROR and lm["mes_status"] == MA_PROXY_KHONG_PHUC_VU
    return {"missing": bool(miss_paths) or (ma_proxy and not chan), "proxy_chan": chan, "mes_loi": lm}


def _is_429(e: Exception | None, resp: dict) -> bool:
    if isinstance(e, httpx.HTTPStatusError) and e.response is not None and e.response.status_code == 429:
        return True
    err = str((resp or {}).get("error") or "")
    return "429" in err or "rate_limit" in err.lower()


def run_one(base: str, key: str, case: dict, timeout: float, session_id: str | None = None,
            context_extra: dict | None = None) -> dict:
    """Hoi + cham mot cau / mot luot. Tach rieng 'thieu ban ghi' (MES phat lai tra 599, them dong vao missing.log)
    va 429: hai loai nay la loi moi truong do, khong phai Sun tra loi sai -> bao cao phai dem rieng."""
    t0 = time.time()
    errs, resp, exc = [], {}, None
    miss0, chan0 = _missing_size(), _chan_size()
    try:
        resp = ask(base, key, case, timeout, session_id=session_id, context_extra=context_extra)
    except Exception as e:
        exc = e
        errs.append(_call_error(e))
    if exc is None:
        errs.extend(score_resp(case, resp))
    dt = time.time() - t0
    miss_paths = _missing_since(miss0)
    chan_paths = _missing_since(chan0, CHAN_LOG)
    pl = phan_loai_thieu(resp, miss_paths, chan_paths)
    missing = pl["missing"]
    unscored = exc is None and is_unscored({"ok": not errs, "errors": errs})
    tm = _tuyen_muon(case)
    return {"id": case["id"], "question": case["question"], "file": case.get("_file"),
            # B65-4: tuyen muon / nhan de in % dinh tuyen dung (chi cau co expect.behavior "tuyen:...")
            "tuyen_muon": tm, "tuyen_nhan": Checker(case, resp).tuyen_nhan() if tm and exc is None else None,
            "ok": not errs, "errors": errs, "seconds": round(dt, 1), "unscored": unscored,
            # chan = luot SAI (da cham) va co thieu ban ghi (co the vi thieu); phu = luot van dat (vd OEE ghep them
            # bi 599); luot chua cham + thieu ban ghi khong tinh chan (khong biet dung sai), van dem trong 'missing'
            "missing": missing, "missing_blocking": missing and bool(errs) and not unscored,
            "missing_paths": miss_paths[:10],
            # B104: proxy chan (khong phai thieu ban ghi) + loi MES doc tu payload co cau truc
            "proxy_chan": pl["proxy_chan"], "chan_paths": chan_paths[:10], "mes_loi": pl["mes_loi"],
            "rate_limited": _is_429(exc, resp), "auth_error": _is_auth(exc),
            "entity": (resp.get("decision") or {}).get("entity"),
            "rows": len((resp.get("planner_result") or {}).get("data") or []),
            "usage": resp.get("usage"), "raw": _raw(resp)}


def score_resp(case: dict, resp: dict) -> list:
    """Cham mot phan hoi da co (dung chung cho goi that va --rescore tu bao cao luu)."""
    errs = []
    ck = Checker(case, resp)
    for name, spec in (case.get("expect") or {}).items():
        fn = getattr(ck, name, None) if not name.startswith("_") else None
        if fn is None:
            errs.append("kiem tra khong ro: %s" % name)
            continue
        try:
            errs.extend(fn(spec))
        except Exception as e:                       # spec hong / thieu snapshot: bao loi, khong dung ca loat
            errs.append("loi khi kiem %s: %s" % (name, e))
    # B10s2b2d: truong rieng lop T nam ngoai `expect` (cases_trakho.yaml) — truoc day khong ai cham
    for name in ("tra_kho", "ky_mo_api"):
        if case.get(name) is not None and name not in (case.get("expect") or {}):
            errs.extend(getattr(ck, name)(case[name]))
    return errs


def _raw(resp: dict) -> dict:
    """Phan can de cham lai offline (--rescore) khi sua bo cham, khong phai hoi lai Sun / Groq."""
    resp = resp or {}
    return {k: resp.get(k) for k in ("decision", "intent", "planner_result", "blocks", "chat_text", "error",
                                     "mes_status", "needs_name", "name_options", "needs_factory") if k in resp}


def _is_auth(e: Exception | None) -> bool:
    return (isinstance(e, httpx.HTTPStatusError) and e.response is not None
            and e.response.status_code in (401, 403))


def _call_error(e: Exception) -> str:
    if _is_auth(e):
        return ("loi goi Sun: khoa API bi tu choi (%d) — dat SUN_API_KEY (hoac --api-key) bang mot khoa trong "
                "API_KEYS cua backend dang cham" % e.response.status_code)
    return "loi goi Sun: %s" % e


def run_chain(base: str, key: str, chain: dict, timeout: float, delay: float = 0.0, on_turn=None) -> dict:
    """Chay het cac luot voi CUNG session_id; luot truoc sai van chay tiep luot sau (do duoc tung luot)."""
    sid = "EVH-%s-%s" % (chain["id"], uuid.uuid4().hex[:6])
    out = []
    for turn in chain["turns"]:
        r = run_one(base, key, turn, timeout, session_id=sid, context_extra=turn.get("context_extra"))
        r["session_id"] = sid
        out.append(r)
        if on_turn:
            on_turn(r)
        if delay:
            time.sleep(delay)
    return {"id": chain["id"], "topic": chain.get("topic", ""), "session_id": sid, "turns": out,
            "ok": chain_ok(out)}


def _pct(a, b):
    return round(a / b * 100, 1) if b else 0.0


def score_chains(chain_results: list) -> dict:
    """Diem theo luot, rieng luot 2-4 (can nho ngu canh), theo chuoi (moi luot dat), dem rieng thieu ban ghi / 429.
    B53a5: luot chua cham bi loai khoi CA tu lan mau (luot, luot 2-4); chuoi khong con luot da cham nao cung bi loai
    khoi mau chuoi — de diem phan anh Sun, khong phan anh viec bo cham thieu dap an."""
    all_turns = [t for c in chain_results for t in c["turns"]]
    turns = [t for t in all_turns if not is_unscored(t)]
    later = [t for c in chain_results for t in c["turns"][1:4] if not is_unscored(t)]
    chains = [c for c in chain_results if any(not is_unscored(t) for t in c["turns"])]

    tp = sum(1 for t in turns if t["ok"])
    lp = sum(1 for t in later if t["ok"])
    cp = sum(1 for c in chains if chain_ok(c["turns"]))
    return {"turns_passed": tp, "turns_total": len(turns), "turn_score": _pct(tp, len(turns)),
            "later_passed": lp, "later_total": len(later), "later_score": _pct(lp, len(later)),
            "chains_passed": cp, "chains_total": len(chains), "chain_score": _pct(cp, len(chains)),
            "unscored": len(all_turns) - len(turns), "chains_unscored": len(chain_results) - len(chains),
            "missing": sum(1 for t in all_turns if t.get("missing")),
            "missing_blocking": sum(1 for t in turns if t.get("missing") and not t.get("ok")),
            "missing_minor": sum(1 for t in turns if t.get("missing") and t.get("ok")),
            "missing_unscored": sum(1 for t in all_turns if t.get("missing") and is_unscored(t)),
            "proxy_chan": sum(1 for t in all_turns if t.get("proxy_chan")),
            "rate_limited": sum(1 for t in all_turns if t.get("rate_limited"))}


def score_tuyen(results: list, chain_results: list) -> tuple:
    """(so luot co ky vong tuyen, so luot dung tuyen) tren ca cau don va cac luot cua chuoi. Luot loi goi Sun
    (tuyen_nhan None vi khong co phan hoi) van tinh la sai: khong biet Sun chon tuyen nao."""
    # main() da gop luot cua chuoi vao results -> bo trung theo doi tuong (khong theo id cau: id co the trung)
    luot, thay = [], set()
    for t in list(results or []) + [t for c in (chain_results or []) for t in c.get("turns") or []]:
        if id(t) not in thay:
            thay.add(id(t))
            luot.append(t)
    co = [t for t in luot if isinstance(t, dict) and t.get("tuyen_muon")]
    return len(co), sum(1 for t in co if t.get("tuyen_nhan") == t["tuyen_muon"])


def _print_result(r: dict) -> None:
    tag = "OK  " if r["ok"] else ("CHUA" if is_unscored(r) else "SAI ")
    note = ((" [thieu ban ghi%s]" % ("" if not r["ok"] else " - phu")) if r.get("missing") else "") \
        + (" [proxy chan]" if r.get("proxy_chan") else "") + (" [429]" if r.get("rate_limited") else "")
    _auth_reason = integration_auth_reason(r)
    if _auth_reason is not None:
        note += " [integration_auth:%s]" % _auth_reason
    print("%s %-8s %-56s %4.1fs%s%s" % (tag, r["id"], r["question"][:56], r["seconds"], note,
                                       "" if r["ok"] else "\n      - " + "\n      - ".join(r["errors"])))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="cases_a.yaml")
    ap.add_argument("--base-url", default=os.getenv("SUN_BASE_URL", "http://localhost:18081"))
    # B53a: khong con khoa mac dinh ghi cung — khoa cu khong co trong API_KEYS cua .env.docker -> 403 ca loat.
    ap.add_argument("--api-key", default=os.getenv("SUN_API_KEY", ""))
    ap.add_argument("--only", default=None)
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--delay", type=float, default=0.0)
    ap.add_argument("--min-score", type=float, default=0.0, help="duoi nguong nay -> ma thoat 1")
    # Q9: the L0 gate scores the understanding score (see _report), while
    # this separate gate fails when the integration/auth count rises above
    # the prod count. Without a baseline the separate gate stays open.
    ap.add_argument("--prod-integration-count", type=int, default=None,
                    help="prod integration/auth turn count; higher current count -> exit 1")
    ap.add_argument("--rescore", default=None,
                    help="cham lai offline tu reports/eval_*.json da luu (khong goi Sun / Groq / MES)")
    args = ap.parse_args()

    cases, chains = load_suite(args.cases)
    if args.only:
        # --only nhan ca id cau le lan id chuoi (chay ca chuoi, khong cat le mot luot: luot 2 can luot 1)
        cases = [c for c in cases if c["id"] == args.only]
        chains = [c for c in chains if c["id"] == args.only]
    if not cases and not chains:
        print("khong co cau nao de cham")
        return 1
    if args.rescore:
        return rescore(args.rescore, cases, chains, args.prod_integration_count)
    if not args.api_key:
        print("thieu khoa API: dat bien SUN_API_KEY (hoac --api-key) = mot khoa trong API_KEYS cua backend dang cham")
        return 2

    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    results = []
    chain_results = []
    n_turns = sum(len(c["turns"]) for c in chains)
    print("Cham %d cau + %d chuoi (%d luot) tren %s\n" % (len(cases), len(chains), n_turns, args.base_url))

    for case in cases:
        r = run_one(args.base_url, args.api_key, case, args.timeout)
        results.append(r)
        _print_result(r)
        if r.get("auth_error"):
            print("DUNG: khoa API bi tu choi — kiem SUN_API_KEY")
            return 2
        if args.delay:
            time.sleep(args.delay)

    for ch in chains:
        print("--- chuoi %s: %s" % (ch["id"], ch.get("topic", "")))
        cr = run_chain(args.base_url, args.api_key, ch, args.timeout, args.delay, on_turn=_print_result)
        chain_results.append(cr)
        results.extend(cr["turns"])
        if any(t.get("auth_error") for t in cr["turns"]):
            print("DUNG: khoa API bi tu choi — kiem SUN_API_KEY")
            return 2

    score = _report(stamp, args.base_url, results, chain_results)
    _gate_count = len(summarize_scores(results)["integration_auth"])
    _gate_ok = integration_gate_ok(_gate_count, args.prod_integration_count)
    if args.prod_integration_count is not None:
        print("GATE integration_auth: %d vs prod %d -> %s"
              % (_gate_count, args.prod_integration_count, "PASS" if _gate_ok else "FAIL"))
    return 1 if score < args.min_score or not _gate_ok else 0


def rescore(path: str, cases: list, chains: list, prod_integration_count=None) -> int:
    """Cham lai offline tu bao cao json da luu (truong `raw` cua tung luot) bang bo cham + YAML hien tai.
    Luot khong co `raw` (bao cao cu, truoc B53a vong 1) -> giu ket qua cu, danh dau 'raw_missing'."""
    p = path if os.path.isabs(path) or os.path.exists(path) else os.path.join(REPORT_DIR, path)
    with open(p, encoding="utf-8") as f:
        old = {r["id"]: r for r in (json.load(f).get("results") or [])}
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S") + "_rescore"
    os.makedirs(REPORT_DIR, exist_ok=True)

    def redo(case):
        o = old.get(case["id"])
        if o is None:
            return None
        r = dict(o)
        if o.get("raw"):                             # raw rong = goi Sun loi -> giu nguyen loi cu
            errs = score_resp(case, o["raw"])
            r.update(ok=not errs, errors=errs, question=case["question"])
            tm = _tuyen_muon(case)
            r.update(tuyen_muon=tm, tuyen_nhan=Checker(case, o["raw"]).tuyen_nhan() if tm else None)
        elif o.get("raw") is None:
            r["raw_missing"] = True
        # co cu (neu co) co the sai theo bo cham moi -> tinh lai tu errors hien tai, ca khi khong co raw
        r.pop("unscored", None)
        r["unscored"] = is_unscored(r)
        r["missing_blocking"] = bool(r.get("missing")) and not r["ok"] and not r["unscored"]
        return r

    results = [x for x in (redo(c) for c in cases) if x]
    chain_results = []
    for ch in chains:
        turns = [x for x in (redo(t) for t in ch["turns"]) if x]
        if turns:
            chain_results.append({"id": ch["id"], "topic": ch.get("topic", ""), "turns": turns,
                                  "session_id": turns[0].get("session_id"), "ok": chain_ok(turns)})
            results.extend(turns)
    if not results:
        print("bao cao %s khong co luot nao khop bo cau hien tai" % path)
        return 1
    n_raw = sum(1 for r in results if not r.get("raw_missing"))
    print("CHAM LAI offline %s: %d/%d luot co phan hoi luu (raw)" % (os.path.basename(p), n_raw, len(results)))
    _report(stamp, "rescore:" + os.path.basename(p), results, chain_results)
    _gate_count = len(summarize_scores(results)["integration_auth"])
    _gate_ok = integration_gate_ok(_gate_count, prod_integration_count)
    if prod_integration_count is not None:
        print("GATE integration_auth: %d vs prod %d -> %s"
              % (_gate_count, prod_integration_count, "PASS" if _gate_ok else "FAIL"))
    return 0 if _gate_ok else 1


def dong_moi_truong(sc: dict) -> str:
    """B104: MOT cho dung dong dem luot loi moi truong (thieu ban ghi / proxy chan / 429) tu score_chains, dung chung
    cho stdout va file .md (JSON luu nguyen `sc`) -> ba noi doc cung mot nguon, khong le nhau khi them loai co."""
    return ("luot thieu ban ghi (missing.log / mes_status 599): %d (chan: sai + thieu %d · phu: van dat %d · "
            "chua cham %d) · luot proxy chan request: %d · luot loi 429: %d"
            % (sc["missing"], sc["missing_blocking"], sc["missing_minor"], sc["missing_unscored"],
               sc.get("proxy_chan", 0), sc["rate_limited"]))


def _report(stamp: str, base_url: str, results: list, chain_results: list) -> float:
    # B53a5: DIEM (va --min-score) tinh tren mau da tru luot chua cham; khong con luot da cham -> 0, khong chia 0
    scored = [r for r in results if not is_unscored(r)]
    unscored = len(results) - len(scored)
    passed = sum(1 for r in scored if r["ok"])
    score = passed / len(scored) * 100 if scored else 0.0
    tok = sum((r.get("usage") or {}).get("total_tokens") or 0 for r in results)
    avg = sum(r.get("seconds") or 0 for r in results) / len(results) if results else 0.0
    print("\nDIEM: %d/%d = %.1f%% · chua cham %d · token: %d · thoi gian trung binh: %.1fs"
          % (passed, len(scored), score, unscored, tok, avg))
    # Q9: _report returns the understanding score below, so --min-score is
    # the L0 gate on understanding. The legacy score stays printed and in
    # the JSON/md reports for comparison, and the integration/auth turns
    # are listed, never silently dropped.
    summary = summarize_scores(results)
    print("UNDERSTANDING: %d/%d = %.1f%% · integration_auth %d · unscored %d"
          % (summary["understanding_passed"], summary["understanding_total"],
             summary["understanding_score"], len(summary["integration_auth"]), summary["unscored"]))
    print("INTEGRATION_AUTH: %s" % format_integration_auth(summary["integration_auth"]))
    dt_tong, dt_dung = score_tuyen(results, chain_results)
    if dt_tong:
        print("DINH TUYEN: %d/%d = %.1f%% dung tuyen (data / about_result / chat)"
              % (dt_dung, dt_tong, _pct(dt_dung, dt_tong)))
    sc = score_chains(chain_results) if chain_results else None
    if sc:
        print("HOI THOAI: luot %d/%d = %.1f%% · luot 2-4 %d/%d = %.1f%% · chuoi dat het %d/%d = %.1f%% · "
              "chua cham %d luot, %d chuoi"
              % (sc["turns_passed"], sc["turns_total"], sc["turn_score"], sc["later_passed"], sc["later_total"],
                 sc["later_score"], sc["chains_passed"], sc["chains_total"], sc["chain_score"],
                 sc["unscored"], sc["chains_unscored"]))
        print("  " + dong_moi_truong(sc))

    rep = {"time": stamp, "base_url": base_url, "score": score, "passed": passed,
           "total": len(scored), "unscored": unscored, "tokens": tok, "results": results,
           "understanding_score": summary["understanding_score"],
           "understanding_passed": summary["understanding_passed"],
           "understanding_total": summary["understanding_total"],
           "integration_auth": summary["integration_auth"]}
    if sc:
        rep["chains"] = {"summary": sc, "results": [{k: v for k, v in c.items() if k != "turns"}
                                                    for c in chain_results]}
    with open(os.path.join(REPORT_DIR, "eval_%s.json" % stamp), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    lines = ["# Ket qua eval %s" % stamp, "",
             "**Diem: %.1f%%** (%d/%d) · chua cham %d · token %d" % (score, passed, len(scored), unscored, tok),
             "**Understanding: %.1f%%** (%d/%d) · integration_auth %d (%s) · unscored %d"
             % (summary["understanding_score"], summary["understanding_passed"],
                summary["understanding_total"], len(summary["integration_auth"]),
                format_integration_auth(summary["integration_auth"]), summary["unscored"]), ""]
    if sc:
        lines += ["**Hoi thoai:** luot %.1f%% (%d/%d) · luot 2-4 %.1f%% (%d/%d) · chuoi %.1f%% (%d/%d) · "
                  "chua cham %d luot, %d chuoi · %s"
                  % (sc["turn_score"], sc["turns_passed"], sc["turns_total"],
                     sc["later_score"], sc["later_passed"], sc["later_total"],
                     sc["chain_score"], sc["chains_passed"], sc["chains_total"],
                     sc["unscored"], sc["chains_unscored"],
                     dong_moi_truong(sc)), "",
                  "| Chuoi | Chu de | Ket qua |", "|---|---|---|"]
        for c in chain_results:
            n_un = sum(1 for t in c["turns"] if is_unscored(t))
            if n_un == len(c["turns"]):
                kq = "chua cham"
            else:
                kq = "dat" if chain_ok(c["turns"]) else "**sai**"
            lines.append("| %s | %s | %s%s |" % (c["id"], c.get("topic", ""), kq,
                                                 " (chua cham %d)" % n_un if n_un and kq != "chua cham" else ""))
        lines.append("")
    lines += ["| Cau | Hoi | Ket qua | Loi |", "|---|---|---|---|"]
    for r in results:
        flag = ((" (thieu ban ghi%s)" % ("" if not r["ok"] else " - phu")) if r.get("missing") else "") \
            + (" (proxy chan)" if r.get("proxy_chan") else "") + (" (429)" if r.get("rate_limited") else "")
        _reason = integration_auth_reason(r)
        if _reason is not None:
            flag += " (integration_auth: %s)" % _reason
        kq = "dat" if r["ok"] else ("chua cham" if is_unscored(r) else "**sai**")
        lines.append("| %s | %s | %s%s | %s |" % (r["id"], r["question"][:60], kq, flag,
                                                  "<br>".join(r["errors"])[:300]))
    with open(os.path.join(REPORT_DIR, "eval_%s.md" % stamp), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("Bao cao: reports/eval_%s.md" % stamp)
    return summary["understanding_score"]


if __name__ == "__main__":
    sys.exit(main())
