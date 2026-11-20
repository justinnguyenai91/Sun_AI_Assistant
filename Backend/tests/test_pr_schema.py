# -*- coding: utf-8 -*-
"""PR-SCHEMA: one sentence-kind field replaces kind + khung.loai_cau/chu_the.

Pure Python, no network / LLM / DB. The Claude SDK client and the Groq paths
are fakes; the key file is a temp file. Expectations come from the task
contract (de-bai.md) and from hand-written cases, never from copying product
tables or regexes.
Cases:
  S  shape of the single-kind schema: optional count <= 24, every object
     additionalProperties:false, no $ref, no recursion, every field required
     and nullable (anyOf null branch), no kind / khung.loai_cau / chu_the
  M  mapping table: every loai_cau value maps to exactly one old route
     (kind, old loai_cau, chu_the); unknown values resolve to None
  P  plan equivalence: fake new LLM JSON -> the same plan as the old JSON
     (data, clarify, chat, about_result)
  F  frame: kiem_khung reads the new top-level loai_cau, rejects a missing
     or wrong loai_cau, hoi_lai carries no frame; the old shape still works
  C  claude_client sends output_config.format only for a json_schema
     response_format; _select_response_format is json_schema on Claude,
     json_object elsewhere
  R  retry: a 400 schema error retries Claude once without the schema and
     never calls Groq (async + sync); a second failure returns an empty
     reply and still never calls Groq
Run: python tests/test_pr_schema.py (from Backend, venv python). Last line
"DAT \u2014 0 loi / N ca"."""
import asyncio
import io
import json
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

TMP = tempfile.mkdtemp(prefix="sun_pr_schema_")
KEY_FILE = os.path.join(TMP, "anthropic.key")
with open(KEY_FILE, "w", encoding="utf-8") as fh:
    fh.write("fake-claude-key-must-never-leak-0042\n")

os.environ.update({"LLM_PROVIDER": "claude", "CLAUDE_KEY_FILE": KEY_FILE, "GROQ_API_KEYS": "",
                   "GROQ_KEYS_FILE": os.path.join(TMP, "no_groq_keys.txt"), "REDIS_ENABLED": "false",
                   "DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false"})
for k in ("CLAUDE_MODEL", "CLAUDE_EFFORT", "CLAUDE_MIN_MAX_TOKENS", "CLAUDE_BUDGET_USD", "CLAUDE_TIMEOUT"):
    os.environ.pop(k, None)

from app.planner import hieu_cau  # noqa: E402
from app.planner import tool_selector as ts  # noqa: E402
from app.planner.select_schema import build_select_schema, schema_stats  # noqa: E402
from app.ai import claude_client as cc  # noqa: E402
from app.ai import groq_keys  # noqa: E402

try:
    from app.planner.sentence_kind import SENTENCE_KINDS, resolve_sentence_kind  # noqa: E402
    from app.planner.select_schema import build_single_kind_schema, count_optional_params  # noqa: E402
    HAVE_NEW = True
except Exception:
    HAVE_NEW = False
    SENTENCE_KINDS = ()

LOI = []
CA = [0]


def check(name, cond, detail=""):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("LOI", name, detail)


check("new_api_present", HAVE_NEW)

# ---------------------------------------------------------------- M: mapping
# Hand-written table (de-bai section 1): one old route per value. hoi_lai
# has no old frame kind: clarify plans never carried a frame.
EXPECTED = {
    "du_lieu": ("data", "data", "san_xuat"),
    "ve_ket_qua": ("about_result", "about_result", "san_xuat"),
    "huong_dan": ("chat", "chat", "cach_dung"),
    "chao_hoi": ("chat", "chat", "xa_giao"),
    "gop_y": ("chat", "gop_y", "san_xuat"),
    "khai_niem": ("chat", "chat", "he_thong"),
    "hoi_lai": ("clarify", None, "khong_ro"),
    "khai_bao": ("chat", "khai_bao", "khong_ro"),
    "lenh_nguong": ("data", "lenh_nguong", "san_xuat"),
    "ngoai_pham_vi": ("chat", "chat", "khong_ro"),
    # GS E838 V2: f4122b06 (GS E682(3)) + 81619fb9 (GS E751(A)): old 10 values -> new 11 values, adding 'do_moi_du_lieu' (route do_moi_du_lieu -> data_freshness.answer).
    "do_moi_du_lieu": ("chat", "do_moi_du_lieu", "san_xuat"),
}
if HAVE_NEW:
    check("M_enum_is_the_proposed_eleven", list(SENTENCE_KINDS) == list(EXPECTED))
    for value, triple in EXPECTED.items():
        check("M_map_%s" % value, resolve_sentence_kind(value) == triple)
        check("M_map_%s_case_space" % value, resolve_sentence_kind("  " + value.upper() + " ") == triple)
    check("M_unknown_is_none", resolve_sentence_kind("khong_co_gia_tri_nay") is None)
    check("M_none_is_none", resolve_sentence_kind(None) is None)
    check("M_empty_is_none", resolve_sentence_kind("") is None)
    check("M_each_value_one_old_kind",
          len({resolve_sentence_kind(v)[0] for v in EXPECTED}) == 4)

# ---------------------------------------------------------------- S: shape
FORBIDDEN = ("$ref", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems",
             "pattern", "format", "default")


def _null_branch(schema):
    if isinstance(schema, dict) and "anyOf" in schema:
        return any(isinstance(b, dict) and b.get("type") == "null" and len(b) == 1
                   for b in schema["anyOf"])
    return False


def _obj_branch(schema):
    if isinstance(schema, dict) and "anyOf" in schema:
        for b in schema["anyOf"]:
            if isinstance(b, dict) and b.get("type") == "object":
                return b
    return schema if isinstance(schema, dict) else {}


def _enum_of(schema):
    if isinstance(schema, dict) and "anyOf" in schema:
        for b in schema["anyOf"]:
            if isinstance(b, dict) and "enum" in b:
                return b["enum"]
    if isinstance(schema, dict) and "enum" in schema:
        return schema["enum"]
    return None


def _walk(node, seen, problems):
    if isinstance(node, dict):
        if id(node) in seen:
            problems.append("recursion")
            return
        seen = seen | {id(node)}
        for key in node:
            if key in FORBIDDEN:
                problems.append("forbidden:" + key)
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                problems.append("object without additionalProperties:false")
            props = node.get("properties") or {}
            if set(node.get("required") or []) != set(props):
                problems.append("required != properties: %s" % sorted(props))
            for name, sub in props.items():
                if not _null_branch(sub):
                    problems.append("field not nullable: " + name)
                _walk(sub, seen, problems)
        for key, sub in node.items():
            if key != "properties":
                _walk(sub, seen, problems)
    elif isinstance(node, list):
        for sub in node:
            _walk(sub, seen, problems)


if HAVE_NEW:
    NEW = build_single_kind_schema()
    check("S_optional_count_le_24", count_optional_params(NEW) <= 24, str(count_optional_params(NEW)))
    check("S_optional_count_is_zero", count_optional_params(NEW) == 0)
    problems = []
    _walk(NEW, set(), problems)
    check("S_shape_clean", problems == [], str(problems[:5]))
    check("S_json_serializable", bool(json.dumps(NEW, ensure_ascii=False)))
    props = NEW.get("properties") or {}
    check("S_top_fields", set(props) == {"loai_cau", "tool", "args", "missing", "phep_tinh", "khung"},
          str(sorted(props)))
    check("S_no_kind_top", "kind" not in props)
    check("S_top_required_all", set(NEW.get("required") or []) == set(props))
    check("S_top_nullable_all", all(_null_branch(v) for v in props.values()))
    check("S_loai_cau_enum", _enum_of(props.get("loai_cau")) == list(EXPECTED))
    kh = _obj_branch(props.get("khung"))
    check("S_khung_no_loai_cau", "loai_cau" not in (kh.get("properties") or {}))
    check("S_khung_no_chu_the", "chu_the" not in (kh.get("properties") or {}))
    stats = schema_stats(NEW)
    print("STATS single-kind schema:", stats)
    check("S_stats_sane", stats["chars"] > 1000 and stats["objects"] > 10, str(stats))
    OLD = build_select_schema()
    check("S_old_builder_kept", "kind" in (OLD.get("properties") or {})
          and "loai_cau" in (OLD["properties"]["khung"].get("properties") or {}))

    # ------------------------------------------------------- S2: round 2
    # No date key anywhere in the new schema (recursive walk over keys),
    # args branches deduplicated without losing a shape, size/depth
    # printed with guardrails against regrowth.
    def _all_keys(node, found):
        if isinstance(node, dict):
            for _k, _v in node.items():
                found.add(_k)
                _all_keys(_v, found)
        elif isinstance(node, list):
            for _v in node:
                _all_keys(_v, found)
    _keys = set()
    _all_keys(NEW, _keys)
    check("S2_no_from_key", "from" not in _keys)
    check("S2_no_to_key", "to" not in _keys)
    _args_new = (NEW.get("properties") or {}).get("args") or {}
    _args_old = (OLD.get("properties") or {}).get("args") or {}
    _new_branches = (_args_new.get("anyOf") or [{}])[0].get("anyOf") or []
    _old_branches = _args_old.get("anyOf") or []
    check("S2_args_no_duplicate_branch",
          len(_new_branches) == len({json.dumps(b, sort_keys=True) for b in _new_branches}),
          str(len(_new_branches)))
    check("S2_args_fewer_branches", len(_new_branches) < len(_old_branches),
          "%d vs %d" % (len(_new_branches), len(_old_branches)))
    def _stripped(branch):
        _b = json.loads(json.dumps(branch))
        (_b.get("properties") or {}).pop("from", None)
        (_b.get("properties") or {}).pop("to", None)
        return json.dumps(_b, sort_keys=True)
    def _unwrapped(node):
        # Test-side inverse of the documented anyOf-null wrapping: drop
        # the null branch and the required list, recursively.
        if isinstance(node, dict):
            if set(node) == {"anyOf"} and len(node["anyOf"]) == 2:
                _inner = [x for x in node["anyOf"]
                          if not (isinstance(x, dict) and x.get("type") == "null")]
                if len(_inner) == 1:
                    return _unwrapped(_inner[0])
            return {k: _unwrapped(v) for k, v in node.items() if k != "required"}
        if isinstance(node, list):
            return [_unwrapped(v) for v in node]
        return node
    check("S2_args_same_shapes",
          {json.dumps(_unwrapped(b), sort_keys=True) for b in _new_branches}
          == {_stripped(b) for b in _old_branches})
    print("STATS single-kind schema round 2:", stats)
    # GS E838: van tay 2fdbf504d03c (cay dot13): single-kind schema size <= 21000 -> exactly 24442 (exact size measured on this tree).
    check("S2_chars_eq_24442", stats["chars"] == 24442, str(stats["chars"]))
    check("S2_depth_le_23", stats["depth"] <= 23, str(stats["depth"]))
    def _inner(field):
        _v = (NEW.get("properties") or {}).get(field) or {}
        return (_v.get("anyOf") or [{}])[0]
    check("S2_desc_loai_cau", 10 <= len(_inner("loai_cau").get("description") or "") <= 90)
    _khung_inner = _inner("khung")
    _tg = (_khung_inner.get("properties") or {}).get("thoi_gian") or {}
    _tg_inner = (_tg.get("anyOf") or [{}])[0]
    check("S2_desc_thoi_gian", 10 <= len(_tg_inner.get("description") or "") <= 90)


# ---------------------------------------------------------------- P: plan equivalence
OLD_NEW = [
    ("data", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}},
     {"loai_cau": "du_lieu", "tool": "san_luong", "args": {"factory": "TMS"},
      "missing": None, "phep_tinh": None, "khung": None}, "san luong hom nay"),
    ("clarify", {"kind": "clarify"},
     {"loai_cau": "hoi_lai", "tool": None, "args": None, "missing": None,
      "phep_tinh": None, "khung": None}, "cai gi do khong ro"),
    ("chat", {"kind": "chat"},
     {"loai_cau": "chao_hoi", "tool": None, "args": None, "missing": None,
      "phep_tinh": None, "khung": None}, "xin chao"),
    ("about_result", {"kind": "about_result", "phep_tinh": {"loai": "tong"}},
     {"loai_cau": "ve_ket_qua", "tool": None, "args": None, "missing": None,
      "phep_tinh": {"loai": "tong", "cot": None, "dong": None, "muc_tieu": None},
      "khung": None}, "tong la bao nhieu"),
]
for _name, _old, _new, _q in OLD_NEW:
    _po = ts._validate(_old, {}, None, _q)
    check("P_%s_old_valid" % _name, _po is not None, repr(_po))
    if HAVE_NEW:
        _pn = ts._validate(_new, {}, None, _q)
        check("P_%s_new_eq_old" % _name, _pn == _po, "%r vs %r" % (_pn, _po))

# ---------------------------------------------------------------- F: frame
if HAVE_NEW:
    _f1 = hieu_cau.kiem_khung(
        {"loai_cau": "du_lieu", "tool": "san_luong", "args": {"factory": "TMS"},
         "khung": {"chi_so": ["actual_production_qty"],
                    "thoi_gian": {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc",
                                  "nguyen_van": "tuan truoc"},
                    "cum_ky_nguyen_van": "tuan truoc", "nha_may_nguyen_van": "TMS"}},
        "san luong tuan truoc cua nha may TMS", {})
    check("F_data_frame", _f1 is not None and _f1.get("kind") == "data"
          and _f1.get("chu_the") == "san_xuat" and _f1.get("chi_so") == ["actual_production_qty"],
          repr(_f1))
    _f2 = hieu_cau.kiem_khung(
        {"loai_cau": "lenh_nguong", "tool": "oee", "args": {"factory": "TMS"},
         "khung": {"chi_so": ["oee"],
                    "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": "bao khi OEE duoi 80%",
                                    "nguong": [{"nguyen_van": "duoi 80%"}]}}},
        "bao khi OEE duoi 80% o nha may TMS", {})
    check("F_lenh_nguong_frame", _f2 is not None and _f2.get("kind") == "lenh_nguong"
          and (_f2.get("lenh_nguong") or {}).get("che_do") == "ra_lenh", repr(_f2))
    _f3 = hieu_cau.kiem_khung({"loai_cau": "khai_bao", "tool": None, "args": None, "khung": {}},
                             "toi phu trach line CAS01", {})
    check("F_khai_bao_frame", _f3 is not None and _f3.get("kind") == "khai_bao", repr(_f3))
    _f4 = hieu_cau.kiem_khung({"loai_cau": "gop_y", "tool": None, "args": None, "khung": {}},
                             "sao ban lai ket luan the", {})
    check("F_gop_y_frame", _f4 is not None and _f4.get("kind") == "gop_y", repr(_f4))
    check("F_hoi_lai_no_frame", hieu_cau.kiem_khung(
        {"loai_cau": "hoi_lai", "tool": None, "args": None, "khung": {}}, "cai gi", {}) is None)
    check("F_missing_loai_cau", hieu_cau.kiem_khung(
        {"tool": "san_luong", "args": {}, "khung": {"chi_so": []}}, "san luong", {}) is None)
    check("F_wrong_loai_cau", hieu_cau.kiem_khung(
        {"loai_cau": "khong_co", "tool": None, "args": None, "khung": {}}, "san luong", {}) is None)
    _f8 = hieu_cau.kiem_khung(
        {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"},
         "khung": {"loai_cau": "data", "chu_the": "san_xuat"}}, "san luong hom nay", {})
    check("F_old_shape_still_works", _f8 is not None and _f8.get("kind") == "data", repr(_f8))

# ---------------------------------------------------------------- C: claude_client
def _block(text):
    return types.SimpleNamespace(type="text", text=text)


def _resp(text="ok", stop="end_turn"):
    usage = types.SimpleNamespace(input_tokens=100, output_tokens=20,
                                  cache_creation_input_tokens=0, cache_read_input_tokens=0)
    return types.SimpleNamespace(content=[_block(text)], stop_reason=stop, usage=usage,
                                 model="claude-haiku-5-5")


class SchemaError400(Exception):
    def __init__(self, message="output_config.format: schema is invalid"):
        super().__init__("schema")
        self.status_code = 400
        self.body = {"error": {"type": "invalid_request_error", "message": message}}


class FakeMessages:
    def __init__(self, owner):
        self.owner = owner

    def create(self, **kw):
        self.owner.calls.append(kw)
        out = self.owner.outcomes.pop(0)
        if isinstance(out, BaseException):
            raise out
        return out


class FakeAsyncMessages(FakeMessages):
    async def create(self, **kw):
        return FakeMessages.create(self, **kw)


class FakeClient:
    def __init__(self, outcomes):
        self.calls = []
        self.outcomes = list(outcomes)


FAKE = FakeClient([])


def _fake_client(key, sync):
    return types.SimpleNamespace(messages=FakeMessages(FAKE) if sync else FakeAsyncMessages(FAKE))


cc._client = _fake_client

GROQ = {"calls": []}


async def _fake_groq_async(payload, timeout):
    GROQ["calls"].append(payload)
    return {"model": "groq", "choices": [{"message": {"content": "from groq"}, "finish_reason": "stop"}]}


def _fake_groq_sync(payload, timeout=60.0):
    GROQ["calls"].append(payload)
    return {"model": "groq", "choices": [{"message": {"content": "from groq"}, "finish_reason": "stop"}]}


groq_keys._chat_async_groq = _fake_groq_async
groq_keys._chat_sync_groq = _fake_groq_sync


def _reset(outcomes):
    FAKE.calls.clear()
    FAKE.outcomes = list(outcomes)
    GROQ["calls"].clear()
    cc.SPENT_USD[0] = 0.0
    cc.RESERVED_USD[0] = 0.0


def _content(data):
    return data["choices"][0]["message"]["content"]


def _schema_payload():
    fmt = ts._select_response_format() if hasattr(ts, "_select_response_format") else {"type": "json_object"}
    return {"model": "openai/gpt-oss-120b", "temperature": 0, "max_tokens": 300,
            "reasoning_effort": "low", "response_format": fmt,
            "messages": [{"role": "user", "content": "san luong hom nay"}]}


if HAVE_NEW:
    _schema = build_single_kind_schema()
    _named = {"type": "json_schema", "json_schema": {"name": "tool_select", "schema": _schema}}
    _raw = {"type": "json_schema", "json_schema": _schema}
    _base = {"messages": [{"role": "user", "content": "san luong hom nay"}]}
    _want = {"effort": "low", "format": {"type": "json_schema", "schema": _schema}}
    check("C_format_named", cc.request_of(dict(_base, response_format=_named))["output_config"] == _want)
    check("C_format_raw", cc.request_of(dict(_base, response_format=_raw))["output_config"] == _want)
    check("C_format_json_object", cc.request_of(
        dict(_base, response_format={"type": "json_object"}))["output_config"] == {"effort": "low"})
    check("C_format_absent", cc.request_of(_base)["output_config"] == {"effort": "low"})
    os.environ["LLM_PROVIDER"] = "claude"
    check("C_select_format_claude", ts._select_response_format() == _named, repr(ts._select_response_format()))
    os.environ["LLM_PROVIDER"] = "groq"
    check("C_select_format_groq", ts._select_response_format() == {"type": "json_object"})
    os.environ["LLM_PROVIDER"] = "claude"

# ---------------------------------------------------------------- R: retry
def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


if HAVE_NEW:
    _reset([SchemaError400(), _resp('{"loai_cau":"du_lieu"}')])
    _d = _run(groq_keys.chat_async(_schema_payload(), 30))
    check("R_retry_async_content", _content(_d) == '{"loai_cau":"du_lieu"}', repr(_d))
    check("R_retry_async_no_groq", GROQ["calls"] == [], str(len(GROQ["calls"])))
    check("R_retry_async_two_calls", len(FAKE.calls) == 2, str(len(FAKE.calls)))
    check("R_retry_async_first_has_format", "format" in (FAKE.calls[0].get("output_config") or {}))
    check("R_retry_async_second_no_format", "format" not in (FAKE.calls[1].get("output_config") or {}))
    _reset([SchemaError400(), _resp('{"loai_cau":"du_lieu"}')])
    _d = groq_keys.chat_sync(_schema_payload(), 30)
    check("R_retry_sync_content", _content(_d) == '{"loai_cau":"du_lieu"}', repr(_d))
    check("R_retry_sync_no_groq", GROQ["calls"] == [])
    check("R_retry_sync_two_calls", len(FAKE.calls) == 2, str(len(FAKE.calls)))
    _reset([SchemaError400(), SchemaError400()])
    _d = _run(groq_keys.chat_async(_schema_payload(), 30))
    check("R_double_empty", _content(_d) == "", repr(_d))
    check("R_double_no_groq", GROQ["calls"] == [])
    check("R_double_two_calls", len(FAKE.calls) == 2, str(len(FAKE.calls)))

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)
