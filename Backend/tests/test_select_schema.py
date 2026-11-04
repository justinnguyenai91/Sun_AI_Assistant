# -*- coding: utf-8 -*-
"""1B-SCHEMA: the tool-selection JSON schema is generated from config.

Pure Python, no network / LLM / DB. The structural validator below is a
small hand-written checker for the schema subset this project emits
(type / properties / required / additionalProperties / items / enum /
anyOf); expectations come from the task contract and from hand-built
config docs, never from copying product tables.
Cases:
  S  schema shape: every object has additionalProperties:false, no
     forbidden keyword (step 3 of the task), no recursion
  C  config drives the schema: add/remove a tool, a group_by dimension,
     a time kind, an object kind; a tool-level metrics field is ignored;
     chi_so enum = ontology metrics + chi_so_them; metadata keys
     (khung_con / examples / nguyen_van_cho_phep) never become fields
  V  hand-built outputs the real validator (hieu_cau.kiem_khung) accepts
     must fit the schema; outputs with stray keys must not fit
  T  schema_stats on the real config is sane and printed
Run: python tests/test_select_schema.py (from Backend). Last line
"DAT - 0 loi / N ca"."""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({"DATABASE_ENABLED": "false", "DW_READ_ENABLED": "false", "REDIS_ENABLED": "false"})

from app.planner import hieu_cau  # noqa: E402
from app.planner.select_schema import build_select_schema, schema_stats  # noqa: E402

LOI = []
CA = [0]


def check(name, cond):
    CA[0] += 1
    if not cond:
        LOI.append(name)
        print("LOI", name)


def validate(value, schema, path="$"):
    """True when value fits schema (subset: type/enum/properties/required/
    additionalProperties/items/anyOf). Returns (ok, where)."""
    if not isinstance(schema, dict):
        return True, path
    if "anyOf" in schema:
        for branch in schema["anyOf"]:
            ok, _ = validate(value, branch, path)
            if ok:
                return True, path
        return False, path + " (no anyOf branch)"
    if "enum" in schema and value not in schema["enum"]:
        return False, path + " (enum)"
    t = schema.get("type")
    if t == "object":
        if not isinstance(value, dict):
            return False, path + " (not object)"
        props = schema.get("properties") or {}
        for req in schema.get("required") or []:
            if req not in value:
                return False, path + " (missing " + req + ")"
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    return False, path + "." + str(key) + " (extra key)"
        for key, sub in props.items():
            if key in value:
                ok, where = validate(value[key], sub, path + "." + str(key))
                if not ok:
                    return ok, where
        return True, path
    if t == "array":
        if not isinstance(value, list):
            return False, path + " (not array)"
        for i, item in enumerate(value):
            ok, where = validate(item, schema.get("items") or {}, "%s[%d]" % (path, i))
            if not ok:
                return ok, where
        return True, path
    if t == "string":
        return (isinstance(value, str), path + " (not string)")
    if t == "integer":
        return (isinstance(value, int) and not isinstance(value, bool), path + " (not integer)")
    if t == "number":
        return (isinstance(value, (int, float)) and not isinstance(value, bool), path + " (not number)")
    if t == "boolean":
        return (isinstance(value, bool), path + " (not boolean)")
    return True, path


FORBIDDEN = ("$ref", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems", "pattern", "format", "default")
METADATA = ("khung_con", "examples", "nguyen_van_cho_phep")


def walk_schema(node, path_ids, problems, prop_names):
    if isinstance(node, dict):
        if id(node) in path_ids:
            problems.append("recursion")
            return
        path_ids = path_ids | {id(node)}
        for key in node:
            if key in FORBIDDEN:
                problems.append("forbidden:" + key)
        if node.get("type") == "object" and node.get("additionalProperties") is not False:
            problems.append("object without additionalProperties:false")
        for key, sub in node.items():
            if key == "properties" and isinstance(sub, dict):
                prop_names.update(sub.keys())
            walk_schema(sub, path_ids, problems, prop_names)
    elif isinstance(node, list):
        for sub in node:
            walk_schema(sub, path_ids, problems, prop_names)


def tools_doc():
    return {
        "common_args": {"factory": "factory code", "top": "top n"},
        "tools": [
            {"name": "alpha", "group_by": ["line"], "extra": {}},
            {"name": "beta", "group_by": [], "extra": {"mode": "x | y - a choice"}},
        ],
    }


def ontology_doc():
    return {
        "metrics": {"m_one": {}, "m_two": {}},
        "dimensions": {"line": {}, "month": {}},
        "khung": {
            "chi_so_them": ["extra_metric"],
            "loai_cau_them": ["khai_bao"],
            "doi_tuong_loai": {"line": {}, "may": {}},
            "chua_hieu_loai": ["ky", "khac"],
            "pham_vi": {"ca": {"gia_tri": {"ca_1": "S1", "ca_2": "S2"}, "cong_cu": ["alpha"]}},
            "hien_thi": {"ten_ma": ["ten", "ma"], "bieu_do": ["bar"]},
            "sap_xep": ["tang", "giam"],
            "lenh_nguong": {"che_do": ["ra_lenh", "ke_lai"]},
            "thoi_gian_kieu": {
                "ky_lich": {"don_vi": ["ngay", "tuan"], "vi_tri": ["nay", "truoc"],
                            "nguyen_van_cho_phep": ["nguyen_van"], "examples": [{"text": "t", "frame": {}}]},
                "khoang": {"nguyen_van_cho_phep": ["nguyen_van"], "khung_con": ["ky_lich"], "examples": []},
            },
        },
    }


def tool_enum(schema):
    return schema["properties"]["tool"]["enum"]


def args_branch(schema, index):
    return schema["properties"]["args"]["anyOf"][index]


def time_branches(schema):
    out = {}
    for branch in schema["properties"]["khung"]["properties"]["thoi_gian"]["anyOf"]:
        out[branch["properties"]["kieu"]["enum"][0]] = branch
    return out


def khung_prop(schema, name):
    return schema["properties"]["khung"]["properties"][name]


# ---------------------------------------------------------------- S: shape
real = build_select_schema()
problems, prop_names = [], set()
walk_schema(real, set(), problems, prop_names)
check("S1 real schema: no shape problem", problems == [])
if problems:
    print("S problems:", problems[:5])
check("S2 metadata keys are never field names", not (set(METADATA) & prop_names))
check("S3 real schema is JSON serializable", bool(json.dumps(real, ensure_ascii=False)))

# ---------------------------------------------------------------- C: config drives schema
base = build_select_schema(tools_doc(), ontology_doc())
check("C1 tool enum from tools doc", tool_enum(base) == ["alpha", "beta"])
check("C2 group_by items enum is the tool's own list",
      args_branch(base, 0)["properties"]["group_by"]["items"]["enum"] == ["line"])
check("C3 tool without group_by has no group_by arg", "group_by" not in args_branch(base, 1)["properties"])
check("C4 extra choice description becomes an enum",
      args_branch(base, 1)["properties"]["mode"]["enum"] == ["x", "y"])
check("C5 chi_so enum = metrics + chi_so_them",
      khung_prop(base, "chi_so")["items"]["enum"] == ["m_one", "m_two", "extra_metric"])
check("C6 time branches from ontology kinds", sorted(time_branches(base)) == ["khoang", "ky_lich"])
check("C7 sub-frame keys exist on khoang", "tu" in time_branches(base)["khoang"]["properties"]
      and "den" in time_branches(base)["khoang"]["properties"])
check("C8 verbatim keys of a kind become string fields",
      time_branches(base)["ky_lich"]["properties"]["nguyen_van"] == {"type": "string"})
check("C9 enum field of a kind", time_branches(base)["ky_lich"]["properties"]["don_vi"]["enum"] == ["ngay", "tuan"])
check("C10 doi_tuong loai enum from ontology",
      khung_prop(base, "doi_tuong")["items"]["properties"]["loai"]["enum"] == ["line", "may"])
check("C11 pham_vi value enum from ontology",
      khung_prop(base, "pham_vi")["properties"]["ca"]["properties"]["gia_tri"]["enum"] == ["ca_1", "ca_2"])
check("C12 loai_cau has the added kind", "khai_bao" in khung_prop(base, "loai_cau")["enum"])

changed = tools_doc()
changed["tools"].append({"name": "gamma", "group_by": ["month"], "extra": {}})
changed["tools"][0]["group_by"] = ["line", "month"]
check("C13 added tool appears", tool_enum(build_select_schema(changed, ontology_doc())) == ["alpha", "beta", "gamma"])
check("C14 added group_by dimension appears",
      args_branch(build_select_schema(changed, ontology_doc()), 0)["properties"]["group_by"]["items"]["enum"] == ["line", "month"])
removed = tools_doc()
removed["tools"] = removed["tools"][:1]
check("C15 removed tool disappears", tool_enum(build_select_schema(removed, ontology_doc())) == ["alpha"])
onto2 = ontology_doc()
onto2["khung"]["thoi_gian_kieu"]["moi_kieu"] = {"don_vi": ["phut"], "nguyen_van_cho_phep": ["nguyen_van"]}
onto2["khung"]["doi_tuong_loai"]["tram"] = {}
check("C16 added time kind appears", "moi_kieu" in time_branches(build_select_schema(tools_doc(), onto2)))
check("C17 added object kind appears",
      khung_prop(build_select_schema(tools_doc(), onto2), "doi_tuong")["items"]["properties"]["loai"]["enum"] == ["line", "may", "tram"])
with_metrics = tools_doc()
with_metrics["tools"][0]["metrics"] = ["zzz_metric"]
check("C18 a tool metrics field does not change the schema",
      json.dumps(build_select_schema(with_metrics, ontology_doc()), sort_keys=True) == json.dumps(base, sort_keys=True))
check("C19 a tool metrics field reaches no args branch and no chi_so enum",
      "zzz_metric" not in json.dumps(build_select_schema(with_metrics, ontology_doc())))
problems2, prop_names2 = [], set()
walk_schema(base, set(), problems2, prop_names2)
check("C20 synthetic schema shape clean and metadata-free", problems2 == [] and not (set(METADATA) & prop_names2))


# ---------------------------------------------------------------- V: validator agreement
def frame(**kw):
    base_frame = {"loai_cau": "data", "chu_the": "san_xuat"}
    base_frame.update(kw)
    return {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}, "khung": base_frame}


ACCEPTED = [
    ("V1 ky_lich", "san luong tuan truoc cua nha may TMS",
     frame(cum_ky_nguyen_van="tuan truoc", nha_may_nguyen_van="TMS", chi_so=["actual_production_qty"],
           thoi_gian={"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "nguyen_van": "tuan truoc"})),
    ("V2 ngay_ten", "san luong ngay 3 thang 4 cua nha may TMS",
     frame(thoi_gian={"kieu": "ngay_ten", "nguyen_van": "ngay 3 thang 4", "ngay_nguyen_van": "ngay 3", "thang_nguyen_van": "thang 4"})),
    ("V3 trong_ngay", "san luong tu dau ca toi nay cua nha may TMS",
     frame(thoi_gian={"kieu": "trong_ngay", "nguyen_van": "tu dau ca toi nay", "bat_dau": "dau_ca", "ket_thuc": "bay_gio", "ngay": {"vi_tri": "nay"}})),
    ("V4 ca", "san luong ca 2 hom nay cua nha may TMS",
     frame(thoi_gian={"kieu": "ca", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "nay"}})),
    ("V5 gan_day", "san luong 7 ngay gan day cua nha may TMS",
     frame(thoi_gian={"kieu": "gan_day", "don_vi": "ngay", "nguyen_van": "7 ngay gan day", "so_nguyen_van": "7"})),
    ("V6 khoang", "san luong tu tuan truoc den tuan nay cua nha may TMS",
     frame(thoi_gian={"kieu": "khoang", "nguyen_van": "tu tuan truoc den tuan nay",
                      "tu": {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "nguyen_van": "tuan truoc"},
                      "den": {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "nay", "nguyen_van": "tuan nay"}})),
    ("V7 tu_moc_den_nay", "san luong tu thang truoc den nay cua nha may TMS",
     frame(thoi_gian={"kieu": "tu_moc_den_nay", "nguyen_van": "tu thang truoc den nay",
                      "moc": {"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "truoc", "nguyen_van": "thang truoc"}})),
    ("V8 khong_co", "san luong cua nha may TMS", frame(thoi_gian={"kieu": "khong_co"})),
    ("V9 khong_ro", "san luong luc nao do cua nha may TMS",
     frame(thoi_gian={"kieu": "khong_ro", "nguyen_van": "luc nao do"})),
    ("V10 doi_tuong + pham_vi", "san luong ca 2 cua line CAS01 nha may TMS",
     frame(doi_tuong=[{"nguyen_van": "line CAS01", "loai": "line"}],
           pham_vi={"ca": {"gia_tri": "ca_2", "nguyen_van": "ca 2"}},
           thoi_gian={"kieu": "ca", "nguyen_van": "ca 2", "ca_nguyen_van": "ca 2", "ngay": {"vi_tri": "nay"}})),
    ("V11 hien_thi + sap_xep", "top 3 line cao nhat thang nay, ve bieu do cot",
     frame(chieu=["line"], hien_thi={"bieu_do": "bar"}, sap_xep={"chieu": "giam", "nguyen_van": "cao nhat"},
           thoi_gian={"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "nay", "nguyen_van": "thang nay"})),
    ("V12 lenh_nguong", "bao khi OEE duoi 80% o nha may TMS",
     {"kind": "data", "tool": "oee", "args": {"factory": "TMS"},
      "khung": {"loai_cau": "lenh_nguong", "chu_the": "san_xuat", "chi_so": ["oee"],
                "lenh_nguong": {"che_do": "ra_lenh", "nguyen_van": "bao khi OEE duoi 80%", "nguong": [{"nguyen_van": "duoi 80%"}]}}}),
    ("V13 phep_tinh", "tong san luong thang nay cua nha may TMS",
     dict(frame(thoi_gian={"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "nay", "nguyen_van": "thang nay"}),
          phep_tinh={"loai": "tong"})),
    ("V14 chua_hieu", "san luong cai gi do la thang nay cua nha may TMS",
     frame(chua_hieu=[{"nguyen_van": "cai gi do la", "loai": "khac"}],
           thoi_gian={"kieu": "ky_lich", "don_vi": "thang", "vi_tri": "nay", "nguyen_van": "thang nay"})),
]
for name, cau, obj in ACCEPTED:
    cleaned = hieu_cau.kiem_khung(obj, cau, {})
    check(name + ": validator accepts", cleaned is not None)
    ok, where = validate(obj, real)
    check(name + ": fits schema", ok)
    if not ok:
        print(name, "schema fail at", where)

REJECTED = [
    ("R1 text key inside thoi_gian", frame(thoi_gian={"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "text": "tuan truoc"})),
    ("R2 ngay key on ngay_ten", frame(thoi_gian={"kieu": "ngay_ten", "nguyen_van": "ngay 3", "ngay": {"vi_tri": "nay"}})),
    ("R3 stray key in khung", dict(frame(), khung=dict(frame()["khung"], la_khoa=1))),
    ("R4 stray key in args", dict(frame(), args={"factory": "TMS", "zzz": 1})),
    ("R5 stray key in phep_tinh", dict(frame(), phep_tinh={"loai": "tong", "la": 1})),
    ("R6 stray key in sub-frame", frame(thoi_gian={"kieu": "khoang", "nguyen_van": "x",
                                                    "tu": {"kieu": "ky_lich", "don_vi": "tuan", "vi_tri": "truoc", "text": "y"}})),
    ("R7 stray key in doi_tuong item", frame(doi_tuong=[{"nguyen_van": "line A", "loai": "line", "them": 1}])),
    ("R8 unknown tool name", dict(frame(), tool="khong_co_tool_nay")),
]
for name, obj in REJECTED:
    ok, _where = validate(obj, real)
    check(name + ": fails schema", not ok)

# ---------------------------------------------------------------- T: stats
stats = schema_stats(real)
print("STATS real schema:", stats)
check("T1 stats fields sane", stats["chars"] > 1000 and stats["objects"] > 10 and stats["enums"] > 10 and stats["depth"] > 3)
check("T2 stats chars matches compact dump", stats["chars"] == len(json.dumps(real, ensure_ascii=False, separators=(",", ":"))))
check("T3 stats of a tiny schema", schema_stats({"type": "object", "properties": {}, "additionalProperties": False}) == {"chars": len('{\"type\":\"object\",\"properties\":{},\"additionalProperties\":false}'), "objects": 1, "enums": 0, "depth": 2})

print(("DAT — 0 loi / %d ca" % CA[0]) if not LOI else ("HONG — %d loi / %d ca: %s" % (len(LOI), CA[0], LOI[:8])))
sys.exit(1 if LOI else 0)
