# -*- coding: utf-8 -*-
"""B12-VET-V1 — tu vung UU TIEN cua ontology phai toi duoc LLM luot chon cong cu.

Goc loi (KH05-A048, luot s2-b11-ct2-1011): cau "nhap xuat ton kho thang 8/2026"
ky vong ton_kho; registry.priority_entity khop dung "inventory", nhung LLM chon
nhap_kho va ghi cum "nhap xuat ton" vao chua_hieu loai khac, vi priority_synonyms
khong bao gio vao system prompt (prompt_build chi sinh tool contracts + time
examples tu config). Test nay ghim duong sua: prompt_build sinh muc priority_terms
tu ontology priority_synonyms, anh xa entity -> tool theo tools.yaml.

Ky vong viet tay tu de bai + luot that; phan day du doc tu config (ontology/tools)
nhu cac test schema, khong chep bang tu nao cua san pham vao test.
Chay: python tests/test_b12_priority_terms.py (tu Backend). Phai DO tren goc.

V2 (GS E114): muc chi con MOT dang moi cum — bo dang khong dau neu dang bo dau
cua no trung mot tu co dau da liet ke, gop ca bien the chi khac khoang trang /
gach noi / gach cheo ve mot dang; giu tieng Han. Khoa gop o test nay viet doc
lap tu loi de bai (bo dau + bo ky tu phan cach + thuong hoa), khong goi ham cua
san pham. Muc <= 1800 ky tu.
"""
import io
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import prompt_build as pb  # noqa: E402

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# --- Khoa gop doc lap (tu loi de bai E114, khong goi ham san pham) ------------
_SEP = re.compile(r"[-/\s]+")


def khoa(cum):
    s = str(cum).replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.combining(c) == 0)
    return _SEP.sub("", s.lower()).strip()


def co_dau(cum):
    s = str(cum)
    if "đ" in s or "Đ" in s:
        return True
    return any(unicodedata.combining(c) > 0
               for c in unicodedata.normalize("NFD", s))


def dang_giu(cac_cum):
    """Dang ky vong moi nhom khoa: dang co dau dau tien, khong co thi dang
    dau tien; thu tu nhom theo thu tu xuat hien."""
    giu = {}
    thu_tu = []
    for cum in cac_cum:
        cum = str(cum or "").strip()
        if not cum:
            continue
        k = khoa(cum)
        if k not in giu:
            giu[k] = cum
            thu_tu.append(k)
        elif co_dau(cum) and not co_dau(giu[k]):
            giu[k] = cum
    return [giu[k] for k in thu_tu]


# --- 1. Muc sinh ra ton tai va nam trong system prompt, sau tool_contracts ----
check("co ham priority_terms_text", callable(getattr(pb, "priority_terms_text", None)))
text = pb.priority_terms_text() if callable(getattr(pb, "priority_terms_text", None)) else ""
check("muc khong rong", len(text) > 500, len(text))
prompt = pb.build_system_prompt()
check("system prompt chua muc priority_terms", bool(text) and text in prompt)
check("muc nam sau tool_contracts",
      prompt.find(text) > prompt.find(pb.tool_contract_text()) >= 0
      if text else False)

# --- 2. Luat chung viet tay (de bai: cum uu tien thang du gop thao tac / co ky) -
check("co tieu de Priority terms", text.startswith("Priority terms"), text[:60])
check("luat: cum gop nhieu thao tac van la cua tool do",
      "joins several operations" in text)
check("luat: moc ky khong ghi de cum uu tien", "names a period" in text)
check("luat: cum uu tien khong bao gio la span chua hieu",
      "never an unknown span" in text)

# --- 3. Dong ton_kho: chi con dang giu viet tay cua ca hong (E114) ------------
ton_lines = [ln for ln in text.splitlines() if ln.startswith("- ton_kho:")]
check("co dung mot dong ton_kho", len(ton_lines) == 1, ton_lines[:1])
ton_line = ton_lines[0] if ton_lines else ""
# E788 #2: the ton report forms left the prompt via priority_prompt_omit; the kho forms stay kept.
for phrase in ("nhập xuất kho", "nxt", "tồn kho",
               "biến động tồn", "재고", "재고 현황"):
    check("dong ton_kho chua dang giu %r" % phrase, phrase in ton_line)
for phrase in ("nhap xuat ton", "ton kho", "nhập-xuất-tồn", "xuất-nhập-tồn",
               "nhập/xuất/tồn", "nhap xuat kho", "nhập-xuất-kho",
               "nhập xuất tồn", "xuất nhập tồn"):
    check("dong ton_kho da bo dang trung %r" % phrase, phrase not in ton_line)
# Cum cua entity khac khong nam tren dong ton_kho
check("dong ton_kho khong chua cum lich bao tri", "lịch bảo trì" not in ton_line)

# --- 4. Day du theo config: moi entity co priority_synonyms deu co dong -------
onto = pb._real_ontology_doc()
tools_doc = pb._real_tools_doc()
tool_by_entity = {}
for t in tools_doc.get("tools") or []:
    if isinstance(t, dict) and t.get("name") and t.get("entity"):
        tool_by_entity.setdefault(str(t["entity"]), []).append(str(t["name"]))
lines = text.splitlines()
for key, spec in (onto.get("entities") or {}).items():
    if not isinstance(spec, dict) or not spec.get("priority_synonyms"):
        continue
    canon = str(spec.get("canonical") or key)
    names = tool_by_entity.get(canon) or []
    check("entity %s co tool trong tools.yaml" % canon, bool(names))
    for name in names:
        mine = [ln for ln in lines if ln.startswith("- %s:" % name)]
        check("co dong cho tool %s (entity %s)" % (name, canon), len(mine) == 1)
        if mine:
            got = mine[0].split(": ", 1)[1].split(", ") if ": " in mine[0] else []
            # E788: phrases under priority_prompt_omit leave the listing by
            # design; coverage is checked for the remaining forms only.
            omit = {khoa(o) for o in (spec.get("priority_prompt_omit") or [])}
            want = [f for f in dang_giu(spec["priority_synonyms"]) if khoa(f) not in omit]
            check("dong %s dung cac dang giu cua %s (E114)" % (name, canon),
                  got == want, got[:3])
            check("dong %s khong trung khoa" % name,
                  len({khoa(g) for g in got}) == len(got), got[:3])
            for phrase in spec["priority_synonyms"]:
                if khoa(phrase) in omit:
                    continue
                check("khoa cua %r duoc phu tren dong %s" % (phrase, name),
                      khoa(phrase) in {khoa(g) for g in got}, str(phrase))

# --- 5. Sinh tu config, khong viet cung: doc gia tao --------------------------
syn_onto = {"entities": {"ent_a": {"canonical": "ent_a",
                                   "priority_synonyms": ["cum alpha", "cum beta"]},
                         "ent_b": {"canonical": "ent_b", "synonyms": ["chi synonyms"]}}}
syn_tools = {"tools": [{"name": "tool_a", "entity": "ent_a"},
                       {"name": "tool_b", "entity": "ent_b"}]}
syn = pb.priority_terms_text(syn_onto, syn_tools)
check("doc gia: cum alpha/beta tren dong tool_a",
      "- tool_a:" in syn and "cum alpha" in syn and "cum beta" in syn, syn)
check("doc gia: entity khong co priority_synonyms thi khong co dong",
      "tool_b" not in syn and "chi synonyms" not in syn, syn)
syn2 = pb.priority_terms_text(
    {"entities": {"ent_a": {"canonical": "ent_a", "priority_synonyms": ["cum alpha"]}}},
    syn_tools)
check("doc gia: bo cum beta khoi ontology thi dong mat cum beta",
      "cum beta" not in syn2 and "cum alpha" in syn2, syn2)
check("doc rong -> muc rong", pb.priority_terms_text({}, {}) == "")
syn3 = pb.priority_terms_text(
    {"entities": {"ent_a": {"canonical": "ent_a", "priority_synonyms": [
        "ton kho", "tồn kho", "tồn-kho", "tồn/kho", "alpha beta", "alpha-beta",
        "입고 현황", "입고현황"]}}},
    syn_tools)
check("doc gia E114: nhom co dau giu dang co dau, bo moi dang trung",
      "- tool_a: tồn kho, alpha beta, 입고 현황" in syn3, syn3)
check("doc gia E114: dang khong dau bi bo khoi muc",
      "ton kho" not in syn3 and "tồn-kho" not in syn3, syn3)

# --- 6. Section + budget -------------------------------------------------------
check("muc <= 1800 ky tu (E114)", len(text) <= 1800, len(text))
stats = pb.section_stats()
check("section_stats co priority_terms", "priority_terms" in stats, list(stats))
if "priority_terms" in stats:
    check("priority_terms khong vuot budget",
          not stats["priority_terms"]["over_budget"], stats["priority_terms"])
    check("chars cua section khop do dai muc",
          stats["priority_terms"]["chars"] == len(text), stats["priority_terms"])
check("thu tu section: priority_terms sau tool_contracts, truoc time_examples",
      [s["name"] for s in pb.spec_sections()].index("priority_terms")
      == [s["name"] for s in pb.spec_sections()].index("tool_contracts") + 1
      if "priority_terms" in [s["name"] for s in pb.spec_sections()] else False)

print("B12_PRIORITY_TERMS: %d/%d ca dung" % (total - fails, total))
sys.exit(1 if fails else 0)
