# -*- coding: utf-8 -*-
"""Nap YAML cau hinh CHAT: khoa trung (o bat ky do sau, ke ca trong list-of-dict) la LOI, khong de "khoa sau thang" nuot im.

yaml.safe_load cua PyYAML bo qua khoa trung (khoa sau de len khoa truoc) nen mot dong chep thua / sua nham o file cau hinh
thanh gia tri sai ma khong ai thay. Mot loader dung chung o day; moi file cau hinh khai tay nen nap qua `nap_chat`
(BAI58: every config file load in app/ now goes through nap_chat, and check_all() validates app/config/ at startup).

HOP DONG LOI (mot cho duy nhat): moi loi khi nap mot tai lieu qua `nap_chat` la `YamlChatLoi` (ValueError), thong bao
co ten tep (hoac "<unicode string>") va vi tri. Noi goi chi bat `YamlChatLoi`, khong tu liet ke loai ngoai le cua PyYAML.
  * YamlTrungKhoa — khoa trung trong cung mapping (hai khoa `<<` cung mapping cung la trung).
  * YamlCuPhap    — moi loi khac cua PyYAML (scanner/parser/composer/constructor: ngoac mo, tab, sai thut le, alias la,
                    `<<: 5`, tag khong an toan...) va tep khong doc duoc theo UTF-8.

MERGE KEY (`<<`): theo spec YAML, khoa khai tai cho ghi de khoa lay tu nguon merge, va giua cac nguon cua `<<: [*a, *b]`
nguon truoc thang — KHONG phai trung. Vi vay khoa trung duoc dem tren `node.value` GOC cua TUNG MappingNode, MOT lan,
ngay truoc lan `flatten_mapping` dau tien cua node do (flatten thay tai cho value: chen khoa merge vao, bo `<<`).
Moi mapping — ca node thuong lan nguon merge viet tai cho / co anchor — deu di qua flatten_mapping (SafeConstructor
.construct_mapping goi no; no goi de quy cho nguon merge), nen moc o day phu het.
"""
import copy
import io
import os

import yaml
from pathlib import Path

_TAG_MERGE = "tag:yaml.org,2002:merge"

# In-memory cache of parsed documents (MUSE-N9-REG). A cold first request
# used to parse the same config file many times (ontology.yaml four times
# in one tim_cac_line call: several modules each load it through their own
# relative path). Parsing is pure and the result is data, so a document is
# cached under its resolved path + mtime + size and every caller receives
# a deep copy: callers may mutate their document without poisoning the
# cache, and an edited file (different mtime or size) is never served
# stale. Only successful parses are cached; errors still raise on every
# load. Nothing is written to disk.
_DOC_CACHE: dict = {}
_DOC_CACHE_MAX = 128


def _doc_cache_key(f):
    """Cache key for a freshly opened file stream, else None.

    String input, unnamed streams, streams not at position 0, and paths
    that cannot be stat'ed are never cached: their content cannot be
    identified reliably.
    """
    name = getattr(f, "name", None)
    if not isinstance(name, str) or not isinstance(f, io.IOBase):
        return None
    if not f.seekable() or f.tell() != 0:
        return None
    try:
        path = os.path.realpath(name)
        st = os.stat(path)
    except OSError:
        return None
    if not os.path.isfile(path):
        return None
    return (path, st.st_mtime_ns, st.st_size)


class YamlChatLoi(ValueError):
    """Lop loi goc cua nap_chat: moi loi nap tai lieu (cu phap, trung khoa, ma hoa). Thong bao co ten tep + vi tri.
    `loai`: nhan ngan cho noi goi ghep thong bao (noi goi khong phai isinstance tung lop)."""
    loai = "loi YAML"


class YamlTrungKhoa(YamlChatLoi):
    """Khoa trung trong YAML; thong bao co ten tep, dong:cot cua khoa trung."""
    loai = "trung khoa"


class YamlCuPhap(YamlChatLoi):
    """YAML khong nap duoc (loi PyYAML hoac tep khong UTF-8); giu nguyen vi tri cua PyYAML (ten tep, line, column)."""
    loai = "YAML khong nap duoc"


class _Chat(yaml.SafeLoader):
    def __init__(self, stream):
        super().__init__(stream)
        self._da_kiem = set()            # MappingNode da kiem trung (Node so sanh theo danh tinh)

    def _kiem_trung(self, node):
        """Dem khoa trung tren node.value GOC (chua flatten). Khoa `<<` khong dem nhu khoa thuong; hai `<<` la trung."""
        thay, merge = {}, None
        for k_node, _v in node.value:
            m = k_node.start_mark
            if k_node.tag == _TAG_MERGE:
                if merge is not None:
                    raise YamlTrungKhoa("%s: key '<<' dup (line %d:%d, first %d)" % (
                        m.name, m.line + 1, m.column + 1, merge))
                merge = m.line + 1
                continue
            k = self.construct_object(k_node, deep=True)
            try:
                hash(k)
            except TypeError:
                continue                 # de SafeLoader tu bao khoa khong hash duoc (-> YamlCuPhap)
            if k in thay:
                raise YamlTrungKhoa("%s: key %r dup (line %d:%d, first %d)" % (
                    m.name, k, m.line + 1, m.column + 1, thay[k]))
            thay[k] = m.line + 1

    def flatten_mapping(self, node):
        if node not in self._da_kiem:      # lan flatten dau tien cua node = value con GOC
            self._da_kiem.add(node)
            self._kiem_trung(node)
        super().flatten_mapping(node)      # goi de quy flatten_mapping cho nguon merge -> nguon cung duoc kiem truoc


def nap_chat(f):
    """yaml.safe_load nhung: khoa trung -> YamlTrungKhoa; moi loi nap khac -> YamlCuPhap (deu la YamlChatLoi).
    `f` la stream hoac chuoi."""
    key = _doc_cache_key(f)
    if key is not None and key in _DOC_CACHE:
        return copy.deepcopy(_DOC_CACHE[key])
    try:
        doc = yaml.load(f, Loader=_Chat)  # noqa: S506 - _Chat ke thua SafeLoader
    except YamlChatLoi:
        raise
    except yaml.YAMLError as e:
        raise YamlCuPhap("%s: %s" % (type(e).__name__, e)) from e
    except UnicodeDecodeError as e:
        raise YamlCuPhap("%s: unreadable UTF-8 (%s)" % (getattr(f, "name", "<stream>"), e)) from e
    if key is not None:
        if len(_DOC_CACHE) >= _DOC_CACHE_MAX:
            _DOC_CACHE.clear()
        _DOC_CACHE[key] = copy.deepcopy(doc)
    return doc


def check_all():
    """Load every YAML config file under app/config/ with nap_chat.

    Fail-fast startup check: a syntax error or duplicate key in any
    config file raises YamlChatLoi carrying the file name and line,
    instead of silently falling back to an empty config. Returns the
    sorted list of config paths that were loaded.
    """
    config_dir = Path(__file__).resolve().parent / "config"
    loaded = []
    for path in sorted(config_dir.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as f:
            nap_chat(f)
        loaded.append(path)
    return loaded
