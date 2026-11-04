# -*- coding: utf-8 -*-
"""B65-5-L0: bo cham hoi quy tren cac luot chat THAT (tests/fixtures/hoi_quy_chat_that.yaml).

Khong phai test pass/fail cua run_all: day la THUOC DO. Ky vong chi noi "dung cong cu + dung bo loc + dung loai",
KHONG chua con so (so luon tu du lieu).

  python tests/hoi_quy_chat_that.py --that     # mac dinh, 0 mang: cham `that` da luu cua moi luot
  python tests/hoi_quy_chat_that.py --chay     # TON GROQ — chi khi duoc phep; can HOI_QUY_URL, HOI_QUY_API_KEY
  python tests/hoi_quy_chat_that.py --chay --gioi-han 10

Ham thuan: cham(ky_vong, ket_qua, so_ngay=True) -> (dat, ly_do). `ket_qua` cung dang `that` cua fixture:
  {loai, entity, ke_hoach{entity, nha_may, from, to, group_by, bo_loc_khac, pham_vi?, hien_thi?}, tra_loi}.
Truong ky vong vang mat = khong cham. khong_bia khong tu cham duoc -> chi them ly do "can cham tay".

--chay (KHONG duoc chay khi chua co phep): gui POST {HOI_QUY_URL}/analyze, body {"input": cau, "context":
{"session_id", "factoryCode", "locale": "vi"}}, header Authorization: Bearer <HOI_QUY_API_KEY> (khong in khoa).
Moi hoi_thoai = 1 session moi, gui theo thoi_diem_vn; luot khong co hoi_thoai = 1 session rieng.
Map phan hoi -> dang `that` (suy tu app.py / response_blocks.answer_kind, KHONG co doan nao la chac):
  loai: needs_factory/needs_period/needs_name/needs_profile -> hoi_lai; intent.source == "chart" -> bieu_do;
        decision.mode == "abstain" -> tu_choi; decision.mode == "chat" -> chat; con lai co du lieu -> du_lieu.
        (cau tu choi co dinh cu ghi answer_kind=empty: khong phan biet duoc -> chi nhan abstain.)
  entity: decision.entity. ke_hoach: tu decision (entity, filters.from/to, group_by, filters con lai -> bo_loc_khac);
        nha_may: decision.nha_may / decision.factory / filters.factory neu co, khong thi None; template_id: None neu thieu.
        pham_vi / hien_thi: None (he thong chua co khung nay).
  tra_loi: chat_text. error_code: truong `error` co cau truc cua phan hoi (khong doc chat_text).
  Truong khong suy duoc de None; cham() khi thieu ke_hoach/tra_loi chi cham loai + entity.
NGAY: ky vong from/to co dinh theo thoi_diem_vn goc. Khi ngay chay != ngay goc cua luot -> BO so from/to
(ghi chu "khac ngay"); KHONG tu doi ngay.
"""
import argparse
import calendar
import json
import re
import unicodedata
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import yaml

try:
    import integration_auth
except ImportError:  # run from another directory: load the sibling module
    _TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
    if _TESTS_DIR not in sys.path:
        sys.path.insert(0, _TESTS_DIR)
    import integration_auth

_TESTS = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_TESTS)
FIXTURE = os.path.join(_TESTS, "fixtures", "hoi_quy_chat_that.yaml")
TOOLS_YAML = os.path.join(_BACKEND, "app", "config", "tools.yaml")

# Loai ky vong -> loai ket qua. chao/cam_xuc/chat/huong_dan_mes deu la "chat" o he thong (answer_kind chat).
_LOAI_KET_QUA = {"chao": "chat", "cam_xuc": "chat", "chat": "chat", "huong_dan_mes": "chat",
                 "du_lieu": "du_lieu", "hoi_lai": "hoi_lai", "tu_choi": "tu_choi", "bieu_do": "bieu_do"}

# Ma nha may: TMS = FAC01, DJVN = DJVN1 (CLAUDE.md); kenh FE con gui FAC01_CLOUD / DJVN1_CLOUD. Khong co bang trong
# app/config doc duoc gon (ten_goi.yaml chi la ten goi), nen giu hang nho o day.
_NHA_MAY = {"FAC01": "TMS", "TMS": "TMS", "DJVN1": "DJVN", "DJVN": "DJVN"}


def _tool_entity():
    """Ten cong cu -> entity, doc tu app/config/tools.yaml (khong chep danh sach cung)."""
    with open(TOOLS_YAML, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    return {t["name"]: t["entity"] for t in d.get("tools", []) if t.get("name") and t.get("entity")}


def _nha_may(v):
    s = str(v or "").strip().upper()
    if s.endswith("_CLOUD"):
        s = s[: -len("_CLOUD")]
    return _NHA_MAY.get(s, s)


def _gb(v):
    """group_by (chuoi hay list) -> tap chuan: chu thuong; line == linecode."""
    if v is None:
        return set()
    xs = [v] if isinstance(v, str) else list(v)
    out = set()
    for x in xs:
        x = str(x).strip().lower()
        out.add("line" if x == "linecode" else x)
    return out


def _ngay_gio(v):
    s = str(v or "").strip().replace(" ", "T")
    return s[:10], (s[11:16] if len(s) >= 16 else "")


def cham(ky_vong, ket_qua, so_ngay=True):
    """Cham mot luot. Tra (dat, ly_do). ly_do rong khi dat sach; ghi chu khong lam hong van nam trong ly_do
    (bat dau bang 'ghi chu:' / 'can cham tay:' / 'mot_phan:')."""
    ky_vong = ky_vong or {}
    kq = ket_qua or {}
    ly_do, dat = [], True

    def hong(msg):
        nonlocal dat
        dat = False
        ly_do.append(msg)

    # --- loai ---
    loai_kv = ky_vong.get("loai")
    loai_kq = kq.get("loai")
    cho_phep = {_LOAI_KET_QUA.get(loai_kv, loai_kv)}
    if ky_vong.get("chap_nhan_hoi_lai"):
        cho_phep.add("hoi_lai")
    if ky_vong.get("chap_nhan_tu_choi"):
        cho_phep.add("tu_choi")
    if loai_kq not in cho_phep:
        hong("loai: ky vong %s, that %s" % (sorted(cho_phep), loai_kq))

    ke_hoach = kq.get("ke_hoach") if isinstance(kq.get("ke_hoach"), dict) else None
    tra_loi = kq.get("tra_loi")
    if ke_hoach is None or tra_loi is None:
        ly_do.append("mot_phan: thieu ke_hoach/tra_loi, chi cham cac muc co du lieu")

    # --- du lieu: cong cu + bo loc ---
    if loai_kv == "du_lieu" and loai_kq == "du_lieu":
        cc = ky_vong.get("cong_cu")
        if cc is not None:
            ent_kv = _tool_entity().get(cc)
            ent_kq = kq.get("entity") or (ke_hoach or {}).get("entity")
            if ent_kv is None:
                hong("cong_cu: %s khong co trong tools.yaml" % cc)
            elif ent_kv != ent_kq:
                hong("entity: ky vong %s (%s), that %s" % (ent_kv, cc, ent_kq))
        if ke_hoach is not None:
            _cham_ke_hoach(ky_vong, ke_hoach, so_ngay, hong, ly_do)

    # --- pham_vi / hien_thi: he thong chua co khung -> khong co truong = khong dat ---
    if ke_hoach is not None or loai_kq == "du_lieu":
        for k in ("pham_vi", "hien_thi"):
            if ky_vong.get(k) is not None and (ke_hoach or {}).get(k) is None:
                hong("%s: ky vong co, ke hoach khong co truong nay" % k)

    # --- tra_loi_khong_chua ---
    if tra_loi is not None:
        low = str(tra_loi).lower()
        for s in ky_vong.get("tra_loi_khong_chua") or []:
            if str(s).lower() in low:
                hong("tra_loi_khong_chua: tra loi co '%s'" % s)

    if ky_vong.get("khong_bia"):
        ly_do.append("can cham tay: khong_bia")
    return dat, ly_do


def _cham_ke_hoach(ky_vong, kh, so_ngay, hong, ly_do):
    if ky_vong.get("nha_may") is not None:
        if _nha_may(ky_vong["nha_may"]) != _nha_may(kh.get("nha_may")):
            hong("nha_may: ky vong %s, that %s" % (ky_vong["nha_may"], kh.get("nha_may")))
    for k in ("from", "to"):
        if ky_vong.get(k) is None:
            continue
        if not so_ngay:
            ly_do.append("ghi chu: khac ngay, bo so %s" % k)
            continue
        ng_kv, gio_kv = _ngay_gio(ky_vong[k])
        ng_kq, gio_kq = _ngay_gio(kh.get(k))
        if ng_kv != ng_kq:
            hong("%s: ky vong %s, that %s" % (k, ng_kv, ng_kq or None))
        elif gio_kv and not gio_kq:
            ly_do.append("ghi chu: thieu gio (%s %s), chi so ngay" % (k, gio_kv))
        elif gio_kv and gio_kv != gio_kq:
            hong("%s: gio ky vong %s, that %s" % (k, gio_kv, gio_kq))
    dts = ky_vong.get("doi_tuong")
    if dts:
        blob = json.dumps(kh.get("bo_loc_khac"), ensure_ascii=False).lower()
        for d in dts:
            nv = str((d or {}).get("nguyen_van") or "").lower()
            if nv and nv not in blob:
                hong("doi_tuong: '%s' khong co trong bo_loc_khac" % nv)
    if ky_vong.get("group_by") is not None:
        thieu = _gb(ky_vong["group_by"]) - _gb(kh.get("group_by"))
        if thieu:
            hong("group_by: thieu %s (that %s)" % (sorted(thieu), kh.get("group_by")))


# ----------------------------------------------------------------- reanchor (replay period rebuild)
# Rebuild an L0 expected period at a replay time instead of dropping from/to.
# The shape of the original period is read from its dates against the original
# Vietnam workday, then rebuilt at the replay Vietnam day. Cutting an open
# period uses the shared ontology table (khung.thoi_gian_loai_so ->
# khung.truc_ngay_loai_so), never a copied table. cut_open_period_for_entity
# is not used here: it anchors its cut to the real today, not the replay day.
ONTOLOGY_YAML = os.path.join(_BACKEND, "app", "config", "ontology.yaml")
_ONTOLOGY_PERIOD_TABLE = None


def _ontology_period_table():
    global _ONTOLOGY_PERIOD_TABLE
    if _ONTOLOGY_PERIOD_TABLE is None:
        table = {}
        try:
            with open(ONTOLOGY_YAML, encoding="utf-8") as fh:
                doc = yaml.safe_load(fh) or {}
            khung = doc.get("khung") or {}
            mapping = khung.get("thoi_gian_loai_so") or {}
            axis = khung.get("truc_ngay_loai_so") or {}
            for entity, kind in mapping.items():
                info = axis.get(kind)
                if isinstance(info, dict):
                    table[entity] = info
        except Exception:
            table = {}
        _ONTOLOGY_PERIOD_TABLE = table
    return _ONTOLOGY_PERIOD_TABLE


def _period_kind(entity):
    if entity is None:
        return None
    return _ontology_period_table().get(str(entity))


def _parse_dt(value):
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None


def _to_vn(dt):
    vn = timezone(timedelta(hours=7))
    if dt.tzinfo is not None:
        return dt.astimezone(vn).replace(tzinfo=None)
    return dt + timedelta(hours=7)


def _strip_accents(text):
    decomposed = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn")


def _workday(vn_dt, entity):
    kind = _period_kind(entity)
    if kind and kind.get("truc") == "06:00" and vn_dt.time() < datetime.strptime("06:00", "%H:%M").time():
        return (vn_dt - timedelta(days=1)).date()
    return vn_dt.date()


def _month_end(day):
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _monday_of(day):
    return day - timedelta(days=day.weekday())


def _rebuild_shape(shape, ref, count):
    if shape == "today":
        return ref, ref
    if shape == "yesterday":
        return ref - timedelta(days=1), ref - timedelta(days=1)
    if shape == "week_to_today":
        return _monday_of(ref), ref
    if shape == "month_to_today":
        return ref.replace(day=1), ref
    if shape == "full_week":
        return _monday_of(ref), _monday_of(ref) + timedelta(days=6)
    if shape == "full_month":
        return ref.replace(day=1), _month_end(ref)
    if shape == "last_week":
        return _monday_of(ref) - timedelta(days=7), _monday_of(ref) - timedelta(days=1)
    if shape == "last_month":
        first = ref.replace(day=1) - timedelta(days=1)
        return first.replace(day=1), first
    if shape == "days_to_today":
        return ref - timedelta(days=count - 1), ref
    return None, None


def _detect_shape(frm, to, ref, question, kind):
    plain = _strip_accents(question)
    candidates = {"today": (ref, ref), "yesterday": (ref - timedelta(days=1), ref - timedelta(days=1)),
                  "week_to_today": (_monday_of(ref), ref), "month_to_today": (ref.replace(day=1), ref),
                  "full_week": (_monday_of(ref), _monday_of(ref) + timedelta(days=6)),
                  "full_month": (ref.replace(day=1), _month_end(ref)),
                  "last_week": (_monday_of(ref) - timedelta(days=7), _monday_of(ref) - timedelta(days=1))}
    first = ref.replace(day=1) - timedelta(days=1)
    candidates["last_month"] = (first.replace(day=1), first)
    hint = None
    if "tuan truoc" in plain or "last week" in plain:
        hint = "last_week"
    elif "thang truoc" in plain or "last month" in plain:
        hint = "last_month"
    elif "hom qua" in plain or "yesterday" in plain:
        hint = "yesterday"
    elif "hom nay" in plain or "today" in plain:
        hint = "today"
    elif "tuan nay" in plain or "this week" in plain:
        hint = "full_week" if (kind and not kind.get("cat_ky_mo") and frm == _monday_of(ref) and to == _monday_of(ref) + timedelta(days=6)) else "week_to_today"
    elif "thang nay" in plain or "this month" in plain:
        hint = "full_month" if (kind and not kind.get("cat_ky_mo") and frm == ref.replace(day=1) and to == _month_end(ref)) else "month_to_today"
    elif re.search(r"\d+\s*ngay", plain):
        hint = "days_to_today"
    if hint and candidates.get(hint) == (frm, to):
        return hint, (to - frm).days + 1
    cut_open = bool(kind and kind.get("cat_ky_mo"))
    order = ["today", "yesterday", "last_week", "last_month"]
    if not cut_open:
        order += ["full_week", "full_month", "week_to_today", "month_to_today"]
    else:
        order += ["week_to_today", "month_to_today", "full_week", "full_month"]
    for name in order:
        if candidates[name] == (frm, to):
            return name, (to - frm).days + 1
    if to == ref and frm < ref:
        return "days_to_today", (to - frm).days + 1
    return None, 0


def _resolve_month(month, ref, nam_thieu):
    if nam_thieu == "gan_nhat_hai_phia":
        options = [(ref.year - 1, month), (ref.year, month), (ref.year + 1, month)]
        scored = sorted(options, key=lambda ym: abs((ym[0] * 12 + ym[1]) - (ref.year * 12 + ref.month)))
        if abs((scored[0][0] * 12 + scored[0][1]) - (ref.year * 12 + ref.month)) == abs((scored[1][0] * 12 + scored[1][1]) - (ref.year * 12 + ref.month)):
            return None
        return scored[0]
    if month <= ref.month:
        return (ref.year, month)
    return (ref.year - 1, month)


def _resolve_day_month(day, month, ref, nam_thieu):
    options = []
    for year in (ref.year - 1, ref.year, ref.year + 1):
        try:
            options.append(datetime(year, month, day).date())
        except ValueError:
            continue
    if not options:
        return None
    if nam_thieu == "gan_nhat_hai_phia":
        scored = sorted(options, key=lambda d: abs((d - ref).days))
        if len(scored) > 1 and abs((scored[0] - ref).days) == abs((scored[1] - ref).days):
            return None
        return scored[0]
    past = [d for d in options if d <= ref]
    return max(past) if past else None


def _month_decision(month, frm_date, to_date, orig_ref, replay_ref, kind):
    """Keep or refuse a month-without-year period. Returns (keep, reason)."""
    if frm_date.month != to_date.month:
        return False, "month_span"
    was_open = to_date == orig_ref and to_date < _month_end(orig_ref)
    now_closed = _month_end(frm_date) < replay_ref
    if was_open and now_closed:
        return False, "period_open_then_closed"
    resolved = _resolve_month(month, replay_ref, (kind or {}).get("nam_thieu"))
    if resolved is None:
        return False, "ambiguous_year"
    if resolved != (frm_date.year, frm_date.month):
        return False, "month_year_changed"
    return True, None


def reanchor_expected(ky_vong, fixture_turn, ran_at, entity=None):
    """Rebuild an L0 expected period at a replay time.

    Returns (new_ky_vong, None) or (None, reason) when a human must decide.
    Only the period shape of the original expectation is reused: a full date
    in the question is kept as-is, a month without a year whose meaning
    changed at replay time is refused, and an unrecognized shape is refused.
    The original from/to values are never used to decide the cut: the cut
    comes from the ontology table for the tool entity at the replay day.
    """
    ky_vong = ky_vong or {}
    if ky_vong.get("from") is None and ky_vong.get("to") is None:
        return dict(ky_vong), None
    turn = fixture_turn if isinstance(fixture_turn, dict) else {}
    orig_dt = _parse_dt(turn.get("thoi_diem_vn") or turn.get("created_at"))
    replay_dt = _parse_dt(ran_at)
    if orig_dt is None or replay_dt is None:
        return None, "missing_time"
    question = turn.get("cau") or ""
    plain = _strip_accents(question)
    if entity is None:
        try:
            entity = _tool_entity().get(ky_vong.get("cong_cu"))
        except Exception:
            entity = None
    kind = _period_kind(entity)
    # thoi_diem_vn is already Vietnam wall time; only a created_at fallback
    # is UTC and needs the +7h shift. ran_at is always recorded in UTC.
    if turn.get("thoi_diem_vn"):
        orig_vn = orig_dt.astimezone(timezone(timedelta(hours=7))).replace(tzinfo=None) if orig_dt.tzinfo is not None else orig_dt
    else:
        orig_vn = _to_vn(orig_dt)
    replay_vn = _to_vn(replay_dt)
    orig_ref = _workday(orig_vn, entity)
    replay_ref = _workday(replay_vn, entity)
    orig_from_s, orig_to_s = ky_vong.get("from"), ky_vong.get("to")
    if (orig_from_s is None) != (orig_to_s is None):
        if re.search(r"\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}", plain):
            return dict(ky_vong), None
        return None, "partial_period"
    orig_from_dt, orig_to_dt = _parse_dt(orig_from_s), _parse_dt(orig_to_s)
    if orig_from_dt is None or orig_to_dt is None:
        return None, "bad_period_date"
    frm_date, to_date = orig_from_dt.date(), orig_to_dt.date()
    time_match = re.search(r"(\d{1,2})[h:](\d{2})", plain)
    has_date_word = bool(re.search(r"ngay|thang|tuan|nam|today|yesterday|week|month|year|\d{1,2}/\d{1,2}", plain))
    if time_match and not has_date_word:
        suffix = _ngay_gio(orig_from_s)[1]
        if suffix:
            frame_time = datetime.strptime(suffix, "%H:%M").time()
        else:
            frame_time = datetime.strptime("%s:%s" % (time_match.group(1), time_match.group(2)), "%H:%M").time()
        orig_q4 = orig_vn.date() - timedelta(days=1) if frame_time > orig_vn.time() else orig_vn.date()
        if frm_date in (orig_vn.date(), orig_vn.date() - timedelta(days=1)) or to_date in (orig_vn.date(), orig_vn.date() - timedelta(days=1)):
            replay_q4 = replay_vn.date() - timedelta(days=1) if frame_time > replay_vn.time() else replay_vn.date()
            delta = replay_q4 - orig_q4
            out = dict(ky_vong)
            out["from"] = (frm_date + delta).isoformat() + (" " + _ngay_gio(orig_from_s)[1] if _ngay_gio(orig_from_s)[1] else "")
            out["to"] = (to_date + delta).isoformat() + (" " + _ngay_gio(orig_to_s)[1] if _ngay_gio(orig_to_s)[1] else "")
            return out, None
    if re.search(r"\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2}|ngay\s+\d{1,2}\s+thang\s+\d{1,2}\s+nam\s+\d{2,4}|thang\s+\d{1,2}\s+nam\s+\d{4}|\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+20\d{2}\b|\b\d{1,2}\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+20\d{2}\b", plain):
        return dict(ky_vong), None
    day_month = re.search(r"ngay\s+(\d{1,2})\s+thang\s+(\d{1,2})(?!\s*nam)", plain)
    if day_month:
        resolved = _resolve_day_month(int(day_month.group(1)), int(day_month.group(2)), replay_ref, (kind or {}).get("nam_thieu"))
        if resolved is None:
            return None, "ambiguous_year"
        if resolved != frm_date:
            return None, "date_year_changed"
        return dict(ky_vong), None
    eng_months = {"january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12}
    eng_day_month = re.search(r"(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december)\b(?!\s*20\d{2})", plain)
    if eng_day_month:
        resolved = _resolve_day_month(int(eng_day_month.group(1)), eng_months[eng_day_month.group(2)], replay_ref, (kind or {}).get("nam_thieu"))
        if resolved is None:
            return None, "ambiguous_year"
        if resolved != frm_date:
            return None, "date_year_changed"
        return dict(ky_vong), None
    month_num = None
    month_only = re.search(r"thang\s+(\d{1,2})(?!\s*nam)", plain)
    if month_only:
        month_num = int(month_only.group(1))
    else:
        eng_month = re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b(?!\s*20\d{2})", plain)
        if eng_month:
            month_num = eng_months[eng_month.group(1)]
    if month_num is not None:
        keep, reason = _month_decision(month_num, frm_date, to_date, orig_ref, replay_ref, kind)
        if not keep:
            return None, reason
        return dict(ky_vong), None
    shape, count = _detect_shape(frm_date, to_date, orig_ref, question, kind)
    if shape is None:
        return None, "cannot_rebuild_period"
    new_frm, new_to = _rebuild_shape(shape, replay_ref, count)
    if kind and kind.get("cat_ky_mo") and new_frm <= replay_ref < new_to:
        new_to = replay_ref
    def fmt(day, orig_s):
        suffix = _ngay_gio(orig_s)[1]
        kept = suffix if suffix == "06:00" else ""
        return day.isoformat() + (" " + kept if kept else "")
    out = dict(ky_vong)
    out["from"], out["to"] = fmt(new_frm, orig_from_s), fmt(new_to, orig_to_s)
    return out, None


# ----------------------------------------------------------------- chay tren fixture
def doc_fixture(path=FIXTURE):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)["luot"]


def _tim_tay(l):
    return l.get("ket_qua_that")


# Mau cau hoi lai CHUNG cua Sun (tien to co dinh, lay tu ma):
#   - app/app.py:3912            "Bạn muốn xem số liệu của khoảng thời gian nào?" (menu moc thoi gian chung)
#   - app/services/data_freshness.py:280-281  _FIXED["vi"], cau tu choi co dinh; noi 2 dong ma nguon:
#       "... bạn hỏi kèm " + "nhà máy (TMS/DJVN), loại số liệu và mốc thời gian giúp mình nhé ..."
# So khop sau khi gop khoang trang, khong phan biet hoa thuong.
MENU_CHUNG_MAU = (
    "bạn muốn xem số liệu của khoảng thời gian nào",
    "bạn hỏi kèm nhà máy (tms/djvn), loại số liệu và mốc thời gian",
)


def _chuan_khoang_trang(s):
    return " ".join(unicodedata.normalize("NFC", str(s or "")).split()).lower()


def la_menu_chung(tra_loi):
    s = _chuan_khoang_trang(tra_loi)
    return any(m in s for m in MENU_CHUNG_MAU)


LOAI_CHAY_CONG_CU = ("du_lieu", "bieu_do")  # Sun da chay cong cu du lieu (ve bieu do cung la chay)


def _ma_trang_thai(l):
    """trang_thai_ky_vong.ma -> int (chap nhan chuoi so); khac -> ValueError (khong bo qua im lang)."""
    ma = (l.get("trang_thai_ky_vong") or {}).get("ma")
    if ma is None or isinstance(ma, int):
        return ma
    try:
        return int(str(ma).strip())
    except ValueError:
        raise ValueError("trang_thai_ky_vong.ma khong phai so: %r (luot %s)" % (ma, l.get("id")))


def la_luot_dung(l):
    return l.get("nguon") == "dung"


def tra_so_khi_khung_chua_chac(luot):
    """Id cac luot THAT (co `that`) co trang_thai_ky_vong.ma 1-4 ma Sun van chay cong cu du lieu (that.loai du_lieu / bieu_do)."""
    out = []
    for l in luot:
        if not isinstance(l.get("that"), dict):
            continue
        ma = _ma_trang_thai(l)
        loai = l["that"].get("loai")
        if ma in (1, 2, 3, 4) and loai in LOAI_CHAY_CONG_CU:
            out.append(l["id"])
    return out


def menu_chung(luot):
    """(ids co cau hoi lai chung trong that.tra_loi, so luot khong dem duoc vi khong con tra_loi)."""
    ids, khong_dem = [], 0
    for l in luot:
        th = l.get("that")
        if not isinstance(th, dict):
            continue
        if th.get("tra_loi") is None:
            khong_dem += 1
            continue
        if la_menu_chung(th["tra_loi"]):
            ids.append(l["id"])
    return ids, khong_dem


def khong_chay_cong_cu(l, ket_qua):
    """--chay: trang thai 1-4 thi ket qua khong duoc la du_lieu / bieu_do. Tra (dat, ly_do)."""
    ma = _ma_trang_thai(l)
    if ma in (1, 2, 3, 4) and (ket_qua or {}).get("loai") in LOAI_CHAY_CONG_CU:
        return False, "khong_chay_cong_cu: trang thai %s ma Sun chay cong cu du lieu" % ma
    return True, ""


def bao_cao_that(luot, ra=print):
    """Cham `that` da luu; in bang + tong. Tra dict so lieu (de test). Luot `nguon: dung` (ca dung, khong co that)
    khong vao baseline: chi in so luong rieng. Luot co `_cham` (dat, ly_do) — do chay() cham san (so_ngay theo
    ngay, khong_chay_cong_cu) — thi dung ket qua do, khong cham lai. Ty le tay chi tinh tren cham=day_du;
    mot_phan bao rieng."""
    tat_ca = list(luot)
    ca_dung = [l for l in tat_ca if la_luot_dung(l)]
    luot = [l for l in tat_ca if not la_luot_dung(l)]
    ra("Bo qua %d ca dung (nguon: dung) khoi baseline" % len(ca_dung))
    dong, tong = [], {}
    for l in luot:
        dat, ld = l["_cham"] if "_cham" in l else cham(l["ky_vong"], l["that"])
        dong.append((l, dat, ld))
    ra("%-16s %-50s %-5s %-8s %s" % ("id", "cau", "tu", "tay", "lech"))
    for l, dat, ld in dong:
        tay = l.get("ket_qua_that") if "_cham" not in l else "-"  # --chay: nhan tay cu khong ap cho tra loi moi
        lech = ""
        if dat and tay == "SAI":
            lech = "TU DONG DAT / TAY SAI"
        elif (not dat) and tay == "DUNG":
            lech = "TU DONG KHONG / TAY DUNG"
        ra("%-16s %-50s %-5s %-8s %s" % (l["id"], str(l["cau"]).replace("\n", " ")[:50],
                                         "DAT" if dat else "KHONG", tay, lech))

    def tl(xs, f):
        xs = list(xs)
        return (sum(1 for x in xs if f(x)), len(xs))

    def pc(a, b):
        return "%d/%d = %.1f%%" % (a, b, 100.0 * a / b if b else 0.0)

    ra("")
    ra("TU DONG dat, toan bo        : " + pc(*tl(dong, lambda r: r[1])))
    ra("TU DONG dat, cham=day_du    : " + pc(*tl([r for r in dong if r[0]["cham"] == "day_du"], lambda r: r[1])))
    n = len(dong)
    dd_dong = [r for r in dong if r[0]["cham"] == "day_du"]
    mp_dong = [r for r in dong if r[0]["cham"] == "mot_phan"]
    nd = len(dd_dong)
    d = sum(1 for r in dd_dong if _tim_tay(r[0]) == "DUNG")
    cr = sum(1 for r in dd_dong if _tim_tay(r[0]) == "CHUA_RO")
    mp_d = sum(1 for r in mp_dong if _tim_tay(r[0]) == "DUNG")
    mp_cr = sum(1 for r in mp_dong if _tim_tay(r[0]) == "CHUA_RO")
    # Q9: failed turns whose stored `that.error_code` is an integration/auth
    # code leave the understanding score and form their own section. The
    # section and the understanding turns partition every scored turn, so
    # a turn can never disappear from both scores.
    auth_entries = []
    auth_obj = set()
    for l, dat, _ld in dong:
        reason = integration_auth.l0_integration_auth_reason(l, auto_pass=dat)
        if reason is not None:
            auth_entries.append({"id": l["id"], "reason": reason})
            auth_obj.add(id(l))
    non_auth = [r for r in dong if id(r[0]) not in auth_obj]
    dd_non = [r for r in non_auth if r[0]["cham"] == "day_du"]
    mp_non = [r for r in non_auth if r[0]["cham"] == "mot_phan"]
    nd_new = len(dd_non)
    d_new = sum(1 for r in dd_non if _tim_tay(r[0]) == "DUNG")
    cr_new = sum(1 for r in dd_non if _tim_tay(r[0]) == "CHUA_RO")
    mp_d_new = sum(1 for r in mp_non if _tim_tay(r[0]) == "DUNG")
    mp_cr_new = sum(1 for r in mp_non if _tim_tay(r[0]) == "CHUA_RO")
    auto_new_passed = sum(1 for r in non_auth if r[1])
    auto_dd_new_passed = sum(1 for r in dd_non if r[1])
    ra("TAY DUNG / day_du             : " + pc(d, nd))
    ra("TAY DUNG / (day_du - CHUA_RO) : " + pc(d, nd - cr))
    ra("TAY DUNG / (mot_phan - CHUA_RO), rieng: " + pc(mp_d, len(mp_dong) - mp_cr))
    ra("")
    ra("HIEU CAU (moi, tru INTEGRATION_AUTH):")
    ra("  TAY DUNG / day_du (moi)             : " + pc(d_new, nd_new))
    ra("  TAY DUNG / (day_du - CHUA_RO) (moi) : " + pc(d_new, nd_new - cr_new))
    ra("  TAY DUNG / (mot_phan - CHUA_RO) (moi), rieng: " + pc(mp_d_new, len(mp_non) - mp_cr_new))
    ra("  TU DONG dat, toan bo (moi)        : " + pc(auto_new_passed, len(non_auth)))
    ra("  TU DONG dat, cham=day_du (moi)    : " + pc(auto_dd_new_passed, nd_new))
    ra("INTEGRATION_AUTH = %d: %s" % (len(auth_entries), integration_auth.format_integration_auth(auth_entries)))
    ra("theo phien ban prod (tay DUNG / tong ; tu dong dat):")
    pb = {}
    for l, dat, _ in dong:
        k = str(l.get("phien_ban_prod", "")).split(" ")[0]
        a = pb.setdefault(k, [0, 0, 0])
        a[1] += 1
        a[0] += 1 if _tim_tay(l) == "DUNG" else 0
        a[2] += 1 if dat else 0
    for k in sorted(pb):
        ra("  %-10s tay %s ; tu dong %s" % (k, pc(pb[k][0], pb[k][1]), pc(pb[k][2], pb[k][1])))
    lech = [(l["id"], dat, l.get("ket_qua_that")) for l, dat, _ in dong
            if "_cham" not in l and (dat and l.get("ket_qua_that") == "SAI") or "_cham" not in l and ((not dat) and l.get("ket_qua_that") == "DUNG")]
    ra("lech tu dong <-> tay: %d luot (de nguoi doc xem, khong phai loi)" % len(lech))
    cd = sum(1 for l in luot if l.get("dap_an") == "can_duyet")

    # --- phan bo trang_thai_ky_vong ---
    def ma_cua(l):
        return (l.get("trang_thai_ky_vong") or {}).get("ma")

    def phan_bo(xs):
        c = {}
        for l in xs:
            c[ma_cua(l)] = c.get(ma_cua(l), 0) + 1
        return ", ".join("%s:%d" % (k, c[k]) for k in sorted(c, key=lambda x: (x is None, x)))

    ra("")
    ra("trang_thai_ky_vong, tat ca (%d luot gom ca dung): %s" % (len(tat_ca), phan_bo(tat_ca)))
    ra("trang_thai_ky_vong, chi chat that (%d luot)     : %s" % (len(luot), phan_bo(luot)))
    ra("ty le Sun xu ly DUNG theo cham tay, tung trang thai (chi chat that):")
    ty_le_ma = {}
    for ma in (1, 2, 3, 4, 5):
        xs = [l for l in luot if ma_cua(l) == ma]
        dd = sum(1 for l in xs if _tim_tay(l) == "DUNG")
        ty_le_ma[ma] = (dd, len(xs))
        ra("  ma %d: %s" % (ma, pc(dd, len(xs))))

    # --- 2 chi so tren cau tra loi THAT da luu ---
    ts_ids = tra_so_khi_khung_chua_chac(luot)
    mc_ids, mc_khong_dem = menu_chung(luot)
    ra("tra_so_khi_khung_chua_chac = %d (muc tieu 0): %s" % (len(ts_ids), ", ".join(ts_ids) or "-"))
    ra("menu_chung = %d (muc tieu 0): %s ; %d luot khong dem duoc (khong con tra_loi, chi co answer_kind)" % (
        len(mc_ids), ", ".join(mc_ids) or "-", mc_khong_dem))

    # --- khoi BASELINE gon, cuoi cung ---
    ra("")
    ra("BASELINE")
    ra("  dung_tay (day_du, bo CHUA_RO): " + pc(d, nd - cr))
    ra("  dung_tay mot_phan (rieng)    : " + pc(mp_d, len(mp_dong) - mp_cr))
    ra("  tu_dong (tong, day_du)       : " + pc(*tl([r for r in dong if r[0]["cham"] == "day_du"], lambda r: r[1])))
    ra("  dung_tay_hieu_cau (day_du, bo CHUA_RO) : " + pc(d_new, nd_new - cr_new))
    ra("  dung_tay_hieu_cau mot_phan (rieng)    : " + pc(mp_d_new, len(mp_non) - mp_cr_new))
    ra("  tu_dong_hieu_cau (tong)              : " + pc(auto_new_passed, len(non_auth)))
    ra("  tu_dong_hieu_cau (day_du)            : " + pc(auto_dd_new_passed, nd_new))
    ra("  integration_auth = %d" % len(auth_entries))
    ra("  integration_auth (id=code)           : %s" % integration_auth.format_integration_auth(auth_entries))
    ra("  tra_so_khi_khung_chua_chac = %d" % len(ts_ids))
    ra("  menu_chung = %d" % len(mc_ids))
    ra("  dap_an can_duyet = %d%s" % (cd, " -> TAM" if cd else ""))
    ra("  (ca dung bo qua: %d)" % len(ca_dung))
    tong.update(n=n, dat=sum(1 for r in dong if r[1]), tay_dung=d, chua_ro=cr, day_du=nd, mot_phan=len(mp_dong), tay_dung_mot_phan=mp_d, lech=len(lech), can_duyet=cd,
                ca_dung=len(ca_dung), tra_so=ts_ids, menu_chung=mc_ids, menu_khong_dem=mc_khong_dem, ty_le_ma=ty_le_ma,
                integration_auth=auth_entries, integration_auth_count=len(auth_entries),
                legacy_tay_dung=d, legacy_tay_total=nd - cr, legacy_auto_passed=sum(1 for r in dong if r[1]), legacy_auto_total=n,
                understanding_tay_dung=d_new, understanding_tay_total=nd_new - cr_new,
                understanding_day_du=nd_new, understanding_chua_ro=cr_new,
                understanding_tay_dung_mot_phan=mp_d_new, understanding_mot_phan_total=len(mp_non) - mp_cr_new,
                understanding_auto_passed=auto_new_passed, understanding_auto_total=len(non_auth),
                understanding_auto_day_du_passed=auto_dd_new_passed, understanding_auto_day_du_total=nd_new)
    return tong


# ----------------------------------------------------------------- --chay (TON GROQ)
def _ngay_vn(s):
    return str(s)[:10]


def phan_hoi_sang_that(resp):
    """Phan hoi /analyze -> dang `that` (xem docstring dau file)."""
    resp = resp if isinstance(resp, dict) else {}
    intent = resp.get("intent") if isinstance(resp.get("intent"), dict) else {}
    dec = resp.get("decision") if isinstance(resp.get("decision"), dict) else {}
    flt = dec.get("filters") if isinstance(dec.get("filters"), dict) else {}
    # The three structural clarify markers, copied from app/response_blocks._is_clarify_answer:
    # a clarify block, any needs_* flag, or decision mode clarify. No text matching is used.
    blocks = resp.get("blocks") if isinstance(resp.get("blocks"), list) else []
    if (any(isinstance(b, dict) and b.get("type") == "clarify" for b in blocks)
            or resp.get("needs_factory") or resp.get("needs_period")
            or resp.get("needs_name") or resp.get("needs_profile")
            or dec.get("mode") == "clarify"):
        loai = "hoi_lai"
    elif intent.get("source") == "chart":
        loai = "bieu_do"
    elif dec.get("mode") == "abstain":
        loai = "tu_choi"
    elif dec.get("mode") == "chat":
        loai = "chat"
    else:
        loai = "du_lieu"
    ent = dec.get("entity") or None
    khac = {k: v for k, v in flt.items() if k not in ("from", "to", "factory")}
    kh = None
    if loai == "du_lieu" and dec:
        kh = {"entity": ent, "template_id": dec.get("template_id"),
              "nha_may": dec.get("nha_may") or dec.get("factory") or flt.get("factory"),
              "from": flt.get("from") or dec.get("from"), "to": flt.get("to") or dec.get("to"),
              "group_by": dec.get("group_by"), "bo_loc_khac": khac or None}
    _err = resp.get("error")
    return {"loai": loai, "entity": ent, "ke_hoach": kh, "tra_loi": resp.get("chat_text"),
            "error_code": _err if isinstance(_err, str) else None}


def _goi(url, key, cau, sid, nha_may):
    # B111: /analyze khong token = can dang nhap MES -> gui token test (env SUN_EVAL_MES_TOKEN, mac dinh gia ro rang).
    tok = os.environ.get("SUN_EVAL_MES_TOKEN") or "token-mes-test-eval-gia"
    body = json.dumps({"input": cau, "context": {"session_id": sid, "factoryCode": nha_may, "locale": "vi",
                                                 "mesToken": tok}}).encode()
    rq = urllib.request.Request(url.rstrip("/") + "/analyze", data=body, method="POST",
                                headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    with urllib.request.urlopen(rq, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def chay(gioi_han=None, prod_integration_count=None):
    url = os.environ.get("HOI_QUY_URL")
    key = (os.environ.get("HOI_QUY_API_KEY") or "").strip()
    if not (url or "").strip() or not key:
        print("Thieu HOI_QUY_URL (vd http://127.0.0.1:19100) hoac HOI_QUY_API_KEY. --chay TON GROQ, chi chay khi duoc phep.")
        return 2
    luot = sorted(doc_fixture(), key=lambda l: l.get("thoi_diem_vn", ""))  # ca dung (nguon: dung) van duoc gui
    if gioi_han:
        luot = luot[:gioi_han]
    run_id = str(int(time.time()))
    kq = []
    for l in luot:
        sid = "hqct-%s-%s" % (run_id, l.get("hoi_thoai") if l.get("hoi_thoai") is not None else l["id"])
        try:
            that = phan_hoi_sang_that(_goi(url, key, l["cau"], sid, l.get("nha_may_phien", "TMS")))
        except Exception as e:  # loi mang/HTTP: ghi loai None, khong in than phan hoi (co the chua khoa)
            that = {"loai": None, "entity": None, "ke_hoach": None, "tra_loi": None}
            print("LOI goi %s: %s" % (l["id"], type(e).__name__))
        kq.append(dict(l, that=that))
    # cham nhu --that, with the expected period rebuilt at the run time;
    # only an unrebuildable period falls back to skipping from/to.
    khong_cc = 0
    for l in kq:
        ran_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        ky_vong_moi, ly_do_dung = reanchor_expected(l["ky_vong"], l, ran_at, entity=(l["that"] or {}).get("entity"))
        if ky_vong_moi is not None:
            dat, ld = cham(ky_vong_moi, l["that"], so_ngay=True)
        else:
            dat, ld = cham(l["ky_vong"], l["that"], so_ngay=False)
            ld.append("cannot_rebuild_period: %s" % ly_do_dung)
        ok_cc, ly = khong_chay_cong_cu(l, l["that"])  # trang thai 1-4 khong duoc chay cong cu du lieu
        if not ok_cc:
            dat = False
            khong_cc += 1
            ld.append(ly)
        l["_cham"] = (dat, ld)  # tong ket dung dung ket qua nay, khong cham lai voi so_ngay=True
        print("%-16s %-50s %s %s" % (l["id"], str(l["cau"])[:50], "DAT" if dat else "KHONG", "; ".join(ld)))
    print("khong chay cong cu khi trang thai 1-4: %d luot vi pham (muc tieu 0)" % khong_cc)
    tong = bao_cao_that(kq)
    if prod_integration_count is not None:
        ok = integration_auth.integration_gate_ok(tong["integration_auth_count"], prod_integration_count)
        print("GATE integration_auth: %d vs prod %d -> %s"
              % (tong["integration_auth_count"], prod_integration_count, "PASS" if ok else "FAIL"))
        return 0 if ok else 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--that", action="store_true", help="cham `that` da luu (mac dinh, 0 mang)")
    ap.add_argument("--chay", action="store_true", help="TON GROQ: gui toi HOI_QUY_URL")
    ap.add_argument("--gioi-han", type=int, default=None)
    ap.add_argument("--prod-integration-count", type=int, default=None,
                    help="prod integration/auth turn count; higher current count -> exit 1")
    a = ap.parse_args(argv)
    if a.chay:
        return chay(a.gioi_han, a.prod_integration_count)
    luot = doc_fixture()
    if a.gioi_han:
        luot = luot[:a.gioi_han]
    tong = bao_cao_that(luot)
    if a.prod_integration_count is not None:
        ok = integration_auth.integration_gate_ok(tong["integration_auth_count"], a.prod_integration_count)
        print("GATE integration_auth: %d vs prod %d -> %s"
              % (tong["integration_auth_count"], a.prod_integration_count, "PASS" if ok else "FAIL"))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
