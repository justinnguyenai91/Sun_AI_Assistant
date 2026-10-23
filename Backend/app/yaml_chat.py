# -*- coding: utf-8 -*-
"""Nap YAML cau hinh CHAT: khoa trung (o bat ky do sau, ke ca trong list-of-dict) la LOI, khong de "khoa sau thang" nuot im.

yaml.safe_load cua PyYAML bo qua khoa trung (khoa sau de len khoa truoc) nen mot dong chep thua / sua nham o file cau hinh
thanh gia tri sai ma khong ai thay. Mot loader dung chung o day; moi file cau hinh khai tay nen nap qua `nap_chat`
(hien chi app/dw/mo_hinh_mien.py dung; cac noi con lai dang yaml.safe_load: response_blocks, planner/{domain_registry,lookup,
ten_goi_map,tool_selector,query_builder,chi_so,thuc_the,time_expressions,planner,khung_vat_ngay}, semantic/loader,
adapters/{oee_service,tra_kho_llm}, ai/{nhan_dinh,phep_tinh} — nen chuyen sang day, ngoai pham vi MHM P1).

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
import yaml

_TAG_MERGE = "tag:yaml.org,2002:merge"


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
                    raise YamlTrungKhoa("%s: khoa '<<' trung (dong %d, cot %d; lan dau o dong %d)" % (
                        m.name, m.line + 1, m.column + 1, merge))
                merge = m.line + 1
                continue
            k = self.construct_object(k_node, deep=True)
            try:
                hash(k)
            except TypeError:
                continue                 # de SafeLoader tu bao khoa khong hash duoc (-> YamlCuPhap)
            if k in thay:
                raise YamlTrungKhoa("%s: khoa %r trung (dong %d, cot %d; lan dau o dong %d)" % (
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
    try:
        return yaml.load(f, Loader=_Chat)  # noqa: S506 - _Chat ke thua SafeLoader
    except YamlChatLoi:
        raise
    except yaml.YAMLError as e:
        raise YamlCuPhap("%s: %s" % (type(e).__name__, e)) from e
    except UnicodeDecodeError as e:
        raise YamlCuPhap("%s: khong doc duoc theo UTF-8 (%s)" % (getattr(f, "name", "<stream>"), e)) from e
