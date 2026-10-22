# -*- coding: utf-8 -*-
"""Nap YAML cau hinh CHAT: khoa trung (o bat ky do sau, ke ca trong list-of-dict) la LOI, khong de "khoa sau thang" nuot im.

yaml.safe_load cua PyYAML bo qua khoa trung (khoa sau de len khoa truoc) nen mot dong chep thua / sua nham o file cau hinh
thanh gia tri sai ma khong ai thay. Mot loader dung chung o day; moi file cau hinh khai tay nen nap qua `nap_chat`
(hien chi app/dw/mo_hinh_mien.py dung; cac noi con lai dang yaml.safe_load: response_blocks, planner/{domain_registry,lookup,
ten_goi_map,tool_selector,query_builder,chi_so,thuc_the,time_expressions,planner,khung_vat_ngay}, semantic/loader,
adapters/{oee_service,tra_kho_llm}, ai/{nhan_dinh,phep_tinh} — nen chuyen sang day, ngoai pham vi MHM P1).
"""
import yaml


class YamlTrungKhoa(ValueError):
    """Khoa trung trong YAML; thong bao co dong:cot cua khoa trung."""


class _Chat(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        if isinstance(node, yaml.MappingNode):
            self.flatten_mapping(node)      # xu ly `<<` truoc: khoa tu merge khong tinh la trung
            thay = {}
            for k_node, _v in node.value:
                k = self.construct_object(k_node, deep=True)
                try:
                    hash(k)
                except TypeError:
                    continue                 # de SafeLoader tu bao khoa khong hash duoc
                if k in thay:
                    raise YamlTrungKhoa("khoa %r trung (dong %d, cot %d; lan dau o dong %d)" % (
                        k, k_node.start_mark.line + 1, k_node.start_mark.column + 1, thay[k]))
                thay[k] = k_node.start_mark.line + 1
        return super().construct_mapping(node, deep=deep)


def nap_chat(f):
    """yaml.safe_load nhung nem YamlTrungKhoa khi co khoa trung. `f` la stream hoac chuoi."""
    return yaml.load(f, Loader=_Chat)  # noqa: S506 - _Chat ke thua SafeLoader
