# Phieu LLM that — cau probe tong hop GS E933 (21/11, S2)

Cach lay: Backend ung vien c7350e97 (= prod deploy-20261121-1048), van tay prompt 2fdbf504d03c, cau hinh prompt_env (claude, spec, claude-haiku-5-5, medium); goi tool_selector.select() that, ghi phieu TRUOC ticket_adapter.to_legacy_obj. Chi cau probe tong hop (khong cau nguoi dung that, E54/E124). Lan chay 2 (lan 1 cho ket qua tuong tu, xem ghi chu).

| # | ngon ngu | cau | kieu | nguyen_van | tu / den | don_vi | nam | y_dinh | chia_theo | plan from..to | group_by |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | vi | sản lượng quý 1 và quý 2 năm nay TMS | ky_lich | quý 1 và quý 2 năm nay |  /  | quy | năm nay |  | [] | None..None | ['line'] |
| 2 | en | TMS production Q1 and Q2 this year | khoang | Q1 and Q2 this year | Q1 this year / Q2 this year |  |  |  | ['quarter'] | None..None | ['quarter'] |
| 3 | ko | TMS 올해 1분기와 2분기 생산량 | ky_lich | 올해 1분기와 2분기 |  /  | quy |  |  | [] | None..None | ['line'] |
| 4 | vi | sản lượng tháng 9 so với tháng 6 TMS | khoang | tháng 9 so với tháng 6 | tháng 6 / tháng 9 |  |  | so_sanh | ['month'] | 2026-06-01..2026-09-30 | ['month'] |
| 5 | en | TMS production September versus June | khoang | September versus June | June / September |  |  | so_sanh | ['month'] | 2026-06-01..2026-09-30 | ['month'] |
| 6 | ko | TMS 9월 대비 6월 생산량 | khoang | 9월 대비 6월 | 6월 / 9월 |  |  | so_sanh | [] | 2026-06-01..2026-09-30 | ['line'] |
| 7 | vi | sản lượng Q1 và Q3 2026 TMS | ky_lich | Q1 và Q3 2026 |  /  | quy | 2026 | so_sanh | [] | None..None | ['line'] |
| 8 | en | TMS production Q1 and Q3 2026 | ky_lich | Q1 and Q3 2026 |  /  | quy | 2026 |  | [] | None..None | ['line'] |
| 9 | ko | TMS 2026년 1분기와 3분기 생산량 | ngay_ten | 2026년 1분기와 3분기 |  /  |  | 2026년 |  | [] | None..None | ['line'] |

Ghi chu S2:
- Cau quy (1-3, 7-9): plan khong co from/to -> hoi lai (trai H34). Phieu: vi/en kieu khoang voi tu/den 'quy 1 nam nay'/'quy 2 nam nay' (hoac 'Q1 this year'); ko + Q1/Q3 kieu ky_lich don_vi quy hoac ngay_ten — nguyen_van liet ke 2 quy. Doan doi khung roi vao khong ro.
- So sanh thang 9 vs thang 6 (4-6): khoang 06-01..09-30 + group_by month (hoac line) -> bang co ca thang 7, 8 khong hoi; y_dinh so_sanh co mat. Ky KHONG lien ke bi gop thanh khoang (H66).
- Lan 1 cung bo cau: cung kieu, khac nho (vd en Q1/Q2 group_by quarter o lan 2, line o lan 1).

## Phieu day du (JSON)

```json
[
 {
  "locale": "vi",
  "question": "sản lượng quý 1 và quý 2 năm nay TMS",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "ky_lich",
    "nguyen_van": "quý 1 và quý 2 năm nay",
    "don_vi": "quy",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "năm nay",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "",
    "den_nguyen_van": ""
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "line"
    ]
   },
   "time_result": {
    "hoi_lai": "khong_ro",
    "nguyen_van": "quý 1 và quý 2 năm nay",
    "phrase": "quý 1 và quý 2 năm nay"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {},
    "cum_ky_nguyen_van": "quý 1 và quý 2 năm nay",
    "nha_may_nguyen_van": "TMS",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khong_ro",
     "nguyen_van": "quý 1 và quý 2 năm nay"
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "en",
  "question": "TMS production Q1 and Q2 this year",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "khoang",
    "nguyen_van": "Q1 and Q2 this year",
    "don_vi": "",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "Q1 this year",
    "den_nguyen_van": "Q2 this year"
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [
    "quarter"
   ],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "quarter"
    ]
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {
     "group_by": [
      "quarter"
     ]
    },
    "chieu": [
     "quarter"
    ],
    "cum_ky_nguyen_van": "Q1 and Q2 this year",
    "nha_may_nguyen_van": "TMS",
    "chi_so": [
     "actual_production_qty"
    ],
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "ko",
  "question": "TMS 올해 1분기와 2분기 생산량",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "ky_lich",
    "nguyen_van": "올해 1분기와 2분기",
    "don_vi": "quy",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "",
    "den_nguyen_van": ""
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "line"
    ]
   },
   "time_result": {
    "hoi_lai": "khong_ro",
    "nguyen_van": "올해 1분기와 2분기",
    "phrase": "올해 1분기와 2분기"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {},
    "cum_ky_nguyen_van": "올해 1분기와 2분기",
    "nha_may_nguyen_van": "TMS",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khong_ro",
     "nguyen_van": "올해 1분기와 2분기"
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "vi",
  "question": "sản lượng tháng 9 so với tháng 6 TMS",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "so_sanh",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "khoang",
    "nguyen_van": "tháng 9 so với tháng 6",
    "don_vi": "",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "tháng 6",
    "den_nguyen_van": "tháng 9"
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [
    "month"
   ],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "month"
    ],
    "from": "2026-06-01",
    "to": "2026-09-30"
   },
   "_scope_stated": {
    "period": true
   },
   "time_result": {
    "from": "2026-06-01",
    "to": "2026-09-30",
    "do_chi_tiet": "khoang",
    "nguon": "khung"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {
     "group_by": [
      "month"
     ]
    },
    "chieu": [
     "month"
    ],
    "cum_ky_nguyen_van": "tháng 9 so với tháng 6",
    "nha_may_nguyen_van": "TMS",
    "y_dinh": "so_sanh",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khoang",
     "nguyen_van": "tháng 9 so với tháng 6",
     "tu": {
      "kieu": "ngay_ten",
      "nguyen_van": "tháng 6",
      "thang_nguyen_van": "tháng 6"
     },
     "den": {
      "kieu": "ngay_ten",
      "nguyen_van": "tháng 9",
      "thang_nguyen_van": "tháng 9"
     }
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "en",
  "question": "TMS production September versus June",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "so_sanh",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "khoang",
    "nguyen_van": "September versus June",
    "don_vi": "",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "June",
    "den_nguyen_van": "September"
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [
    "month"
   ],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "month"
    ],
    "from": "2026-06-01",
    "to": "2026-09-30"
   },
   "_scope_stated": {
    "period": true
   },
   "time_result": {
    "from": "2026-06-01",
    "to": "2026-09-30",
    "do_chi_tiet": "khoang",
    "nguon": "khung"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {
     "group_by": [
      "month"
     ]
    },
    "chieu": [
     "month"
    ],
    "cum_ky_nguyen_van": "September versus June",
    "nha_may_nguyen_van": "TMS",
    "y_dinh": "so_sanh",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khoang",
     "nguyen_van": "September versus June",
     "tu": {
      "kieu": "ngay_ten",
      "nguyen_van": "June",
      "thang_nguyen_van": "June"
     },
     "den": {
      "kieu": "ngay_ten",
      "nguyen_van": "September",
      "thang_nguyen_van": "September"
     }
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "ko",
  "question": "TMS 9월 대비 6월 생산량",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "so_sanh",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "khoang",
    "nguyen_van": "9월 대비 6월",
    "don_vi": "",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "6월",
    "den_nguyen_van": "9월"
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "chenh_ky",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "from": "2026-06-01",
    "to": "2026-09-30",
    "group_by": [
     "line"
    ]
   },
   "phep_tinh": {
    "loai": "chenh_ky"
   },
   "_scope_stated": {
    "period": true
   },
   "time_result": {
    "from": "2026-06-01",
    "to": "2026-09-30",
    "do_chi_tiet": "khoang",
    "nguon": "khung"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {},
    "cum_ky_nguyen_van": "9월 대비 6월",
    "nha_may_nguyen_van": "TMS",
    "phep_tinh": {
     "loai": "chenh_ky"
    },
    "y_dinh": "so_sanh",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khoang",
     "nguyen_van": "9월 대비 6월",
     "tu": {
      "kieu": "ngay_ten",
      "nguyen_van": "6월",
      "thang_nguyen_van": "6월"
     },
     "den": {
      "kieu": "ngay_ten",
      "nguyen_van": "9월",
      "thang_nguyen_van": "9월"
     }
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "vi",
  "question": "sản lượng Q1 và Q3 2026 TMS",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "so_sanh",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "ky_lich",
    "nguyen_van": "Q1 và Q3 2026",
    "don_vi": "quy",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "2026",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "",
    "den_nguyen_van": ""
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "line"
    ]
   },
   "time_result": {
    "hoi_lai": "khong_ro",
    "nguyen_van": "Q1 và Q3 2026",
    "phrase": "Q1 và Q3 2026"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {},
    "cum_ky_nguyen_van": "Q1 và Q3 2026",
    "nha_may_nguyen_van": "TMS",
    "y_dinh": "so_sanh",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khong_ro",
     "nguyen_van": "Q1 và Q3 2026"
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "en",
  "question": "TMS production Q1 and Q3 2026",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "ky_lich",
    "nguyen_van": "Q1 and Q3 2026",
    "don_vi": "quy",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "2026",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "",
    "den_nguyen_van": ""
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": []
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "line"
    ]
   },
   "time_result": {
    "hoi_lai": "khong_ro",
    "nguyen_van": "Q1 and Q3 2026",
    "phrase": "Q1 and Q3 2026"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {},
    "cum_ky_nguyen_van": "Q1 and Q3 2026",
    "nha_may_nguyen_van": "TMS",
    "chi_so": [
     "actual_production_qty"
    ],
    "thoi_gian": {
     "kieu": "khong_ro",
     "nguyen_van": "Q1 and Q3 2026"
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 },
 {
  "locale": "ko",
  "question": "TMS 2026년 1분기와 3분기 생산량",
  "ticket": {
   "loai_cau": "du_lieu",
   "cong_cu": "san_luong",
   "chi_so": [
    "actual_production_qty"
   ],
   "y_dinh": "",
   "nha_may": "TMS",
   "nha_may_nguyen_van": "TMS",
   "thoi_gian": {
    "kieu": "ngay_ten",
    "nguyen_van": "2026년 1분기와 3분기",
    "don_vi": "",
    "vi_tri": "",
    "ngay_tuan": "",
    "so_nguyen_van": "",
    "ngay_nguyen_van": "",
    "thang_nguyen_van": "",
    "nam_nguyen_van": "2026년",
    "chot": "",
    "bat_dau": "",
    "ket_thuc": "",
    "gio_bat_dau_nguyen_van": "",
    "gio_ket_thuc_nguyen_van": "",
    "ca_nguyen_van": "",
    "tu_nguyen_van": "",
    "den_nguyen_van": ""
   },
   "doi_tuong": [],
   "pham_vi": [],
   "chia_theo": [],
   "dims_mode": "",
   "detail": false,
   "sap_xep": {
    "chieu": "",
    "so_luong_nguyen_van": ""
   },
   "phep_tinh": {
    "loai": "",
    "muc_tieu_nguyen_van": ""
   },
   "hien_thi": {
    "ten_ma": "",
    "bieu_do": "",
    "an_cot": []
   },
   "tham_chieu": "khong",
   "thieu": [],
   "nguong": {
    "che_do": "",
    "nguyen_van": []
   },
   "chua_hieu": [
    {
     "nguyen_van": "1분기",
     "loai": "ky"
    },
    {
     "nguyen_van": "3분기",
     "loai": "ky"
    }
   ]
  },
  "plan": {
   "kind": "data",
   "tool": "san_luong",
   "entity": "production",
   "args": {
    "factory": "FAC01",
    "group_by": [
     "line"
    ]
   },
   "time_result": {
    "hoi_lai": "khong_ro",
    "nguyen_van": "2026년 1분기와 3분기",
    "phrase": "2026년 1분기와 3분기"
   },
   "khung": {
    "kind": "data",
    "chu_the": "san_xuat",
    "tool": "san_luong",
    "args": {},
    "cum_ky_nguyen_van": "2026년 1분기와 3분기",
    "nha_may_nguyen_van": "TMS",
    "chi_so": [
     "actual_production_qty"
    ],
    "chua_hieu": [
     {
      "nguyen_van": "1분기",
      "loai": "ky"
     },
     {
      "nguyen_van": "3분기",
      "loai": "ky"
     }
    ],
    "thoi_gian": {
     "kieu": "khong_ro",
     "nguyen_van": "2026년 1분기와 3분기"
    },
    "nha_may": [
     "FAC01"
    ]
   }
  }
 }
]
```
