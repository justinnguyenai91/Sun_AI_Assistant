# -*- coding: utf-8 -*-
"""MOT LENH chay toan bo kiem thu cua Sun.

  python tests/run_all.py                 # chi tang 1 day du (khong ton quota Groq) — truoc moi commit
  python tests/run_all.py --nhanh         # tang 1, BO QUA 15 bo "nang" dung mes_core/sun_core — moi lan sua (~3 phut)
  python tests/run_all.py --tuan-tu       # tung bo mot, nhu truoc TANG1-SS (Python thuan truoc, roi docker/nang)
  python tests/run_all.py --song-song 2   # toi da 2 bo docker cung luc (mac dinh 8, xem DEFAULT_SONG_SONG)
  python tests/run_all.py --song-song-thuan 4  # toi da 4 bo Python thuan cung luc (mac dinh 8 hoac SUN_RUN_ALL_JOBS)
  python tests/run_all.py --song-song 0   # nhu truoc B05t: moi bo docker/nang cung luc (may rieng, ranh)
  python tests/run_all.py --timeout 60    # thoi han MOI bo (phut), ghi de mac dinh 5 / 25 phut
  python tests/run_all.py --eval          # + tang 2: eval A/C phat lai du lieu MES da ghi
  python tests/run_all.py --legacy        # + tang 3: 76 cau hoi thuc te (MES that qua tunnel)
  python tests/run_all.py --all --delay 3 # ca ba tang

Moi tang can moi truong khac nhau, vi vay tach co:
  tang 1  — khong can gi (chi Python + thu vien trong requirements).
  tang 2  — Sun chay bang docker-compose.eval.yml (MES tro vao bo phat lai), cong 18081.
  tang 3  — Sun chay binh thuong, co tunnel toi MES that, cong 18081.
Tang 2 va 3 goi Groq: dung --delay 3 de khong tu gay rate-limit.

Ket thuc in bang tong hop; ma thoat 1 neu co tang nao hong. Mot bo la OK khi ma thoat 0 VA khong co
dong nao bat dau `SAI ` VA doc duoc diem (B03sb: bo quen cong loi vao ma thoat, hay chet truoc dong ket,
khong duoc lot thanh OK). Ctrl-C: dung moi bo, van in bang (bo chua xong ghi DA DUNG), ma thoat 130.

Moi bo co thoi han (B03s): qua han -> SIGINT ca nhom tien trinh (de finally cua bo — docker rm container
tam — kip chay), sau 60 s van con thi SIGKILL; bo do ghi "QUA GIO", cac bo khac chay tiep. Co bo qua gio
thi in cac container sun_test_* moi con sot kem lenh xoa (khong tu xoa). Dau va cuoi moi luot (chu SP 16/10) tu
`docker rm -fv` container sun_test_* bi bo lai: da dung >= 30 phut hoac chay > 3 gio; khong dung sun_test_eval*,
container dang chay cua luot khac, hay container khong co tien to sun_test_ (pick_stale_containers).

Thu tu chay (TANG1-SS, chu SP 20/10): bo docker/nang (toi da --song-song) VA bo Python thuan (toi da
--song-song-thuan) chay cung luc; xong het moi chay nhom TUAN_TU (bo do thoi gian / kho that / ghi cho chung —
xem TUAN_TU) tung bo mot, mot minh. --song-song-thuan 1 hay --tuan-tu: giu dung thu tu cu. Moi bo van in khoi
log rieng khi xong (khong tron dong), bang TONG HOP giu thu tu UNIT. Them bo MOI co do thoi gian (ReDoS,
"< 0,5 s"), doc kho that hay ten/cong/file co dinh -> ghi vao TUAN_TU.

Bang TONG HOP (B20c) in lai moi dong `SAI ` / `CO LOI` cua bo HONG (doc tren ca log — khoi log moi bo chi in
4.000 ky tu cuoi), va CANH BAO bo nao chay qua 60% thoi han nhom (sap QUA GIO -> tach;
tu B05r: han 25 phut / nguong CANH BAO 60% x 25 = 15 phut).

QUY UOC DONG KET QUA cho moi bo (B05q; ca 17 cua test_run_all kiem tinh tren ma nguon):
  - Dong khop _SCORE_RES in CUOI CUNG la ket qua cua bo (_score lay dong cuoi, bat ke regex nao).
  - Khong in ti so ("a/b ca_dung", "DIEM: a/b", ...) hay "DAT — 0 loi_" trong GHI CHU SAU dong ket: run_all doc
    nham GHI CHU do lam diem cua bo. GHI CHU dat TRUOC dong ket.
  - Bo UNIT in ti so a<b, hoac 0/0 (khong chay ca nao), ma thoat 0 -> HONG (giu diem). EVAL/LEGACY khong ap.
"""
import argparse
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)

# Ten cac tang co dau tieng Viet; khi chuyen huong ra file, stdout cua Windows ve cp1252 va ca lan
# chay chet ngay o dong tieu de dau tien (UnicodeEncodeError) — bao cao hong vi may chu khong phai
# vi kiem thu. Ep utf-8 o day de khong ai phai nho dat PYTHONIOENCODING.
for _stream in (sys.stdout, sys.stderr):
    try:
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except ValueError:  # stdout da bi thay bang doi tuong khong doi duoc ma hoa
        pass

# Nhom thu ba: "" = Python thuan (vai giay), "docker" = dung container tam sun_test_<ngau nhien>,
# "nang" = docker VA mat tren 5 phut -> --nhanh bo qua. Do tren 113 ngay 22/09, run_all day du song song
# (B03z): dung 5,1 / ca hong 2,9 / fact hong 11,5 / dung may-lich-kiem 6,3 / ton 5,3 phut; ca bo ~11,5 phut
# (truoc B03z: fact hong mot file 26-30 phut). Bo nao vuot 60% han nhom (15 phut toi B05q,
# B05q 24 phut; tu B05r: han 25 phut / nguong CANH BAO 15 phut — xem TIMEOUTS) thi tach tiep (xem _fact_base.py);
# B20c: fact hong lai len 1.292 s (them bang -> moi --check lau hon) -> tach (i, j, i6-7) ra _ij.
# B20d: sun_reader 1.310-1.372 s -> _lach; dung mes_core 1.139-1.159 s -> _khoa (nen chung _core_base.py);
# dung may/lich/kiem 1.075-1.080 s -> _k + _lm. B20e: nhap/xuat kho ca hong (845 s rieng) -> _djvn (nen chung
# _move_base.py); sun_core gop (735 s rieng) -> _pha (nen chung _sun_core_base.py).
# Cac bo docker/nang chay SONG SONG: moi bo co container rieng, khoa trong mkdtemp rieng, bien
# moi truong rieng tung process (da kiem 21/09) -> khong giam len nhau. Toi da DEFAULT_SONG_SONG bo cung luc.
UNIT = [
    ("Ghim gói: requirements.txt ghim ==bản prod, .venv test khớp (lệch → HONG)", ["tests/test_ghim_goi.py"], ""),
    ("Mốc thời gian (vi/en/ko)", ["tests/test_time_expressions.py"], ""),
    ("KHOAN-GAN-NHAT: ngay gan nhat co du lieu trong 90 ngay (GS E249, #3174/#3175)",
     ["tests/test_latest_day_with_data.py"], ""),
    ("KHOAN-BO-DOC-GIO-HOI-SAU: ky hoi sau tu khung luot, khong doc cau tho (GS E458/E459)",
     ["tests/test_bo_doc_gio_hoi_sau.py"], ""),
    ("Quét bí mật trước push (Tools/kiem_bi_mat.py): gsk/JWT/AIza/sk-ant/ghp/PRIVATE KEY/password, file .env*, che giá trị",
     ["tests/test_kiem_bi_mat.py"], ""),
    ("1.4 aidev post-deploy probe (Tools/aidev_probe.py): login body email+password, no removeSession, login file kept, secret scan",
     ["tests/test_aidev_probe.py"], ""),
    ("B64-0: trung tâm thời gian — mọi cụm mốc/chia/hỏi lại, bất biến find(), grep regex thời gian không tăng",
     ["tests/test_thoi_gian_chung.py"], ""),
    ("B64-0 tester: cuối năm/tháng 2 nhuận/tuần vắt năm tính tay, find cũ 7c7fb58 == mới, chia nhóm bắt nhầm, CHO_PHEP bắt regex giả, ReDoS",
     ["tests/test_thoi_gian_chung_tester.py"], ""),
    ("KHOAN-KOEN-SERIAL-GIO-V4: ko/en dem_serial giu phieu LLM, buoi dung mot minh la hom nay, buoi kem gio khong nuot gio, span bia may/gio bi bo (GS E293/E296)",
     ["tests/test_koen_serial_window.py"], ""),
    ("KHOAN-KO-CHONCAP-V2: choice labels vi/en/ko at 6 sites from shared ontology labels, no parallel source",
     ["tests/test_ko_choncap.py"], ""),
    ("KHOAN-KO-KHOANG-GIO-KIEM-PHIEU-SUA-V1: lop kiem phieu trong_ngay - khoang gio < 12 tran ma span neo buoi khong-phai-sang -> hoi lai (GS E439)",
     ["tests/test_ko_khoang_gio_kiem_phieu.py"], ""),
    ("KHOAN-KO-BUOI-PHIEU-SUA-V1-L2: buoi cua khoang gio toi MES - buoi viet 1 lan o cuoi khoang ap cho ca 2 dau (L1), 12 gio trua = 12:00 (L2), jeonyeok/evening = chieu-toi (L3), qua dem hoi lai (L4) (GS E447)",
     ["tests/test_ko_buoi_phieu_sua.py"], ""),
    ("KHOAN-NGAY-TUAN-SUA-V1-L2: ngay trong tuan (ngay_tuan) tren ky_lich tuan - thu 7 tuan truoc la 1 ngay, khong phai 7 tuan; N ngay qua tinh ca hom nay; thu chua toi / ky sau hoi lai tuong_lai (GS E472/E476)",
     ["tests/test_ngay_tuan.py"], ""),
    ("KHOAN-K6-C7A-DOI-MOC-TUONG-LAI-SUA-V1: ky lich tron tuong lai (ngay/tuan/thang/quy/nam, vi_tri sau/sau_nua) hoi lai tuong_lai kem span from/to; ky qua khu va gio trong ngay chua toi giu nguyen (GS E552)",
     ["tests/test_k6_c7a_future_span.py"], ""),
    ("KHOAN-K6-C7B-TIME-RESULT-THAM-SO-SUA-V1: HoiLai tuong_lai cua ky lich tron (C7a) mang span from/to vao time_result cua reconcile; HoiLai khong tham_so giu nguyen dang cu (GS E552)",
     ["tests/test_k6_c7b_future_time_result.py"], ""),
    ("KHOAN-NAM-TUONG-DOI-SUA-V1: nam tuong doi trong doi_moc (vi/en/ko ngoai/nay/sau/kia, dem so N nam truoc) - so thang/so dem khong bi lay lam nam; dem bang chu / nam khong doc duoc hoi lai nam_tuong_doi_la (GS E488)",
     ["tests/test_nam_tuong_doi_doi_moc.py"], ""),
    ("KHOAN-THANG-NAY-NAM-TRUOC-M3-SUA-V1: thang/quy nay + nam truoc = cung ky nam truoc tron ky (GS E508); lech khac -1 hoi lai; tuan + nam tuong doi hoi lai khong_ro; _parse_truong khong doc lai so thang/ngay lam nam 000N",
     ["tests/test_thang_nay_nam_truoc_doi_moc.py"], ""),
    ("MUSE-Q1: 364 câu Muse đã chấm (fixtures/muse_q1.csv, hôm nay 15/10/2026 10:30) — câu Sun đúng không được lùi, "
     "câu chờ B65-8/B65-8b bất ngờ đúng → XPASS nhắc cập nhật CSV, câu eval chỉ đếm",
     ["tests/test_muse_q1.py"], ""),
    # HAM-CHET V3B (GS E516): khung_vat_ngay removed, no production caller.
    # test_c16v2_tester.py deleted (all cases pinned khung_vat_ngay).
    # test_muse_c16_tester.py trimmed to 5 cases (hieu_thoi_gian stability only).
    ("MUSE-C16 tester (trimmed, HAM-CHET V3B): time_expressions.hieu_thoi_gian stable across repeated calls (5 ca)",
     ["tests/test_muse_c16_tester.py"], ""),
    # test_b70b_vat_ngay_muse.py trimmed to 2 cases (ReDoS guard for kept time_window_vat_ngay YAML only).
    ("MUSE-C16 (Beam, B70b) (trimmed, HAM-CHET V3B): ReDoS guard for kept time_window_vat_ngay YAML patterns (2 ca)",
     ["tests/test_b70b_vat_ngay_muse.py"], ""),
    ("B64-5: tuần ISO / khoảng tuần (vắt năm, W53, tuần không tồn tại → hỏi lại), kỳ hiện tại/ngoái/vừa rồi, 2025-Q1, "
     "khoảng tháng ISO, trước/sau ngày X và 'tuần 3' trần → hỏi lại, câu tần suất không chia",
     ["tests/test_b64_5_tuan_ky.py"], ""),
    ("B64-1 tester: tháng lịch cuối tháng/năm nhuận 4 đường, không mất kỳ, N tháng/năm trơn hỏi lại, ReDoS",
     ["tests/test_b64_1_tester.py"], ""),
    ("B64-5 tester: tuần ISO vắt năm/W53 tính tay, kỳ hiện tại/ngoái 5 ngày biên, quý/khoảng tháng, tần suất vs chia, hỏi lại, resolver không nuốt số tuần thành cửa sổ tương đối",
     ["tests/test_b64_5_tester.py"], ""),
    ("B64-5 v3: câu gốc có cụm hỏi lại → cả kỳ chưa rõ: find() None, 'sau ngày X đến Y' hỏi lại, resolver xét cả "
     "original_input, /analyze hỏi kỳ kể cả có kỳ cũ (0 lượt MES), câu tiếp nối không hỏi lại vẫn kế thừa",
     ["tests/test_b64_5_v3.py"], ""),
    ("E138-R5C: cổng kỳ / báo tương lai / chặn bảng cũ chỉ đọc phiếu (D1-D3, D5, B6-b2, B11) — không đọc lại câu thô",
     ["tests/test_e138_r5c_tester.py"], ""),
    ("E138-R5C V3: khi không có phiếu (bộ chọn tắt) giữ đúng hành vi trước V1 — đọc lại câu thô ở cổng kỳ / báo tương lai / chặn bảng cũ / filters hỏi lại",
     ["tests/test_e138_r5c_v3_no_plan.py"], ""),
    ("B64-5c: năm đứng trước tháng/quý, khoảng 'D tháng M đến D tháng M', 'N tháng đầu/cuối năm Y', 지난 N개월/일/주/년, "
     "en dash YYYY–M hỏi lại — 4 ngày biên, ca âm, ReDoS 20.000 ký tự",
     ["tests/test_b64_5c.py"], ""),
    ("B64-5c tester: ca cố tình làm hỏng — năm trước tháng/quý, khoảng D tháng M, N tháng đầu/cuối, 지난 N, 3 lỗi coder tự thấy (bỏ năm, 20/12→5/1 đảo, em dash), năm 0000, ReDoS 20.000 ký tự",
     ["tests/test_b64_5c_tester.py"], ""),
    ("B64-1: 'N tháng/năm gần nhất' theo tháng lịch (cuối tháng, 29/02) ở resolver/query_builder/2 đường adapter, "
     "'N tháng/năm' trơn → hỏi lại kể cả có kỳ cũ, 'line 2 tháng 9' / '2 năm 2025' không đọc nhầm, hết 30/365 ngày",
     ["tests/test_b64_1_thang_lich.py"], ""),
    ("B10g: thiếu mã nhà máy → hỏi lại, 4 dịch vụ + _resolve_base_url không lùi về FAC01/MES TEST, 0 lượt HTTP",
     ["tests/test_b10g_nha_may.py"], ""),
    ("B07f: gõ thẳng ≥2 mã cùng loại (line/máy/công đoạn) → bỏ lọc khoá đó + ghi chú đủ mã, không giấu mã sau",
     ["tests/test_b07f_nhieu_ma.py"], ""),
    ("GO-FB-PLANNER (E564/E565): request without _tool_plan asks back (llm_unclear) instead of the regex fallback; _tool_plan tickets keep the identical plan",
     ["tests/test_go_fb_planner.py"], ""),
    ("CORS-DEL: preflight DELETE /history/conversations/<sid> cho phép (RequestIDMiddleware + CORSMiddleware), GET/POST giữ, PUT/PATCH/* không, origin lạ không allow-origin",
     ["tests/test_cors_delete.py"], ""),
    ("Ngôn ngữ trả lời", ["tests/test_locale.py"], ""),
    ("KHOAN-TRACE-LOCALE: cau truy vet khong dau co ma serial/lo/tem giu tieng Viet (ma la token trung tinh), tieu de truy vet dung ten hien thi TMS/DJVN thay ma FAC01/DJVN1", ["tests/test_trace_locale.py"], ""),
    ("B112 fix: dedup wrapper khong doc ngu canh truoc kiem chu phien, target la tu vay, guard May+nam khong regex thoi gian, FE gan request_id", ["tests/test_b112_fix_security_locale.py"], ""),
    ("B112 fix người chấm", ["tests/test_rv_B112_FIX.py"], ""),
    ("Cảnh báo dữ liệu", ["tests/test_data_notes.py"], ""),
    ("Eval lớp D: 30 câu theo vai trò, luật SQL chỉ đọc, CSV dựng lại đúng byte, kiểm lại kho khác/lệch số (B11c)",
     ["tests/test_b11c_lop_d.py"], ""),
    ("Eval lớp D — tester độc lập: neo 15 câu tự tính lại, lọc nhà máy, scope/is_valid, hỏi lại không mốc, không lộ đáp án, đột biến (B11c)",
     ["tests/test_b11c_tester.py"], ""),
    ("Block source chuẩn: nguồn kho/API, giờ VN, phạm vi, cách tính, độ phủ (B54a1)",
     ["tests/test_source_block_b54a1.py"], ""),
    ("Block source chuẩn — tester độc lập: POST /analyze thật qua TestClient, song song, đột biến (B54a1)",
     ["tests/test_source_block_b54a1_integration.py"], ""),
    ("Block source chuẩn — tester độc lập: metric trùng/đồng nghĩa, biên scope 50/100, nhà máy lạ, Anh/Hàn (B54a1)",
     ["tests/test_source_block_b54a1_pha.py"], ""),
    ("Mọi câu trả lời có số đều kèm đúng một khối source, câu không số không có source (B54)",
     ["tests/test_b54_source_guarantee.py"], ""),
    ("Điểm chung cuối /analyze vòng 2 B54: nhánh except build_blocks và mở rộng nhiều phần vẫn có đúng một khối source, idempotent",
     ["tests/test_b54_finalize.py"], ""),
    ("B54 vòng 3: hỏi lại có số vẫn [text, clarify] 0 source, vá kiem lúc chạy không đổi blocks",
     ["tests/test_b54_vong3.py"], ""),
    ("Che bí mật trong response /analyze + bản lưu DB, bỏ data_source/URL nội bộ (B54s)",
     ["tests/test_scrub_b54s.py"], ""),
    ("Che bí mật — tester độc lập: nhánh lỗi 500/503/504/502, dữ liệu lồng sâu, /export cùng luật /history, link ký tự đặc biệt (B54s)",
     ["tests/test_b54s_tester.py"], ""),
    ("Che bí mật — tester độc lập vòng 2: DSN/ADMIN/API key khác, request_id khớp log, 4xx, userId/user_id, khoá ngắn (B54s)",
     ["tests/test_b54s_tester2.py"], ""),
    ("Che bí mật — tester độc lập vòng 3: mẫu DSN (@ trong mật khẩu/user, asyncpg, redis), _safe_rid, traceback chuỗi lỗi, 422 /history, đột biến (B54s)",
     ["tests/test_b54s_tester3.py"], ""),
    ("Che mật khẩu DSN theo giá trị — tester B54s2: nhóm ký tự @#?/: email unicode, lỗi asyncpg/SQLAlchemy/redis thật, đột biến bản chép (B54s2)",
     ["tests/test_b54s2_tester.py"], ""),
    ("Lỗi phân tích DSN của thư viện (asyncpg kho, SQLAlchemy import, redis, meter) chỉ còn tên loại, không mảnh mật khẩu (B54s2)",
     ["tests/test_dsn_parse_b54s2.py"], ""),
    ("Che mật khẩu DSN — tester B54s2 vòng 2: asyncpg DSN hỏng kiểu mới, lỗi nối chỉ tên loại / lỗi SQL sau nối giữ thông điệp, SQLAlchemy import, gộp thử B09d4/B58, đột biến (B54s2)",
     ["tests/test_b54s2_tester2.py"], ""),
    ("OEE theo ngày quét (B08d)", ["tests/test_oee_scan_date.py"], ""),
    ("B66: đếm số serial của một máy trong khung giờ theo kết quả sản xuất (biên [từ,đến), +7h, DISTINCT/MANUAL, hỏi lại)", ["tests/test_b66_dem_serial.py"], ""),
    ("KHOAN-LIET-KE-SERIAL-SUA-V1: liet_ke serial chi tiet sau dem_serial detail=true (DISTINCT gio dau, sap gio VN, cot whitelist, tran 1000, /analyze)", ["tests/test_liet_ke_serial.py"], ""),
    ("KHOAN-LIET-KE-SERIAL-P2-SUA-V1: dem_serial detail hien thi (schema detail, nhan 6 cot x 3 ngon ngu, cau tk_bi_cat, co truncated_detail, ngay khung)", ["tests/test_dem_serial_detail_hien_thi.py"], ""),
    ("KHOAN-BO-FIND-DEM-SERIAL-SUA-V1: dem_serial bo find — cua so tu args/khung phieu qua doi_moc, khong khung thi hoi lai (20 ca)", ["tests/test_bo_find_dem_serial.py"], ""),
    ("B66 tester S3: đếm serial — biên, định tuyến không nuốt câu khác, 3 ngôn ngữ (1072 ca)", ["tests/test_b66_tester.py"], ""),
    ("B66-noi: câu đếm serial vào được nhánh dem_serial qua /analyze, cổng chưa-có-công-cụ + B70a không chặn (32 ca)", ["tests/test_b66_noi.py"], ""),
    ("B66-noi tester S1T: dương tính giả, đầu-cuối biến thể, MES lỗi, tương tác ca B70a (53 ca)", ["tests/test_b66_noi_tester.py"], ""),
    ("B66-noi-b: dem_serial đọc khung giờ between…and / ngày d/m trần (hỏi lại, không đoán) + mẫu ko serial không máy (34 ca)", ["tests/test_b66_noi_b.py"], ""),
    ("B66-noi-b tester: cổng khung giờ nhận mọi khung của bộ đọc chung (giữa X và Y), đối chứng không chặn nhầm (60 ca)", ["tests/test_b66_noi_b_tester.py"], ""),
    ("RULEONLY-V2 (B66): mien chan khung gio chi khi phieu noi cong cu phuc vu la dem_serial, khong theo luat doc cau (E320 (1))", ["tests/test_ruleonly_dem_serial.py"], ""),
    ("MUSE-C18 (B66): dem serial — ngoai khung khong tinh bo_dong, gio chat, nhan chuan, cuc tri nam", ["tests/test_b66_dem_muse.py"], ""),
    ("MUSE-C18 tester (B66): ca pha dem serial", ["tests/test_b66_dem_muse_tester.py"], ""),
    ("MUSE-C18 v2 tester S1: gio/khung/nhan dem serial (76 ca)", ["tests/test_c18v2_tester.py"], ""),
    ("MUSE-C25 tester: cat danh sach dai nhieu line (_cau_hoi, ghi_chu_khong_dong)", ["tests/test_c25_tester.py"], ""),
    ("MUSE-C25 v2 tester: 3 loi vong 1 + ca pha theo lop", ["tests/test_c25v2_tester.py"], ""),
    ("MUSE-C15 (B65-7b) nhieu_line: test_b65_7b_nhieu_line_muse", ["tests/test_b65_7b_nhieu_line_muse.py"], ""),
    ("B65-7b phần nối (P1) nhiều line: test_b65_7b_noi", ["tests/test_b65_7b_noi.py"], ""),
    ("B65-7c: bản sao danh mục line, dòng ngoài danh mục, nhãn loại vi/en/ko: test_b65_7c", ["tests/test_b65_7c.py"], ""),
    ("B65-7c P3: notice time_defaulted theo cờ, ZWSP sau từ loại, cắt danh sách hỏi lại: test_b65_7c3", ["tests/test_b65_7c3.py"], ""),
    ("B65-7c P3 tester S1: lop ky tu vo hinh (Cf/Zs) sau tu loai: test_b65_7c3_tester", ["tests/test_b65_7c3_tester.py"], ""),
    ("B65-7b phần nối (P1) tester S1T: test_b65_7b_tester", ["tests/test_b65_7b_tester.py"], ""),
    ("MUSE-C15 (B65-7b) nhieu_line: test_muse_c15_tester", ["tests/test_muse_c15_tester.py"], ""),
    ("MUSE-C15 (B65-7b) nhieu_line: test_muse_c15_v2_tester", ["tests/test_muse_c15_v2_tester.py"], ""),
    ("MUSE-C15 (B65-7b) nhieu_line: test_muse_c15_v3_tester", ["tests/test_muse_c15_v3_tester.py"], ""),
    ("MUSE-C17/C12 moc_noi_tai._ngay (giờ có ':', thập phân 3/6, múi chặt): test_moc_ngay_muse", ["tests/test_moc_ngay_muse.py"], ""),
    ("MUSE-C17/C12 moc_noi_tai._ngay (giờ có ':', thập phân 3/6, múi chặt): test_muse_c17_tester", ["tests/test_muse_c17_tester.py"], ""),
    ("MUSE-C17/C12 moc_noi_tai._ngay (giờ có ':', thập phân 3/6, múi chặt): test_muse_c17_v2_tester", ["tests/test_muse_c17_v2_tester.py"], ""),
    ("MUSE-C17/C12 moc_noi_tai._ngay (giờ có ':', thập phân 3/6, múi chặt): test_muse_c12_tester", ["tests/test_muse_c12_tester.py"], ""),
    ("MUSE-C17/C12 moc_noi_tai._ngay (giờ có ':', thập phân 3/6, múi chặt): test_muse_c12_v2_tester", ["tests/test_muse_c12_v2_tester.py"], ""),
    ("Dừng máy / dừng line đường API loại đoạn âm / > 24 giờ / không đọc được như kho (B09d3b): biên 0/86400, hai scope tách, OA, ghi chú vi/en theo nhà máy, cache, đột biến",
     ["tests/test_oee_loss_valid_b09d3b.py"], ""),
    ("Dừng máy / dừng line B09d3b — tester vòng 1: list/dict lossTime qua _load/execute, nhà máy lạ, bảng hoàn toàn rỗng, chuỗi VN \"95,5\", trùng dòng không khử trùng",
     ["tests/test_oee_loss_valid_b09d3b_tester1.py"], ""),
    ("OEE: ca, body MES lạ, thiếu lượt quét, lỗi ghép (B08e1)", ["tests/test_oee_b08e.py"], ""),
    ("OEE B08e1: ca phá của tester", ["tests/test_oee_b08e1_pha.py"], ""),
    ("OEE B08e1: ca phá _fetch_all vòng 2", ["tests/test_oee_b08e1_pha2.py"], ""),
    ("OEE B08e1: ca phá vòng 3 (vỏ trang qua execute, body lạ mới)", ["tests/test_oee_b08e1_pha3.py"], ""),
    ("E312 planner OEE budget: plan field (not raw wording) picks 180/90, env wins", ["tests/test_e312_planner_oee_budget.py"], ""),
    ("MUSE-C20 tester: phan_trang + _fetch_all theo lớp", ["tests/test_muse_c20_tester.py"], ""),
    ("MUSE-C20 (B08e4): phan_trang — totalPages/MES_MAX_PAGES lạ không văng, trang đầy không rõ tổng ghi chú", ["tests/test_phan_trang_muse.py"], ""),
    ("MUSE-C21: wh/supply _fetch qua phan_trang (Muse)", ["tests/test_phan_trang_kho_muse.py"], ""),
    ("MUSE-C21 tester S3: _fetch wh/supply theo lớp + so gốc", ["tests/test_muse_c21_tester.py"], ""),
    ("B72: trang giữa rỗng/vỏ khi biết totalPages → cắt + ghi chú (oee/wh/supply)", ["tests/test_b72_trang_giua.py"], ""),
    ("B72 tester S1t: phá trang giữa rỗng/vỏ ma trận 3 service + không lùi 960 bộ + lỗi HTTP", ["tests/test_b72_tester.py"], ""),
    ("B72b: nhớ totalPages lớn nhất → trang giữa vỏ không có totalPages vẫn cắt + ghi chú (3 service)", ["tests/test_b72b_nho_tong.py"], ""),
    ("B72b tester: 3 service × vị trí × 14 kiểu vỏ × chuỗi totalPages, trang cuối rỗng thật không cắt, cache OEE, 330 bộ trang hợp lệ y hệt gốc 05d7e8a",
     ["tests/test_b72b_tester.py"], ""),
    ("MUSE-C22: views_service số/ngày/vỏ qua luật chung (Muse)", ["tests/test_views_so_muse.py"], ""),
    ("MUSE-C23 tester (S3) — tỷ lệ NG chung trên cùng tập dòng đủ: ví dụ đề, so hàm cũ 400 bộ, rác/NaN/inf/âm/bool/chuỗi, tổng tràn, 100k dòng, đột biến a–d",
     ["tests/test_c23_tester.py"], ""),
    ("MUSE-C23 vòng 2 (S1): lớp số bịa — tràn SL lô/NG, inf/NaN trộn dòng tốt, SL lô 0, 1e-300, chuỗi VN/EN", ["tests/test_c23v2_tester.py"], ""),
    ("MUSE-C22 tester S3: phá số/ngày/vỏ/nhãn + so gốc 4 view", ["tests/test_muse_c22_tester.py"], ""),
    ("MUSE-C13: chi_ra_top mã/tên an toàn (Muse)", ["tests/test_chi_ra_top_ten_muse.py"], ""),
    ("MUSE-C13 tester S3: so gốc 3000 + oracle 1800", ["tests/test_muse_c13_tester.py"], ""),
    ("MUSE-C9: phep_tinh bỏ khoá kỹ thuật thô khỏi nhãn/cách tính (Muse)", ["tests/test_phep_tinh_khoa_muse.py"], ""),
    ("MUSE-C9 v3 tester S3: so gốc 900 đầu vào, khoá thô", ["tests/test_muse_c9_v3_tester.py"], ""),
    ("OEE B53c: MES 5xx/599 -> mất kết nối, OP > 100% giữ số + ghi chú", ["tests/test_oee_b53c.py"], ""),
    ("OEE B53c: tester doc lap (factory la, bien 499/500, so lon, ranh nam, dims trung, w=0+loss am)", ["tests/test_oee_b53c_qa.py"], ""),
    ("B65-1: chỉ số chung — một bảng qua chi_so/enrich/chi_ra_top/_view_oee/ontology cùng số, gộp Σ/Σ, "
     "B53c2 (so trên số tròn, OEE > 100 do loss âm), H40 hiệu suất = OP, grep gác phép chia ngoài chi_so",
     ["tests/test_chi_so_chung.py"], ""),
    ("B65-1: bản nhận định chung — trạng thái bất thường > kỳ mở > không ngưỡng > đạt, xếp hạng ≥ 2 line, "
     "≤ 1500 ký tự; 5 đường (generate_analysis/answer_about_result/chi_ra_top/cau_du_phong/generate_insights) "
     "cùng số; 0 DEFAULT_KPI_TARGETS",
     ["tests/test_nhan_dinh_chung.py"], ""),
    # <1 s, chi stdlib; tester so ban cu 8a61f62 (git show vao mkdtemp)
    ("MUSE-C4 — tu_nhan_dinh chịu được bản nhận định thiếu khoá / sai kiểu; 4 hàm chết đã xoá",
     ["tests/test_metrics_insights_muse.py"], ""),
    ("MUSE-C4 tester — so cũ/mới tu_nhan_dinh + ca phá",
     ["tests/test_metrics_insights_muse_tester.py"], ""),
    ("B65-3b: sổ chỉ số một nguồn (danh_gia.yaml chi_so) — chiều tốt H47–H50, vượt 100 = đạt + ghi chú, tồn kho "
     "không chấm, kỳ mở có ngưỡng 'đến giờ có N line dưới X' (ca 7383), sổ lỗi → không chấm, heatmap theo sổ, "
     "grep gác 0 danh sách chỉ số cứng",
     ["tests/test_so_chi_so_chung.py"], ""),
    ("B65-3b tester: 'vẫn tính là đạt' chỉ khi có ngưỡng và đạt (kỳ mở / không ngưỡng chỉ nêu vượt), heatmap giữ "
     "chiều thấp-tốt cho mọi khoá regex cũ defect|loss|lỗi|dừng (lossMinutes, lossCount, defectCount, cột tiếng Việt)",
     ["tests/test_b65_3b_tester.py"], ""),
    ("B65-1 lượt 3: '95,5' = 95.5 (synthesis/_sap_theo, chuỗi EN không đổi), ví dụ OEE = OA x OP x OQ, xếp hạng "
     "sau enrich, tháng trống chỉ nêu riêng khi limit/order_by, checker ty_le_gop + chuỗi H437",
     ["tests/test_b65_1_luot3.py"], ""),
    ("B65-1 vòng sửa: một luật đọc chuỗi số ('1,000' = 1000 ở mọi đường), OA/OQ từ số âm vẫn hiện + ghi chú + "
     "'bất thường', tháng trống không vào xếp hạng",
     ["tests/test_b65_1_vong_sua.py"], ""),
    ("Tên cột chuẩn", ["tests/test_columns.py"], ""),
    # <1 s: kiem tinh requirements.txt — SQLAlchemy ghim 2.0 + greenlet (image 2.1.1 khong khoi dong)
    ("requirements: SQLAlchemy 2.0 + greenlet (B10c)", ["tests/test_requirements_pin.py"], ""),
    ("Đối chiếu lời gốc (schema)", ["tests/test_reconcile.py"], ""),
    # ~5 s, POST /analyze qua TestClient (Groq / planner / Redis gia; khong Groq / MES that)
    ("B65-4 — định tuyến chung: bộ chọn quyết thì regex không đè (3 tin 13/10), chọn None giống 12273de (lưới "
     "~900 ca), E2 thu hẹp, [GopY] chỉ log, grep gác regex cũ chỉ ở dự phòng",
     ["tests/test_dinh_tuyen_chung.py"], ""),
    ("E525 — du phong bo nhanh: khong phieu -> llm_busy, co phieu -> theo phieu, cau bait khong phieu van llm_busy", ["tests/test_du_phong_bo_nhanh.py"], ""),
    ("B65-4 tester — token MES theo tuyến, góp ý phiên mới, câu cực đoan × selector lỗi, E1, đột biến",
     ["tests/test_b65_4_tester.py"], ""),
    # ~10 s, POST /analyze qua TestClient (Groq / planner / Redis / DB gia)
    ("B65-2 lượt 1 — tầng 7 kiểm số CHỈ GHI LOG: số đúng không cờ / số bịa có cờ (+ đột biến), đầu vào rác, "
     "[KiemSo] che token + câu hỏi ≤ 80, ~29 đường /analyze chat_text giống từng byte khi tắt, /history bỏ kiem_so",
     ["tests/test_kiem_so_chung.py"], ""),
    # ~3 s, khong TestClient
    ("B65-2 lượt 2 — một bộ đọc số (\"95,5\" = 95.5) cho _num / _chart_num / columns / chi_ra_top, offline không "
     "chọn dòng điền 0, \"efficiency\" → performance_rate (H40 a), kiem_so_tong_hop trên log giả",
     ["tests/test_b65_2_luot2.py"], ""),
    # ~15 s: tester B65-2 (129 ca) — tang 7 khong doi payload, so bia / so dung, bo doc so cu vs moi
    ("B65-2 tester — tầng 7 không đổi payload/HTTP với payload rác, số bịa bị bắt, số đúng không cờ, đột biến",
     ["tests/test_b65_2_tester.py"], ""),
    # ~3 s: vong sua sau tester
    ("B65-2 vòng sửa — offline giữ tháng 0 thật (1 cột số / chỉ số lỗi), ngày tên tháng tiếng Anh không cờ, "
     "ban_ghi 2000 dòng nhanh",
     ["tests/test_b65_2_vong_sua.py"], ""),
    # ~10 s: 35 so eval 9869 tai dung tu eval_*.json 5b54a8c + snapshots (thieu file -> bo qua phan C/D)
    ("B65-2b L1 — tầng 7 bớt báo nhầm: đếm/tổng theo nhãn (không hiệu/tỉ lệ, không khớp %), 'HH giờ MM phút', "
     "'≈ số tròn' chỉ khớp tổng, ChiRaTop + synthesis ghi nguồn; 35 số eval 9869 + đột biến; chạy lại 5b54a8c",
     ["tests/test_b65_2b_l1.py"], ""),
    ("B65-2b L1 tester — số bịa lọt tập đếm/tổng theo nhãn, che giờ không nuốt số thật, ghi_nguon không hợp thức hoá số LLM",
     ["tests/test_b65_2b_l1_tester.py"], ""),
    ("B65-2b L1b tester — siết '≈ số tròn': sai số min(nửa đơn vị, 5 %), 1 chữ số có nghĩa, cụm xấp xỉ ngay trước số, 약/정도",
     ["tests/test_b65_2b_l1b_tester.py"], ""),
    ("B65-2b L2 — cờ KIEM_SO_CHAN tắt = payload y hệt; bật: câu LLM có số lạ viết lại 1 lượt → câu mẫu nhận định "
     "(0 số lạ) / câu cố định; câu tất định chỉ log; Groq lỗi/hết giờ/rỗng; vi/en/ko; đột biến",
     ["tests/test_b65_2b_l2.py"], ""),
    ("B65-2b L2 tester — câu đúng không bị thay, câu sai bị thay, câu mẫu không nhãn nội bộ / đúng ngôn ngữ, ContextVar song song, cờ tắt byte-y-hệt nhiều nhánh, lịch sử",
     ["tests/test_b65_2b_l2_tester.py"], ""),
    # ~230 s (113 tai cao, 77% han 300 s): tester5 B65-2b L2 — pha cau mau (ten la, nhan dinh hong, fuzz, dau-cuoi), 0 Groq / MES
    ("B65-2b L2 tester5 — câu mẫu bị phá: tên lạ, nhận định hỏng, fuzz, đầu–cuối",
     ["tests/test_b65_2b_l2_tester2.py"], ""),
    # ~3 s: chan_so lam sach ten trong cau mau, doc KIEM_SO_CHAN_TIMEOUT an toan (MUSE-C7)
    ("MUSE-C7 — chan_so: tên từ dữ liệu an toàn trong câu mẫu, đọc env KIEM_SO_CHAN_TIMEOUT an toàn",
     ["tests/test_chan_so_ten_muse.py"], ""),
    # ~80 s: tester MUSE-C7 (577 ca) — _sach_ten / _doc_timeout bi pha
    ("MUSE-C7 tester — ca phá _sach_ten / _doc_timeout, so với bản chan_so cũ (git → mktemp)",
     ["tests/test_chan_so_muse_tester.py"], ""),
    ("B65-2c — lịch sử chat không giữ câu LLM có số lạ sau khi chặn: chỉ history/ra_soat/context_manager/models "
     "đọc bảng messages; 3 đường (dữ liệu/chat/about_result) mọi tin assistant = câu đã chặn; lượt 2 không mang số sai "
     "vào prompt; ≥2 tin assistant; record_exchange hỏng → thử lại; cờ tắt giống 9acd455; đột biến",
     ["tests/test_b65_2c.py"], ""),
    ("B65-2c tester — ca phá history.record_exchange / _thay_cau_da_chan với kho DB giả (0 DB thật / Groq)",
     ["tests/test_b65_2c_tester.py"], ""),
    ("B65-4c — about_result chỉ khi bảng cũ đủ (chiều / chỉ số / nhà máy / kỳ), tách chiều = truy vấn lại, "
     "'bảng vừa rồi' + bảng đủ -> bảng cũ",
     ["tests/test_b65_4c.py"], ""),
    ("E4-phieu — E4 theo phieu (GS E509/E510): phieu du truong khop bang -> about_result, "
     "thieu truong / khac nha may / ky / chieu -> truy van lai, bang ky mo cu >10 phut khong lap",
     ["tests/test_e4_phieu.py"], ""),
    ("K4-E4 inherited scope - E4 does not flip when period and factory match the table only by "
     "inheritance (the _inherited mark); a stated scope still flips, a differing stated scope "
     "still returns period_differs / factory_differs",
     ["tests/test_k4_e4_inherited_scope.py"], ""),
    ("E5-phieu — E5 theo phieu (GS E509/E510): phieu chat neu nha may / ky / chi so / chieu khac bang cu "
     "-> du phong (planner), thieu truong / chi kho / khong bang -> giu chat, khong doc cau hoi",
     ["tests/test_e5_phieu.py"], ""),
    # ~1 s, ham thuan (khong TestClient)
    ("B65-3 lượt 1 — phép tính bằng mã (Σtử/Σmẫu, không cộng %, bảng cắt, ca biên) + lịch ca TMS (UTC/VN, "
     "ca qua đêm, nghỉ, OVERTIME, process cuối) + dự báo chỉ TMS có chữ 'dự báo', đột biến",
     ["tests/test_phep_tinh_chung.py"], ""),
    # ~15 s, ham thuan + POST /analyze qua TestClient (Groq / planner / Redis / lich ca gia)
    ("B65-3 lượt 2–3 — spec phép tính ở bộ chọn, QA/phân tích chỉ chép KẾT QUẢ PHÉP TÍNH (bỏ 'TÍNH TOÁN'), "
     "dự báo cuối ca TMS trên đường about_result + data, B53b2rv cờ cắt trước bảng / entity None",
     ["tests/test_phep_tinh_noi.py"], ""),
    # ~3 s, bo cua tester B65-3: ReDoS/rac doan_loai, gio khong mui gio, ky dong + "cuoi ca hom qua", Groq ban
    ("B65-3 tester — doan_loai rac/ReDoS, dự báo chỉ kỳ đang chạy TMS, kỳ đóng im lặng, đường data/QA",
     ["tests/test_b65_3_tester.py"], ""),
    # <1 s, chi stdlib; tester so ban cu 8a61f62 (git show vao mkdtemp)
    ("MUSE-C3 — nhãn hiển thị trong câu lý do phep_tinh, bi_phu_dinh mặc định True khi lỗi",
     ["tests/test_phep_tinh_nhan_muse.py"], ""),
    ("MUSE-C3 tester — so cũ/mới phep_tinh trên đầu vào ngẫu nhiên + ca phá",
     ["tests/test_phep_tinh_nhan_muse_tester.py"], ""),
    ("MUSE-C3 tester vòng 2 — ca phá nhãn hiển thị phep_tinh",
     ["tests/test_phep_tinh_nhan_muse_tester2.py"], ""),
    # ~10 s, ham thuan + POST /analyze gia (0 Groq / MES)
    ("B65-3e — 'giảm bao nhiêu?' trên bảng theo kỳ = kỳ sau − kỳ trước do mã tính (H03.2: −43 833, 93 986 → 50 153), "
     "% → điểm %, 'so với kế hoạch' giữ phép cũ, phủ định; 'dự báo cuối ca hôm nay' qua luật ngoài phạm vi",
     ["tests/test_b65_3e.py"], ""),
    # <1 s: B65-3d L3b — dong kho oee_range doi ten cot -> ten chuan chi_so, so kho == API, thieu/rac -> None, dot bien
    ("B65-3d L3b — cột kho (line_loss_minutes/out_qty/defect_qty_manual) đổi tên chuẩn qua chi_so.gop, số kho = số API",
     ["tests/test_b65_3d_l3b.py"], ""),
    ("B65-3d L3b tester — 400 ca kho == API == tay, đột biến (anh xạ cột, None→0, operating = work − loss)",
     ["tests/test_b65_3d_l3b_tester.py"], ""),
    # ~5 s: "dang chay hom qua" giu ky, token MES khi about_result roi xuong planner, du phong bang cu co nhan dinh
    ("B65-4b lượt 1 — 'đang' không là kỳ thứ hai, _thieu_token() hai chỗ gọi, dự phòng Groq bận có bản nhận định",
     ["tests/test_b65_4b.py"], ""),
    # ~40 s: ~310 cau eval/user_style x 4 kieu LLM viet lai, so bo gac dong bang a2bc113 voi ban doc span
    ("B65-4b lượt 2 — bảng so bộ gác thời gian cũ (regex a2bc113) / mới (span time_expressions)",
     ["tests/test_b65_4b_bang.py"], ""),
    # ~10 s, POST /analyze qua TestClient (Groq / planner / Redis / DB gia)
    ("B65-4d — H1859: E5 chat + đổi nhà máy/kỳ -> dự phòng, E4 'lỗi gì' -> lỗi theo symptom giữ nhà máy/kỳ, "
     "nhãn gop_y theo lớp, 1 câu người dùng = 1 dòng messages, tầng 6 prompt + nhãn cột, kiem_ky_thuat",
     ["tests/test_b65_4d.py"], ""),
    ("KHOAN-CHAT-NHAMAY-V1 — chat factory names from LIVE_MAP via user_facing_factories(live_factories()): no internal codes in the prompt, empty env still lists live factories, third live factory appears",
     ["tests/test_chat_factory_names.py"], ""),
    # ~1 s, ham thuan + ket noi kho gia (0 DB): ten may tu danh muc, may khong so = so 1, nha may tu factory_registry
    ("B65-7 lượt 1 — thuc_the: nhà máy / máy một cửa (viết liền/tách, máy anh em -> hỏi lại, khác nhà máy -> gợi ý)",
     ["tests/test_b65_7_thuc_the.py"], ""),
    ("B65-7 lượt 1 tester — số lượng/thời gian sau tên máy không là số máy, DELETED cùng tên, ca phá",
     ["tests/test_b65_7_tester.py"], ""),
    # ~10 s, ham thuan + danh muc gia + POST /analyze gia (0 Groq / MES / DB): hoi thoai 1861, 1860
    ("B65-7 lượt 2 — mã gõ kiểm trong danh mục từng loại (1861 model không thành line), trùng loại / nhà máy khác "
     "-> hỏi lại, máy + công cụ không lọc máy -> chưa hỗ trợ, câu rỗng nêu bộ lọc, nhà máy qua một cửa thuc_the",
     ["tests/test_b65_7_luot2.py"], ""),
    ("B65-7 lượt 2 tester — mã gõ hoa/thường/vi-en-ko, từ thường không là mã, kho tắt giữ hành vi cũ",
     ["tests/test_b65_7_luot2_tester.py"], ""),
    # ~3 s, ham thuan + danh muc gia + _token_ok gia (0 Groq / MES / DB): luat chu SP 16/10 ma o nha may khac
    ("B65-7 lượt 2b — mã/máy chỉ có ở nhà máy khác: gợi ý chỉ khi token có quyền ở đó, không quyền không nạp danh "
     "mục / không nêu tên; kỳ 'Q3-2026' không là mã; mã gõ cách khoảng ghép đúng một mã",
     ["tests/test_b65_7_luot2b.py"], ""),
    # ~5 s, ham thuan + danh muc gia (0 Groq / MES / DB): P0 Muse ve ten goi
    ("B65-7 lượt 4 — ≥2 mã đã kiểm nối bằng hoặc/so với/vs/과 không giữ một mã; có từ loại mà tên gọi không đúng "
     "loại thì không đặt khoá; tên gọi trần trùng tên máy (fusing DJVN1) hỏi lại",
     ["tests/test_b65_7_luot4.py"], ""),
    ("B65-7 lượt 4 tester — hỏi lại không thừa, ranh từ/NBSP/ZWSP, quyền nhà máy, opts value=mã, ghi chú H74 đứng đầu",
     ["tests/test_b65_7_luot4_tester.py"], ""),
    ("B65-7 lượt 4 vòng 2 — có từ loại mà tên gọi khác loại thì hỏi lại (không lọc im lặng), notice time_defaulted "
     "không nuốt ghi chú H74, trạm = công đoạn",
     ["tests/test_b65_7_luot4_v2.py"], ""),
    # ~5 s, ham thuan + POST /analyze gia: "giam bao nhieu?" sau so sanh ky (H03.2, eval deploy 55b96f7)
    ("B65-4e — hỏi mức chênh giữa hai kỳ: bảng cũ không có đúng hai kỳ / chỉ số mơ hồ (có cột kế hoạch) -> "
     "truy vấn lại theo kỳ; bảng hai kỳ rõ chỉ số -> tính từ bảng",
     ["tests/test_b65_4e.py"], ""),
    # ~60 s, ham thuan + POST /analyze gia (0 Groq / MES): cau co tu chi ky khong doc duoc khong lay ky cu cua phien
    ("B69 — câu có từ chỉ kỳ bộ đọc không ra mốc ('hqua', 'tuần trc', '어제'...) -> hỏi kỳ, không gọi MES/bảng "
     "với kỳ cũ; câu không từ thời gian vẫn kế thừa kỳ; đổi nhà máy giữ kỳ",
     ["tests/test_b69_ke_thua_ky.py"], ""),
    ("B69 v2", ["tests/test_b69_v2.py"], ""),
    ("B69 tester", ["tests/test_b69_tester.py"], ""),
    # ~60 s, ham thuan + POST /analyze gia (0 Groq / MES): cau neu ca chua loc duoc theo khung ca (H59)
    ("B70a — câu nêu ca ('ca đêm', 'night shift', '야간', 'theo ca' mà công cụ không chia ca) -> hỏi lại có "
     "hướng dẫn, không trả số cả ngày; câu không nêu ca giữ nguyên định tuyến",
     ["tests/test_b70a_ca.py"], ""),
    ("4.5 G1 — shift frame resolution from the registered calendar (workday 06:00->06:00, "
     "night shift crossing midnight, no calendar -> no frame, factory is part of the key)",
     ["tests/test_45_shift_frame.py"], ""),
    ("4.5 G2 - warehouse shift-calendar read by (factory, line_id, date) + [start, end) frame filter",
     ["tests/test_45_g2_shift_calendar.py"], ""),
    ("4.5 G3 — specific shift question wired to its calendar frame (resolved frame rewrites "
     "the query plan, unresolved keeps the B70a block with a specific note, non-shift "
     "questions never touch the calendar loader)",
     ["tests/test_45_g3_shift_gate.py"], ""),
    ("KHOAN-410A — how-to question with no knowledge source yet: fixed sentence vi/en/ko "
     "and answer_kind chua_co_tri_thuc when the flag is on, base chat when off; the other "
     "8 turn kinds unchanged; ra_soat groups the kind (flag-gated, 0 Groq / MES)",
     ["tests/test_410a_knowledge_gap.py"], ""),
    ("MUSE-45-ACC — 4.5 independent acceptance: section-1 invariants in vi/en/ko "
     "(specific-shift frame only, no_calendar never whole-day, H69 night of yesterday "
     "workday, factory key FAC01/DJVN1, trace not blocked, comparisons not exempt)",
     ["tests/test_45_acceptance.py"], ""),
    ("4.5 lead merge — the app gate loader bridges to the G2 async warehouse reader "
     "(name, ISO date -> date, line code -> line_id via dim_org, async -> sync)",
     ["tests/test_45_lead_merge.py"], ""),
    ("4.5 round 5 — reading assignment to the nearest started shift (owner law 31/10: "
     "look back at most one day, invalid segments still build a shift, counting frame "
     "[shift start, next shift start))",
     ["tests/test_45_v5_shift_assignment.py"], ""),
    # run_all chi chay FILE DAU cua moi bo (cac file sau thanh doi so bi bo qua) -> tester tach bo rieng
    ("B70a tester vòng 1 — thêm ca phá: ngưỡng/dự báo có tên ca/rewriter/khung giờ/từ vựng", ["tests/test_b70a_tester.py"], ""),
    ("B70a tester vòng 2 — truy vết 'ca nào' không bị chặn, khung giờ một đầu đơn vị, reconcile giữ shift",
     ["tests/test_b70a_tester2.py"], ""),
    ("B70a tester vòng 3 — so sánh ngụy trang không bị cho qua như truy vết, khung giờ dương/âm tính giả, ReDoS 30k",
     ["tests/test_b70a_tester3.py"], ""),
    ("B65-8c — khung giờ còn sót ('between 7 and 9 am', 'from 7 to 9 yesterday', 'T7-9h', '7.10-9.10 hôm qua', ～ toàn khổ, "
     "시에서) -> hỏi lại; khoảng ngày/số lượng không bị chặn nhầm", ["tests/test_b65_8c.py"], ""),
    ("B65-8c tester — khung giờ dương/âm tính giả, between 7:00 and 9:00, ReDoS 50k (t[:m.start()] O(n²))",
     ["tests/test_b65_8c_tester.py"], ""),
    # ~2 s, ham thuan + git show ban goc 1dae49b (0 Groq / MES): "N don vi qua <x>" giu True nhu goc
    ("B69b (MUSE-C14) — 'Last_Week'/'hum_wa'/'hum wa' là từ chỉ kỳ, 'line_A3'/'wafer' không; "
     "khác bản gốc 1dae49b chỉ ở câu có '_'/'wa'/dấu câu CJK",
     ["tests/test_b69_c14_muse.py"], ""),
    ("B69b (MUSE-C14) tester v1", ["tests/test_b69_c14_tester.py"], ""),
    ("B69b (MUSE-C14) tester v3", ["tests/test_b69_c14_v3_tester.py"], ""),
    ("Tải backup Drive", ["tests/test_drive_fetch.py"], ""),
    ("Câu hỏi khảo sát Khaosat/cau-hoi.yaml (B44)", ["tests/test_khaosat_yaml.py"], ""),
    # ~1 s: node --test logic.js + kiem tinh ma nguon; co Frontend/dist-khaosat thi kiem ca ban build (khong chay npm)
    ("Giao diện khảo sát Frontend/src/khaosat (B46)", ["tests/test_khaosat_ui.py"], ""),
    # ~1 s: node --test feedback.js + kiem tinh App/MessageBubble/i18n (khong chay npm, khong mang)
    ("Nút 👍/👎 FE chat Sun (B59)", ["tests/test_fe_feedback.py"], ""),
    # ~10 s: tester B59 vong 1 — unicode la (RTL/ZWSP/surrogate le), request_id trung cuc bo, gui 2 lan
    # nhanh, phien cu/sender hoa, vote kieu la, bien gioi 500/501 ky tu ket hop + 5 dot bien (mkdtemp)
    ("Nút 👍/👎 FE chat Sun — thử phá vòng 1 (B59)", ["tests/test_b59_tester.py"], ""),
    # ~15 s: container Postgres tam (khong publish cong, noi IP bridge) + API khao sat qua TestClient
    ("API khảo sát Khaosat/api.py (B45)", ["tests/test_khaosat_api.py"], "docker"),
    # ~15 s: tester B45 — SQLi, unicode/NUL/surrogate, body lon, vong dong, doi top3 (container tam rieng)
    ("API khảo sát — thử phá (B45)", ["tests/test_khaosat_api_pha.py"], "docker"),
    # ~15 s: phieu up/down POST /feedback + /admin/api/feedback + feedback trong lich su (Postgres tam, khong cong)
    ("Phiếu đánh giá câu trả lời /feedback (B56a)", ["tests/test_feedback.py"], "docker"),
    # ~20 s: tester B56a — so huu (hoa/thuong, NFD, SQLi), do qua thoi gian, body lon, admin tham so bien,
    # create_all tren schema cu, nginx co /feedback (Postgres tam rieng, khong cong)
    ("Phiếu đánh giá /feedback — thử phá (B56a)", ["tests/test_feedback_pha.py"], "docker"),
    # ~15 s: tester B56a vong 2 — nginx tam (sun-frontend, --add-host backend:127.0.0.1, khong cong): nginx -t, 413 >16k;
    # kep ngay/offset bien, cau hoi theo dung user (Postgres tam rieng)
    ("Phiếu đánh giá /feedback — thử phá vòng 2 (B56a)", ["tests/test_feedback_pha2.py"], "docker"),
    # ~15 s: ho so ca nhan tu khai — cum "chuyen toi", cau khai bao, /profile, quyen khong mo rong,
    # 4 dot bien (Postgres tam rieng, khong cong)
    ("Hồ sơ cá nhân tự khai chuyền/model/nhà máy, 'chuyền tôi' (B55a)", ["tests/test_ca_nhan.py"], "docker"),
    # ~5 s: KHOAN-DA-NHA-MAY-TOI V1 — profile factory wins over session factory on the
    # ticket path when the question says "my factory" (no Docker: fake profile/selector/MES)
    ("Nhà máy hồ sơ thắng nhà máy phiên khi hỏi 'nhà máy tôi' (KHOAN-DA-NHA-MAY-TOI V1)",
     ["tests/test_m2_my_factory_ticket.py"], ""),
    # <1 s: tester B55a — alias nha may TMS/DJVN vs .env.docker thuc, tieng Han/Nhat, bien nam khai bao,
    # factory NUL/rat dai, user_id rong (Python thuan, khong docker)
    ("B55a tester — alias nha may vs .env.docker, tieng Han/Nhat, bien nam, user_id rong",
     ["tests/test_b55a_tester1.py"], ""),
    # <1 s: job ra soat hang ngay — tung luat, uu tien, tran quota, LLM gia hong / ma la / 429, che du lieu ca nhan,
    # khoa, don_dep khong dong ra_soat/ (Python thuan, mkdtemp)
    ("Job rà soát hằng ngày — luật, LLM giả, che dữ liệu cá nhân (B56b)", ["tests/test_ra_soat.py"], ""),
    # ~15 s: ra_soat tren Postgres tam (init_db, khong cong): SQL noi request_id + user_id, READ ONLY, dem tung nhom
    ("Job rà soát hằng ngày — Postgres tạm (B56b)", ["tests/test_ra_soat_db.py"], "docker"),
    # ~3 s: tester B56b — thu pha che du lieu ca nhan (email/SDT/ten/emoji/chuoi dai), ranh gioi 15 s / 3 / 30 phut,
    # phien xen ke, nhieu nhom, du lieu cu empty, khoa song song / mo coi, ngay VN 31/12 (Python thuan, mkdtemp)
    ("Job rà soát hằng ngày — thử phá (B56b)", ["tests/test_ra_soat_pha.py"], ""),
    # <1 s: bang tinh PHAM_VI, gop viec, tran 10 / ngay, che, CSV hoi BOM 10 cot (Python thuan, LLM gia, mkdtemp)
    ("Job rà soát — phân loại phạm vi + sinh việc (B56c)", ["tests/test_ra_soat_phan_loai.py"], ""),
    ("Job rà soát — phân loại phạm vi, thử phá (B56c)", ["tests/test_ra_soat_phan_loai_pha.py"], ""),
    ("Job rà soát — phân loại phạm vi, thử phá vòng 2 (B56c)", ["tests/test_ra_soat_phan_loai_pha2.py"], ""),
    # ~15 s: kiem tinh compose/Dockerfile/.dockerignore, giao dien mount sau API, log bo query (uvicorn that tren
    # 127.0.0.1), quan_tri tren Postgres tam (khong publish cong)
    ("Triển khai khảo sát sun_khaosat (B47)", ["tests/test_khaosat_trien_khai.py"], "docker"),
    # <1 s: tester B47 — che SDT dinh chu co dau tach, BoQueryLog args la, dist la, quan_tri doi so la
    ("Triển khai khảo sát — thử phá (B47)", ["tests/test_khaosat_trien_khai_pha.py"], ""),
    # ~1 s: bao cao vong tu /xuat.json tren du lieu gia 30 nguoi (khong DB, khong mang), che ten, xep hang
    ("Báo cáo vòng khảo sát Khaosat/bao_cao.py (B48)", ["tests/test_khaosat_xuat.py"], ""),
    ("Nạp mes_raw", ["tests/test_load_raw.py"], "docker"),
    ("Khóa nạp mes_raw", ["tests/test_load_raw_lock.py"], "docker"),
    # <1 s: DON1610 — DW_KEEP=2, kiem cho trong truoc pg_restore (disk_usage gia), chon container sun_test_* bo lai, quet docker rm -v
    ("Giữ 2 bản raw, chỗ trống trước nạp, dọn container tạm (DON1610)", ["tests/test_don1610.py"], ""),
    ("Keep one raw copy after a passing night (GS E397/E400)", ["tests/test_keep_newest_only.py"], ""),
    ("DW_KEEP default 1, drop old copy only after new loads (GS E641)", ["tests/test_dw_keep1.py"], ""),
    # ~3 phut: container tam, pg_dump -Fc trong container, nap/pha/nap lai nhieu lan
    ("Dữ liệu máy t_equipment_raw_data → sun_core eq (B30c)", ["tests/test_load_eq.py"], "docker"),
    # Tester B30c: thu pha (file cat, interface_date rac, "1,5", thang 0 dong, swap bi chan / SIGKILL, hai lan nap)
    ("Dữ liệu máy eq — thử phá (B30c)", ["tests/test_load_eq_pha.py"], "docker"),
    ("Dựng mes_core", ["tests/test_build_core.py"], "nang"),
    ("Dựng mes_core — --check/khóa/hết giờ", ["tests/test_build_core_khoa.py"], "nang"),
    ("Build mes_core - user-action key check, fast, no DB (UA-KEYS-TMS)", ["tests/test_build_core_ua_keys_nhanh.py"], ""),
    ("Dựng mes_core — ca hỏng", ["tests/test_build_core_hong.py"], "nang"),
    ("Dựng mes_core — fact hỏng", ["tests/test_build_core_fact_hong.py"], "nang"),
    ("Dựng mes_core — fact hỏng (lỗi/ca/bộ lọc)", ["tests/test_build_core_fact_hong_ij.py"], "nang"),
    ("Dựng mes_core — dừng máy hỏng", ["tests/test_build_core_fact_hong_k.py"], "nang"),
    ("Dựng mes_core — lịch/kiểm hỏng", ["tests/test_build_core_fact_hong_lm.py"], "nang"),
    ("Tồn cuối kỳ — ca hỏng", ["tests/test_build_core_stock_hong.py"], "nang"),
    ("Nhập/xuất kho — ca hỏng", ["tests/test_build_core_move_hong.py"], "nang"),
    ("Nhập/xuất kho — ca hỏng (DJVN/B03e2b)", ["tests/test_build_core_move_hong_djvn.py"], "nang"),
    ("Nhập/xuất kho — kiểm thử độc lập", ["tests/test_build_core_move_kiemthu.py"], "docker"),
    # ~2 phut: nhap SX RETURN tu t_stock_movement_adjustment_history (B04k)
    ("Nhập/xuất kho — nhập SX RETURN (B04k)", ["tests/test_build_core_move_rt.py"], "docker"),
    ("Nhập/xuất kho — nhập SX RETURN, kiểm thử độc lập (B04k)", ["tests/test_b04k_kiemthu.py"], "docker"),
    ("Nhập/xuất kho — RETURN âm đầu triển khai / sau mốc 2024-09-01, kiểm thử độc lập (B04n)", ["tests/test_b04n_kiemthu.py"], "docker"),
    # ~1.5 phut: cau dem RT cua --check o co TMS (2 trieu nhan, 513k lich su) < 30 s, so khong doi (JD0710)
    ("Nhập/xuất kho — câu đếm RT của --check nhanh ở cỡ TMS, số không đổi (JD0710)",
     ["tests/test_build_core_move_rt_nhanh.py"], "docker"),
    # ~1 phut: JD0710 tester vong 1 — lemma FILTER NULL, bang trong/dung moc/nha may la/qty=0/toan DELETED,
    # do thoi gian OEE B08b / kg a33f7f4 / GI thieu ngay (:4316) o co TMS
    ("Nhập/xuất kho — JD0710 tester: ca biên + đo giờ các câu còn lại ở cỡ TMS",
     ["tests/test_jd0710_tester.py"], "docker"),
    ("Kiểm khớp API — K17 so mọi phiếu D019001, nhãn vượt nhập GR+RT, kiểm thử độc lập (B04l)", ["tests/test_b04l_kiemthu.py"], "docker"),
    ("Tồn theo nhãn — ca hỏng", ["tests/test_build_core_onhand_hong.py"], "nang"),
    ("Tồn theo nhãn — ca hỏng (cột/o12)", ["tests/test_build_core_onhand_hong_cot.py"], "nang"),
    ("Tồn theo nhãn — ca hỏng (đột biến/DJVN)", ["tests/test_build_core_onhand_hong_dot.py"], "nang"),
    ("Tồn theo nhãn — kiểm thử độc lập", ["tests/test_build_core_onhand_kiemthu.py"], "docker"),
    ("Mốc go-live DJVN — ca hỏng", ["tests/test_build_core_golive_hong.py"], "docker"),
    ("Mốc go-live DJVN — kiểm thử độc lập", ["tests/test_build_core_golive_kiemthu.py"], "docker"),
    ("Lượt quét chỉ i_reflect='Y' như API (B08e2)", ["tests/test_build_core_reflect.py"], "docker"),
    ("Lượt quét i_reflect — kiểm thử độc lập (B08e2)", ["tests/test_build_core_reflect_pha.py"], "docker"),
    ("Kỳ đóng sổ dim_period (B09a)", ["tests/test_build_core_period.py"], "docker"),
    ("B09a — kiểm thử độc lập (ranh giới giờ UTC, loại lạ/NULL, go-live DJVN)", ["tests/test_b09a_tester.py"], "docker"),
    ("Biến động tồn kho theo kỳ fact_stock_period (B09c2a) — mã D026, kỳ đầu, gap, đột biến",
     ["tests/test_build_core_stock_period.py"], "docker"),
    ("B09c2a — kiểm thử độc lập (2 mã sống / mã lạ / hoa-thường / kỳ đầu qua năm 31/12–01/01 / kỳ trùng tháng / sun_reader)",
     ["tests/test_b09c2a_tester.py"], "docker"),
    ("B09c2b2 — kiểm thử độc lập (mã danh mục qua material_id: rỗng/NULL/2 mã sống/hoa-thường/nhà máy khác; line, gia công giữ chuỗi raw; đột biến core_70)",
     ["tests/test_build_core_stock_dm_b09c2b2_tester.py"], "docker"),
    ("B09c2b6 — bỏ biến động của nhãn / đợt in DELETED (kỳ, tồn tại chỗ, kiểm nhập; đột biến core_75/core_90/INSP_FILTER)",
     ["tests/test_build_core_label_deleted_b09c2b6.py"], "docker"),
    ("B09c2b6 — kiểm thử độc lập (nhãn mồ côi, nhà máy khác, i_state lạ, đột biến label_dead)",
     ["tests/test_build_core_label_deleted_b09c2b6_tester.py"], "docker"),
    ("B03z — kiểm thử độc lập", ["tests/test_build_core_b03z_kiemthu.py"], "docker"),
    ("Người trực line × ngày — ca hỏng", ["tests/test_build_core_workforce_hong.py"], "docker"),
    ("Giờ làm line (process cuối) — mẫu số OEE line", ["tests/test_build_core_line_minutes.py"], "docker"),
    ("Giờ làm line — kiểm thử độc lập (cố phá)", ["tests/test_build_core_line_minutes_pha.py"], "docker"),
    ("Bảng gộp theo ngày facts_daily_* (B08)", ["tests/test_build_core_facts_daily.py"], "docker"),
    ("Tử số OP theo tact lệnh (B08b) — tester: tact 1e-9/1e9/-0, tact theo lệnh, kho cũ thiếu cột, đột biến",
     ["tests/test_b08b_tester.py"], "docker"),
    ("Bảng gộp theo ngày (B08) — tester: qua đêm, ranh giới tháng, đột biến, sửa tay", ["tests/test_tester_b08.py"],
     "docker"),
    ("Bảng gộp theo ngày (B08) — tester vòng 2: khoá NULL, làm tròn, dòng trùng, OEE không lịch",
     ["tests/test_tester_b08_v2.py"], "docker"),
    ("Sửa lịch trong kho — khai lặp, mẫu form 11 TMS (B03v3)", ["tests/test_build_core_cal_fix.py"], "docker"),
    ("Sửa lịch trong kho — khung 00:00 DJVN, quét đêm (B03v3)", ["tests/test_build_core_cal_fix_djvn.py"], "docker"),
    ("Sửa lịch trong kho — kiểm thử độc lập (ghép bản khai)", ["tests/test_build_core_cal_fix_pha.py"], "docker"),
    ("Sửa lịch trong kho — kiểm thử độc lập vòng 2 (biên cửa sổ ghép, đột biến)", ["tests/test_build_core_cal_fix_ghep.py"], "docker"),
    ("Sửa lịch trong kho — bản khai bị phần hai phía cùng chọn (B03v4)", ["tests/test_build_core_cal_fix_ghep4.py"],
     "docker"),
    ("Sửa lịch trong kho — kiểm thử độc lập B03v4 vòng 2 (ca mơ hồ bản khai — không sửa)",
     ["tests/test_build_core_cal_fix_ghep4b.py"], "docker"),
    ("Sửa lịch trong kho — kiểm thử độc lập B03v4 vòng 3 (ngưỡng, thứ tự luật, đột biến)",
     ["tests/test_build_core_cal_fix_ghep4c.py"], "docker"),
    ("Khiếu nại chất lượng — ca hỏng", ["tests/test_build_core_claim_hong.py"], "docker"),
    ("Khiếu nại chất lượng — kiểm thử độc lập", ["tests/test_build_core_claim_pha.py"], "docker"),
    ("Số lỗi của lệnh SX = lỗi MANUAL (B31b)", ["tests/test_build_core_po_defect.py"], "docker"),
    ("Lỗi linh kiện theo chuyền của trạm + *_goc (B38c)", ["tests/test_build_core_defect_tram.py"], "docker"),
    ("B38c — kiểm thử độc lập (không trạm mà công đoạn khác chuyền, mã trùng, trạm nhà máy khác)",
     ["tests/test_build_core_defect_tram_pha.py"], "docker"),
    ("B38c vòng 2 — kiểm thử độc lập (điều kiện mới không che lỗi thật, WARNING dòng ghi tại công đoạn)",
     ["tests/test_build_core_defect_tram_pha2.py"], "docker"),
    ("B39b/B38d — kiểm thử độc lập (_KG_PO từng byte, CATALOG_UNIQUE đủ bảng, lặp NULL/hoa thường/DELETED)",
     ["tests/test_build_core_b39b_tester.py"], "docker"),
    ("B40a — kiểm thử độc lập (xuất kho: PO khác nhà máy/DELETED, bán, ranh giới UTC+7, go-live, GR/RT cột mới)",
     ["tests/test_build_core_kg_b40a_tester.py"], "docker"),
    ("B40b — kiểm thử độc lập (cạnh NCC → vật tư: RT không thành cạnh, qc_result lạ/NULL chỉ log, sửa tay cạnh/fact → SAI)",
     ["tests/test_build_core_kg_b40b_tester.py"], "docker"),
    ("B40b — kiểm thử phá (nhà máy/mã QC bẩn, RT, ranh giới UTC+7 ngày kiểm, go-live DJVN)",
     ["tests/test_build_core_kg_b40b_pha.py"], "docker"),
    ("B40c — cạnh khiếu nại (level = source) và bảo trì (chuyền → máy qua bảng nối, level = app_status), độ phủ, "
     "sửa tay cạnh/fact, nối thẳng id máy → SAI",
     ["tests/test_build_core_kg_b40c.py"], "docker"),
    ("B40c — kiểm thử độc lập (as_of thiếu/rỗng, ranh 31/12–01/01, DELETED/HIDDEN, go-live 31/05–01/06, đối tác "
     "nhà máy khác, SQL cũ vs mới md5, máy trùng khoá, bảng khiếu nại rỗng)",
     ["tests/test_build_core_kg_b40c_tester.py"], "docker"),
    ("B40c2 — kiểm thử độc lập (iqc → linh kiện: linh kiện nhà máy khác/DELETED/trùng mã, part NULL không lùi về "
     "vật tư, ranh 31/12–01/01, đột biến coalesce / bỏ điều kiện nhà máy, hồi quy md5 so 0f0ffac)",
     ["tests/test_build_core_kg_b40c2_tester.py"], "docker"),
    ("4.2 fix cross-review — B40c T10 / B40c2 R exclude only the new tree rel phan_loai, old rels still byte-equal",
     ["tests/test_rv_42_FIX.py"], ""),
    ("4.2 fix cross-review round 3 — kg_node/kg_edge on old types and rels, J allows only the MES workforce change, old A asks to regenerate",
     ["tests/test_rv_42_FIX_V3.py"], ""),
    ("B40g — lần kiểm đầu (first_date/action/sorted_qty, kết quả cuối, GR vượt sorted, lệch mốc go-live)",
     ["tests/test_build_core_b40g.py"], "docker"),
    ("B40g — kiểm thử độc lập (qc NULL có action, i_dte_log_i NULL, UTC+7 31/12, moc DJVN, cột mới không đổi số/cạnh)",
     ["tests/test_build_core_b40g_tester.py"], "docker"),
    ("B40g3 — luật lần kiểm đầu 30/09 (first_ng = ng_qty > 0, REJECTED/SAVED + PASS là PASS, tử số có qc_result, "
     "GR vượt sorted theo kế hoạch 50+40 / 91, đột biến first_ng / core_60 về action)",
     ["tests/test_build_core_b40g3.py"], "docker"),
    ("B40g3 — kiểm thử độc lập (ng_qty âm / 0.5 / NULL có action, REJECTED + FAIL/PLANNED/qc NULL, SAVED + PLANNED/FAIL/PASS, "
     "kế hoạch 2 lần kiểm có GR DELETED / lần kiểm DELETED, lô theo nhãn NG)",
     ["tests/test_build_core_b40g3_tester.py"], "docker"),
    ("B40g4 — kết quả cuối lô lần đầu NG: nhóm pass (luật 5, REJECTED/SAVED + PASS, SORTING chưa sorted), khong_dat "
     "(lô theo nhãn FAIL), ng_qty NaN -> first_ng false + log; đột biến first_ng / bỏ <> 'NaN' / bỏ nhánh pass",
     ["tests/test_build_core_b40g4.py"], "docker"),
    ("B40g4 — kiểm thử độc lập (thứ tự CASE SPECIAL/SORTING/RETURN + PASS, nhãn FAIL có cha, nhãn PLANNED / qc NULL, "
     "action lạ, ng_qty ±Infinity / NaN, qty NaN)",
     ["tests/test_build_core_b40g4_tester.py"], "docker"),
    ("B40g5 — ng_qty ±Infinity / NaN -> first_ng false (< 'Infinity' ở core_60 và phép tính lại), hao hụt bỏ lô "
     "qty / sorted_qty không hữu hạn + log không in NaN; đột biến bỏ < 'Infinity' hai phía, bỏ FILTER hữu hạn",
     ["tests/test_build_core_b40g5.py"], "docker"),
    ("B40c3 — mô tả khieu_nai ghi đích theo source; log phiếu trỏ danh mục nhà máy khác (tách mã NULL, số vẫn thành "
     "cạnh); đột biến đếm 0 / gộp NULL / bỏ lọc nhà máy",
     ["tests/test_build_core_kg_b40c3.py"], "docker"),
    ("B36d — cạnh cây tổ chức: last = least(ngày xoá con, ngày xoá cha) (H12=a); con xoá trước cha giữ ngày con; "
     "cha u = i -> chỉ xét con; last < first chỉ đếm; đột biến tính lại bỏ ngày cha / greatest / sửa tay last",
     ["tests/test_build_core_kg_b36d.py"], "docker"),
    ("B36d — kiểm thử độc lập: cha chỉ có ở nhà máy khác, nhiều tầng (chỉ cha trực tiếp), cha u < i / u = i / HIDDEN / "
     "'deleted' thường, xoá cùng ngày, ranh giới năm 31/12–01/01, trạm -> máy; đột biến core bỏ least cha (8 tầng / "
     "từng tầng, bản chép mkdtemp) và tính lại bỏ cha / u >= i",
     ["tests/test_b36d_tester.py"], "docker"),
    ("B40c3 + B40g5 — kiểm thử độc lập (Infinity/NaN trên numeric và double, mã nhà máy chữ thường / dấu cách / "
     "rỗng, iqc linh kiện khác nhà máy + NCC cùng nhà máy, market partner_factory_code NULL, sorted âm / qty NULL)",
     ["tests/test_build_core_b40c3_b40g5_tester.py"], "docker"),
    ("B40d1 — cạnh ncc_dat_mua (NCC -> vật tư theo ngày đặt, PO mua raw): tính tay, go-live DJVN, đếm ngày hẹn về; "
     "đột biến bỏ DELETED / sai chiều / bỏ mã nhà máy NCC / n_rows + 1 / tính lại bỏ DELETED",
     ["tests/test_build_core_kg_b40d1.py"], "docker"),
    ("B40d1 — kiểm thử độc lập (đơn HIDDEN, dòng/đơn DELETED chéo, NCC/vật tư lạ, mã nhà máy chữ thường, đơn nhà máy khác, ngày đặt rác/NULL/dấu cách, 31/12–01/01, ranh go-live DJVN, gộp n_rows, partner/đơn lặp, rel cũ không đổi khi thêm n7)",
     ["tests/test_build_core_kg_b40d1_tester.py"], "docker"),
    ("B40e — kiểm thử độc lập (walk_sql lọc ngày biên 31/12, mốc NULL, hiệu lực còn, stop_types nút đầu, injection)",
     ["tests/test_build_sun_core_b40e_tester.py"], "docker"),
    ("B38e — kiểm thử độc lập (uom chết/sống lặp, ví dụ fl NULL đủ trường)",
     ["tests/test_build_core_b38e_tester.py"], "docker"),
    ("B31b — kiểm thử độc lập (đột biến DELETED/serial+model, check_api trừ lỗi sau chụp)", ["tests/test_tester_b31b.py"], "docker"),
    ("B31b vòng 2 — kiểm thử độc lập (po_factory_code NULL/chữ thường, đột biến core_30/core_35/_LATE)", ["tests/test_tester_b31b_v2.py"], "docker"),
    ("B03o2/B05c — kiểm thử độc lập (SĐT Hàn, URL, khoảng trắng)", ["tests/test_tester_b03o2.py"], "docker"),
    ("Role chỉ đọc sun_reader", ["tests/test_dw_reader.py"], "docker"),
    ("Role chỉ đọc sun_reader — lách quyền", ["tests/test_dw_reader_lach.py"], "docker"),
    # ~25 s: asyncpg gia (ky dong/mo, fallback, che mat khau) + container tam chay that 2 cau SQL bang sun_reader qua TCP
    ("Backend đọc kho: tồn chốt kỳ INVENTORY đã đóng (B10a)", ["tests/test_dw_reader_backend.py"], "docker"),
    # vai giay, Python thuan (asyncpg/MES gia): tester B10a — mat khau chua '@', loc line+NCC, ky thieu gio
    ("Backend đọc kho — kiểm thử phá (B10a)", ["tests/test_dw_reader_pha.py"], ""),
    ("Backend đọc kho — kiểm thử phá vòng 2 (che DSN, so đường API cũ)", ["tests/test_dw_reader_pha2.py"], ""),
    # vai giay, Python thuan (MES/asyncpg gia): B10b2 — chi doc kho khi MES xac nhan token dung nha may
    ("Backend đọc kho — kiểm token MES trước khi đọc (401/403/601, lỗi mạng, cache 10 phút có trần) (B10b2)",
     ["tests/test_dw_reader_token.py"], ""),
    ("Backend đọc kho — kiểm token MES, kiểm thử phá (so _common/_url cũ, token lạ, MES chậm) (B10b2)",
     ["tests/test_dw_reader_token_pha.py"], ""),
    ("Backend đọc kho — kiểm token MES song song, kiểm thử phá vòng 2 (huỷ giữa chừng, 30 request, asyncpg thật) (B10b2)",
     ["tests/test_dw_reader_token_pha2.py"], "docker"),
    # ~25 s, Python thuan (MES/asyncpg gia): B10b3 — 200-rong khong mo kho, tran 4 ket noi, close treo, loi la
    ("Backend đọc kho — 200 rỗng không mở kho, trần 4 kết nối, close treo → terminate, lỗi lạ → API (B10b3)",
     ["tests/test_dw_reader_b10b3.py"], ""),
    ("Backend đọc kho — B10b3 kiểm thử độc lập (huỷ sát acquire, hết giờ khi chờ lượt, close+terminate cùng lỗi)",
     ["tests/test_dw_reader_b10b3_kiemthu.py"], ""),
    ("KG index trong dw_reader + tra danh mục luật 6 (MUSE-43-G2, kho/MES giả)",
     ["tests/test_kg_index_reader.py"], ""),
    ("Bộ đọc kho nguồn (ii) raw_serials (MUSE-44-G2, kho giả)",
     ["tests/test_44_g2_raw_serials.py"], ""),
    # Round 7 (group 6): each suite registers exactly ONE file (test_run_all case 17/5d);
    # the rv files of round 1 are separate suites now, no case is dropped.
    ("MUSE-44-G2 rv L2 — raw_serials cross-review round 2 (fake warehouse)",
     ["tests/test_rv_44_G2_L2.py"], ""),
    ("MUSE-44-G2 rv L2 v3 — raw_serials cross-review round 3 (fake warehouse)",
     ["tests/test_rv_44_G2_L2_V3.py"], ""),
    # vai giay, Python thuan (MES/kho gia): B10d — kho la ban sao PRODUCTION, chi routing key prod doc kho
    ("Backend đọc kho — chỉ mã production (TMS/DJVN/*_PROD) đọc kho bằng mã gốc; mã test/cloud đi API (B10d)",
     ["tests/test_dw_reader_b10d.py"], ""),
    ("Backend đọc kho — B10d kiểm thử độc lập (khoảng trắng, mã lạ, thiếu URL production, cache bí danh)",
     ["tests/test_dw_reader_b10d_kiemthu.py"], ""),
    ("Backend đọc kho — B10d vòng 2 kiểm thử (base rỗng/lạ, khoá viết thường, env đổi lúc chạy, base trỏ MES test)",
     ["tests/test_dw_reader_b10d_kiemthu2.py"], ""),
    # ~10 s, Python thuan (asyncpg gia, dot bien tren ban sao mkdtemp): B10s1 — cong SQL tu do tra_kho
    ("Cổng tra_kho (B10s1): SQL tự do chỉ đọc core.* — 30 câu độc/hợp lệ, lớp đầu vào, lọc nhà máy $1, LIMIT 200, "
     "readonly, 5 đột biến", ["tests/test_tra_kho_guard.py"], ""),
    # <1 s, Python thuan, khong DB: B10s1 sun-tester — them ca OPERATOR(), alias/CTE ten "core", CTE thu 2
    # ghi, FOR UPDATE long, homoglyph Cyrillic, ::money (ca nao cung phai van bi tu choi hoac van loc $1)
    ("Cổng tra_kho (B10s1) — sun-tester: OPERATOR(), alias/CTE tên 'core', CTE thứ 2 ghi, FOR lồng, "
     "homoglyph Cyrillic, ::money", ["tests/test_b10s1_tester1.py"], ""),
    # ~2 s, Python thuan (LLM/kho/Redis gia, dot bien tren ban sao mkdtemp): B10s2a — LLM viet SQL tra_kho
    ("tra_kho LLM (B10s2a): 15 câu LLM giả, sửa 1 lần, bảng ngoài yaml, luật MANUAL/scope/unit, nhà máy trước LLM, "
     "COUNT bảng gộp, luật bảng danh sách trắng (vế AND ngoài cùng), cấm JOIN fact / bí danh trùng cột, cache theo "
     "nhà máy, SUM ảnh chụp / khác đơn vị / FILTER (B10s2b1), 22 đột biến", ["tests/test_tra_kho_llm.py"], ""),
    # <1 s, Python thuan: B10s2a sun-tester — 21 cau SQL qua kiem_cau_llm v1 nhung cong sai so (<>, OR, NOT,
    # alias trung cot, COUNT(cot), JOIN dim_org) phai bi tu choi
    ("tra_kho LLM (B10s2a) — sun-tester: <>, OR, NOT is_valid, alias trùng cột, COUNT(cột), JOIN dim_org",
     ["tests/test_tra_kho_llm_tester.py"], ""),
    # <1 s, Python thuan: B10s2a sun-tester vong 2 — 67 cau thu vuot danh sach trang (ngoac long, dao ve, HAVING,
    # FILTER, E-string, comment long nhau...) + 4 ca ho TON KHO cong nhieu thang (nhom C, HONG cho den khi sua)
    ("tra_kho LLM (B10s2a) — sun-tester vòng 2: vượt danh sách trắng, tồn kho cộng nhiều tháng",
     ["tests/test_tra_kho_llm_tester2.py"], ""),
    # <1 s, Python thuan: B10s2a sun-tester vong 3 — 51 ca vuot luat month bat buoc va _kiem_ham_gop
    ("tra_kho LLM (B10s2a) — sun-tester vòng 3: month bắt buộc (dạng, IN, BETWEEN, LIKE, HAVING...), SUM/AVG DISTINCT, SUM bảng gộp",
     ["tests/test_tra_kho_llm_tester3.py"], ""),
    # ~5 s, Python thuan + POST /analyze qua TestClient (MES/Groq/kho gia): B10s2b1 — tra_kho vao chat sau co
    # TRA_KHO_CHAT (mac dinh tat), thu tu nha may -> production -> kho -> token truoc LLM, 10 dot bien
    ("tra_kho vào chat (B10s2b1): cờ TRA_KHO_CHAT tắt = y hệt trước, TMS→FAC01 / DJVN→DJVN1, hỏi lại khi thiếu/lạ "
     "nhà máy, routing test / kho tắt / không token / token bị từ chối → câu cố định và 0 lần LLM viết SQL, "
     "0 dòng / >200 dòng / giai_thich lẫn số; B10s2b2a: kỳ mở/vắt mốc/lịch kho lỗi → đường cũ, thiếu kỳ → hỏi lại, "
     "literal SQL vượt tháng đóng bị chặn, template tra_kho ẩn khi cờ tắt, surrogate lẻ /analyze không 500; "
     "19 đột biến", ["tests/test_tra_kho_chat.py"], ""),
    ("tra_kho vào chat — sun-tester: 3 lỗ B10s2a2 (SUM(a+a) ảnh chụp, SUM(qty+rows), FILTER) biến thể, token/nhà máy "
     "rỗng/None/hỏng/surrogate/Hàn/lạ → 0 lần sinh_va_chay, cờ tắt = tool ẩn", ["tests/test_tra_kho_chat_tester.py"], ""),
    ("tra_kho kỳ (B10s2b2a) — sun-tester: SQL OR/<>/NOT/truy vấn con/UNION lọt tháng mở (kiem_ky), cache SQL, kỳ mở/vắt tháng/giao năm, "
     "lịch kho lỗi, thiếu kỳ, token trước lịch kho, surrogate, template ẩn", ["tests/test_tra_kho_ky_tester.py"], ""),
    ("tra_kho kỳ (B10s2b2a v2) — sun-tester vòng 2: kiem_ky cấu trúc (HAVING/CTE/JOIN/IN/BETWEEN/toàn khổ/chú thích/alias)", ["tests/test_tra_kho_ky_tester2.py"], ""),
    ("tra_kho khớp kỳ (B64-3): mốc SQL khớp from/to kế hoạch — lệch ngày/năm/thiếu đầu/chồng/date_trunc lẻ/EXTRACT/"
     "IN thiếu-hở/CTE hở → chặn; sửa 1 lần rồi ky_lech hỏi lại kỳ; prompt có kỳ; cache theo kỳ; bảng tháng kỳ lẻ ghi chú",
     ["tests/test_tra_kho_khop_ky.py"], ""),
    ("tra_kho khớp kỳ (B64-3) — sun-tester: ép hai chiều (chặn nhầm SQL đúng / lọt SQL lệch), ranh giới 31/12-01/01, CTE hở, UNION nhánh hẹp, ReDoS, thiếu kỳ → 0 LLM", ["tests/test_b64_3_tester.py"], ""),
    # vai giay, POST /analyze qua TestClient (MES/Groq/kho gia): B10s2b2b — ky mo chon lai cong cu API mot lan
    ("tra_kho kỳ mở → số MES API (B10s2b2b): tháng này/hôm nay/tuần này/vắt mốc × TMS/DJVN chọn lại 1 lần với "
     "tra_kho ẩn → bảng API + ghi chú, 0 số kho; chọn lại ra tra_kho/chat/None/lỗi, lần 2 lỗi → đường cũ, không lần 3; "
     "ContextVar không rò (song song), cache select không trả tra_kho khi ẩn, han_thang bắt buộc + prompt lọc kỳ",
     ["tests/test_tra_kho_ky_mo_api.py"], ""),
    ("tra_kho kỳ mở → API (B10s2b2b) — sun-tester: ContextVar song song/huỷ/ngoại lệ, khoá cache không đổi khi không ẩn, "
     "log không lộ token, ghi chú không rò sang request sau, ranh giới 31/12–01/01, tên tool biến thể, cờ nhiều dạng",
     ["tests/test_tra_kho_ky_mo_api_tester.py"], ""),
    # vai giay, POST /analyze qua TestClient (select/MES/kho gia): B10s2b2g — luot quet khi bo chon tra chat / None
    ("Lượt quét khi bộ chọn trả chat/None/hỏng (B10s2b2g + R5A): không kỳ → hỏi kỳ; phiếu bộ chọn đứng nguyên, "
     "không khối nào đè sang tra_kho (cờ bật/tắt, kỳ trong câu/ngữ cảnh, nhà máy nêu trong câu); bộ chọn tự chọn "
     "tra_kho thì kho vẫn chạy; 'máy quét hỏng'/'quét mã lỗi' không khớp; kế hoạch data/about_result giữ nguyên; "
     "thiếu nhà máy hỏi trước", ["tests/test_b10s2b2g_luot_quet.py"], ""),
    ("Lượt quét (B10s2b2g) — sun-tester: không khớp 'quét' khác nghĩa, NFD/kiểu lạ không ném, kế hoạch hỏng, sản lượng/chào "
     "không bị đè, nhà máy lạ, ngữ cảnh kỳ hỏng, ranh giới 31/12–01/01, cờ tắt không còn câu cố định kho (R5A)",
     ["tests/test_b10s2b2g_tester.py"], ""),
    ("Lượt quét (B10s2b2g v4) — tester4: lỗi hoa/NFD/ranh giới 31/12–01/01, lượt quét theo PO, kế hoạch hỏng, nhà máy lạ",
     ["tests/test_b10s2b2g_tester4.py"], ""),
    # R5A: khoi de chu de chi kho sau bo chon da bo — phieu chat/None/hong khong con bi de sang tra_kho
    ("E138-R5A chủ đề chỉ kho: phiếu chat/None/hỏng cho câu chỉ-kho tổng hợp không bị code đè sang tra_kho "
     "(cờ bật/tắt, kỳ trong câu/ngữ cảnh); bộ chọn tự chọn tra_kho thì kho vẫn chạy; đột biến khôi phục khối → đỏ",
     ["tests/test_e138r5a_chi_kho.py"], ""),
    # R5B: truy vet lay ma tu args.ma cua phieu (khong regex cau); top/sap xep tu khung.sap_xep + args.top
    ("E138-R5B truy vết / top: mã từ phiếu (adapter ma/ten/chieu, validate giữ, thiếu mã hỏi lại kể cả khi câu có chuỗi giống mã); "
     "order_by từ khung.sap_xep + chi_so khung, text mâu thuẫn không đổi; pha trả lời chi_ra_top cũng từ khung phiếu (V2); grep nguồn không còn truy_vet_plan / _top_order_by(plan, user_input) / nhan_dien(user_input), 35 ca",
     ["tests/test_e138r5b_truy_vet_top.py"], ""),
    # <1 s, Python thuan: B10s2b2d — bo cham eval lop T cham duong tra_kho (intent.source + decision.entity)
    ("Bộ chấm lớp T (B10s2b2d): tra_kho co/khong/tu_choi + ky_mo_api chấm từ intent.source + decision.entity, "
     "T11 không còn đạt nhờ chữ 'production', _raw giữ intent, câu T01–T03/T09–T11 không bị priority_entity kéo",
     ["tests/test_b10s2b2d_cham_T.py"], ""),
    # <1 s, Python thuan: B10s2b2d sun-tester — pha bo cham lop T bang phan hoi gia + moc thoi gian yaml
    ("Bộ chấm lớp T (B10s2b2d) — sun-tester: intent thiếu/null/nguồn khác không đạt nhầm, tu_choi kèm dòng, "
     "chữ tra_kho chỉ trong text, ky_mo_api lẫn dòng kho, --rescore _raw cũ không intent, mốc kỳ T01–T14",
     ["tests/test_b10s2b2d_tester.py"], ""),
    # <1 s, Python thuan: B10s2b2e — desc san_luong/tra_kho tach "luot quet" khoi "san luong", co nhieu dang
    ("Mô tả công cụ (B10s2b2e): san_luong = sản phẩm, không đếm lượt quét; tra_kho nhận lượt quét kỳ đóng; "
     "cờ TRA_KHO_CHAT tắt/bật nhiều dạng, 17 tên/entity không đổi",
     ["tests/test_b10s2b2e_mo_ta.py"], ""),
    ("Tester B10s2b2e: _validate kind lạ/hỏng, tra_kho tắt/bật, ngày đảo/ngày không tồn tại, desc ASCII, tên không trùng",
     ["tests/test_b10s2b2e_tester.py"], ""),
    # vai giay, POST /analyze qua TestClient (MES/Groq/kho/DB gia): B10f — duong schema mang mesToken vao kho
    ("Backend đọc kho — đường schema (tool_selector) mang mesToken: TMS đọc kho, FAC01/không token đi API (B10f)",
     ["tests/test_dw_reader_b10f.py"], ""),
    # vai giay, POST /analyze + 6 ham adapter (MES/Groq/kho gia): B09e1 — ghi chu khoang ngay, origin kho, 0 luot MES
    ("Backend đọc kho — 6 đường kho: ghi chú khoảng ngày + ngày bản sao, block source origin=kho, 0 lượt MES khi "
     "cache token ấm (B09e1)",
     ["tests/test_b09e_kho_nguon.py"], ""),
    # vai giay, Python thuan (MES/kho gia): B09e1 tester1 — ranh cache token 600s, khoang vat nam, DJVN loi 0 dong,
    # dot bien doc lap (vo hieu mark_note)
    ("Backend đọc kho — B09e1 tester1: ranh TOKEN_CHECK_S=600s, khoảng vắt năm 12/2025-1/2026, DJVN lỗi 0 dòng "
     "(B57), đột biến độc lập (vô hiệu mark_note)",
     ["tests/test_b09e1_tester1_bien.py"], ""),
    # vai giay, Python thuan (asyncpg/MES gia): B09c2b1 — nhap/xuat/ton ky dong doc fact_stock_period, con lai API
    ("Backend đọc kho — nhập/xuất/tồn kỳ INVENTORY đã đóng (fact_stock_period, đổi kiểu, lỗi → DwUnavailable) (B09c2b1)",
     ["tests/test_dw_reader_b09c2.py"], ""),
    ("Nhập/xuất/tồn kỳ X: kỳ đóng + token → kho, kỳ mở/không token/MES TEST/kho lỗi → API, gap ẩn/hiện (B09c2b1)",
     ["tests/test_supply_inout.py"], ""),
    ("Kho: ô số rác/NaN/chuỗi VN-EN không văng bảng, ô thiếu = 0, cộng dồn bỏ dòng None, y hệt gốc 306567b (B71b)",
     ["tests/test_b71b_so_kho.py"], ""),
    ("Kho: tester B71b — giá trị lạ × 7 trường × 3 hàm _norm_*, tử/mẫu cùng tập dòng, nhánh API/kho nhất quán, y hệt gốc (B71b-s1t)",
     ["tests/test_b71b_tester.py"], ""),
    ("Kho: B89 tên đối tác partner_name trên bảng nhập/xuất (Laguna MUSE-B89L)",
     ["tests/test_b89_ten_doi_tac_muse.py"], ""),
    ("Kho: tester B89 — tên kiểu lạ/strip/vi-ko, nhiều tên cùng mã, không cột khi không gom partner, 600 bộ so bản 727b16a",
     ["tests/test_b89l_tester.py"], ""),
    ("B62x — auth_plan.token_tu_plan / khoa_token một cửa cho 8 adapter, auth/token kiểu lạ không văng, token hỏng vẫn TokenHong",
     ["tests/test_auth_plan_muse.py"], ""),
    ("B62x tester (C28 S2) — 8 adapter × auth lạ, token hợp lệ + khoá cache oee y hệt bản 81c166c",
     ["tests/test_c28_tester.py"], ""),
    # ~1 phut, tester S1t (e74261e): 888 ca, cache oee khong khoa "-" cho token hong, dem_serial TokenHong, 7 dot bien
    ("B62x tester (S1t e74261e) — token hỏng không chạm cache khoá \"-\", khoá từ token đã chuẩn hoá, dem_serial "
     "TokenHong, 401/403 không thử token khác",
     ["tests/test_b62x_tester.py"], ""),
    # ~1-2 phut, tester 2 (BAI 41 SUA eced9f4): ~22 900 ca, 3 cache ghi am, 8 dot bien
    ("B62x tester 2 (BÀI 41 SỬA) — 28 dạng token hỏng × 7 cửa × 4 hướng: TokenHong, 0 lần chạm cache (oee/gateway/"
     "_token_cache), không khoá \"-\"; hai token tốt không chung cache",
     ["tests/test_b62x_tester2.py"], ""),
    # BAI 45 (B62y): ma tran dang token x 13 cua, tro tu Han mot nguon, NEN tu dem dai, tai hien 16eff9e, 17 dot bien
    ("B62y (BÀI 45) — một luật token người hỏi mọi cửa (mép Unicode, Bearer lặp, nhiều khoá), trợ từ Hàn một nguồn "
     "ở 3 nơi, cạnh từ so sánh qua chuỗi từ đệm dài",
     ["tests/test_b62y.py"], ""),
    # BAI 45 (B62y) tester S1t: oracle viet tay x 16 cua (ca ApiDataAdapter san luong/loi), log/payload khong lo token,
    # ontology tam (ban chep) -> 3 noi tro tu doi theo, NEN tu dem dai + do thoi gian (TUAN_TU), 16 dot bien
    ("B62y tester (BÀI 45) — oracle luật token × 16 cửa (kể cả sản lượng/lỗi), hỏng → TokenHong 0 MES 0 cache, không lộ "
     "token trong log; trợ từ Hàn theo ontology tạm ở 3 nơi; từ đệm dài tuyến tính; 16 đột biến",
     ["tests/test_b62y_tester.py"], ""),
    # ~1-2 phut, BAI 45 SUA (b996acd) tester 2: 8 duong ra MES trong ApiDataAdapter (GET/POST/POST base/PO action/
    # phan trang/ghep line/kho loi/kho PO) + 4 nhanh adapter x 279 dang auth, token dich vu bien, quet tinh, 14 dot bien
    ("B62y tester 2 (BÀI 45 SỬA) — mọi đường ra MES của cửa sản lượng/lỗi (GET/POST/phân trang/ghép line/kho) "
     "cùng một luật token người hỏi, hỏng → TokenHong 0 MES; không còn chỗ tự đọc mes_token/token; 14 đột biến",
     ["tests/test_b62y_tester2.py"], ""),
    ("Kho: B89 sửa — tên đối tác từ englishName/nationalName (MES thật không có name), nhãn cột partner",
     ["tests/test_b89_s1fix.py"], ""),
    ("Nhập/xuất/tồn kỳ X — ca phá B09c2b1 (gating token/routing test, regex, gap, số âm, làm tròn, DwUnavailable)",
     ["tests/test_b09c2b1_pha.py"], ""),
    ("Nhập/xuất/tồn — ca phá độc lập B09c2b3 (nxt đứng riêng, ontology trên câu eval, trùng mã, Infinity, NFC, auth)",
     ["tests/test_b09c2b3_pha.py"], ""),
    # vai giay, Python thuan (MES/kho gia): B09d1 — loi thanh pham thang lich da dong doc facts_daily_defect
    ("Lỗi thành phẩm tháng lịch đã đóng từ kho (facts_daily_defect, MANUAL); tháng mở/không token/MES TEST/kho lỗi → API (B09d1)",
     ["tests/test_dw_month_b09d1.py"], ""),
    ("Lỗi thành phẩm tháng lịch — ca phá độc lập B09d1 (ranh năm, giờ UTC/VN, from/to có giờ, phạm vi, tên triệu chứng RUNNING)",
     ["tests/test_dw_month_b09d1_tester.py"], "docker"),
    # vai giay, Python thuan (MES/kho gia): B57 — nha may chua khai bao loi thanh pham (kho 0 dong) -> ghi chu
    ("Lỗi thành phẩm rỗng/0 + kho 0 dòng product (DJVN) → ghi chú 'chưa khai báo'; TMS/kho lỗi/qty lạ → không (B57)",
     ["tests/test_defect_note_b57.py"], ""),
    ("Ghi chú chưa khai báo lỗi TP — ca phá độc lập B57 (dispatch wh/supply/views, gather, qty lạ, kho lỗi/huỷ, _run thật cổng đóng)",
     ["tests/test_defect_note_b57_tester.py"], ""),
    ("Lệnh SX tháng lịch đã đóng đọc facts_daily_po + một lời gọi _read_dw (B09d2, B09d1a)",
     ["tests/test_dw_month_b09d2.py"], ""),
    # vai giay, Python thuan (kho gia): moc phu NGAY trong thang da dong (GS E536/E537)
    ("Mốc phủ ngày trong tháng đã đóng: kho thiếu ngày cuối tháng → API, đủ ngày → kho (GS E536/E537)",
     ["tests/test_dw_day_coverage.py"], ""),
    ("Lệnh SX tháng lịch — ca phá độc lập B09d2 (ranh năm, giờ +07:00, phạm vi kiểu lạ, kho NaN/Infinity, nhóm lạ)",
     ["tests/test_dw_month_b09d2_tester.py"], ""),
    ("Lệnh SX tháng lịch — vòng sửa 1 B09d2: phạm vi falsy vẫn gửi MES → API, câu cần tact → API, kho thiếu tháng → API",
     ["tests/test_dw_month_b09d2_sua1.py"], ""),
    ("Lỗi thành phẩm tháng lịch — vòng sửa 1 B09d2: phạm vi falsy → API, kho thiếu tháng → API (B09d1)",
     ["tests/test_dw_month_b09d1_sua1.py"], ""),
    ("Lệnh SX tháng lịch — tester vòng 2 B09d2: câu tact qua planner thật (raw_query/takt/tiếng Hàn) → API, phạm vi NBSP/BOM, độ phủ ranh tháng",
     ["tests/test_dw_month_b09d2_tester2.py"], ""),
    ("Lỗi thành phẩm tháng lịch — tester vòng 2 B09d2: phạm vi NBSP/BOM, độ phủ vắt năm thiếu tháng giữa (B09d1 không lùi)",
     ["tests/test_dw_month_b09d1_tester2.py"], ""),
    ("Lệnh SX tháng lịch — vòng sửa 2 B09d2: cổng tact quét raw_query (Việt/Anh/Hàn qua planner thật), contact không khớp, đột biến bỏ raw_query",
     ["tests/test_dw_month_b09d2_sua2.py"], ""),
    ("Lệnh SX tháng lịch — tester vòng 3 B09d2: phá cổng tact (TACT/takt-time/tact_time/택트, contact/intact/tactic, NBSP/ZWSP, raw_query không phải chuỗi, filters CONTACT)",
     ["tests/test_dw_month_b09d2_tester3.py"], ""),
    ("group_by chuỗi một chiều B09d2c: 5 template lệnh SX ra dòng gộp ('month' = ['month']) cả API lẫn kho, /process-defect giữ nguyên",
     ["tests/test_planner_gb_chuoi_b09d2c.py"], ""),
    ("group_by chuỗi B09d2c — tester vòng 1: nhân chứng planner cũ 7652d91 (mọi template khác giữ y hệt, 5 template lệnh SX đổi), ranh 31/12–01/01, chuỗi Hàn/Anh/dấu phẩy thừa, pareto/limit, số âm",
     ["tests/test_planner_gb_chuoi_b09d2c_tester.py"], ""),
    ("Dừng máy / dừng line tháng lịch đã đóng đọc facts_daily_loss + lịch is_valid, bảo chứng K11–K15 trên kho thật (B09d3)",
     ["tests/test_dw_month_b09d3.py"], ""),
    ("Dừng máy / dừng line tháng lịch — ca phá độc lập B09d3 (từng máy/line so bảng gốc fact_loss_time, 10 tháng, mã trùng, đường API thật, đột biến qua execute, view cũ 7652d91 = mới)",
     ["tests/test_dw_month_b09d3_tester.py"], ""),
    ("Dừng máy / dừng line tháng lịch — tester vòng 2 B09d3: lịch âm/−0.0/chuỗi/sNaN/1e400 → API hoặc nhận đúng, view line/máy, DJVN lịch invalid nhiều, 5 kỳ thật khác, đột biến chặn lịch",
     ["tests/test_dw_month_b09d3_tester2.py"], ""),
    ("OEE tháng lịch đã đóng đọc facts_daily_line_oee (B09d4): cộng rồi chia, OP > 100 % giữ số + bất thường (H13), thiếu tact → OP trống, kho thiếu cột/rỗng/thiếu tháng → API, đột biến",
     ["tests/test_dw_month_b09d4.py"], ""),
    ("OEE tháng lịch B09d4 — tester vòng 1: 21 dòng thật TMS 11/2025 (ideal tính độc lập từ dump) = API = tính tay, số docs 92,56 % (ngày có lịch) vs 109,19 % (cả ngày quét), 1 ngày/vắt năm/go-live DJVN/loss>work/work 0, plan None, kho thật thiếu cột → API, đột biến",
     ["tests/test_b09d4_tester.py"], ""),
    ("avgTactTime B09d4b: kho tact_sum/tact_po_count (facts_daily_po), Σtact / số lệnh có tact cho cả API lẫn kho (Σ/Σ, không TB của TB), nhóm không tact → None, top-N None cuối, câu tact tháng đóng đọc kho, lọc tact → API, kho thiếu cột → API + log, đột biến",
     ["tests/test_b09d4b.py"], ""),
    ("Điền tháng thiếu B09d2d: dòng điền số lượng 0 / tỉ lệ None / không chép line, tháng ≤ hiện tại, sắp month None cuối, so tập tháng, top-N không điền, data bẩn, 'Month'/ZWSP = 'month' (lệnh SX), đột biến",
     ["tests/test_fill_thang_b09d2d.py"], ""),
    ("Điền tháng thiếu B09d2d — tester vòng 1: cột tỉ lệ tên lạ / year, hoa-thường camelCase, nhân chứng e915a24 (mọi template, /process-defect, nhánh line), limit/order_by month desc, vắt năm/tương lai, OEE sau điền, 5 đột biến",
     ["tests/test_fill_thang_b09d2d_tester.py"], ""),
    ("Điền tháng thiếu B09d2d — sửa vòng 1: year dòng điền suy từ tháng (không 0), order_by month desc giữ giảm, không dòng nào có month / data rỗng thì không điền (B09d2e), limit=True, đột biến",
     ["tests/test_fill_thang_b09d2d_sua1.py"], ""),
    ("Điền tháng thiếu B09d2d — tester vòng 2: 3 lỗi vòng 1 qua pipeline, group_by [year,month,line]/[quarter,month], thứ tự dòng thật giữ như _response_phase (order_by month không direction/descending), dữ liệu lẫn defectDate, ranh năm, DJVN1, câu rỗng báo không có dữ liệu",
     ["tests/test_fill_thang_b09d2d_tester2.py"], ""),
    ("Điền tháng thiếu B09d2d — sửa vòng 2: một hàm _order_desc đọc chiều order_by cho cả _apply_order_by và bước điền (thiếu direction/None/''/descending = giảm, ' ASC ' = tăng), đột biến",
     ["tests/test_fill_thang_b09d2d_sua2.py"], ""),
    ("Điền tháng thiếu B09d2d — tester vòng 3: ma trận direction (None/''/ASC/NBSP/ZWSP/số/bool/list/ascending) hai bước cùng chiều, số kho FAC01 10/11/01 + ranh năm 12/2024–02/2025, limit 0/-1/'abc' vẫn điền, đột biến",
     ["tests/test_b09d2d_tester3.py"], ""),
    ("Sắp/cắt B09d2f: order_by + limit chạy cho adapter oee/wh/supply/views (hoi_sau giữ nguyên), field 'Month'/'OEE' khớp khoá dòng, 'ascending' = tăng, lỗi sắp ghi WARNING, tháng điền có ghi chú 'không có dữ liệu', đột biến",
     ["tests/test_b09d2f.py"], ""),
    ("Sắp/cắt B09d2f — tester: limit lạ (\"3\"/2.5/Decimal/NaN/inf/list), Decimal/\"1,200\"/NaN/dòng không dict, ma trận direction, field hoa/thường, hoi_sau giữ nguyên, ghi chú tháng điền qua ranh năm vi/en, top-N không bịa khi không sắp được, đột biến",
     ["tests/test_b09d2f_tester.py"], ""),
    ("Sắp/cắt B09d2f — tester vòng 2: 3 nhóm số/chuỗi/thiếu (chuỗi số \"95\", Decimal, bool, ±inf, NaN/\"nan\"/ô trống/NBSP, dòng không dict) cả asc/desc, ổn định khi bằng nhau, limit lạ, field hoa/thường/NBSP, dòng thiếu cột đầu/cuối, \"top 3 line OEE thấp nhất\" qua to_semantic_plan không cắt bịa, đột biến",
     ["tests/test_b09d2f_tester2.py"], ""),
    ("Sắp/cắt B09d2g: luật 5 cho nhánh computed + gom nhóm line + gom nhiều chiều (chỉ cắt limit khi đã sắp thật; field lạ/thiếu/cả cột None → đủ dòng + log), enrich tỉ lệ trước khi sắp (\"line đạt kế hoạch thấp nhất\"), ma trận giá trị/limit/field/direction, đột biến",
     ["tests/test_b09d2g.py"], ""),
    ("Sắp/cắt B09d2g — tester độc lập vòng 1: giá trị âm/plan âm (achievement_rate = None) qua C/L/G, nhánh gom nhiều chiều qua kế hoạch THẬT (to_semantic_plan -> DecisionEngine, không Groq) với \"top\" không order_by -> không bịa top N, nhà máy lạ, field hoa/thường khớp khoá thật (plan_attainment_percent) có giá trị âm/> 100%, bảng rỗng qua kế hoạch thật",
     ["tests/test_b09d2g_tester1.py"], ""),
    ("Sắp/cắt B09d2h: \"top N\" ra đúng N dòng — ghép field metric chuẩn ↔ cột gom (totalDefectQty/totalActualQty/totalPlanQty) qua ontology source_fields; tool_selector đặt order_by khi chắc metric + chiều (vi/en; Hàn, phủ định, so sánh, mức thay đổi, kém/worst → không đặt); kế hoạch thật 3 nhánh × 2 nhà máy, đột biến, 6 điểm eval",
     ["tests/test_b09d2h.py"], ""),
    ("Ghi chú OP > 100 % theo line B60: line sát thực tế (yaml FAC01 RA01/CA01/SA01/MO01) → \"hiếm, có thể sự cố hệ thống\"; line khác + mọi DJVN → \"lệch giờ in tem/quét\"; biên 100/100.01, op_pct lạ (None/âm/NaN/inf/chuỗi/bool), line None/\"?\", yaml hỏng, mã nhà máy chuẩn hoá, số trước/sau bằng nhau, warnings vi/en/ko",
     ["tests/test_b60_op_line.py"], ""),
    ("Token người hỏi — ca phá B10f (schema/regex/app chọn khoá, Bearer, cache theo token)",
     ["tests/test_b10f_pha.py"], ""),
    ("Token người hỏi — ca phá B10f vòng 2 (clean/bearer, 601 FeatureCode, phân trang đứt giữa chừng, /files/mes)",
     ["tests/test_b10f_pha2.py"], ""),
    ("Token người hỏi — ca phá B10f vòng 3 (JWT/base64, nhánh FeatureCode, gộp truncated, _token_ok 601)",
     ["tests/test_b10f_pha3.py"], ""),
    ("B62 token giả (T10): Authorization = \"Bearer <token người hỏi>\" trên san_luong /productionOrder/search, oee, "
     "wh, supply — qua planner lẫn gọi thẳng adapter; thiếu/rỗng = chế độ dịch vụ, CÓ mà hỏng = no_permission/403 "
     "0 lượt MES (H72=b, mục 7 /analyze + /files/mes); hai "
     "request song song không rò token; không token ngay sau có token; đột biến dịch vụ-trước / biến chung bị bắt",
     ["tests/test_b62_token_gia.py"], ""),
    ("B62 tester: đột biến (dịch vụ-trước / bỏ ContextVar / bỏ header / bearer dịch vụ lên đầu / bỏ nhánh hỏng) làm "
     "test_b62 đỏ; OEE ghép _attach_real_oee dùng token dịch vụ = theo thiết kế (kho-du-lieu-MES.md:654)",
     ["tests/test_b62_tester.py"], ""),
    ("B62b token hỏng: error_code no_permission:token_hong, lưu messages, thông điệp vi/en/ko, token dịch vụ hỏng không báo sai người dùng, không lộ token; đột biến m1-m6", ["tests/test_b62b_token_hong.py"], ""),
    ("B62c token hết hạn: MesAuthError mang status; error_code no_permission:token_het_han chỉ khi 401/601 + token người dùng; /files/mes log lý do; đột biến m1-m6", ["tests/test_b62c_het_han.py"], ""),
    # <1 s, Python thuan: B62e la_loi_token nhan status chuoi; _cfg_err dung chung la_loi_cau_hinh
    ("B62e — la_loi_token: status '401'/'601' chuỗi như số, 403/None/bool/chuỗi lạ giữ 'quyền'; app.py _cfg_err dùng errors.la_loi_cau_hinh", ["tests/test_b62e.py"], ""),
    # <3 s, Python thuan: B75 ghi chu cat dong cua nhan_dinh co nguon trong kiem_so; lich ca loi != lich rong
    ("B75 — '(đã lược N ý cho gọn)' / '(N items omitted)': N ghi vào nd → kiem_so không báo số lạ, số bịa vẫn bắt; moc_noi_tai lịch ca lỗi MES/thiếu quyền nói rõ, khác 'không có lịch ca'", ["tests/test_b75.py"], ""),
    # <3 s, khong Groq/MES, gio ghim: B76 ko 'HH:MM부터 HH:MM까지'; khung ngay mai / vat nua dem / chua toi hoi lai dung ly do
    ("B76 — '19:04부터 20:04까지' đọc được; '19:04-20:04 ngày mai' / '22:00–02:00' đếm serial hỏi lại đúng lý do (không 'Cho mình khung giờ'); cổng B70a nói rõ khung chưa tới", ["tests/test_b76.py"], ""),
    # <1 s, Python thuan: B78 ghi chu ky mo cho LLM giu ca cum cam 'dat / khong dat KPI' va 'khong cham' (vi/en)
    ("B78 — ghi chú kỳ mở cho LLM: 'TUYET DOI khong ket luan dat / khong dat KPI' + 'khong cham…' (vi), 'NEVER conclude KPI met / not met' + 'do not score…' (en); kỳ đóng không ghi chú", ["tests/test_b78.py"], ""),
    ("B78 tester — ghi chú kỳ mở: cả hai ý ở mọi nhánh vi/en/ko, kỳ đóng None, không số lạ, câu đầu như 72aaef3, đột biến mktemp", ["tests/test_b78_tester.py"], ""),
    ("B76 tester — ko HH:MM không đọc nhầm, phân lớp qua_nua_dem/dao, cổng sản lượng khung chưa tới qua /analyze (en/ko/vi)", ["tests/test_b76_tester.py"], ""),
    # <3 s, khong Groq/MES: B77 lich ca loi token het han (401/601/TokenHong) != thieu quyen (403)
    ("B77 — lich_hom_nay(bao_loi) tách token hết hạn ('_loi': 'token') khỏi thiếu quyền; _nhip_cho_bang cho đi qua; ghi chú 'phiên đăng nhập MES hết hạn' vi/en; bao_loi=False giữ None", ["tests/test_b77.py"], ""),
    # <3 s, khong Groq/MES: B82 lich loi 601 cau hinh FeatureCode -> mes (khong token); locale rong -> vi o ten_loai/nhan_loai
    ("B82 — lich_hom_nay: 601 FeatureCode/cấu hình → '_loi': 'mes' (không 'token'); thuc_the.ten_loai / ten_goi_map.nhan_loai locale rỗng → tiếng Việt", ["tests/test_b82.py"], ""),
    ("B82 tester — lich_hom_nay mọi mã/kiểu MesAuthError (status chuỗi/None/bool, featurecode), lỗi khác → mes, bao_loi=False → None; locale rỗng/tab/None/bool/số/EN/ko-KR", ["tests/test_b82_tester.py"], ""),
    ("B77 tester — lich_hom_nay nhãn token/quyền/mes (biên status, 601 featureCode, ngày rác), _LICH_LUOT không chứa _loi, DJVN, ghi chú vi/en; đột biến token→quyền / bỏ nhánh token → đỏ", ["tests/test_b77_tester.py"], ""),
    ("B75 tester — so_y_luoc: N lớn có nguồn, N+1/bịa vẫn bắt, đột biến m1-m5 trên bản sao nguồn; moc_noi_tai lịch lỗi: ưu tiên, giá trị lạ, DJVN/kỳ nhiều ngày/bảng rỗng", ["tests/test_b75_tester.py"], ""),
    # <2 s, khong Groq/MES: B73 hoi quy H1859.10 — "chi tiet la loi gi" giu chieu symptom (khong detail), ty le loi van join defect_percent
    ("B73 — 'chi tiết là lỗi gì', 'what defects', '어떤 불량' sau câu lỗi theo line → chia line × symptom, không liệt kê từng dòng; tỷ lệ lỗi theo line vẫn join defect_percent; raw data vẫn liệt kê", ["tests/test_b73.py"], ""),
    ("B73 tester — bien the hoi loai loi, sau bang san luong/OEE/kho, dau phien, ty le loi, raw data, ReDoS, yaml H1859/H1860", ["tests/test_b73_tester.py"], ""),
    ("B62e tester — la_loi_cau_hinh == inline cu, _ma_http biên, subprocess hành vi độc lập cwd", ["tests/test_b62e_tester.py"], ""),
    # ~15 s, khong Groq/MES/DB: B93 MES 404/5xx/599/timeout tren nhap/xuat kho -> 200 + cau than thien; quyen/200 nhu 02cfdfa
    ("B93 — MES lỗi HTTP 404/5xx/599 + timeout ở nhập/xuất kho → 200, câu có mã lỗi vi/en/ko, không lộ token; 401/403/601 và MES 200 y hệt 02cfdfa", ["tests/test_b93_mes_loi_http.py"], ""),
    ("B93 tester — gateway gắn request/response, 7 đường × vi/en/ko, lỗi không phải httpx không bị nuốt, 8 đột biến", ["tests/test_b93_tester.py"], ""),
    ("B99: đếm serial nhận khung giải sẵn (bat_dau=dau_ca → đầu ca đầu tiên hôm nay theo lịch MES, không lịch 06:00, chưa vào ca), 3 đột biến", ["tests/test_b99_serial_tu_sang.py"], ""),
    ("B99 tester S1T: đầu ca từ lịch MES — nhiều ca/workDate khác ngày/lịch rỗng-lỗi/chưa vào ca/ISO/khung hỏng/3 ngôn ngữ/ca 1 05:00, 9 đột biến", ["tests/test_b99_tester.py"], ""),
    # ~40 s, khong Groq/MES/DB: B93b MES 404/5xx/599 o san luong/OEE/dung may/loi -> cau B93; quyen/200 nhu 553c4d3
    ("B93b — MES lỗi HTTP ở sản lượng/OEE/dừng máy/lỗi → 200 + câu B93 vi/en/ko (không 500, không nuốt thành rỗng); timeout vẫn mes_unreachable; 3 đột biến", ["tests/test_b93b.py"], ""),
    # ~35 s, khong Groq/MES/DB: gateway that + httpx.MockTransport; trang 2 404, cache, 429, 200 HTML, timeout, quyen, tra_kho, token trong URL
    ("B93b tester S1T — 404 trang 2, 5xx sau cache, 429, 200 không JSON (như 553c4d3), timeout/ConnectError, 401/601, tra_kho chọn lại, token trong URL; 5 đột biến", ["tests/test_b93b_tester.py"], ""),
    # ~2 phut, khong Groq/MES/DB: B102 (BAI 47 G2) luot MES loi sau khi chot ke hoach van luu ngu canh; cau tiep ke thua
    ("B102 — MES 599/404/500/timeout/401 sau khi chốt kế hoạch vẫn lưu ngữ cảnh (kỳ, nhà máy, chủ đề); câu tiếp H1859/H7383 + vi/en/ko kế thừa đúng lượt lỗi; đánh dấu 'chưa có số' (bảng cũ không vẽ/đọc như số kỳ mới); 16eff9e tái hiện; 7 đột biến", ["tests/test_b102.py"], ""),
    # ~2 phut, khong Groq/MES/DB: B102b ngu canh phien luu o MOT diem (finally quanh planner) cho moi cach ket thuc luot
    ("B102b — ngữ cảnh lưu ở một điểm: MES lỗi httpx/quyền, rỗng, hỏng, lỗi lạ thoát planner (500) × vi/en/ko, đổi kỳ 'còn tuần trước?'; chủ phiên + dấu 'chưa có số'; 04530792 tái hiện; 5 đột biến", ["tests/test_b102b.py"], ""),
    # ~1 phut, khong Groq/MES/DB: sun-tester doc lap — cong hoi lai ky/nha may, nhieu nha may loi, 401 cung phien, 4 phien song song, luot rong
    ("B102b tester — E2E /analyze: cổng hỏi lại kỳ, nhiều nhà máy lỗi, 401 cùng phiên, 4 phiên song song, lượt rỗng rồi vẽ biểu đồ; 04530792 tái hiện", ["tests/test_b102b_tester.py"], ""),
    # ~2 phut, khong Groq/MES/DB: B102b vong 2 — mot co che cho-lam-ro cho moi cong hoi lai + ngu canh cau nhieu nha may; 61f4bd48 do; 5 dot bien
    ("B102b v2 — cổng hỏi lại giữ phần đã hiểu (kỳ / nhà máy / cả hai), ngữ cảnh lưu cả yêu cầu nhiều nhà máy; E2E /analyze; 61f4bd48 tái hiện; 5 đột biến", ["tests/test_b102b_v2.py"], ""),
    # ~1 phut, khong Groq/MES/DB: tester S1T doc lap voi S3
    ("B102c1-dong — mã dạng-mã một nguồn (thuc_the), tập từ ngừng lấy từ nguồn sẵn có + ontology.khung.tu_ngung_ten, `ten` không dính mốc thời gian vi/en/ko; E2E /analyze; đột biến", ["tests/test_b102c1_dong.py"], ""),
    ("B102c1-dong E2E — câu chat → /analyze (goi_analyze) vi/en/ko: tên lạ báo sạch, mã dạng-mã nhất quán", ["tests/test_b102c1v8_e2e_tester.py"], ""),
    ("B102 tester S1T — lỗi trước khi chốt không ghi rác, không ghi đè ngữ cảnh tốt, 4 phiên song song (gather) không lẫn kế hoạch, mọi chỗ đọc bảng qua get_last_result, TTL/xoá dấu, câu lỗi + lượt thành công y hệt 16eff9e, vi/en/ko mới; 7 đột biến", ["tests/test_b102_tester.py"], ""),
    # ~1 s, Python thuan (khong Groq/MES/DB): build_blocks + notice chong gui dup + lich su cu, dot bien trong mkdtemp
    ("B106 — bất biến 'đọc riêng khối text là đủ ý': hỏi lại (nhà máy/kỳ/tên gọi/hồ sơ), lỗi, notice kỳ mặc định, ui_command, mọi loại trả lời × vi/en/ko; clarify/notice có text_ref; 7 đột biến", ["tests/test_b106.py"], ""),
    # ~5 s, khong Groq/MES/DB: tester S1T doc lap — build_blocks + notice chong gui dup + /history that (DB gia)
    ("B106 tester S1T — mọi loại trả lời × vi/en/ko/ko-KR/en-US: chỉ đọc text đủ ý + đúng ngôn ngữ, FE vẽ đủ không hiện hai lần, text_ref có thật/ngay trước, không sửa đầu vào, gọi lại không đổi; value nút đọc lại qua _has_period/_first_factory_code thật; /history tin cũ; Message.content = 1bf3ef3; 10 đột biến", ["tests/test_b106_tester.py"], ""),
    # ~30 s, khong Groq/MES/DB: tester S1T vong 2 cham 317fe98 — /analyze + /history THAT (DB trong bo nho)
    ("B106 tester S1T vòng 2 — /analyze + /history thật × vi/en/ko: 5 điểm a3a1289, đường lỗi (build_blocks/che hỏng ± chat_text), bất biến ≥1 khối text có chữ trên mọi đường (cả LLM trả rỗng, tin lỗi cũ), preview không nhãn nội bộ, hợp đồng cột FE rộng; 13 đột biến", ["tests/test_b106_tester2.py"], ""),
    # ~150 s (gom 19 dot bien, moi dot bien chep Backend vao mkdtemp), khong Groq/MES/DB: tester S1T vong 3 cham 3ce173c + vong 4 cham efde73c
    # — /analyze + /history + preview THAT tren SQLite trong bo nho
    ("B106 tester S1T vòng 3 — /analyze + /history + preview thật (SQLite bộ nhớ) × vi/en/ko: (a) LLM rỗng / 429 / chọn công cụ 429, MES không tới, hỏi lại có lựa chọn bằng chữ (nguyên tử, >8 cắt đúng M), ui_command chữ rỗng, bảng/biểu đồ thiếu chữ KHÔNG mất số liệu, 15 dạng tin cũ (b)(c), dang_xu_ly / che hỏng / build_blocks hỏng / time_defaulted + vòng 4: câu tối thiểu từ dữ liệu, notice giữ mã, internal_error theo ngôn ngữ, bẫy chuỗi con DJVN/BA1, P3(d), cấm câu dữ liệu ở lượt chat, _hoi_ky/_hoi_nha_may giống từng byte 3ce173c; 19 đột biến", ["tests/test_b106_tester3.py"], ""),
    ("B93c — MES trả 200 không đọc được (HTML/JSON hỏng) → MesKhongDocDuoc dùng chung, câu B93 vi/en/ko; log MES che URL/body; không cache thân hỏng; đột biến", ["tests/test_b93c.py"], ""),
    # ~50 s, khong Groq/MES/DB: gateway that + httpx.MockTransport, 6 cua (ca nhap/xuat kho), log DEBUG tach theo ca
    ("B93c tester S1T — 200 HTML/JSON cụt/rỗng/text ở 6 cửa (cả nhập/xuất kho) × vi/en/ko, không cache thân hỏng, 200 JSON y hệt 16eff9e, log mọi mức không token/query/thân/tham số, trang 2 hỏng, 8 đột biến", ["tests/test_b93c_tester.py"], ""),
    ("MUSE-N9-B93C - defect rate by process/line/model x vi/en/ko for a single month reaches the defect branch (no mes_chua_co_api); explicitly by month and process stays unsupported; by machine stays unsupported by equipment only; HTML-then-ok cache case stays defect", ["tests/test_n9_b93c.py"], ""),
    ("MUSE-N9-B93C round 3 - lock migration for test_b93b (dung_vi_ok_user, loi_vi_ok_user) and test_b102_tester (b_nhom_ok, g_rong): named old-to-new conversions with self-checks, live probe checks for the new group_by/ctx", ["tests/test_n9_b93c_v3.py"], ""),
    ("KHOAN-LOI-THANG class - explicit defect/loss-time dimension over one month survives semantic+decision stages x vi/en/ko; frame defect_count verdict not overridden by defect_percent default", ["tests/test_loi_thang_dims.py"], ""),
    ("MUSE-N9-REG - domain_registry cold start median <= 1.15 x prod ref median (interleaved A/B, 3 runs each side, get_registry + first tim_cac_line; no ref: <= 0.8 s); synonym matching identical to root fixture over every ontology synonym (vi/en/ko, boundary/excluded_before/subject_gate contexts); recompile-in-a-loop mutation breaks the gate", ["tests/test_n9_registry_cold.py"], ""),

    # ~6 phut (13 dot bien x probe), khong Groq/MES/DB: gateway that + httpx.MockTransport, so voi e032142 qua git archive
    ("B93d — lỗi quyền MES dựng ở MỘT chỗ (mes_gateway.loi_quyen: không thân/query); token/phiên proxy/query không vào log mọi mức, payload, tin lưu, meter, lịch sử; nhánh quyền y hệt e032142; quét cấu hình mọi logger.* module MES; đột biến", ["tests/test_b93d.py"], ""),
    ("B62b S3 tester: token hỏng/hết hạn × ngôn ngữ, đếm save_message",["tests/test_b62b_s3_tester.py"], ""),
    ("B62d nhãn token ở 10 chỗ nuốt MesAuthError (401/601/TokenHong raise, 403 giữ), closure truy_vet/dem_serial, log nhãn chỗ phụ; 12 đột biến", ["tests/test_b62d_nhan_token.py"], ""),
    ("B62d tester S1T: 10 chỗ × 8 biến thể lỗi (401/601/featureCode/TokenHong/403/status chuỗi/None/500), /analyze truy_vet+dem_serial × token người dùng/dịch vụ × vi/en, đường thật sản lượng/OEE, chỗ phụ, không lộ token", ["tests/test_b62d_tester.py"], ""),
    ("B62c tester S1T: chu ký MesAuthError, status lạ, token rỗng/hỏng, locale, /files/mes, rò rỉ token", ["tests/test_b62c_tester.py"], ""),
    ("DB sun_core gộp hai nhà máy", ["tests/test_build_sun_core.py"], "nang"),
    ("DB sun_core — ca phá --check", ["tests/test_build_sun_core_pha.py"], "nang"),
    ("DB sun_core — kiểm thử độc lập", ["tests/test_build_sun_core_kiemthu.py"], "nang"),
    ("DB sun_core — sửa view phải bị bắt", ["tests/test_build_sun_core_kiemthu2.py"], "nang"),
    ("Graph danh mục kg_node/kg_edge (B06) — hai nhà máy, đột biến, đi 4 bước", ["tests/test_build_core_kg.py"], "nang"),
    ("Graph danh mục (B06) — tester: dữ liệu bẩn, đột biến SQL, đi vòng BOM", ["tests/test_build_core_kg_pha.py"], "nang"),
    ("Mốc thời gian cạnh graph (B36) — tester: cha xoá/con đổi cha, PO không kế hoạch, valid_from rác, hai nhà máy",
     ["tests/test_tester_b36.py"], "nang"),
    ("Cạnh lượt quét po_quet_tram (B37) — tester: PO số lệnh NULL khác nhà máy, trạm/PO xoá, qua đêm 31/12, ca lạ, go-live, +10k cạnh",
     ["tests/test_tester_b37.py"], "nang"),
    ("Kiểm khớp kho–API 23 câu (check_api)", ["tests/test_check_api.py"], "docker"),
    # <1 s, Python thuan (mkdtemp, reader_sql gia loc theo dieu kien SQL)
    ("Kiểm khớp kho–API — K22 IQC theo lần kiểm, K23 PM theo pk, phiếu kho dư chỉ ghi chú (B04b1)",
     ["tests/test_check_api_b04b1.py"], ""),
    ("Kiểm khớp kho–API — K22/K23 tester: trùng dòng kho, ranh giới 30/06-01/07, số âm, pmNo trùng, rò URL (B04b1)",
     ["tests/test_check_api_b04b1_tester.py"], ""),
    ("Kiểm khớp kho–API — kiểm thử độc lập (đầu vào hỏng)", ["tests/test_tester_b04.py"], ""),
    # <1 s, Python thuan (mkdtemp, reader_sql gia)
    # B04m: gop ca bo kiem thu doc lap (cu test_tester_b04j.py) vao day
    ("Kiểm khớp kho–API — số không đọc được / NaN / inf ra mã 2 hoặc lệch, _num / compare bị phá (B04j)",
     ["tests/test_check_api_b04j.py"], ""),
    ("Kiểm khớp kho–API — lỗi chỉ MANUAL (B04c, kiểm thử độc lập)", ["tests/test_tester_b04c.py"], "docker"),
    ("Chụp snapshot API MES (MES giả)", ["tests/test_chup_api.py"], ""),
    # <1 s, Python thuan (fixture tu viet): tests/eval/expected.py — khoa dong theo lop, lossTime giay->phut,
    # khu trung dong khi lan ghi snapshot chong nhau, rac NA/N-A/None tung truong (MUSE-C1)
    ("MUSE-C1 — expected.py: _row_id theo lớp khoá, khử trùng dòng snapshot chồng nhau, lossTime giây→phút, rác NA/None",
     ["tests/test_expected_b04d.py"], ""),
    ("MUSE-C1 tester — ca phá expected.py vòng 3: _row_id, _junk_token, _key_part_ok (ca [NEN] chỉ INFO)",
     ["tests/test_expected_b04d_muse_tester.py"], ""),
    # <1 s, fixture tu viet (khong snapshot that / mang / DB)
    ("MUSE-C6 — expected.py: tồn đọc closingQty, bỏ đoạn dừng rác, số lô IQC chỉ dòng có phiếu (H68=b)",
     ["tests/test_expected_kho_dung_muse.py"], ""),
    ("MUSE-C6 tester — ca phá expected.py (fixture tổng hợp)",
     ["tests/test_expected_kho_dung_muse_tester.py"], ""),
    # <1 s: du lieu gia, khong DB / MES — dau, STOCK MOVE +/-, CANCEL, DELETED, dung sai, tran 4 luot
    ("Đối chiếu mã D026 ↔ cột /stock-closing-report theo vật tư (B09c1)", ["tests/test_doi_chieu_ky.py"], ""),
    # <1 s: phan A du lieu gia (phan B --db khong chay o day) — tron nha may, trang la, ky rong, hai lan chup
    ("B09c1 — kiểm thử độc lập (trộn nhà máy, trang lạ, kỳ rỗng, hai lần chụp)",
     ["tests/test_doi_chieu_ky_b09c1_tester.py"], ""),
    # Python thuan nhung ~8 s va sinh nhieu tien trinh (buoc gia, hai job chong nhau) -> nhom chay song song
    ("Job đêm — điều phối/khoá/báo cáo", ["tests/test_job_dem.py"], "docker"),
    ("B12b-B — kiểm thử độc lập (cảnh báo sáng tuỳ chọn: mã≠0, quá giờ, SIGKILL, tag 2 lần, JSON lớn, markdown, BUOC_KHO)",
     ["tests/test_b12b_b_tester.py"], "docker"),
    ("Job đêm — dọn backup/log cũ", ["tests/test_don_dep.py"], ""),
    # <1 s, Python thuan (_psql gia, mkdtemp) — do chat luong graph + bao cao/so dem truoc
    ("Job đêm — chất lượng graph KG_QUALITY + vụn B36c/B37b/B40f/B40h/B40g6 (B42b)", ["tests/test_b42b.py"], ""),
    ("B42b — kiểm thử độc lập (KG_QUALITY sai dạng, ngưỡng đúng 2 điểm, số tính tay trên DB tạm)", ["tests/test_b42b_tester.py"], "docker"),
    ("B42b — kiểm thử vòng 2 (KG_QUALITY NaN/Infinity, mốc đêm trước, job không chết)", ["tests/test_b42b_tester2.py"], ""),
    ("B42b — kiểm thử vòng 3 (int > 1e308, bậc NaN trong trung_tam, job không chết)", ["tests/test_b42b_tester3.py"], ""),
    ("B42b — kiểm thử vòng 4 (biên float max, bậc trung_tam qua _kg_num, job không chết)", ["tests/test_b42b_tester4.py"], ""),
    # <1 s, Python thuan (du lieu gia, mkdtemp) — trang HTML xem graph: tiem ten, chan hub, an ten loai nguoi
    ("Trang xem graph HTML tự chứa (B43)", ["tests/test_xem_graph.py"], ""),
    # <1 s, Python thuan (mkdtemp) — tester doc lap: ranh 31/12-01/01, n_rows am, tieng Anh/Han round-trip JSON,
    # cot cam quet toan file nguon, ghi loi giua chung giu file cu, nha may la qua main(), file mau thuc (neu co)
    ("Trang xem graph — kiểm thử độc lập (31/12-01/01, n_rows âm, Anh/Hàn, cột cấm toàn file, ghi lỗi giữa chừng) (B43)",
     ["tests/test_xem_graph_tester.py"], ""),
    # <1 s, Python thuan (mkdtemp, MockTransport)
    ("Job đêm — giờ VN chung, xoay vòng jsonl/thư mục tạm chụp, che token (B05g/B05i)", ["tests/test_b05g.py"], ""),
    ("Job đêm — kiểm thử độc lập B05g/B05i (xoá thư mục tạm, che token, chữ ký bảng)", ["tests/test_tester_b05g.py"], ""),
    # <1 s, Python thuan (mkdtemp, MockTransport)
    ("Vụn B05k (che token, dọn dẹp, ngày VN)", ["tests/test_b05k.py"], ""),
    # ~3 s, gia gio_vn (khong Groq / MES): moc 00:00/06:59/07:00 VN, ranh nam/thang/nhuan, grep chan date.today() moi
    ("B61: \"hôm nay\" theo ngày VN — rỗng không 'chưa đến', HÔM NAY prompt, T04 không lấy cuối kỳ, grep chặn ngày máy",
     ["tests/test_b61_hom_nay_vn.py"], ""),
    ("B61 tester — admin _range, mes_gateway TTL, khoá cache 00:00 VN, AST không còn ngày UTC", ["tests/test_b61_tester.py"], ""),
    # <2 s, gia gio_vn (khong Groq / MES): 4 ham ky mo/ky mac dinh, so cu/moi month_closed, gac grep, dot bien
    ("B64-8: một luật kỳ mở (thang_da_qua/thang_dong/ky_con_chay) + kỳ mặc định đầu tháng → hôm nay VN (H27 b)",
     ["tests/test_b64_8.py"], ""),
    ("B64-8 tester — ranh giờ VN/UTC mọi chỗ gọi, so cũ/mới 8e3c32c, grep, import riêng", ["tests/test_b64_8_tester.py"], ""),
    # <3 s, gia gio_vn (khong Groq / MES / DB): 3 moc 04:19/23:59/00:00 VN moi cho doi, gac grep GIU, 5 dot bien
    ("B64-2: mọi chỗ tự lấy giờ / tự đặt +7 đi qua gio_vn — bỏ env lệch giờ, khoá cache, tháng đóng, grep GIU",
     ["tests/test_b64_2_mui_gio.py"], ""),
    # ~12 s, dong ho gia o datetime.datetime (khong Groq / MES / DB): ham that x 12 moc, so cu/moi 493e6ae (worktree mkdtemp), grep GIU, import rieng
    ("B64-2 tester — đồng hồ giả chạm hàm thật (adapter/oee/app/tunnel/cache/kho), so cũ/mới 493e6ae env=7, grep GIU, import riêng",
     ["tests/test_b64_2_tester.py"], ""),
    # <5 s, LLM gia (khong Groq / MES / Redis): bo gac sau rewriter + prompt that gui di + moi cau eval
    ("B64-4: rewriter thôi tự đổi ngày — 'từ đầu năm'/'N tháng gần nhất'/'year to date' đi nguyên văn tới bộ đọc trung tâm "
     "(vi/en/ko, có/không nhà máy, LLM chép/đổi dạng/bỏ/thêm cụm), prompt ≤ 7636 byte, mọi câu eval",
     ["tests/test_b64_4_rewriter.py"], ""),
    ("B64-4 tester — bộ gác kỳ theo hôm nay: câu đúng giữ nguyên, cắt cụm không mất chữ, ngày biên, prompt, ReDoS, log",
     ["tests/test_b64_4_tester.py"], ""),
    ("Vụn B05k — kiểm thử độc lập (lộ token, ngày VN 31/12, dest hỏng)", ["tests/test_tester_b05k.py"], ""),
    # ~1 s, Python thuan (mkdtemp, TestClient chi gan admin_api.router)
    ("Job đêm — băng cảnh báo trên /admin/usage (B05h)", ["tests/test_b05h.py"], ""),
    ("Tunnel MES production — băng đỏ /admin/usage, TCP connect cổng tạm (B52)", ["tests/test_b52.py"], ""),
    ("Tunnel MES production (B52) — tester", ["tests/test_b52_tester.py"], ""),
    ("Job đêm B05h — kiểm thử độc lập (HTML, symlink, quyền, JSON lớn, compose)", ["tests/test_tester_b05h.py"], ""),
    ("Rà soát sáng trên /admin/usage — danh sách trắng, che, file lạ, 👍/👎 (B56d)", ["tests/test_b56d.py"], ""),
    ("Rà soát sáng B56d — kiểm thử độc lập (ranh dem_phieu, ranh năm, quyền thư mục, số âm, email RFC)",
     ["tests/test_b56d_tester1.py"], ""),
    ("Job đêm B05h vòng 2 — kiểm thử độc lập (symlink FIFO, TOCTOU, token khoảng trắng, mask 8 MB, log)",
     ["tests/test_tester_b05h_v2.py"], ""),
    # ~20 s, sinh tien trinh + ngu (heartbeat/qua gio) -> nhom chay song song
    ("Job đêm — kiểm thử độc lập (đầu vào hỏng)", ["tests/test_tester_b05.py"], "docker"),
    # ~15 s, sinh tien trinh (job that bi SIGKILL, buoc ngu) -> nhom chay song song
    ("Job đêm — trạng thái/không giữ backup/không tải lại", ["tests/test_b05_vong3.py"], "docker"),
    # ~2 s, sinh tien trinh (buoc gia, chup_api that dung o thieu cau hinh) -> nhom chay song song
    ("Job đêm — env MES riêng cho chup_api (cron)", ["tests/test_b05f_env_mes.py"], "docker"),
    # ~3 s, sinh tien trinh (buoc gia, don_dep that) -> nhom chay song song
    ("Job đêm — quota Drive: thử lại, một nhà máy hỏng không chặn nhà máy kia (B05j)", ["tests/test_b05j.py"],
     "docker"),
    # ~4 s, sinh tien trinh (buoc gia, don_dep that, heartbeat) -> nhom chay song song
    ("Job đêm — quota Drive: kiểm thử độc lập B05j (hạn chót, tham số, nguồn trong báo cáo, heartbeat)",
     ["tests/test_tester_b05j.py"], "docker"),
    # <1 s, Python thuan (mkdtemp, MockTransport, don_dep that trong thu muc tam)
    ("Job đêm — kiểm thử độc lập B05m (giữ bản mới nhất đã nạp, nhiều đêm, co_san)",
     ["tests/test_tester_b05m.py"], ""),
    # ~3 s, sinh tien trinh (job_dem -> chup_api that toi 127.0.0.1:9 bi tu choi) -> nhom chay song song
    ("Job đêm — env MES: kiểm thử độc lập (lộ bí mật, MES TEST, file env dạng khó)",
     ["tests/test_tester_b05f.py"], "docker"),
    # <1 s, Python thuan (read_env_file / mes_step_env / safe_url tren file gia)
    ("Job đêm — env MES vòng 2: file env đối chiếu docker compose, safe_url",
     ["tests/test_tester_b05f_v2.py"], ""),
    # <1 s, Python thuan (du lieu gia, khong DB)
    ("Ứng viên tên gọi thực thể (B07a)", ["tests/test_ten_goi.py"], ""),
    ("Ứng viên tên gọi thực thể — kiểm thử độc lập (B07a)", ["tests/test_ten_goi_tester.py"], ""),
    ("Ứng viên tên gọi thực thể — kiểm thử độc lập vòng 5 (B07a)", ["tests/test_ten_goi_tester_v2.py"], ""),
    ("Ứng viên tên gọi thực thể — kiểm thử độc lập vòng 6 (B07a)", ["tests/test_ten_goi_tester_v3.py"], ""),
    # <1 s, Python thuan (YAML + CSV da duyet, mkdtemp; khong DB / LLM)
    ("Tên gọi đã duyệt -> mã, hỏi lại khi mơ hồ (B07b)", ["tests/test_ten_goi_map.py"], ""),
    # <1 s, Python thuan (YAML + CSV that, mkdtemp; khong DB / LLM)
    ("Tên gọi đã duyệt — kiểm thử độc lập (B07b)", ["tests/test_ten_goi_map_tester.py"], ""),
    # <2 s, Python thuan (httpx.post gia, snapshots MES neu co; khong Sun / Groq / MES that)
    ("Eval hội thoại nhiều lượt — khung chuỗi, session, chấm chuỗi, 599/429 (B53a)", ["tests/test_b53a_hoithoai.py"], ""),
    # ~40 s, container tam sun_test_<ngau nhien> (core.* seed tay, khong dung mes_core); khong Groq / MES
    ("Hỏi sâu — nghi phạm, chấm điểm nền 28 ngày, lịch/nhân lực, walk chặn nút (B11a)", ["tests/test_hoi_sau.py"],
     "docker"),
    # <1 s, Python thuan (run gia; khong DB / Groq / MES)
    ("Hỏi sâu — kiểm thử độc lập, phá đầu vào/cắt walk (B11a)", ["tests/test_hoi_sau_pha.py"], ""),
    # ~1,5 phut, container tam sun_test_<ngau nhien> (core.facts_daily_* gia); 22 dot bien; khong Groq / MES / sun_dw
    ("Ngày bất thường — nền 28 ngày, điểm MAD, trần, CSV BOM, --kiem percentile_cont độc lập (B12a)",
     ["tests/test_bat_thuong.py"], "docker"),
    ("Ngày bất thường — tester độc lập vòng 1: ranh giới năm, tiêu đề CSV trùng cột, bảng rỗng, nhà máy lạ (B12a)",
     ["tests/test_bat_thuong_tester1.py"], ""),
    # <1 s, Python thuan (run gia; khong DB / Groq / MES)
    ("Cảnh báo sáng — đo ngưỡng trên nhãn chủ SP, ngưỡng biên ==, loại sự cố thật / bất thường số liệu, thiếu dữ liệu ≠ 0 (B12b)",
     ["tests/test_bat_thuong_b12b.py"], ""),
    ("Cảnh báo sáng — tester độc lập: ngày mới nhất lịch 0 sản lượng, ngày tương lai, giờ VN/UTC, hai nhà máy, biên ==, nhãn lạ, loại bất thường số liệu (B12b)",
     ["tests/test_bat_thuong_b12b_tester.py"], ""),
    ("Proxy ghi MES — chặn ../, bind, trần ghi — kiểm thử độc lập (B53a3)", ["tests/test_b53a3_recorder_tester.py"], ""),
    # ~8 s, Python thuan (asyncpg.connect gia, ca qua gio / huy co ngu that; khong DB / Groq / MES)
    ("Hỏi sâu — đọc kho: cầu nối thread, chặn SQL lạ, line 0/2 nút, quá giờ/huỷ trả lượt (B11b1)",
     ["tests/test_hoi_sau_dw.py"], ""),
    # ~2 s, Python thuan (Sun gia, upstream MES gia 127.0.0.1, thu muc tam)
    ("Eval lớp H — lượt chưa chấm ra khỏi mẫu số, nạp bản ghi thiếu (B53a5)", ["tests/test_b53a5_chua_cham.py"], ""),
    ("Eval lớp H + nạp thiếu — kiểm thử độc lập (B53a5)", ["tests/test_b53a5_tester.py"], ""),
    # ~1 s, Python thuan (Sun gia, proxy phat lai that tren 127.0.0.1 cong ngau nhien, thu muc tam)
    ("Eval — cờ thiếu bản ghi / proxy chặn từ trường có cấu trúc, chan.log (B104)",
     ["tests/test_b104_co_thieu.py"], ""),
    # ~2 s, Python thuan (Sun gia, proxy phat lai that tren 127.0.0.1 cong ngau nhien, dot bien trong mkdtemp)
    ("Eval — cờ thiếu bản ghi / proxy chặn — kiểm thử độc lập (B104)", ["tests/test_b104_tester.py"], ""),
    ("Eval Q9 — failed integration/auth turns leave the understanding score, listed separately, separate gate (MUSE-13-Q9)", ["tests/test_q9_integration_auth.py"], ""),
    ("L0 Q9 — hoi_quy_chat_that splits integration/auth turns out of the understanding score, both measures, separate gate (MUSE-13-Q9 round 2)", ["tests/test_q9_l0_integration_auth.py"], ""),
    # <10 s, Python thuan (server gia http.server tren 127.0.0.1 cong 0, mkdtemp): 1B7a — phat lai cau that theo phien + bang so sanh hai ban, SQL chi doc, 2 dot bien
    ("Replay 1B7a — per-session replay of real turns, two-build compare table, read-only export SQL, mutations", ["tests/test_replay_real_turns.py"], ""),
    ("Replay 1B-B0 — CHAM-405 grade table, tool table, reanchor, clarify markers, mutations", ["tests/test_replay_grade_405.py"], ""),
    ("1B.3 one brain — one understanding call per question, window of N turns without numbers, mutations", ["tests/test_1b3_one_turn.py"], ""),
    ("1B-G3 follow-up group_by — shared default dimensions, follow-up inherits, no dimension splits by line (H64)", ["tests/test_1b_follow_group_by.py"], ""),
    ("1B-SCHEMA — tool-selection JSON schema generated from tools.yaml + ontology.yaml, config-driven enums, validator agreement, mutations", ["tests/test_select_schema.py"], ""),
    ("M3G-PHIEU1 — shared ticket schema from tools.yaml + ontology.yaml, stats, format description from the schema, mutations", ["tests/test_ticket_schema.py"], ""),
    ("KHOAN-B16 — prompt B1-B6: dem_serial contract, Q5 ask-back, station in R2.10, ticket descriptions, format-description routing, tra_kho gate", ["tests/test_b16_prompt.py"], ""),
    ("M3G-DUNG1 — tool arguments from the understanding ticket + routing table + enum lint, mutations", ["tests/test_ticket_args.py"], ""),
    ("PR-SCHEMA — one loai_cau field replaces kind + khung.loai_cau / chu_the, mapping table, plan equivalence, Claude json_schema + one retry without schema, never Groq, mutations", ["tests/test_pr_schema.py"], ""),
    ("M3-TICHHOP — unified ticket adapter to the legacy select shape, kiem_khung reads tickets, spec-mode ticket schema + generated format description, tools.yaml contract lint", ["tests/test_ticket_adapter.py"], ""),
    ("PR-BUILD — spec-driven prompt build: section order, generated sections, budgets, PROMPT_BUILD branch, legacy byte hash", ["tests/test_pr_prompt_build.py"], ""),
    ("CT1411-CUNGKY — R3.8 back-reference period rule + khong_co examples in the real built prompt, hand ticket inherits the L1 period", ["tests/test_ct1411_cungky_prompt.py"], ""),
    ("B12 — ontology priority terms reach the selection prompt, generated per tool from priority_synonyms + tools.yaml", ["tests/test_b12_priority_terms.py"], ""),
    ("B12-VET-V3 — capability follow-up on a data topic stays a data question (R4.3 in history_askback, no budget raised)", ["tests/test_b12_vet_v3.py"], ""),
    ("B12-VET-V4 — latest data topic kept separately in context_manager (GS E117): non-data turns never overwrite it, topic switch carries no old object filters, new VN day drops it", ["tests/test_b12_vet_v4.py"], ""),
    ("B12-VET-V5 — generic object phrase (type name + determiner/count words from config, GS E118) counts as an empty slot and is filled from the data topic with a same-type object; V4 names renamed to English (data_topic)", ["tests/test_b12_vet_v5.py"], ""),
    ("B12-VET-V6 — data topic on the REAL path: full bct-1937 replay through /analyze with recorded frames and a cold context read (session cache rebuilt from the DB) between turns; the topic keeps its objects under its own cache key, follow-ups fill, B166 plan has no missing [may]", ["tests/test_b12_vet_v6.py"], ""),
    ("E849 — test trong Backend/tests khong duoc tro DB prod: quet tinh **/*.py, cam chuoi cong prod va setdefault DATABASE_URL tro DSN (GS E849)", ["tests/test_e849_no_prod_db_port.py"], ""),
    # dot13 merge (S2, GS E867): suites of DAT rounds E808-E866 not yet listed; each checked with _verdict -> True
    ("E808 — T1 prompt pins (dot 12)", ["tests/test_e808_t1_prompt.py"], ""),
    ("E811/E797 — dot 12 fixture replay through /analyze", ["tests/test_e811_e797_dot12_fixture.py"], ""),
    ("E814 — multi-year period on the real path (to_legacy_obj -> kiem_khung -> doi_moc)", ["tests/test_e814_nhieu_nam_den_that.py"], ""),
    ("E828 — night shift on the real path", ["tests/test_e828_ca_dem_duong_that.py"], ""),
    ("E846 — serial count grouped by line (dem_serial)", ["tests/test_e846_dem_serial_theo_line.py"], ""),
    ("E854 — cut the open actual period before the range clamp in decide", ["tests/test_e854_cut_before_clamp.py"], ""),
    ("E856 — disjoint periods ask back, no-year months unclear (GS E856)", ["tests/test_e856_disjoint_periods.py"], ""),
    ("E863 R4 — LOI_KHAI_BAO re-raised before broad except (declaration errors surface)", ["tests/test_e863_r4_khai_bao_noi.py"], ""),
    ("E866 K — parenthesis inside a token splits phrase tokens (tool_selector)", ["tests/test_e866_k_paren_token.py"], ""),
    # dot13 final merge (S2, GS E888/E892): suites of DAT rounds E863 C1-E884
    ("E863 C1 — composed range endpoint read on the real path", ["tests/test_e863_c1_composed_endpoint.py"], ""),
    ("E868 — one year cluster is shared by both range ends", ["tests/test_e868_shared_year_range.py"], ""),
    ("E869 — Korean column labels and period-end markers read from ontology", ["tests/test_e869_ko_labels_source.py"], ""),
    ("E872 — Korean year-month range ends", ["tests/test_e872_ko_year_month.py"], ""),
    ("E873 — shared-year join only on the root frame", ["tests/test_e873_join_root_only.py"], ""),
    ("E875B — bare day-part words ask back", ["tests/test_e875_day_part_ask.py"], ""),
    ("E881 — DATABASE_URL only from env, lazy engine, import never raises", ["tests/test_e881_database_url_env.py"], ""),
    ("E882 — cut hint names the concrete next range", ["tests/test_e882_cut_hint_dated.py"], ""),
    ("E884 — find() length cap asks back instead of truncating", ["tests/test_e884_find_length_cap.py"], ""),
    # dot14 merge (S2): suites of DAT rounds E889/E894/E895/E898
    ("E889 — closed future-hour hint at the working-day start", ["tests/test_e889_closed_hour_hint.py"], ""),
    ("E894 — Korean year suffix read from ontology", ["tests/test_e894_year_suffix_source.py"], ""),
    ("E895 — bare year as a range endpoint (adapter only)", ["tests/test_e895_bare_year_endpoint.py"], ""),
    ("E898 — gio -> het_ca window reaches tier 4 when only the shift calendar is missing", ["tests/test_e898_hour_to_shift_end.py"], ""),
    ("E900 — quarter endpoints inside a khoang read as that quarter (vi/en/ko), 'thang 4/2025' stays a month", ["tests/test_e900_quarter_range.py"], ""),
    ("E900 — het_ca window shows the real end hour and end date from the adapter (PI + DS)", ["tests/test_e900_shift_end_hours_shown.py"], ""),
    ("E902 — one production-day start per turn (contextvar, default 06:00, minute-aware) read by lich_ca/shift_frame/scan_count", ["tests/test_e902_day_start_ctx.py"], ""),
    ("E903 — named periods: half-year, N months at the start/end of the year, month part and fiscal year ask back", ["tests/test_e903_named_periods.py"], ""),
    ("E915 — en day_text year group without backtracking, length guard for hieu_thoi_gian (ReDoS)", ["tests/test_e915_redos_day_en.py"], ""),
    ("E917A — comparison wording and disjoint days ask back, adjacent periods still merge (vi/en/ko)", ["tests/test_e917a_compare_disjoint_day.py"], ""),
    ("E904 — factory day start wired into every data turn of /analyze (Factory Configuration, reset after the turn)", ["tests/test_e904_day_start_wiring.py"], ""),
    ("E904 V2/V3 — Factory Configuration read only on data turns with a token, at most once per turn", ["tests/test_e904_day_start_no_extra_mes.py"], ""),
    ("E904 — serial count morning frame reads the turn day start (minute-aware)", ["tests/test_e904_dem_serial_day_start.py"], ""),
    ("E909 — doi_moc path reads the turn day start (window, closed end, E750 cut)", ["tests/test_e909_doi_moc_day_start.py"], ""),
    ("E910 — day_start.is_set() and serial-count fallbacks use the turn day start", ["tests/test_e910_day_start_is_set.py"], ""),
    ("E910 — future-hour hint closes at the turn day start", ["tests/test_e910_day_end_hint.py"], ""),
    ("E916 B10 — _validate drops group_by for tools declaring group_by: []", ["tests/test_e916_groupby_empty.py"], ""),
    ("E920 — reconcile notes a dropped split (find_mismatches + fragment)", ["tests/test_e920_dropped_split_note.py"], ""),
    ("E926 — dem_serial group_by line", ["tests/test_e926_dem_serial_line.py"], ""),
    ("E928 F1 — lazy day-start config wiring at the three grid points, shared TTL memo", ["tests/test_e928_lazy_day_start_config.py"], ""),
    ("E933-1 — cau() never returns a raw placeholder", ["tests/test_e933_no_raw_placeholder.py"], ""),
    ("E934-2 — ticket frame k carried into the checked frame", ["tests/test_e934_ticket_frame_k.py"], ""),
    ("E935-A — dem_serial split by shift", ["tests/test_e935_dem_serial_shift.py"], ""),
    ("E937 — station node counts every machine (DISTINCT serial + overlap)", ["tests/test_e937_station_multi_machine.py"], ""),
    ("E938 — ReDoS fixes in May day patterns and month_span list", ["tests/test_e938_redos_p1_p2.py"], ""),
    ("E939 F1b — warehouse ask-type gate before the day-start grid", ["tests/test_e939_gate_before_grid.py"], ""),
    ("E940 A1Q3 — listed contiguous months and years merge by real dates (H34)", ["tests/test_e940_a1q3_months_years.py"], ""),
    ("E940 A1Q — listed contiguous quarters merge by real dates (H34)", ["tests/test_e940_a1q_contiguous_quarters.py"], ""),
    ("E940 B1 — relative year and quarter", ["tests/test_e940_b1_relative_year_quarter.py"], ""),
    ("E940 C1 — comparison range asks back", ["tests/test_e940_compare_range_ask_back.py"], ""),
    ("E941 — Factory Configuration read never marks MES API origin", ["tests/test_e941_config_read_no_origin.py"], ""),
    ("E942 A1 — station production and OEE filtered by the station's running machines", ["tests/test_e942_station_production_oee.py"], ""),
    ("E948 F1b2 — machine ask-back gate before the day-start grid", ["tests/test_e948_machine_gate_before_grid.py"], ""),
    ("E949 A1Q2 — ky_lich listed periods with a separate year field", ["tests/test_e949_ky_lich_year_field.py"], ""),
    ("E937-B — machine class / process / line nodes count every machine (DISTINCT)", ["tests/test_e937b_class_multi_machine.py"], ""),
    ("E940 C2-V1 — two-period frame (hai_ky) at frame level", ["tests/test_e940_c2v1_two_period_frame.py"], ""),
    ("E940 C2-V2 — hai_ky plans run as two single-period runs", ["tests/test_e940_c2v2_two_runs.py"], ""),
    ("E940 C2-V3 — validated hai_ky carried to the real frame path", ["tests/test_e940_c2v3_real_frame.py"], ""),
    ("E959 — machine questions answer with parent station figures", ["tests/test_e959_machine_to_station.py"], ""),
    ("E962 — production-day axis for recent frames, yesterday hour windows", ["tests/test_e962_time_group.py"], ""),
    ("E967 — two runs for scan_count and single-day dem_serial pairs", ["tests/test_e967_two_runs_scan_dem.py"], ""),
    ("E969 — open period label not marked outside the period", ["tests/test_e969_open_period_label.py"], ""),
    ("E969B — listed years: contiguous / disjoint", ["tests/test_e969b_year_list.py"], ""),
    ("E970 — hai_ky adapter: unit group_by, cluster stray exemption, khoang two periods", ["tests/test_e970_hai_ky_adapter.py"], ""),
    ("E971 — hai_ky runs before multi-metric on the real select path", ["tests/test_e971_two_runs_real_select.py"], ""),
    ("E972 — hour spans anchored to the one hour-range cluster", ["tests/test_e972_hour_range_anchor.py"], ""),
    ("E975 — Factory Configuration read only for production-day turns", ["tests/test_e975_config_read_gate.py"], ""),
    ("E975B — every fake mes_gateway.request accepts the real signature", ["tests/test_e975b_fake_gateway_signature.py"], ""),
    ("E977 — dem_serial multi-day window", ["tests/test_e977_dem_many_days.py"], ""),
    ("E977B — hai_ky dem_serial with two multi-day periods", ["tests/test_e977b_two_multi_day_periods.py"], ""),
    ("E984 — duplicate resolved hai_ky periods ask back", ["tests/test_e984_two_period_same_hoi_lai.py"], ""),
    ("E986 — two day parts in one day ask back", ["tests/test_e986_two_day_parts.py"], ""),
    ("E994 — clear sentences: duplicate periods, dem_serial multi-day head", ["tests/test_e994_clear_sentences.py"], ""),
    ("E987 — week N / first / last week of month M", ["tests/test_e987_week_of_month.py"], ""),
    ("E989 M4 — same-tool answered turn keeps declared group_by", ["tests/test_e989_aggregate_any_dim.py"], ""),
    ("E989 C2 — loss_count charts drawn", ["tests/test_e989_chart_loss_count.py"], ""),
    ("B12-VET-V9 — R4.3 anchored to the conversation data topic (object and tool of the latest data turn) instead of the screen (GS E121); no budget raised", ["tests/test_b12_vet_v9.py"], ""),
    ("B12-VET-V10 — a clarify ticket that follows up, names a valid tool and misses only the object is equivalent to data with an empty object slot (GS E123): the checked frame is filled from the data topic and the plan loses missing [may]; any condition missing keeps the ask-back", ["tests/test_b12_vet_v10.py"], ""),
    ("B12-VET-V11 — R2.6 links the support question to R4.3 (GS E125/E126): asking if a quantity is supported is khai_niem only when R4.3 does not apply (no data topic); sentence_kind budget 3176 approved", ["tests/test_b12_vet_v11.py"], ""),
    ("B12-VET-V13 — nhap_kho contract excludes the nightly data-load batch job (GS E129): the do-not-use sentence names the nightly batch job that loads MES data, whatever name that data load goes by, as system data not goods into stock; contract ceiling 9950 pending GS approval via CAN-S2", ["tests/test_b12_vet_v13.py"], ""),
    ("B12-VET-V14 — tier-1 repair (GS E131): v3/v4 prompt pins updated to the V13 total 19987; context_manager comment drops the old field name; hieu_cau normalizes only via mo_hinh_mien ten_chuan, generic-object results identical before/after", ["tests/test_b12_vet_v14.py"], ""),
    ("DEM1-CUM-CHUNG-V1 — a data ticket still holding only a generic object phrase after the data-topic fill is rewritten as an ask-back missing the object (GS E136): no topic or a different-type topic asks back (vi/en/ko), a same-type topic still fills, a proper name keeps the old path, the legacy frame shape is untouched", ["tests/test_dem1_generic_object.py"], ""),
    ("KHOAN-TU-LOAI-KO-NGUON-SUA-V1 — object-type words in tool_selector come from the shared ontology source hieu_cau._object_type_phrases reads (ko station words ask back missing [may], vi/en unchanged, code and named station stay data, generic kho/line is the whole factory for a non-requires_one tool)", ["tests/test_tu_loai_nguon_chung.py"], ""),
    ("E138-KHE19-V1 — a generic object phrase the data topic cannot fill asks back in every language (GS E131/E156): the validator's phrase-name check recomposes Hangul and drops determiner tokens from the shared ontology reference words, and a topic-filled slot drops the args derived from the generic phrase", ["tests/test_e138_khe19_generic_slot.py"], ""),

    ("PR-BUILD — prompt lint: L0/405 overlap, uppercase allowlist, rule sources, budgets, spec match, --report, self-tests", ["tests/test_pr_prompt_lint.py"], ""),
    ("KHOAN-XACNHAN-NGAN-V3 — brief go-ahead confirmation after a data turn is du_lieu (R4.4, spec mode), plain acknowledgement stays chao_hoi, legacy hash + describe_turn unchanged", ["tests/test_xacnhan_ngan.py"], ""),
    ("1B-G6b — frame scope/display: khung.pham_vi -> _scope, ten_ma -> _display, wh scope beats wording, follow-up inheritance", ["tests/test_g6b_frame_scope_display.py"], ""),
    ("KHOAN-E312-A1-WH-SUA-V2 — wh gr/gi scope type from _scope only (E312/E554): missing or unknown type raises CauLoi wh_hoi_loai before any MES fetch, present type beats contradicting wording, raw_query None vs wording gives the same ask-back", ["tests/test_e312_a1_wh_scope.py"], ""),

    ("KHOAN-PHAMVI-PHRASE-V1 — LLM scope value written as a phrase resolves to its own key's code; unknown value is dropped with a warning", ["tests/test_pham_vi_phrase.py"], ""),

    ("PR-SCOPE — every khung.pham_vi key a tool can fill has an adapter branch reading it (_scope, never wording regex), shift note or filter", ["tests/test_pr_scope_routing.py"], ""),
    ("1B-G6b-v2/v3 — last_scope_frame wiring: previous validated frame stored at the single save point under its own key (multi-metric last_frame untouched), passed to kiem_khung, frame cache keyed by it, pham_vi catalogue rule in the frame prompt", ["tests/test_g6b_v2_inherit_wire.py"], ""),
    ("M3G-VONG-14 — next_scope_frame: one shared scope-frame law for data/about_result/chat/ask_back, display preference kept across turns, scope only from data turns (supervisor 06/11)", ["tests/test_next_scope_frame.py"], ""),
    ("1B.4 one brain — single state save point, turn record for every branch, period kind kept, mutations", ["tests/test_1b4_turn_record.py"], ""),
    ("GS E435 hotfix — /history assistant response has the same top-level keys and values as /analyze (5 paths x vi/en/ko), legacy messages in the same frame, no internal keys", ["tests/test_history_shape_matches_analyze.py"], ""),
    ("GS E441 hotfix 3 — table cells are scalars: intraday groups spread into Line | Output rows + total (vi/en/ko), safety latch in bao_dam_co_chu / finalize, old /history messages flattened", ["tests/test_table_scalar_cells.py"], ""),
    ("GS E452 hotfix 4 — reopened message in its TURN locale (stored locale, else the question's language, not the conversation's), serial count table labels vi/en/ko, raw-key labels of stored tables relabelled; 2 mutations", ["tests/test_turn_locale_labels.py"], ""),
    ("1B-G1 ask back — clarify kind, calculation without a table, missing union, data-built replies, mutations", ["tests/test_1b_ask_back_unclear.py"], ""),
    ("1B-G2 kind by context — about_result only with a table on screen, gop_y from the turn frame, prompt rules", ["tests/test_g2_kind_by_context.py"], ""),
    ("M3G-VONG-6 plan carries frame — a data plan carries its validated frame, so the inherited display mode reaches the semantic plan even without khung_luot", ["tests/test_plan_carries_frame.py"], ""),
    ("1B-G1 ambiguous phrase — ontology.ambiguous_phrases asks which tool, pins and how-to excluded", ["tests/test_g1_ambiguous_phrase.py"], ""),
    ("1B.5/1B.6 one brain — no gate overrides the LLM, 429 -> overloaded (never a period menu), one retry in cap", ["tests/test_1b56_one_brain_busy.py"], ""),
    ("1B-E32 intraday production decision carries the service period (from/to) next to factoryCode", ["tests/test_e32_intraday_decision.py"], ""),
    ("KHOAN-NGUON-LECH — production-number answers state their source (final-scan counting vs actuals per production order) and a next turn from the other source, same session/factory/day, adds one note with both turns' numbers, both sources and the shared reason", ["tests/test_nguon_lech_3228.py"], ""),
    ("1B gate F — named month/date from the selector frame -> right period ('tháng 9/2026' = whole month, vi/en/ko), mutations",
     ["tests/test_1b_named_period.py"], ""),
    ("1B gate F — multi-metric run asks again only when no period source exists (args fallback), mutation", ["tests/test_1b_period_in_args.py"], ""),
    ("PR-S2 (E39/E40) — deterministic rules in code: how-to chat, no model dates, shift keys, named month, own-period aggregate", ["tests/test_pr_s2_deterministic.py"], ""),
    ("1B gate F — only the frame metrics an entity is missing reach its plan (MUSE-R-1BF Q3)", ["tests/test_1b_frame_metrics_scope.py"], ""),
    ("E138-C0 — defect rate/count by dimension: truthful template provides, computed production join, grouping by plan entity", ["tests/test_e138c0_loi_line.py"], ""),
    ("KHOAN-35-C0-PROVIDES — template provides invariant: every provides metric has a column or computation in its template definition, computed steps resolve, mutations", ["tests/test_template_provides_invariant.py"], ""),
    ("E138-C5B — defect counts by defect code x line: separate code/name columns, unknown-line group + note, same matrix on plain and computed paths, two factories, warehouse flat rows, mutations", ["tests/test_e138c5b_loi_line_ma.py"], ""),
    ("1B gate F — H67 open period of actual figures cut at today on every path + one chokepoint in decide (MUSE-R-1BF2..5)", ["tests/test_1b_open_period_cut.py"], ""),
    ("1B gate F — time frame has one place khung.thoi_gian, stray args/top-level frame moved (supervisor 04/11), mutation", ["tests/test_1b_time_frame_place.py"], ""),
    ("1B gate F — factory name from the model resolved via the one factory source, unknown -> ask back, prod keys never mapped to test keys", ["tests/test_1b_factory_name.py"], ""),
    ("LUAT 1.13 rule 10 — Claude Haiku channel first, original Groq payload only on Claude failure, key never logged", ["tests/test_claude_channel.py"], ""),
    ("DEM4 cache log — one [LLM-usage] line per Claude turn (ms/input/cache_read/cache_write/output), missing fields -> 0, no key, mutation", ["tests/test_dem4_cache_log.py"], ""),
    ("HOA-e470fff — hoà giải bất biến: câu tối thiểu B106 lấy từ khung_tra_loi (BÀI 49), tập mã lỗi MES một nơi cho bộ chấm eval; 6 đột biến", ["tests/test_hoa_e470fff.py"], ""),
    ("HOA-e470fff tester — /analyze thật 1 / 0 dòng × vi/en/ko/ngôn ngữ lạ, 3 mã lỗi MES vào bộ chấm eval, không còn mã viết tay trong run_eval, vòng import", ["tests/test_hoa_e470fff_tester.py"], ""),
    # ~2 s, adapter that + mes_gateway gia (khong MES / Groq / kho)
    ("Lệnh SX gửi factoryPk theo nhà máy — TMS/DJVN, không nhà máy, env hỏng, cổng kho, đột biến (B53b3)",
     ["tests/test_b53b3_factorypk.py"], ""),
    # ~5 s, POST /analyze qua TestClient (MES / Groq / kho gia; khong DB / Groq / MES that)
    ("Hỏi sâu vào chat — luật định tuyến, cổng token/DW, H7 cắt kỳ, 2 bảng nghi phạm (B11b2)",
     ["tests/test_hoi_sau_chat.py"], ""),
    ("Hỏi sâu thiếu chi_so — hỏi lại hs_tham_so, bất biến theo raw_query (E312)", ["tests/test_e312_hoisau_missing_chiso.py"], ""),
    # ~5 s, POST /analyze qua TestClient (kho / Groq gia; khong DB / Groq / MES / kho that)
    ("Độ mới dữ liệu từ kho + chặn chat tự nêu ngày/số — vi/en/ko, kho tắt/lỗi, đột biến (B58)",
     ["tests/test_b58_do_moi.py"], ""),
    # ~10 s, kho that chi doc qua docker exec sun_dw (bo qua neu khong co), TestClient (Groq / Redis gia)
    ("B58 tester — ngày đúng kho thật, nguồn hỏng/timeout/lộ DSN, 3 nhánh chat qua guard, ngày tương đối, đột biến",
     ["tests/test_b58_tester.py"], ""),
    # <1 s, chi ham loc + AST app.py (khong Groq / MES / DB)
    ("Lọc chat theo nhóm mốc thời gian (tuyệt đối/tương đối vi/en/ko, năm dính chữ), guard trong _chat_via_llm (B58 sửa v1)",
     ["tests/test_b58_moc_tuong_doi.py"], ""),
    # ~3 s, POST /analyze qua TestClient (Groq gia; khong Groq / MES / Redis that)
    ("B58 tester vòng 2 — mốc tương lai bịa chưa lọc, câu trả lời thật từ bảng không mất, mọi lối gọi route_llm qua guard",
     ["tests/test_b58_tester2.py"], ""),
    # <1 s, chi ham loc (khong Groq / MES / DB)
    ("B58 echo — guard giu so / ky / nam / ngay chi nhac lai cau hoi hien tai, tung lan xuat hien (KHOAN-B58-ECHO-V1)",
     ["tests/test_b58_echo_question.py"], ""),
    ("B58 date echo — guard giu ngay/thang chi nhac lai cau hoi theo gia tri, vi/en/ko, hom qua (KHOAN-B58-0610-V1)",
     ["tests/test_b58_date_echo.py"], ""),

    # ~5 s, POST /analyze qua TestClient (LLM gia bat payload; khong Groq / MES / DB / Redis that)
    ("Chat LLM: không hướng dẫn thao tác màn hình MES (vi/en/ko) + lịch sử hội thoại ≤ 6 lượt, hỏng không lỗi (B86 + B88)",
     ["tests/test_b86_b88.py"], ""),
    # ~5 s, POST /analyze qua TestClient + DB gia bat SQL (khong Groq / MES / DB / Redis that)
    ("Chat LLM B86 + B88 tester — injection/role lạ trong lịch sử, tin dài, unicode, rid trùng, DB lỗi, quyền phiên",
     ["tests/test_b86_b88_tester.py"], ""),
    # ~3 s, Python thuan + chan_so voi LLM gia (khong Groq / MES / DB / Redis)
    ("Tầng 7 so nhãn kỳ trong câu trả lời với from/to đã chạy, lệch → chặn như số lạ (vi/en/ko, #1874) (B87)",
     ["tests/test_b87.py"], ""),
    # tester S1t 96aec72: 138 ca + 9 dot bien (LLM gia, 0 Groq / MES / DB)
    ("B87 tester — nhãn kỳ con trong kỳ hợp lệ, ngày không năm theo năm kỳ, câu hỏi không cho qua, viết lại luôn kiểm kỳ",
     ["tests/test_b87_tester.py"], ""),
    # tester S1t2 7d5060a: 214 ca + 8 dot bien — vat nam, bien, ky tuong lai, 2 ky, ngay khong nam khi ky nam truoc
    ("B87 tester 2 — kỳ vắt năm/biên/tương lai một phần/so 2 kỳ, ngày không năm khi kỳ năm trước, viết lại vẫn lệch → câu mẫu",
     ["tests/test_b87_tester2.py"], ""),
    # ~10 s, synthesis LLM gia + POST /analyze qua TestClient (Groq / planner / Redis / MES gia) + 2 dot bien
    ("Tầng 6 khung kỳ do mã dựng + thứ tự cố định khung→trả lời→ghi chú→bộ lọc, gộp cảnh báo OP, 'chưa hỗ trợ' theo ngôn ngữ (B98+B101)",
     ["tests/test_b98_synthesis.py"], ""),
    # ~2 phut: /analyze (LLM gia o groq_keys, MES gia, dong ho co dinh) + 7 dot bien chay ban sao Backend trong mkdtemp
    ("B98+B101 tester S1T: trình tự 4 phần mọi nhánh (LLM/dự phòng/rỗng/dừng máy/serial/truy vết/bảng cũ/ngưỡng), kỳ đúng, gộp cảnh báo, chặn số giữ khung, không lộ khoá nội bộ, 7 đột biến",
     ["tests/test_b98_tester.py"], ""),
    # ~2-3 phut: bo dung + /analyze (LLM gia chet / so la) + 7 dot bien chay ban sao Backend trong mkdtemp
    ("BÀI 49: MỘT bộ dựng câu không qua LLM (khung_tra_loi) cho dự phòng LLM chết và câu mẫu chặn số — nguồn ngưỡng (anh đặt / đã duyệt), xếp hạng, kỳ mở, vi/en/ko, 7 đột biến",
     ["tests/test_b49.py"], ""),
    # ~7-8 phut: AST toan app + bo dung + /analyze (429 / KIEM_SO_CHAN / ky mo / bang cu) + 14 dot bien trong mkdtemp
    ("BÀI 49 tester S1T: đúng MỘT nơi dựng dòng nhận định (AST toàn app, kể cả đường bảng cũ), nguồn + giá trị ngưỡng, đếm độc lập, vi/en/ko, kỳ mở, bất biến số, /analyze 429 + KIEM_SO_CHAN + bảng cũ LLM rỗng, 14 đột biến",
     ["tests/test_b49_tester.py"], ""),
    # <1 s, DB gia bat SQL
    ("Lịch sử chat chỉ lấy hội thoại của người hỏi (lọc user_id, ẩn danh = IS NULL) (B88 quyền)",
     ["tests/test_b88_quyen.py"], ""),
    # ~5 s, POST /analyze qua TestClient (Groq / Redis gia; khong Groq / MES / Redis that)
    ("Ngữ cảnh hội thoại tất định — line từ câu, chiều tháng, câu chờ kỳ, decision.filters (B53b1)",
     ["tests/test_b53b1_ngu_canh.py"], ""),
    # ~3 s, POST /analyze qua TestClient (Groq / Redis gia; khong Groq / MES / Redis that)
    ("Ngữ cảnh hội thoại tất định — tester vòng 1: song song, Redis lỗi, 2 lần hỏi lại, T8/tháng này (B53b1)",
     ["tests/test_b53b1_ngu_canh_tester2.py"], ""),
    # <1 s, Python thuan (YAML ten goi that, khong LLM / MES / DB)
    ("Tên gọi LLM đặt vào params (ROTOR A → RA01), lọc nhà máy, khoá bộ chấm TG06 (B07g)",
     ["tests/test_b07g_ten_goi.py"], ""),
    # <1 s, Python thuan (YAML ten goi that, khong LLM / MES / DB)
    ("Tên gọi LLM — kiểm thử độc lập: thứ tự nhà máy plan.params, va chạm tên YAML, ten sai LLM giữ nguyên (B07g)",
     ["tests/test_b07g_tester.py"], ""),
    # <1 s, Python thuan (YAML ten goi that, khong LLM / MES / DB)
    ("Tên gọi — LLM cắt đuôi mã (ASS → ASSB, ARM → ARMC), mã thật người gõ giữ, 0/1/≥2 mã (B07c1)",
     ["tests/test_b07c1_ma_bi_cat.py"], ""),
    # <1 s, Python thuan (YAML ten goi that, khong LLM / MES / DB)
    ("Tên gọi cắt đuôi — kiểm thử độc lập: mã thật ARMA/ASSA giữ, nhà máy lạ, None/rỗng, kiểu lạ (B07c1)",
     ["tests/test_b07c1_tester.py"], ""),
    # ~3 s, ham thuan + POST /analyze qua TestClient (MES / Groq / Redis gia)
    ("Chỉ ra top-1 tất định — H03/H05/H06, hoà, plan 0, NaN, thiếu tháng, T8, khoá câu chờ theo user (B53b2)",
     ["tests/test_b53b2_chi_ra_top.py"], ""),
    ("Chỉ ra top-1 tất định — kiểm thử độc lập: T2..T7 mơ hồ, chiều 'không đạt', bảng cũ bị cắt (B53b2)",
     ["tests/test_b53b2_tester.py"], ""),
    ("Chỉ ra top-1 tất định — kiểm thử độc lập vòng 2: cặp T2..T7, T8 T9 T10, cờ bảng cắt N/N+1, xoá lịch sử (B53b2)",
     ["tests/test_b53b2_tester2.py"], ""),
    ("Mốc thời gian month_span — kiểm thử độc lập vòng 3: nối \"->\", \"tháng X đến tháng Y\" không \"từ\", "
     "đảo chiều có/không năm, đột biến guard (B53b2)",
     ["tests/test_b53b2_tester3.py"], ""),
    # ~2 s, ham thuan time_expressions.find (khong Groq / MES / Redis)
    ("Khoảng tháng theo nhóm — {T8, tháng 8, 08/2026} × năm × nối chung × thuận/đảo/vắt năm, "
     "'T1 năm nay', đột biến (B53b2b)",
     ["tests/test_b53b2b_khoang_thang.py"], ""),
    ("Khoảng tháng — tester vòng 1 độc lập: bug abbr thiếu \"năm\"/\"-\" cho năm đầu (roi về "
     "month_year đơn, mất \"đến ...\"), ranh 31/12-01/01, âm (B53b2b)",
     ["tests/test_b53b2b_tester.py"], ""),
    # ~3 s, ham thuan + POST /analyze qua TestClient (planner / Groq / Redis gia), dot bien trong mkdtemp
    ("Chỉ ra top-1 trên bảng computed (plan_qty / actual_production_qty) — H05 CA01, H06 PR01, hoà, "
     "trộn tên cột, line×tháng, đột biến (B53b5)",
     ["tests/test_b53b5_cot_computed.py"], ""),
    ("Chỉ ra top-1 trên bảng computed — kiểm thử độc lập: tên cũ NaN/inf che tên mới hợp lệ, limit > số dòng không bị coi là cắt (B53b5)",
     ["tests/test_b53b5_tester1.py"], ""),
    ("Chỉ ra top-1: tên cột trước hỏng (NaN/inf/rác/bool) thì rơi qua tên sau hợp lệ, theo lớp + đột biến (B53b5 vòng 2)",
     ["tests/test_b53b5_lay_so.py"], ""),
    ("Chỉ ra top-1 — kiểm thử độc lập (tester2): Decimal ở tên mới (plan_qty/actual_production_qty) bị _so() "
     "loại oan như rác, trái quy ước Decimal-là-số của planner.py/dw_reader.py (B53b5 vòng 2)",
     ["tests/test_b53b5_tester2.py"], ""),
    ("Chỉ ra top-1: Decimal là số (NaN/sNaN/Infinity/quá lớn → bỏ, kiểu lạ khác vẫn bỏ) + đột biến (B53b5 vòng 3)",
     ["tests/test_b53b5_decimal.py"], ""),
    # ~3 s, ham thuan + POST /analyze qua TestClient (planner / Groq / Redis gia) + bo cham tren snapshot gia
    ("Chỉ ra top-1 trên bảng dừng máy / lỗi / OEE (H04.2, H10.2, H14.2, H11.2, H12.2), câu 'nhất' không xếp hạng, "
     "hoà, NaN/âm/chuỗi số, hai nhà máy; bộ chấm bỏ dòng ℹ️ + đáp án defect_by_line/oee_by_line (B53e1, B53e5)",
     ["tests/test_b53e1_chi_so_nhat.py"], ""),
    ("Top-1 dừng máy / lỗi / OEE — kiểm thử độc lập: câu 'nhất' không xếp hạng, rows rác, đáp án cũ không đổi, dòng ℹ️ (B53e1/B53e5)",
     ["tests/test_b53e1_tester.py"], ""),
    # ~3 s, ham thuan + POST /analyze qua TestClient (planner / Groq / Redis gia)
    ("Giữ ngữ cảnh hội thoại: 'máy đó' → mã máy vừa chỉ ra, hỏi sâu dùng line của máy (H10.3/H10.4), "
     "'theo model thì sao?' sau đổi nhà máy (H07.4), 'why?' giữ tiếng Anh (H08.4); Redis tắt/lỗi như cũ (B53e234)",
     ["tests/test_b53e234_ngu_canh.py"], ""),
    ("Giữ ngữ cảnh hội thoại — kiểm thử độc lập (B53e234)", ["tests/test_b53e234_tester.py"], ""),
    ("Nạp thiếu productionOrder không pk + 4 lỗi vặt B53a5v (B53a6)", ["tests/test_b53a6_nap_khong_pk.py"], ""),
    ("Nạp thiếu không pk — kiểm thử độc lập (B53a6)", ["tests/test_b53a6_tester.py"], ""),
    ("Nạp thiếu không pk — kiểm thử độc lập vòng 2 (B53a6)", ["tests/test_b53a6_tester2.py"], ""),
    ("Nạp thiếu không pk — kiểm thử độc lập vòng 3 (B53a6)", ["tests/test_b53a6_tester3.py"], ""),
    ("Chạy toàn bộ — quá giờ/song song", ["tests/test_run_all.py"], ""),
    ("Chạy toàn bộ — CÁCH LY (CT4e): bộ trong cach_ly.txt vẫn chạy, in riêng, không tính đỏ; quá 72 giờ đỏ lại; "
     "dòng sai định dạng / tên lạ / ngày tương lai → đỏ", ["tests/test_cach_ly.py"], ""),
    ("1B gate F — retired suites (retired.txt): not run, file kept, --chi still runs one; bad list → red; "
     "no guard suite retired", ["tests/test_retired.py"], ""),
    # Python thuan nhung ~10 s va sinh nhieu tien trinh -> cho vao nhom chay song song
    ("Chạy toàn bộ — kiểm thử độc lập", ["tests/test_run_all_kiemthu.py"], "docker"),
    # ~30 s, chay lai test_run_all.py trong tien trinh con -> nhom chay song song
    ("Chạy toàn bộ — mọi bộ in dòng kết quả đọc được, cả nhánh hỏng (B05o, kiểm thử độc lập)",
     ["tests/test_tester_b05o.py"], "docker"),
    ("B03sb — kiểm thử độc lập", ["tests/test_b03sb_kiemthu.py"], "docker"),
    # ~2-4 phut: container tam, phien psql cua check_db bi pha (dau moc, NOTICE, restart/kill container, song song)
    ("Dựng mes_core — phiên psql giữ mở của --check bị phá (B05r, kiểm thử độc lập)",
     ["tests/test_tester_b05r.py"], "docker"),
    # <1 s, chi doc van ban SQL + build_core.FORBIDDEN_* (khong kho / MES / Groq)
    ("SQL đo nhãn SP ↔ lô vật tư chỉ đọc — SELECT/WITH, cột cấm, lọc nhà máy, đột biến (B10b-0)",
     ["tests/test_do_b10b0_tinh.py"], ""),
    # <1 s, dung lai bo kiem cua B10b-0 + luat PO (id, nha may), nhan SP song, fact loc nha may / GI production
    ("SQL đo cạnh nhãn SP → PO → lô qua GI production chỉ đọc — PO (id, nhà máy), nhãn sống, đột biến (B10b-0b)",
     ["tests/test_do_b10b0b_tinh.py"], ""),
    # ~2-3 phut: container tam, hai DB raw fixture + sun_core; dung / --check / dot bien core_96
    ("Xác nhận lắp ráp theo nhãn serial — state, scan mồ côi/của dòng xoá, DJVN rỗng, view core.* (B10b-0c)",
     ["tests/test_build_core_serial_verif.py"], "docker"),
    # <1 phut: tester bo sung — bang rong, so am, ranh gioi nam, nha may la, bang con lech nha may chinh no
    ("Xác nhận lắp ráp theo nhãn serial — tester: bảng rỗng, số âm, ranh 31/12–01/01, nhà máy lạ, bảng con lệch "
     "nhà máy (B10b-0c)",
     ["tests/test_build_core_serial_verif_tester.py"], "docker"),
    ("B10b-1a — graph thực thể PO/GI (kg_tt_node / kg_tt_edge): tính tay TMS/DJVN, nhãn/đợt in DELETED, PO DELETED / "
     "nhà máy khác / trước go-live, nhãn VT không lô, độ phủ M1/M4; đột biến bỏ lọc / bỏ nhà máy / đảo chiều / "
     "n_rows + 1 / đổi kiểu / tính lại bỏ lọc PO; kg_node/kg_edge cũ không đổi",
     ["tests/test_build_core_kg_tt.py"], "docker"),
    # ~3 phut: co TMS (2 trieu nhan), fact_* khong thong ke nhu trong build; dot bien bo ANALYZE bi huy o 60 s (B63)
    ("B63 — kg_tt nhanh ở cỡ TMS khi fact_* chưa có thống kê: ANALYZE trước kg_tt_node / kg_tt_edge, EXPLAIN không nối "
     "chỉ theo nhà máy, < 60 s, số y hệt bản cũ (bảng rỗng, hai nhà máy id trùng); đột biến bỏ ANALYZE → HONG",
     ["tests/test_build_core_kg_tt_nhanh.py"], "docker"),
    # <1 s, run gia mo phong tung cau SQL (khong DB / Groq / MES)
    ("B10b-2a — truy vết xuôi/ngược (thuần): đầu vào xấu trước SQL, nhãn không có / chỉ ở nhà máy kia / không PO, "
     "id trùng hai nhà máy, trần + bị cắt, lô ở nhiều PO, độ chắc thang/qua_po/theo vật tư; SQL lọc nhà máy, LIMIT $n",
     ["tests/test_truy_vet.py"], ""),
    # ~2 phut: container tam, hai DB raw + sun_core, SQL that qua PREPARE / EXECUTE, dot bien SQL
    ("B10b-2a — truy vết trên SQL thật (core.kg_tt_*): tính tay + truy vấn độc lập, id trùng FAC01/DJVN1, chuỗi độc "
     "qua $n; đột biến bỏ lọc nhà máy / trần - 1 / đảo chiều cạnh",
     ["tests/test_truy_vet_db.py"], "docker"),
    # ~2 phut: tester doc lap (thuan + container tam)
    ("B10b-2a tester — truy vết: 9 câu SQL đều lọc nhà máy, mã nhãn/lô trùng FAC01/DJVN1 không lẫn, độ chắc + NCC theo "
     "vật tư, trần 1/5000 + bị cắt, PO không nhãn VT, đầu vào xấu trước SQL, NCC khớp truy vấn độc lập",
     ["tests/test_truy_vet_tester.py"], "docker"),
    # ~5 s, POST /analyze qua TestClient (MES / Groq / kho gia, run gia cua test_truy_vet; khong DB / Groq / MES)
    ("B10b-2c — truy vết vào chat: luật định tuyến (ca âm hỏi sâu / tra kho / câu có 'lô' 'nhãn'), hỏi lại mã, mã "
     "điều khiển / > 100 ký tự, SQL ngoài danh sách trắng bị chặn, 'có thể đã dùng' + NCC theo vật tư, bị cắt / "
     "không tìm thấy / không nối được, FAC01 không thấy DJVN1, cổng kho hỏng → đường cũ, 0 lượt LLM",
     ["tests/test_truy_vet_chat.py"], ""),
    ("KHOAN-412 V2 (A) — tang du lieu truy vet serial goi thang ham: E178 noi scan_id sang fact_production_scan, DJVN danh sach khai bao [ASSB, ARMB], dem PO theo ngay quet gio VN khong plan_date",
     ["tests/test_412_data_layer.py"], ""),
    ("KHOAN-412 V3 (7.5) - serial production-chain trace in chat: ticket serial -> ten serial_no / chieu serial, service + dw_reader serial path, tvs_* answers vi/en/ko, every acceptance edge, BAI 54 user Bearer on every MES turn",
     ["tests/test_412_serial_trace.py"], ""),
     ("KHOAN-412-DOC-V1 — serial trace: mid-station scans without a production row (LEFT JOIN, PO from the first scan with one, no-PO sentence) + both-factory search when no factory is explicit (ask back when in both, not found naming both, 4-turn chain ignores the session factory)",
      ["tests/test_412_doc_v1.py"], ""),

    ("KHOAN-76 V2 (7.6) - lot layer: thin fact_serial_lot from the label -> detail lot rule, truy_vet_lot reader (lot of a serial, serials in a lot, seq gaps), 5 mutants",
     ["tests/test_76_lot_layer.py"], ""),
    ("KHOAN-76 V3 (7.6) - thin fact_serial_defect (label factory key) + has_defect True / None (PO model-registered defects, DJVN line outside [ASSB, ARMB]) / False, 7 mutants",
     ["tests/test_76_serial_defect.py"], ""),
    ("KHOAN-TRACE-LOT-SQL-V1 - sql_serials_in_lot loc lo truoc roi moi sap xep/LIMIT (CTE MATERIALIZED, EXISTS defect di du index (factory, label_id)): cu = moi tren fixture postgres that, EXPLAIN khong Index Scan (node_type, code), buffer moi < cu; count/seqs khong doi",
     ["tests/test_trace_lot_sql_plan.py"], ""),
    ("KHOAN-KG-TRUYVET-XUOI-V1 - sql_nhan_sp_cua_po / sql_nhan_vt_cua_po dung som theo PO (LATERAL tung PO, ORDER BY p.po, Incremental Sort): cu = moi tren fixture dict (nhieu PO, 1 cap nhieu canh, PO khong nhan, LIMIT cat giua PO, ma trung, 2 nha may), ghim hinh dang SQL, 3 dot bien",
     ["tests/test_kg_trace_forward_sql.py"], ""),

    ("KHOAN-76 V4 (7.6) - same-lot answer in chat: ticket cung_lo -> _validate -> truy_vet_service same_lot (counts True / None / False, k/N cut, notes, factory), 5 mutants",
     ["tests/test_76_same_lot_chat.py"], ""),
    # ~5 s, tester B10b-2c: ca co tinh lam hong (cau thuong co lo / nhan / trace, ma SQL / dau nhay, do chac, nha may, 0 LLM, index)
    ("B10b-2c tester — truy vết trong chat: câu thường 'lô' 'nhãn' 'trace' không bị bắt nhầm, mã có dấu nháy / SQL / rỗng / dài, "
     "không 'đã dùng' trần cho cạnh qua_po, NCC theo vật tư không biết lô, FAC01 không lộ DJVN1 (lô trùng tên), 0 lượt LLM, "
     "index lot_no, ghim danh sách công cụ",
     ["tests/test_b10b_2c_tester.py"], ""),
    # <1 s, chi stdlib + ma repo; tester so ban cu 8a61f62 (git show vao mkdtemp)
    ("MUSE-C5 — tiêu đề bảng truy vết nhãn VT: trung tính khi xuôi / thẳng, 'có thể đã dùng' chỉ khi qua PO / lạ",
     ["tests/test_truy_vet_tieu_de_muse.py"], ""),
    ("MUSE-C5 tester — so cũ/mới _truy_vet_tables + ca phá tiêu đề bảng nhãn VT",
     ["tests/test_truy_vet_tieu_de_muse_tester.py"], ""),
    ("B10b-2d — truy vết: cổng kho hỏng (kho tắt / DwUnavailable / lỗi kết nối / snapshot / kết quả lạ) → câu cố định vi/en/ko, "
     "0 lượt LLM, không số; tiêu đề bảng nhãn VT chỉ 'có thể đã dùng' cho cạnh suy qua PO; đột biến đỏ",
     ["tests/test_b10b_2d.py"], ""),
    ("B10b-2d tester (S3) — cổng kho hỏng ở câu truy vết: 16 kiểu hỏng × chiều × ngôn ngữ → câu cố định, 0 LLM, không số; locale lạ; cổng do câu hỏi giữ đường cũ; đột biến",
     ["tests/test_b10b_2d_tester.py"], ""),
    # <1 s, run gia mo phong tung cau SQL (khong DB / Groq / MES)
    ("B10b-3a — lan nghi phạm (thuần): đầu vào xấu trước SQL (nhà máy / po_ids / nhãn NBSP, zero-width / cụm / "
     "buoc-nhanh-tran biên), cụm lỗi luật core_35, hub chặn động + bi_cat, ranh nhánh N/N+1, vòng, trần, id trùng "
     "FAC01/DJVN1, line/model/ca chỉ là thuộc tính; rel đối chiếu build_core; đột biến nhánh + 1 / cho line đi tiếp",
     ["tests/test_lan_nghi_pham.py"], ""),
    # ~3-6 phut (do 10/10 luc 113 tai ~14): container tam, sun_core + do thi gia 3 hub (20k PO line / model,
    # 50k nhan VT), SQL that qua PREPARE / EXECUTE, dot bien
    ("B10b-3a — lan nghi phạm trên SQL thật: 3 bước có hub < 5 s, mỗi nút ≤ nhánh, tổng ≤ trần, tính tay + truy vấn "
     "độc lập, id trùng FAC01/DJVN1; đột biến bỏ lọc nhà máy / bỏ trần nhánh / cho line đi tiếp / nhánh + 1",
     ["tests/test_lan_nghi_pham_db.py"], "docker"),
    # <1 s, tester: lan() so voi BFS doc lap tren 300 do thi ngau nhien (id trung hai nha may, hub, vong, nut mat ma)
    ("B10b-3a tester — lan nghi phạm: lan() == BFS độc lập 300 đồ thị ngẫu nhiên, trần là tập con, 59 đầu vào xấu "
     "không chạy SQL, SQL lọc nhà máy + chỉ đọc, hub/line/model không lọt biên, độ chắc đủ",
     ["tests/test_lan_nghi_pham_tester.py"], ""),
    # ~25 s: container tam, bang kg_* toi thieu, may cua tram tren SQL that (nguoc, line, khong quet, hub, tran, id trung, 30k PO < 5 s)
    ("B10b-3a2 tester — trạm → máy trên SQL thật: máy không kéo trạm, máy của line/process/trạm không quét không ra, "
     "trạm hub chỉ ra máy, id trùng FAC01/DJVN1, trần cắt máy, 30.000 PO + 3.000 máy < 5 s, đột biến MAY_NGOAI_HUB",
     ["tests/test_lan_nghi_pham_tester_db.py"], "docker"),
    # ~10 s, khong Groq/MES: ky lien gop / ky roi hoi lai (H34), quy ngoai 1..4, 0 ky, qua nam, ma dinh ngay, ReDoS
    ("B65-8 L1 — parser thời gian: kỳ liền/rời H34, quý sai, 0 kỳ, đầu/cuối năm, mã SN, gạch Unicode, ReDoS",
     ["tests/test_b65_8.py"], ""),
    # vai s, tester: 178 ca bien parser thoi gian B65-8
    ("B65-8 L1 tester — parser thời gian: 178 ca biên (năm tương đối, nửa năm, kỳ rời, ReDoS)",
     ["tests/test_b65_8_tester.py"], ""),
    # vai s, tester L2: "nay" giua cau, khung gio, ky tuong lai (cau co dinh)
    ("B65-8 L2 tester — 'nay' giữa câu, khung giờ (phút/ngày đi kèm), kỳ tương lai 'chưa tới'",
     ["tests/test_b65_8_l2_tester.py"], ""),
    # ~12 s, khong Groq/MES: to hop dau noi x dang gio x buoi x ngay — khung gio khong bao gio thanh ca ngay
    ("B65-8 L2 vòng sửa 3 — khung giờ theo lớp: ~12.000 tổ hợp dấu nối × giờ đầu/cuối (thiếu đơn vị, 7.00, 7g) × "
     "buổi (chiều/tối/pm/trưa/đêm, trước/sau) × ngày: đọc đúng hoặc hỏi lại, không bao giờ cả ngày; ReDoS",
     ["tests/test_b65_8_l2.py"], ""),
    # <1 s, khong Groq/MES: hoi quy B65-8 L2 — dai so do ("0.25-8 mm", "1.30-2 kg") khong thanh khung gio
    ("B65-8d — số đo thập phân / dải kèm đơn vị đo (mm, kg, %, độ, V, m/s, USD…) không thành khung giờ; "
     "'h.mm' phút ≠ 00 chỉ là giờ khi vế kia chắc là giờ; 7:30-9, 7h-9h, 8.30-9.30 vẫn là khung",
     ["tests/test_b65_8d.py"], ""),
    # <1 s, khong Groq/MES: ca pha cua tester B65-8d (don vi la, ranh gioi nam, "2-5 g", "7.30-9 am")
    ("B65-8d tester — số đo kèm đơn vị lạ không thành khung giờ; khung thật vẫn đọc; '2-5 g' hỏi lại",
     ["tests/test_b65_8d_tester.py"], ""),
    # <1 s, khong Groq/MES: khung hai ve tran co tu buoi sat cum ("sang 7-9 hom qua") doc theo buoi
    ("B65-8e — 'sáng 7-9', '7-9 tối', '7-9 in the morning', '오전 7-9시' đọc theo buổi; buổi mâu thuẫn → hỏi lại; "
     "'line 7-9' trơn và dải có đơn vị đo vẫn không là khung giờ",
     ["tests/test_b65_8e.py"], ""),
    # <1 s, khong Groq/MES: B65-8b-b — "tu dau thang 9 toi nay" dung thang 9; ngay tran + khung gio chu so; "20/9 ca sang"; "2.5 may"
    ("B65-8b-b — 'từ đầu tháng 9 tới nay'/'since early September' = 01/09→hôm nay; '31/12 8.30-9.30'; '20/9 ca sáng' là ngày; "
     "'2.5 máy chạy'/'10.5 NG' không là ngày; '다음 주요' không là tuần sau",
     ["tests/test_b65_8b_b.py"], ""),
    # <1 s, khong Groq/MES: tester B65-8b-b — thang 13/tuong lai/giua-cuoi, khung gio 31/12, ca 1-3, may/NG, han, ReDoS 50k
    ("B65-8b-b tester — 'từ đầu tháng N tới nay' đúng N (cả biên năm); giữa/cuối/tháng 13 không đọc; khung 8.30-9.30 sau ngày trần; "
     "'20/9 ca sáng'; '2.5 máy'; '다음 주요'",
     ["tests/test_b65_8b_b_tester.py"], ""),
    # <1 s, khong Groq/MES: B79 — "tu dau thang N" (khong "toi nay") = 01/N..hom nay; duoi la -> hoi lai (danh sach trang)
    ("B79 — 'từ đầu tháng N' không 'tới nay' = 01/N→hôm nay; khoảng hai đầu không bị nuốt; ko '10월 초부터'; đuôi hợp lệ",
     ["tests/test_b79.py"], ""),
    ("B79 tester — lớp 'từ đầu tháng N' + mã model/line/ca; không dấu, hoa thường, en, ko",
     ["tests/test_b79_tester.py"], ""),
    ("B79 v2 tester — since_month còn đuôi (mốc khác / từ kết thúc / loại trừ / so sánh / năm / ngày) → hỏi lại",
     ["tests/test_b79v2_tester.py"], ""),
    ("B79 v3 tester — đuôi thời gian chưa liệt kê (giờ, 7d, FY25, H1, thứ…) → hỏi lại, không bỏ đuôi im lặng; ReDoS",
     ["tests/test_b79v3_tester.py"], ""),
    ("B79 v4 (MUSE-C26) — danh sách trắng đuôi since_month: mã chỉ sau danh từ thực thể, HOA chỉ tên nhà máy/chỉ số; ≥ 60 đuôi lạ; ReDoS 20k",
     ["tests/test_b79v4.py"], ""),
    ("B79 v4 tester — đuôi giờ/ca/tuần/loại trừ/HOA lạ/ZWSP × 4 tiền tố (443 ca) + ReDoS 20k",
     ["tests/test_b79v4_tester.py"], ""),
    ("B79b — phần ĐẦU câu trước since_month theo danh sách trắng: loại trừ / giờ / kỳ khác (vi, không dấu, en, ko) → hỏi lại; chỉ số / nhà máy / thực thể + mã / từ hỏi giữ 01/N → hôm nay",
     ["tests/test_b79b.py"], ""),
    ("B79b tester S3 — đầu câu: loại trừ khác / giờ / kỳ khác / số lạ → hỏi lại; đầu hợp lệ đa dạng giữ 01/N → hôm nay; ReDoS 20k",
     ["tests/test_b79b_tester.py"], ""),
    # <1 s, khong Groq/MES: tester S3 cua B65-8e (ca 'nen sua sau' con HONG co chu y -> S1 quyet)
    ("B65-8e tester S3 — buổi + hai vế trần + đơn vị ngày/tháng (오후 7-9월) không thành khung giờ; night 9-11 không giờ sai",
     ["tests/test_b65_8e_tester.py"], ""),
    # <1 s, khong Groq/MES: B65-8f bang don vi ngay/thang/thoi luong x vi/en/ko x co/khong buoi
    ("B65-8f — mọi đơn vị ngày/tháng/tuần/năm/giờ-phút (vi/en/ko) sau '7-9' + buổi không thành khung giờ; 7-9시/7-9h vẫn là giờ",
     ["tests/test_b65_8f.py"], ""),
    # ~13 s, khong Groq/MES: so voi goc aba9a07 (fixture) ~8.000 cau -> 0 LUI (chu don vi mo dau moc khong roi ve ca ngay/ky)
    ("B65-8f vòng 2 — 'sáng 7-9 ngày hôm qua', 'chiều 1-3 ngày 15/10', 'tuần sau/này', day before yesterday giữ khung giờ gắn mốc "
     "hoặc hỏi lại, 0 lùi so với aba9a07; đơn vị thật trần không là giờ; ReDoS 20k < 1 s",
     ["tests/test_b65_8f_v2.py"], ""),
    # ~11 s, khong Groq/MES: buoi bi bo im lang (thap phan, buoi sau moc, khong dau) -> hoi lai; so voi goc 91ea6ae chi doi sang ASK
    ("B65-8g — buổi + mốc cả ngày/kỳ phải hỏi lại: số thập phân + đơn vị đo, 'sáng hôm qua', '7-9 hôm qua sáng', "
     "'toi 7-9 hom qua', yesterday morning, 어제 오전; 'sáng nay'/ca sáng/'tôi muốn'/'chuyển sang' giữ nguyên; ReDoS 20k < 1 s",
     ["tests/test_b65_8g.py"], ""),
    # <5 s, khong Groq/MES: tester S3 B65-8g — 'dem/sang/toi' khong dau + so nguyen tran, 'sáng tạo' khong bi hoi lai
    ("B65-8g tester S3 — 'dem 5 loi hom qua', 'chuyển sang 3 line hôm qua', 'sáng tạo hôm qua', 'tôi muốn…' không bị hỏi lại; "
     "buổi sau mốc / yesterday morning / 어제 오전 hỏi lại; 'sáng nay' giữ cả ngày; ReDoS 20k < 1 s",
     ["tests/test_b65_8g_tester.py"], ""),
    # ~10 s, khong Groq/MES: tester S3 cua B65-8f — chu don vi la dau moc ngay/ky khong lam mat khung gio im lang
    ("B65-8f tester S3 — 'sáng 7-9 ngày hôm qua'/'ngày 15/10'/'tuần trước'/day before yesterday giữ khung giờ hoặc hỏi lại; "
     "đơn vị thật (ngày/tháng/일/월/시간/phút/kg/%) không là giờ; so aba9a07 0 lùi; ReDoS 20k < 1 s",
     ["tests/test_b65_8f_tester.py"], ""),
    # <5 s, khong Groq/MES: QUYET S1 20/10 — cau co buoi khong duoc ra ca ngay/ky im lang (WIN dung hoac hoi lai); B65-8g: ca thap phan
    ("B65-8f v2 tester S3 — 'sáng 7-9 tuần hôm qua', 'sáng 7-9 phút hôm qua', 'chiều 0.5-1.5 kg hôm qua', '오전 7-9 월': có buổi thì "
     "không rơi về cả ngày/kỳ im lặng (khung đúng hoặc hỏi lại); không buổi giữ cả ngày",
     ["tests/test_b65_8f_v2_tester.py"], ""),
    # ~7 s, khong Groq/MES: B65-8b — thoi gian viet tat / ngay dang la / nua nam / ky tuong lai tuong doi (Muse Q1-Q5)
    ("B65-8b — 'hqua'/'hôm wa'/'tuần trc'/'sang nay', '15.10'/'20/9'/'ngày 15-10', nửa đầu/cuối năm = năm nay, 'tháng 12 tới' "
     "(năm đúng), ngày mai/tuần sau/tháng sau/내일 = kỳ tương lai ('chưa tới'), '7월 8월' + 'hôm nay và ngày mai' hỏi lại; "
     "50 câu Muse Q1 cũ; đối chứng 'version 15.10'/'15.10 kg'/'line H1'/'1/2 ca'/'A20/9' không đổi; ReDoS 20k < 1 s",
     ["tests/test_b65_8b.py"], ""),
    # ~3 s, khong Groq/MES: B65-8b tester S1 — duong tinh gia cua bo doc moi (so do dau cau, "tu thang 9 toi hom nay", 29.2/31/4)
    ("B65-8b tester S1 — số đo đầu câu ('3.5 tấn', '12.5 ngày', '20.9 tr') không là ngày; 'từ tháng 9 tới hôm nay' không thành tháng 9 "
     "năm sau; 'tháng 12 tới' vào 15/01·15/12·31/12; 29.2/31/4/32/10 không ra mốc; đối chứng 'version 15.10'/'H2O'/'1/2 ca' giữ",
     ["tests/test_b65_8b_tester.py"], ""),
    # <1 s, Python thuan: lam sach JSON yeu cau co cau truc cua LLM (chua noi vao tool_selector o luot 1)
    ("B65-5 lượt 1 — hieu_cau.kiem_yeu_cau: kind lạ/JSON hỏng → None, cụm kỳ/nhà máy phải là chuỗi con câu "
     "(có/không dấu, ZWSP/NBSP, vi/en/ko), chỉ số/chiều theo ontology, không nhận số LLM chèn, fuzz 2.000, 20.000 ký tự < 1 s",
     ["tests/test_hieu_cau_chung.py"], ""),
    # <1 s, tester: so LLM chen moi truong, factory/ky bia, chuoi con ngan, long sau 3000, dot bien
    ("B65-5 lượt 1 tester — hieu_cau: số LLM chèn (args lồng, top/muc_tieu bịa, chữ số Ả Rập/full-width) không lọt, "
     "factory/from-to bịa bị bỏ, cụm 't'/'ang nay' không nhận, lồng sâu 3000 không RecursionError, 4 đột biến bị bắt",
     ["tests/test_hieu_cau_tester.py"], ""),
    # ~60 s, Python thuan + cay goc f283844 (git archive vao mkdtemp, subprocess); LLM gia, khong Groq / MES / DB
    ("B65-5 L2a phần A — khung hiểu câu trong lượt tool_select: cờ HIEU_CAU_KHUNG tắt = prompt/payload giống từng byte "
     "f283844, kiem_khung theo ontology, lỗi 429/timeout/json, cache, ContextVar, 6 đột biến",
     ["tests/test_b65_5_khung_tang1.py"], ""),
    # ~4,5 phut, tester S1: 258 ca tang 1 + 15 dot bien (LLM gia)
    ("B65-5 L2a phần A tester — cụm 2 ký tự chỉ khớp câu còn dấu (ca/cả, to/tổ), mảnh Hàn, cache theo cờ, đột biến",
     ["tests/test_b65_5_khung_tang1_tester.py"], ""),
    # Python thuan + cay goc f283844 (git archive vao mkdtemp, subprocess) + 17 dot bien; LLM gia, khong Groq / MES / DB
    ("B65-5 schema — khung thêm ca, sắp xếp, khai_bao/cua_toi, lenh_nguong, ẩn cột, đang chạy, nguồn tồn, mã lô/nhãn "
     "toàn số (chuỗi con, danh mục, không số từ LLM); cờ tắt = từng byte f283844",
     ["tests/test_b65_5_schema.py"], ""),
    ("B65-5 schema tester (S1t e9da1e9) — ca đúng loại, sắp xếp đúng chiều, cua_toi có dấu, ngưỡng một cụm số, mã gạch",
     ["tests/test_b65_5_schema_tester.py"], ""),
    # ~3 phut, tester S1t lan 2 (ae16ce2): 174 ca + co tat == 588e641 + 16 dot bien; LLM gia, khong Groq / MES / DB
    ("B65-5 schema tester 2 (S1t ae16ce2) — nghĩa trên cả câu: ca 12h, 주간/교대, top + thấp nhất, ngưỡng (mức, nhóm "
     "nghìn, 2k, -5), mã gạch dài / dd-mm-yyyy",
     ["tests/test_b65_5_schema_tester2.py"], ""),
    # ~20 s, tester S1t lan 3 (BAI 40 SUA 2 @ 170dd61): nghia ca cau, sap_xep_khong, cua_toi khong dau, bien + 18 dot
    # bien trong mkdtemp; LLM gia, khong Groq / MES / DB
    ("B65-5 schema tester 3 (S1t3) — nv ngắn không đi vòng nghĩa cả câu: ngưỡng cắt cụt số (2 nghìn, 1 500, 80.000, "
     "line 2), at least / most recent / 높은순, cua_toi không dấu (anh minh, ca toi, line cua toi tuan toi)",
     ["tests/test_b65_5_schema_tester3.py"], ""),
    # ~1 phut, tester S1t lan 4 (BAI 40 SUA 3 @ d5f474a, _neo): nv lap so khac, dau/NBSP/zero-width, 만/천/억, 1.5k,
    # tu so sanh sat ngoai nv, cua_toi cau dai, cau rat dai (tuyen tinh), dot bien cu + 10 dot bien moi trong mkdtemp
    ("B65-5 schema tester 4 (S1t4) — neo nv vào câu gốc: nv lặp cho số khác, dấu/NBSP/zero-width, 만/천/억, nv chứa "
     "hai ngưỡng, cua_toi câu dài, câu rất dài không bậc hai, móc đột biến cũ còn nghĩa",
     ["tests/test_b65_5_schema_tester4.py"], ""),
    # ~1-2 phut, tester S1t lan 5 (BAI 40 SUA 4 @ 23e92d0): thoi gian tuyen tinh 30k/60k/120k, luat nguong thong
    # nhat moi nv, bo nho dem khong ro khi doi cau hinh, tro tu tieng Han, 13 dot bien trong mkdtemp
    ("B65-5 schema tester 5 (S1t5) — câu 30k/60k/120k tuyến tính, cùng câu nv khác nhau cho ngưỡng nhất quán, "
     "bộ nhớ đệm không rò khi đổi cấu hình, trợ từ Hàn theo ontology (그어제는 bỏ)",
     ["tests/test_b65_5_schema_tester5.py"], ""),
    # ~25 s, Python thuan: moc noi tai (ngang hang / ke hoach / nhip) + lich_ca.nhip_ngay, dot bien trong mkdtemp
    ("B65-3c lượt 1 — mốc nội tại: nhịp theo dấu chênh (TMS, ngày SX đang chạy, ca đêm lùi ngày, DJVN/kỳ nhiều ngày "
     "bỏ + ghi chú), kế hoạch Σ/Σ, ngang hàng theo chiều (chưa rõ chiều không nói tốt/kém), mọi số ∈ kiem_so, không "
     "'đạt', 20.000 dòng < 1 s; đột biến đảo dấu nhịp / bỏ chiều / TB cộng %",
     ["tests/test_moc_noi_tai_chung.py"], ""),
    # ~ vai s, tester: so trong loi khop tap_hop_le, 500 line, plan=0, now bien ca, NaN lich, 7 dot bien
    ("B65-3c lượt 1 tester — mốc nội tại: số trong lời ⊂ tap_hop_le (vi/en), 500 line ≤ 900 ký tự, plan=0/NaN/chuỗi, "
     "now trước/đúng biên/sau ca, lịch NaN không ném, 7 đột biến (DJVN, ky_mo, nhiều ngày, dấu nhịp, Σ/Σ, bất thường, chiều)",
     ["tests/test_moc_noi_tai_tester.py"], ""),
    # ~3 s, oee_service gia: moc noi tai noi vao nhan_dinh/van_ban (ky mo/dong x TMS/DJVN, cat 1500 giu dong moc) + app._nhip_cho_bang
    ("B65-3d lượt 2 — mốc nội tại nối vào nhan_dinh + app: lich_hom_nay đúng 1 lần (TMS kỳ mở 1 ngày), kỳ đóng/nhiều "
     "ngày/DJVN không gọi lịch, MES lỗi/MesAuthError không ném (nhịp None + ghi chú), mọi số ⊂ tap_hop_le, 3 đột biến",
     ["tests/test_b65_3d_l2.py"], ""),
    # ~10 s, offline: tester S3 cho L2 — 1454 ca gia, ca dem 00:00-05:59 (ngay SX con chay), contextvar, dot bien
    ("B65-3d lượt 2 tester — ca đêm: ngày SX còn chạy tới 06:00 là kỳ mở (không chấm đạt/xu hướng), vắt năm, đột biến",
     ["tests/test_b65_3d_l2_tester.py"], ""),
    # ~3 s, offline: tester S1t cho L3 — lich su ky dong Σ/Σ, ky truoc/3 thang (thang 28-31, vat nam), ranh ngay SX, bo loc he thong, dot bien
    ("B65-3d lượt 3 tester — lịch sử kỳ đóng: Σ/Σ tính tay, kỳ trước đúng độ dài, ranh 06:00, snapshot, đột biến",
     ["tests/test_b65_3d_l3_tester.py"], ""),
    # ~20 s, offline: tester S3 cho L3 — 1772 ca lich su ky dong, bang da loc deny-by-default, chieu defect
    ("B65-3d lượt 3 tester S3 — 1772 ca lịch sử kỳ đóng, bảng đã lọc",
     ["tests/test_b65_3d_l3_s3_tester.py"], ""),
    # ~3 s, offline: tester S1t v4 — deny-by-default khoa loc, finalYn/reflect, tap trung lap, dot bien
    ("B65-3d lượt 3 v4 tester — khoá lạ/lồng/rỗng, finalYn/reflect, tập trung lập, đột biến",
     ["tests/test_b65_3d_l3v4_tester.py"], ""),
    # ~3 s, offline: B80 — state/order khong trung lap, phan trang chi trung lap khi trang dau + trang du, b1/b2/b3 cua B65-3b, dot bien
    ("B80 — khoá lọc: state/order, phân trang; ngưỡng kể lại; chi_so_cua_cot casefold",
     ["tests/test_b80.py"], ""),
    # ~2 s, offline: B80 tester S1t — ma tran gia tri page/offset/size/limit/state/order, top-N, ke lai theo lop, templates.yaml
    ("B80 tester — ma trận giá trị phân trang/state/order, kể lại theo lớp",
     ["tests/test_b80_tester.py"], ""),
    # ~2 s, offline: B81 — ke lai ngoi ba vi/en/ko khong luu nguong, lenh that van luu, dot bien
    ("B81 — kể lại lời người khác (vi/en/ko) không lưu ngưỡng; lệnh thật vẫn lưu",
     ["tests/test_b81.py"], ""),
    # ~1 s, offline: B81 tester S1t — ke lai theo lop (chu the bat ky / nghe noi / cuoi cau / ko bat ky vi tri)
    ("B81 tester — kể lại theo lớp (chủ thể bất kỳ, nghe nói, cuối câu)",
     ["tests/test_b81_tester.py"], ""),
    # ~2 s, offline: B81 v2 tester — bien the 4 lop, lenh that, ReDoS 30000, lop 6
    ("B81 v2 tester — biến thể kể lại, lệnh thật, ReDoS, ngưỡng giả định",
     ["tests/test_b81v2_tester.py"], ""),
    # ~3 s, offline: B83 — ke lai con lot (per / đồn / sep chot-dat / 그러더라 / ...래 / boss set) khong luu; lenh dau cau
    # gui Sun co duoi trich dan van luu; dot bien tung lop
    ("Ngưỡng giả định: kể lại theo lớp + lệnh đầu câu có đuôi trích dẫn vẫn lưu (B83)",
     ["tests/test_b83.py"], ""),
    ("Ngưỡng giả định: tester B83 (kể lại đầu/giữa/cuối, câu ghép, ReDoS)",
     ["tests/test_b83_tester.py"], ""),
    # ~1 s, offline: B84 — "đạt" (con dau) la dong tu ket qua: "line 2 đạt target OEE 90%" khong la lenh dat nguong
    ("Ngưỡng giả định: 'đạt / met / 달성' kể kết quả không phải lệnh đặt; câu đếm / lệnh rõ giữ nguyên (B84)",
     ["tests/test_b84.py"], ""),
    # ~1 s, offline: B84 tester — cau ghep "da dat 90, gio dat 95" khong luu 90, en/ko, HOA, ky tu vo hinh, ReDoS
    ("B84 tester — câu kể kết quả không lưu số kết quả (ghép, en/ko, HOA, vô hình, ReDoS)",
     ["tests/test_b84_tester.py"], ""),
    # ~1 s, offline: B84 v2 tester — cau ghep ket qua + lenh (noi bang roi/thi/nen/va), ten rieng, ReDoS
    ("B84 v2 tester — ghép kết quả + lệnh không lưu số kết quả; tên riêng kể lại",
     ["tests/test_b84v2_tester.py"], ""),
    # ~1 s, offline: B84 v3 tester — cau ket qua + lenh (ca co dau va khong dau), 49 ca
    ("B84 v3 tester — câu kết quả + lệnh chỉ lưu số lệnh; không dấu mơ hồ không lưu",
     ["tests/test_b84v3_tester.py"], ""),
    ("B84b tester (S3) — câu ghép không dấu 'da dat <số> … lệnh … <số>': lưới chủ thể × từ nối × lệnh (không dấu / trộn dấu), câu đơn 'da dat target', hoa/ZWSP/toàn khổ/khoảng trắng, ReDoS",
     ["tests/test_b84b_tester.py"], ""),
    ("B84b v2 tester (S1) — 'da dat' không dấu: trộn dấu, khoảng trắng, câu đơn, 'đa dat' / 'da đat'; 'đat' một mình vẫn lưu",
     ["tests/test_b84b_v2_tester.py"], ""),
    # ~1 s, offline: B83 v2 tester — "anh bao dat ..." luu, "anh Bao chot ..." (ten rieng) khong luu, hoi quy B81/B83
    ("B83 v2 tester — 'anh bảo đặt' lưu, 'anh Bảo chốt' (tên riêng) không lưu, hồi quy kể lại",
     ["tests/test_b83v2_tester.py"], ""),
    # ~1 s, offline: B84 s2 — cau ghep ket qua + lenh chi luu so sau lenh; "anh Bảo chốt" (ten rieng) khong luu
    ("B84 s2 — câu ghép kết quả + lệnh chỉ lưu số lệnh; 'anh Bảo chốt' (tên riêng) không lưu",
     ["tests/test_b84_s2.py"], ""),
    # ~1 s, offline: goi_y_nguong chiu rac tung phan tu, khong log canh bao, 28 ca pha cua tester
    ("Gợi ý ngưỡng — kiểm kiểu (Muse C2)",
     ["tests/test_goi_y_nguong_muse.py"], ""),
    ("Gợi ý ngưỡng — tester (Muse C2)", ["tests/test_goi_y_nguong_muse_tester.py"], ""),
    # ~5 s, 0 Postgres/MES/Groq: SQL kiem qua chuoi, gia tri nhay cam khong lot file ra / log, 13 dot bien (mkdtemp)
    ("B67 lượt 1 — danh mục màn hình → API → tên tham số (không giá trị, không người dùng)",
     ["tests/test_b67_danh_muc.py"], ""),
    ("B67 lượt 1 tester — path/khoá chữ thường là giá trị, base64 '=', JSON lồng sâu, nhãn menu % @",
     ["tests/test_b67_danh_muc_tester.py"], ""),
    # ~1 s, fake logs: an out-of-dictionary segment is kept only when >= 10 distinct users name it (KHOAN-71B, E235)
    ("7.1-B — giữ đoạn đường dẫn khi ≥ 10 người khác nhau gọi (log giả)",
     ["tests/test_71b_segment_rule.py"], ""),
    # ~1 s, fake logs: constant column keeps an allow-listed value sent by >= 95% of a row's calls (KHOAN-71B-COT-HANG, E236)
    ("7.1-B — cột hang: giá trị cố định qua allow-list, ≥ 95% lượt (log giả)",
     ["tests/test_71b_constant_column.py"], ""),
    # ~ vai s, Python thuan, 0 kho: lich su ky dong (ky truoc / 3 thang) Σ/Σ, ky so bien, 6 dot bien trong mkdtemp
    ("B65-3c lượt 3a — mốc lịch sử kỳ đóng: kỳ mở không so, kỳ trước cùng độ dài/tháng lịch, 3 tháng lịch trước "
     "(nhuận, 29/02, 31/x), phía thiếu/0 dòng bỏ + ghi chú (không lấp 0), khoá line kho↔MES, chiều thap_tot, "
     "số ⊂ kiem_so vi/en, ngang hàng từ xep_hang",
     ["tests/test_moc_lich_su.py"], ""),
    ("B65-3c lượt 3a tester: kỳ trước cuối tháng/29-02/vắt năm, Σ/Σ không trung bình %, chiều lỗi, khoá NBSP/hoa-thường, "
     "dữ liệu rác, kỳ mở không in số kỳ đóng, số ⊂ kiem_so",
     ["tests/test_moc_lich_su_tester.py"], ""),
    # ~2 s, dw_reader GIA, 0 MES/Groq/DB: app._lich_su_cho_bang chi doc kho khi ky DONG (thang/ngay/quy), phia thieu bo + ghi chu, 3 dot bien
    ("B65-3d lượt 3 — lịch sử kỳ đóng từ kho nối vào nhan_dinh/app: kỳ mở 0 lượt kho, kỳ trước đúng độ dài + 3 tháng lịch, "
     "kho tắt/snapshot thiếu/DwUnavailable bỏ + ghi chú không gọi API thay, FAC01/DJVN1 không lẫn, bảng lọc bỏ, Σ/Σ, số ⊂ kiem_so",
     ["tests/test_moc_lich_su_app.py"], ""),
    # ~5 s, 0 MES/Groq/DB/Redis: /analyze THAT voi ngu canh / bang cu gia, 6 dot bien trong mkdtemp
    ("B65-3b lượt 2 — ngưỡng giả định theo hội thoại: lệnh đặt/đổi/bỏ/xem vi/en/ko do mã đọc, không rõ → hỏi lại "
     "(0/âm/NaN/0.95/>100/hai số), ca 7383 trên bảng vừa xem (kỳ mở không 'không đạt', PR01/ARMA nêu riêng), H54 >100, "
     "số ⊂ kiem_so, phiên mới không mang ngưỡng, đổi nhà máy",
     ["tests/test_nguong_gia_dinh.py"], ""),
    ("B65-3b lượt 2 tester — phủ định lệnh ghi (đặt/bỏ) vi có dấu/không dấu/en/ko, số không sạch, chuan_luu DB hỏng",
     ["tests/test_nguong_gia_dinh_tester.py"], ""),
    # ~3 s, 0 MES/Groq/DB/Redis: /analyze THAT voi DB gia, dot bien trong bo nho
    ("B68 — kiểm chủ phiên: sid của người khác/phiên chưa có chủ/DB lỗi → phiên mới (không đọc ngữ cảnh, last_result, "
     "không ghi vào cuộc cũ), so khớp userId chính xác, record_exchange không chiếm phiên, đột biến làm đỏ",
     ["tests/test_b68_chu_phien.py"], ""),
    ("B68 tester — sid ở header/query/body gốc, userId lệch user_id, phiên ẩn danh, Redis mồ côi không lộ (T6)",
     ["tests/test_b68_tester.py"], ""),
    # ~40 s: Redis + Postgres tam rieng (sun_test_*), 0 Groq/MES; dot bien B68B_MUT=M1|M2|M3 lam do
    ("B68b — hai request song song cùng sid: giành chủ NX nguyên tử, chống gửi dúp cùng câu, lịch sử theo request_id",
     ["tests/test_b68b_song_song.py"], "docker"),
    # ~10 s, 0 MES/Groq/DB/Redis that: Redis gia + /analyze that, dot bien trong bo
    ("B68b vòng 2 — khoá chống dúp gồm mọi đầu vào (nhà máy/locale/token/ten_goi/header), notice dang_xu_ly v2, "
     "payload không v2 không phát lại, đột biến làm đỏ",
     ["tests/test_b68b_khoa_ngu_canh.py"], ""),
    ("B68b v2 tester — ca phá theo lớp: token lồng/ngoài context không lọt Redis/log, context lớn/sâu, notice vi/en/ko, huỷ giữa chừng, Redis chết",
     ["tests/test_b68b_v2_tester.py"], ""),
    # ~2 phut: Redis + Postgres tam rieng (sun_test_*), 0 Groq/MES; dua that 50 vong
    ("B68b tester — 50 vòng đua khác người/cùng người cùng sid, khoá dúp thiếu nhà máy/token, lỗi giữa chừng, "
     "notice dang_xu_ly đúng hợp đồng, Redis chết lúc chờ, câu gần giống không gộp",
     ["tests/test_b68b_tester.py"], "docker"),
    # ~25 s: bo gia trong mkdtemp; do so bo chong nhau bang moc thoi gian -> nam trong TUAN_TU
    ("TANG1-SS — Python thuần song song (≤ N), nhóm TUAN_TU chạy sau một mình, log từng bộ không trộn, "
     "Ctrl-C/QUA GIO trong bể song song, SUN_RUN_ALL_JOBS/--song-song-thuan",
     ["tests/test_tang1_ss.py"], ""),
    ("B65-5-L0: fixture hồi quy 69 lượt chat thật đúng định dạng (id, tập cho phép, không email/khoá/anchor) "
     "+ bộ chấm cham() + đột biến bỏ luật entity / khong_chua",
     ["tests/test_hoi_quy_chat_that_dinh_dang.py"], ""),
    ("BÀI 53: token MES không đi trong body / URL gửi MES (POST /report cũ qua mes_gateway, gateway lọc body + "
     "tham số bằng scrub_secrets) + token dịch vụ đọc env ở MỘT chỗ (mes_token.doc_token_dich_vu, AST); "
     "D0 = e470fff đỏ + 8 đột biến",
     ["tests/test_bai53.py"], ""),
    ("BÀI 53 đầu-cuối: câu chat thật (hàng phế / tổng lượng mất / takt time / total loss) → /analyze → planner + "
     "ApiDataAdapter thật → nhánh không endpoint → BÀI 55: 0 lượt /report, error mes_chua_co_api; mọi lượt MES "
     "không token trong body / URL, token ở header",
     ["tests/test_bai53_e2e.py"], ""),
    ("BÀI 55 (gốc BÀI 53): nhánh không endpoint không gọi MES (MesChuaCoApi, câu vi/en/ko); gateway che theo giá "
     "trị bí mật của lượt; production_order_search + làm giàu PO + tải file qua gateway; lỗi nói ra (không []); "
     "đầu-cuối /analyze; mes_source.py đã xoá. Đỏ trên 04530792 (67/125)",
     ["tests/test_bai55.py"], ""),
    ("MUSE-B105 (3.7): the 'not supported' sentence names the part that really mismatches - reason recorded "
     "by QueryBuilder.diagnose (action / metric / dimension), one sentence builder only "
     "(planner/unsupported_reason.py), vi/en/ko labels only in ontology (labels / khung.cau_chung); "
     "4 mismatch kinds x vi/en/ko through the real /analyze + full labels + no technical key leaked + "
     "unknown reason -> generic sentence + 3 mutations + guard-scope table (443 rows) + English-name ratchet",
     ["tests/test_b105.py"], ""),
    ("BÀI 55 tester độc lập: token ở tuple/list lồng/chuỗi lạ, MES lỗi (500/404/599, ReadError/ConnectTimeout/"
     "WriteError/PoolTimeout, 200 HTML/chuỗi/số) × 4 câu chat → /analyze: HTTP 200 + câu B93, không 500, không "
     "lộ token (response + log); lỗi lạ cùng 500 internal_error ở mọi cửa; template trỏ /report không gọi MES; "
     "tải file /files/mes lỗi truyền tải",
     ["tests/test_bai55_tester.py"], ""),
    ("BÀI 53 tester S1: 8 câu chat × 3 ngữ cảnh qua /analyze (/report, template POST/GET, ghép line PO, OEE, kho, "
     "nhập kho) → URL / body / header khác / log / response không token, header đúng token; so nền e470fff từng "
     "lượt; gateway gửi đúng từng byte body hợp lệ (mọi template); bearer == luật oee; 13 đột biến + D0",
     ["tests/test_bai53_tester.py"], ""),
    ("BÀI 54: lượt MES phụ (ghép cột OEE) mang token người hỏi qua ngữ cảnh auth_plan; 401/403 bỏ cột + ghi chú",
     ["tests/test_bai54.py"], ""),
    ("BÀI 54 tester: câu truy vết / hỏi sau / tiếng Hàn / DJVN qua /analyze, mọi lượt MES mang token người hỏi; "
     "ngữ cảnh song song + create_task",
     ["tests/test_bai54_tester.py"], ""),
    # ~60 s, khong Groq/MES/DB: BAI 54 v5 — ai hoi CHI tu khai bao (token_tu_plan / co_token_hong xoa, tham so token
    # chi la kenh kiem), LOI_KHAI_BAO co TokenHong va noi len truoc moi except quanh luot MES, ratchet AST R1-R5
    ("BÀI 54 v5: token người hỏi chỉ từ khai báo; TokenHong/Tron/ChuaKhai nổi lên trước mọi except quanh lượt MES; "
     "khoá cache/nhánh không lấy từ tham số token; ratchet AST R1–R5; e2e /analyze vi/en/ko TMS+DJVN",
     ["tests/test_bai54_v5.py"], ""),
    # ~2 phut, khong Groq/MES/DB: BAI 54 v5 tester — e2e A/B/hong/fuzz token qua /analyze, handler ngoai cung, 4 handler
    # duong kho, quet AST execute()/Authorization/tham so token, 5 dot bien
    ("BÀI 54 v5 tester: e2e A/B/token hỏng/fuzz TMS+DJVN vi/en/ko; lỗi khai báo lọt tới handler ngoài cùng; 4 handler "
     "đường kho; quét AST except quanh execute + Authorization + tham số token; 5 đột biến",
     ["tests/test_bai54_v5_tester.py"], ""),
    # ~4 phut, khong Groq/MES/DB: BAI 54 v5b tester — ma tran /analyze (no_permission / mes_unauthorized / 500 / A) TMS+DJVN
    # vi/en/ko, tiem loi khai bao tai TUNG lan doc khai bao (kho tat + bat), luat AST R1-R6 co lo khong (RLO = phat hien)
    ("BÀI 54 v5b tester: ma trận /analyze lỗi khai báo, tiêm lỗi từng lần đọc khai báo, lỗ của luật AST R1–R6",
     ["tests/test_bai54_v5b_tester.py"], ""),
    # ~30 s rang / < 5 phut khi may tai, khong Groq/MES/DB: BAI 54 v5c — BAO DAM CHINH (luat AST R1-R6 chi la bao dong
    # som): boc tai chinh ham doc khai bao, dem lan doc + doc tho ContextVar, tiem loi vao TUNG lan doc tren /analyze that
    # TMS+DJVN vi/en/ko (kho tat + bat); 4 tien trinh con. Dot bien (BAI54QD_DOT=1) chay tay, khong o day.
    ("BÀI 54 v5c quét động: tiêm lỗi khai báo vào từng lần đọc khai báo trên /analyze, đếm điểm đọc đã tiêm = thấy",
     ["tests/test_bai54_quet_dong.py"], ""),
    # CT4e (chu SP 26/10, Q2): 5 bo BAI 54 v7 (409077aa, ban moi nhat dang canh bat bien hien hanh) — truoc day khong dang
    # ky. Khong Groq/MES/DB. Giay do chay rieng tren 113 luc tai (3 bo cung luc + 1 luot tang 1): 13 / 44 / 0 / 44 / 747 s.
    ("BÀI 54 v7: chốt gateway (kiem_luot_mes) + chốt tầng mạng httpx + lỗi khai báo dính; 15 đột biến",
     ["tests/test_bai54_v7.py"], ""),
    ("BÀI 54 v7 chấp nhận đầu-cuối: mọi request ra MES mang đúng token người hỏi A dưới 14 đột biến/cách lách (chế độ sau)",
     ["tests/test_bai54_v7_chap_nhan.py"], ""),
    ("BÀI 54 v7 tester vòng 2: khớp host MES, requests, client giả, bất biến cấp lớp",
     ["tests/test_bai54_v7_host_tester.py"], ""),
    ("BÀI 54 v7 tester: song song 2 người, rò bộ đếm, luồng/executor",
     ["tests/test_bai54_v7_tester.py"], ""),
    # BAI 59 chap nhan dau-cuoi ko/vi (285 ca, ratchet Hangul, NEN-TEN = BIET_TRUOC khong tinh SAI). Khong Groq/MES/DB.
    ("BÀI 59 chấp nhận đầu-cuối: câu ko = câu vi cùng nghĩa, ratchet không thêm Hangul ngoài nguồn chung",
     ["tests/test_bai59_chap_nhan.py"], ""),
    # MUSE P1-B110-V2 (tro tu Han): chap nhan 964 ca x 2 che do, bo them, test nguoi cham. test_rv_b110.py KHONG dang ky: con 3 ca do (loi1 x2, loi4 x1) la GIA DINH de cho phep.
    # ~360 s do duoc 27/10 (964 ca x 2 che do + 6 ban sao lach, nhieu tien trinh) > tran 300 s cua nhom "" -> "nang": han 25 phut, --nhanh bo qua
    ("MUSE B110-V2 chấp nhận: 964 ca x 2 chế độ, bản sao lách sai 0", ["tests/test_b110_chap_nhan.py"], "nang"),
    ("MUSE B110-V2 thêm: 22 ca", ["tests/test_b110_them.py"], ""),
    ("MUSE B110-V2 người chấm chéo (R-B110v2): 8 ca", ["tests/test_rv_B110v2.py"], ""),
    # Gop 27/10 toi (ban rut gon): B110-V3/V3b va 3.1 P4-GHEP-V3. KHONG dang ky test_rv_b110 (3 ca do GIA DINH) va
    # test_mhm_p4_ghep_chap_nhan (ca H tieng Han do da biet, cho 3.2).
    ("MUSE B110-V3 người chấm: ratchet Hangul data_freshness, 8 ca", ["tests/test_rv_P1_B110_V3.py"], ""),
    ("MUSE B110-V3b: từ 'nhà máy' tiếng Hàn đọc từ cấu hình tu_loai_han, 7 ca", ["tests/test_b110_v3b.py"], ""),
    ("MUSE B110-V3b người chấm (L2): Hàn/Việt/Anh tên lạ + _bo_cap_so_nha_may, 13 ca", ["tests/test_rv_P1_B110_V3b_L2.py"], ""),
    ("MUSE P4-GHEP: thời gian ghép (hậu tố am/pm từ yaml)", ["tests/test_thoi_gian_ghep.py"], ""),
    ("MUSE P4: cờ tắt P4 giữ hành vi sun/job", ["tests/test_p4_co_tat.py"], ""),
    ("MUSE P4-GHEP-V3 người chấm", ["tests/test_rv_MHM_P4_GHEP_V3.py"], ""),
    # 3.4 MHM-P5-CHO: trang thai cho bo sung (cho_bo_sung.py). KHONG dang ky test_mhm_p5_cho_bo_sung_chap_nhan (A3/A4 do den khi bat co P4 bo_nhan_cau_yaml).
    ("MUSE P5-CHO: cho_bo_sung.ghi/thu_ghep, 11 ca", ["tests/test_cho_bo_sung.py"], ""),
    ("MUSE P5-CHO người chấm: khung gio chu/EN, bien 10 phut, 11 ca", ["tests/test_rv_MHM_P5_CHO.py"], ""),
    ("MUSE P5-CHO-HAN: han doc tu cho_bo_sung.yaml, log het han / tra loi muon, cau khong lien quan = cau moi, vi/en/ko, 33 ca", ["tests/test_cho_bo_sung_han.py"], ""),
    ("MUSE P5-CHO one-brain: ask-back reply decided by the ticket after the selector (no pre-selector rewrite), 28 cases", ["tests/test_one_brain_ask_back_reply.py"], ""),
    ("KHOAN-E312-ASKBACK-APP: generic CauLoi from an adapter becomes an ask-back turn (vi/en/ko) and records the waiting item; the 5 specific classes keep their branch; other errors are not swallowed, 26 cases", ["tests/test_e312_askback_generic.py"], ""),
    ("KHOAN-E312-DE-ENGINE: decide reads entity/intent/group_by from the semantic plan fields only; same plan with different or empty raw_query gives the identical plan (_from_schema False and True), 51 cases", ["tests/test_e312_decision_engine_fields.py"], ""),
    ("KHOAN-E312-TS-S1: tool_selector reads breakdown / fragment / reference / direct-question / bare-topic / reason intent from the ticket frame only (chieu, tham_chieu, loai_cau, y_dinh); _chieu_top negation gate skipped when the frame states sap_xep/chi_so (GS E567(4)); same ticket with reworded question gives the same plan, 33 cases", ["tests/test_e312_ts_s1.py"], ""),
    ("KHOAN-E312-TS-S2: reconcile_with_text takes the period / latest only from the ticket frame khung.thoi_gian (doi_moc); no frame period -> no period from the raw text, inherit or ask back as before; same ticket with reworded question gives the same plan, 28 cases", ["tests/test_e312_ts_s2.py"], ""),
    ("KHOAN-E312-SEMRES-APP: app.py has no semantic_resolver import or call (AST); the debug payload is built from the turn tool plan without calling resolve; Planner(None, ...) still executes a schema plan, 14 cases", ["tests/test_e312_semres_app.py"], ""),
    ("KHOAN-E312-SEMRES-XOA: the deleted regex resolver module is absent and no Backend/app source imports it (AST); Planner still imports and builds with None, 6 cases", ["tests/test_e312_semres_xoa.py"], ""),
    ("KHOAN-E622-V2: scan_count has no grouping (tools.yaml group_by == []); a follow-up + dims_mode add plan through /analyze gains no new group_by key, ticket group_by passes verbatim", ["tests/test_e622_scan_count_no_grouping.py"], ""),
    ("KHOAN-E622-B: dem_serial branch restores pending objects via serial_pending_objects (may as E201-1; khung_gio / factory answered slots are new); own object / other tool / no answered slot restore nothing, 44 cases", ["tests/test_e622_serial_pending_wiring.py"], ""),
    ("KHOAN-C4-E2E-HOI-LAI-MAY-SUA-V1 (M2): C4 ask-back end to end, via POST /analyze.", ["tests/test_c4_ask_back_e2e.py"], ""),
    ("KHOAN-E312-M2-DEM-SERIAL-SUA-V1: dem_serial resolves the machine ONLY from", ["tests/test_e312_dem_serial_ticket.py"], ""),
    ("E312-XOA (GS E589(b)): decide never invents a defect metric.", ["tests/test_e312_de_xoa.py"], ""),
    ("E312 (M1): Planner._ten_goi_bo must NOT recompute set keys from the sentence.", ["tests/test_e312_m1_ten_goi.py"], ""),
    ("E312 — OEE loss kind is decided by ticket fields only, never by the", ["tests/test_e312_oee_loss_scope.py"], ""),
    ("E312 CHI-RA-TOP SONG: fresh vi/en/ko cases per group (top-N, negation, scope/object, loss_count), control + frame-only proof", ["tests/test_e312_chi_ra_top_song.py"], ""),
    ("E312 — chon bao cao ton theo TRUONG PHIEU, khong theo cau hoi.", ["tests/test_e312_supply_ticket_only.py"], ""),
    ("E312/E554: hoi_sau selection is ticket-first.", ["tests/test_e312_ts_hoisau_ticket.py"], ""),
    ("K3 monthrange hub (GS E534): the two direct monthrange uses now go through", ["tests/test_k3_monthrange_hub.py"], ""),
    ("KHOAN-K6-C1-GIU-KHONGRO-SUA-V1 (M4, GS E541 Q1): _khong_ro_giu_lai keeps", ["tests/test_k6_c1_keep_unclear.py"], ""),
    ("KHOAN-K6-C2-GAN-DAY-SUA-V1 (M1 round 1): scope of the E483 +1 day.", ["tests/test_k6_c2_recent_scope.py"], ""),
    ("KHOAN-GO-FB-DE-ENGINE: decide keeps only the schema path (GS E564); 15 schema plans byte-identical to the pre-change root, non-schema plans get schema behaviour with no entity rescue, fallback identifiers gone from the source", ["tests/test_go_fb_decision_engine.py"], ""),
    ("KHOAN-4203-CUM-TEN: window-only reply fills the waiting khung_gio slot and keeps the waiting station name (GS E544), vi/en/ko", ["tests/test_4203_cum_ten.py"], ""),
    ("MUSE-B108: retry / correct previous question through fake /analyze, vi/en/ko, 30 cases", ["tests/test_b108_rerun.py"], ""),
    ("KHOAN-E655 groq_keys fallback: real module kept, missing module stubbed, other import errors re-raised", ["tests/test_groq_keys_fallback.py"], ""),
    ("MUSE-B108 unit: rerun.record/expiry_minutes/is_rerun + English-name ratchet, 28 cases", ["tests/test_b108_rerun_unit.py"], ""),
    ("KHOAN-31B: rerun note only when this turn runs the same tool as the asked question (ask-back keeps dem_serial; vi/en/ko), 25 cases", ["tests/test_31b_ask_back_keeps_tool.py"], ""),
    ("MUSE-71: screen catalog load at runtime - callable / not_get / masked_path flags, path overrides validation", ["tests/test_71_catalog.py"], ""),
    ("MUSE-72: screen read client - GET only, catalog whitelist, write-path block, asker token, secret scrubbing", ["tests/test_72_read_client.py"], ""),
    ("MUSE-72-B S2 probe: screen catalog paths are absolute, factory_absolute_url must not add the API prefix", ["tests/test_72b_s2_probe.py"], ""),
    ("MUSE-72-C: screen reads - 3 MES calls per turn, page-size cap from one constant, one log line per call (blocked and raised included)", ["tests/test_72c_limits.py"], ""),
    ("MUSE-72-B round 3 probe: yaml paths relative to the API prefix, callable GET paths built by factory_absolute_url", ["tests/test_r72b2s_probe.py"], ""),
    ("MUSE-72-FLAG: HOI_MAN_HINH off blocks screen reads with zero MES calls, on behaves like test 72", ["tests/test_72_flag.py"], ""),
    ("KHOAN-411B: screen lookup from the verbatim ticket span - exact code / menu label / whole code token, role filter, 15 ca", ["tests/test_73_screen_lookup.py"], ""),
    ("KHOAN-411B: screen plan - data-API rule (shared lookup / masked-period / screen-total calls), hang constants, 30 ca", ["tests/test_73b_screen_plan.py"], ""),
    ("KHOAN-411B: screen service - 29-row acceptance table of doc 4.6 (SO 17 / HOI 12 on the fixture) + old-catalog table + P1/P2 + LOI 3a, 75 ca", ["tests/test_73c_screen_service.py"], ""),
    ("KHOAN-GOP9: screen auth path - header via auth_plan, cache by token, LOI_KHAI_BAO out, 14 ca", ["tests/test_screen_auth_header.py"], ""),
    ("MUSE E138-R2: mot nguon nha may = LLM args.factory (nhanh x tinh huong, B7, planner, multi-factory), 89 ca", ["tests/test_e138r2_nha_may.py"], ""),
    ("E150 end-to-end /analyze: new session, UI DJVN, question names TMS (planner / danh_muc / dem_serial x intents x vi/en/ko), 168 cases", ["tests/test_e150_analyze_e2e.py"], ""),
    ("E138-R1: selector receives the verbatim sentence, rerun note from the ticket (fake selector, no real chat sentences), 13 ca", ["tests/test_e138r1_cau_goc.py"], ""),
    ("E138-R1 V3: hai cong hoi lai (nha may / ky) o ca hai thu tu, vi/en/ko; luot hoi lai chi ghi o co span; ca hai cong dung chung mot ham quyet dinh; 3 dot bien, 29 ca", ["tests/test_e138r1v3.py"], ""),
    ("E138-R1 V4: extract chi ghi factory_code khi phieu co span; _factory_from_llm ve scope_filters; cau noi tiep chi doi ky khong gan note chay lai; 4 dot bien, 42 ca", ["tests/test_e138r1v4.py"], ""),
    ("RERUN-THAM-SO: rerun note only when the whole plan snapshot matches (serial/line/group_by/factory/kind change -> no note; ask-back supplement, retry phrase, identical ticket keep it), /analyze e2e, 4 dot bien, 45 ca", ["tests/test_rerun_full_params.py"], ""),
    ("KHOAN-E138-R4-C4: resolved ticket summary in analysis prompt (R4) + turn-level MES error merge (C-4); 58 ca", ["tests/test_e138r4c4.py"], ""),
    ("KHOAN-E138-R4C4-V2: MES errors stay per factory across >1 factory (P4); resolved ticket summary text from khung_tra_loi vi/en/ko, 34 checks", ["tests/test_e138r4c4_fix.py"], ""),
    ("MUSE E138-R3: danh_muc/dem_serial parameters from the LLM frame (list/parent args, phrase-only matching, listing mode, ticket chia_theo mapping), 35 cases", ["tests/test_e138r3_tham_so.py"], ""),
    ("MUSE E138-R3 V4: end-to-end /analyze catalogue chain — fake selector returns a ticket, real select/adapter/validate/app, danh_muc receives list/parent/factory, 20 cases", ["tests/test_e138r3v4_analyze_e2e.py"], ""),
    ("E159-B1: dem_serial reads args.time_window, H-2 on resolved from/to of a frame naming no day", ["tests/test_e159_b1.py"], ""),
    ("3.1e: machine choice list names each machine's station (catalogue workstation_name)", ["tests/test_31e_station_in_choice.py"], ""),
    ("31C: named station/machine phrase neither KG nor catalogue resolves -> ask-back names it + lists real stations, vi/en/ko, 97 cases", ["tests/test_31c_station_not_found.py"], ""),
    ("E201-4: station phrase minus ontology type names, word match -> one station runs / several asked, "
     "none -> difflib suggestions capped at 10; 4 mutants (0 Groq / MES)",
     ["tests/test_e201_station_suggest.py"], ""),
    ("KHOAN-E312-C-STATION-SUA-V1: station scope from the ticket only (E312/E554): ticket field + match -> scope, + no match -> clarify, absent -> None, same ticket + changed raw text -> same result; 17 cases", ["tests/test_e312_station_from_ticket.py"], ""),
    ("KHOAN-E312-E-DANHMUC-SUA-V1: danh_muc from the ticket only (E312/E554): frameless plan answers from list/parent/code args, frameless plan with no ticket object asks back (missing_object), framed behaviour unchanged, same ticket + changed text -> same result; 19 cases", ["tests/test_e312_danhmuc_ticket_only.py"], ""),
    ("E201-2: one current-shift frame (line calendar -> factory calendar -> K1 -> default) for san_luong intraday, dem_serial dau_ca and lich_ca; same source sentence; 3 mutants (0 Groq / MES)",
     ["tests/test_e201_shift_frame.py"], ""),
    ("E659: open-ended morning frame - current_shift with no running shift asks back chua_vao_ca (GS E668 (2)/E671); a running shift still returns its window; 21 cases",
     ["tests/test_e659_khung_gio_mo_khoanh.py"], ""),
    ("E201-1: period-only follow-up after a machine ask-back keeps the asked machine phrase -> dem_serial's own HoiLai (machine list, missing 'may'); "
     "L4 choice counts with the L3 window; 4 mutants (0 Groq / MES)",
     ["tests/test_e201_ask_back_context.py"], ""),
    ("E624: real-path turn records - records written by the real writer, read back by the real readers, 22 cases", ["tests/test_e624_gan_tay_luot.py"], ""),
    ("E624: real-path ticket frames - ticket to adapter to frame check keeps the sampled frame keys, 24 cases", ["tests/test_e624_gan_tay_phieu.py"], ""),
    ("E201-3: future window reply names the normalized hour (+ ticket day for a future day, E216b), never the raw phrase, "
     "'yesterday' tip only for today; 5 mutants (0 Groq / MES)",
     ["tests/test_e201_future_hour.py"], ""),
    ("E201-5: clarify replies carry the asked slot as missing (line / ma / may / period), turn record names it, "
     "code / name answer keeps the asked period; 3 mutants (0 Groq / MES)",
     ["tests/test_e201_5_ask_back_slot.py"], ""),
    ("E201-5B: rule plans answering a non-period ask-back keep the asked period (deep-dive L2), "
     "DmClarify / ScanClarify / intraday HoiLai carry missing; 3 mutants (0 Groq / MES)",
     ["tests/test_e201_5b_ask_back_period.py"], ""),
    ("E214 - rerun title only on answers with numbers; a rerun ending in an ask-back drops the title and prefixes the understood question (vi/en/ko); 3 mutants (0 Groq / MES)",
     ["tests/test_e214_rerun_header.py"], ""),
    ("E163: replay prod tickets #2769/#2770/#2771/#2919 through /analyze (fake selector ticket, no window question, counted window), 44 checks", ["tests/test_e163_b1_replay.py"], ""),
    ("3.1a: named start hour still ahead today -> future reason, not 'shift not started' (unit + /analyze), 23 checks", ["tests/test_31a_hour_ahead.py"], ""),
    ("3.1a (GS E192): hour next to an unreadable day-part word (dem/trua/Korean evening+night) asks back, never read without it, 26 checks", ["tests/test_31a_day_part_unreadable.py"], ""),
    ("HF5 port (GS E547): span dropping a readable day-part word asks back when it would change the hour (vi/en), separator 'toi' keeps 08:00, 19 checks", ["tests/test_hf5_day_part_port.py"], ""),
    ("3.1a (GS E192 DO): trong_ngay ticket with an hour verbatim but an empty mark reads the hour or asks back, never drops the period, 8 checks", ["tests/test_31a_empty_hour_mark.py"], ""),
    ("3.1a (GS E195 DO): period phrase joined across a separating word keeps the period, digit gap refuses, hour spans stay one substring, 11 checks", ["tests/test_31a_joined_period_phrase.py"], ""),
    ("E168: HR person columns — only worker_name/worker_code, only in an HR person table; other HR columns stay forbidden, no core SQL reads raw HR", ["tests/test_e168_hr_columns.py"], ""),
    ("KHOAN-412 (A): khoa kho cho bang fact_shift_workforce — tap cot dung phep, moi cot cam them vao la bi forbidden_column bat, worker_name/worker_code khong o bang khac, _check tinh lai doc lap EXCEPT ALL hai chieu", ["tests/test_412_warehouse_locks.py"], ""),
    # MUSE NEN-N3v2-L2: test nguoi cham R-NEN-N3v2 (khoa group_by rot chieu + ghi chu). test_nen_n3_chap_nhan (2 ca do, can N2v2) va test_nen_n3_review (5 ca do ngoai pham vi) KHONG dang ky.
    ("MUSE NEN-N3v2 người chấm: nhieu_line theo group_by, rớt chiều giữ line + ghi chú, 15 ca", ["tests/test_rv_NEN-N3v2-L2.py"], ""),
    ("MUSE NEN-N3v3: ghi chú cắt chiều group_by qua khung_tra_loi vi/en/ko", ["tests/test_nen_n3v3.py"], ""),
    ("MUSE NEN-N3v3 người chấm: 6 cặp chiều x vi/en/ko", ["tests/test_rv_NEN_N3v3.py"], ""),
    ("MUSE NEN-N3v4: chuan_bi_gop không nuốt LOI_KHAI_BAO", ["tests/test_nen_n3v4.py"], ""),
    ("MUSE NEN-N3v4 người chấm", ["tests/test_rv_NEN_N3v4.py"], ""),
    # Gop 27/10 (ung-vien-2810b): 3.2 (kieu thoi gian G1v2/G2v2 + nguoi cham) va BAI 57 (mot nguon nha may song). Moi bo < 5 s,
    # khong Groq/MES/DB. 28/10: them test_hieu_cau_thoi_gian + test_rv_32_G3/G4 (goi MUSE-32-G4).
    ("MUSE 3.2 kiểu thời gian: doi_moc tầng 2, 42 kiểm", ["tests/test_kieu_thoi_gian.py"], ""),
    ("KHOAN-GAN-DAY-PHU-LUC: gan_day calendar +1 day, bare unit -> previous full period, 43 checks", ["tests/test_gan_day_lich.py"], ""),
    ("MUSE 3.2 chấp nhận: 120 câu vi/en/ko hợp lệ qua doi_moc", ["tests/test_cau_kieu_thoi_gian_hop_le.py"], ""),
    ("MUSE 3.2 chấp nhận: 182 ca tầng 2 (tay + YAML)", ["tests/test_kieu_thoi_gian_chap_nhan.py"], ""),
    ("TON cuối tháng N: ngay_ten chot=cuoi -> ngày cuối tháng cho kho (ngày chuẩn 17/11/2026)", ["tests/test_cuoi_thang_n.py"], ""),
    ("MUSE 3.2 kiểm khung thời gian: đột biến trên 120 câu YAML", ["tests/test_kiem_khung_thoi_gian_chap_nhan.py"], ""),
    ("MUSE 3.2-R chấp nhận (ATDD): understand_time, cổng, time_window, sản lượng trong ngày, 3 câu thật", ["tests/test_32r_acceptance.py"], ""),
    ("MUSE 3.2-R vòng 2: mọi lý do HoiLai có câu hỏi riêng, hoi_lai không kèm time_window", ["tests/test_32r_a_v2.py"], ""),
    ("KHOAN-K6-C6-HOILAI-NAM-SUA-V3-L2: nam_tuong_doi_la maps to hoi_ky_khong_ro in the ontology table; 300-year phrases vi/en/ko ask back with that key", ["tests/test_k6_c6_year_reason.py"], ""), 
    ("KHOAN-KHONG-CO-HOI-LAI-SUA-V1: không nêu kỳ -> menu kỳ chung, lý do tầng 2 giữ câu riêng", ["tests/test_khong_co_hoi_lai.py"], ""), 
    ("MUSE 3.2-R vòng 3: nối tầng 1 -> tầng 4 cho dau_ca -> het_ca", ["tests/test_32r_a_v3.py"], ""),
    ("MUSE 3.2-R v2: ca qua đêm het_ca, pi_window Hàn trần, lỗi lạ ra câu báo lỗi", ["tests/test_32r_b_v2.py"], ""), 
    ("MUSE 3.2-R v3: dau_ca -> het_ca past-day full shift, no calendar -> ca_chua_co_lich, calendar failure -> MES error", ["tests/test_32r_b_v3.py"], ""), 
    ("MUSE 3.2-R-c: shift question with a time-tier time_window passes B70a to production_intraday", ["tests/test_32r_c.py"], ""), 
    ("MUSE 3.2-R v4: real-LLM frames replay (0 silent-wrong), prompt shapes vi/en/ko, dirty strings, determinism", ["tests/test_32r_v4.py"], ""),
    ("S2 02/11: intraday scan fetch starts one day early (DJVN 06:xx scans filed under the previous MES date)", ["tests/test_scan_from_prev_day.py"], ""),
    ("MUSE 3.2 G1 người chấm vòng 2", ["tests/test_rv_32_G1_L2.py"], ""),
    ("MUSE 3.2 G1v2 người chấm", ["tests/test_rv_32_G1v2.py"], ""),
    ("MUSE 3.2 G2 người chấm", ["tests/test_rv_32_G2.py"], ""),
    ("MUSE 3.2 G2v2 người chấm", ["tests/test_rv_32_G2v2.py"], ""),
    ("MUSE 3.2 G3 reviewer: child-frame prompt limit, thoi_gian block", ["tests/test_rv_32_G3.py"], ""),
    ("MUSE 3.2 G4 reviewer: missing-year by number kind", ["tests/test_rv_32_G4.py"], ""),
    ("MUSE 3.2 time-range understanding (hieu_cau) acceptance", ["tests/test_hieu_cau_thoi_gian.py"], ""),
    ("MUSE BAI57: một nguồn nhà máy sống (factory_registry.LIVE_MAP), ratchet danh sách viết tay", ["tests/test_bai57.py"], ""),
    ("MUSE-M1B-KENH: LLM channel in groq_keys.chat_async (groq default, muse gateway, fallback, provider counts)", ["tests/test_m1_llm_channel.py"], ""),
    ("MUSE BAI57 người chấm vòng 1", ["tests/test_rv_BAI57.py"], ""),
    ("MUSE BAI57v2 người chấm vòng 2", ["tests/test_rv_BAI57v2.py"], ""),
    # MUSE-35-G1: 3.5 nhieu chi so tang 2 plan_metrics + chua_hieu loai chi_so (khong e2e: G2).
    ("MUSE 3.5 nhieu chi so: plan_metrics tang 2 (36 ca tay + corpus + canary)", ["tests/test_multi_metric_acceptance.py"], ""),
    ("MUSE 3.5 nhieu chi so: chua_hieu loai chi_so doc tu ontology.khung.chua_hieu_loai", ["tests/test_frame_metric_unknown.py"], ""),
    ("MUSE 3.5 nhieu chi so: ratchet multi_metric.py khong kien thuc ngon ngu", ["tests/test_multi_metric_ratchet.py"], ""),
    ("MUSE 3.5 nhieu chi so: e2e app.py N luot cong cu + co bong/bat + khung luot truoc", ["tests/test_multi_metric_e2e.py"], ""),
    ("MUSE 3.5 nhieu chi so G2: prompt tang 1 sinh tu ontology, loi cau hinh khoi dong, ten hien thi no_tool", ["tests/test_multi_metric_g2.py"], ""),
    ("KHOAN-TON-MIEN-KY-SUA-V1: ton khong ky mien hoi ky (ontology period_optional, plan_metrics + dong_khung tinh den)", ["tests/test_ton_mien_ky.py"], ""),
    ("KHOAN-MM-TOOL-V1: plan_metrics honours the LLM-chosen tool (1B.5, #3258)", ["tests/test_mm_chosen_tool.py"], ""),
    ("KHOAN-MM-VARIANCE-V1: 13 real variance_qty frames pinned to current law (E279c)", ["tests/test_mm_variance.py"], ""),
    ("KHOAN-MM-TRAN5-V3: data ticket with empty tool, frame metrics spanning tools -> data plan (E298; RED on root until apply round)", ["tests/test_mm_tool_from_frame.py"], ""),
    ("MUSE-1B-G4: metric-to-tool alignment (tools.yaml metrics, frame align, multi-metric ask_separately, giai_may hoi_may)", ["tests/test_g4_metric_tool_align.py"], ""),
    ("PR-TOOLS: tool contracts in tools.yaml (returns, use when, do not use when naming a close tool, parameters), "
     "tool_contract_block, no L0 4-gram leak, prompt _build_messages byte-identical",
     ["tests/test_pr_tool_contracts.py"], ""),

    # ~750 s (130 dot bien luat tinh thu vien/cho goi, moi dot bien mot tien trinh) -> "nang": han 25 phut, --nhanh bo qua
    ("BÀI 54 v7 tester luật: 130 đột biến lách thư viện/chỗ gọi phải bị chốt chặn",
     ["tests/test_bai54_v7_luat_tester.py"], "nang"),
    ("BÀI 56 — MỘT nơi dựng câu cho người dùng (khung_tra_loi) đủ vi/en/ko: AST không còn câu theo ngôn ngữ ngoài danh sách "
     "ngoại lệ có lý do; danh mục câu 3 ngữ; CAU_THEO_MA khóa errors.*; /analyze lỗi MES ×3 mã, không quyền, chặn số × "
     "4 loại câu × vi/en/ko; vi/en y hệt 552ba3f3, ko đỏ trên bản cũ; 8 đột biến",
     ["tests/test_bai56.py"], ""),
    ("BAI 56 REST - remaining scanner-counted functions (dw_reader.kg_index/_kg_*, mes_catalog.lookup_code, "
     "mo_hinh_mien.nap_b, yaml_chat._kiem_trung): short English internal messages, exception types unchanged, "
     "no new scanner exception entries",
     ["tests/test_bai56_rest.py"], ""),
    ("BAI 56 REST reviewer (M1 cross-review) - nap_b messages keep contract tokens: vai_tro_canh.chua: for a "
     "dropped chua edge, generic assign one role for other roles, to_chuc.goc names the chua tree",
     ["tests/test_rv_BAI56_REST.py"], ""),
    ("RV 42 NO V2 - nap_b role messages for every chua edge + planner canonical-only whitelist + luoc_do ontology",
     ["tests/test_rv_42_NO_V2.py"], ""),
    ("MUSE-R-BAI56-REST-V2 - reviewer probes for nap_b contract tokens round 2",
     ["tests/test_rv_BAI56_REST_V2.py"], ""),
    ("BÀI 56 vòng 4 — đầu-cuối qua /analyze vi/en/ko: locale thô (ko-KR, ' KO ', ký tự rộng, fr/ja, số, rỗng) đi thẳng vào "
     "ktl.ngon_ngu; câu cố định data_freshness nằm ở khung_tra_loi; nhan_loai không str() trước",
     ["tests/test_bai56_v4.py"], ""),
    ("BÀI 56 v5 — khoá cột kỹ thuật + nhãn vi/en/ko (columns.NHAN), chi_so trả MÃ lý do: mọi view qua execute có nhãn "
     "3 ngữ; bất biến nhan_dinh / cờ bảng sản lượng so với 3fa43aae; luật đặt tên khoá; danh_gia cot; mã lý do × "
     "vi/en/ko; kiem_so; /analyze + CSV vi/en/ko",
     ["tests/test_bai56_v5.py"], ""),
    ("BÀI 56 v5 tester 2 — _o_tho NaN/inf/Decimal/set, mã lý do rác, hậu tố chỉ-có-cột-% đúng chỗ, nhãn NHAN 3 ngữ, "
     "đầu-cuối /analyze vi/en/ko", ["tests/test_bai56_v5_tester2.py"], ""),
    ("BÀI 56 v5b tester — hậu tố chỉ-có-cột-% theo từng danh sách × OA/OP/OQ × vi/en/ko, vị trí pct, "
     "đầu-cuối /analyze", ["tests/test_bai56_v5b_tester.py"], ""),
    # ~15 s: probe BAI 56 v5 + /analyze gia moi view x vi/en/ko + node --test columnTitle (khong npm, khong mang)
    ("B109 — tiêu đề cột giao diện lấy từ columns.NHAN: planner_result.column_labels mọi view × vi/en/ko, khoá phái "
     "sinh, bảng rỗng; FE dùng nhãn backend trước (node --test + kiểm tĩnh); eval A11b/c/d required_labels",
     ["tests/test_b109_nhan_cot.py"], ""),
    ("MUSE-B109C — nhãn theo bảng (truy_vet) + nhãn cột dẫn xuất FE, mọi bảng × vi/en/ko, ca âm khoá lạ",
     ["tests/test_b109c_labels.py"], ""),
    ("MUSE-B109C — FE: nhãn ko từ nguồn chung (terms/ui ko), dimTitle/merge, ba hàm D3 qua t()/dimTitle",
     ["tests/test_b109c_frontend.py"], ""),
    # B111 (luat B1): /analyze khong token -> "can dang nhap MES" vi/en/ko, 0 luot MES, khong token dich vu tren luot
    # HTTP (ke ca X-API-Key dung); dich_vu(ly_do) chi voi ly do khai bao; /files/mes + /export 401 khi khong token
    ("B111 — bỏ chế độ dịch vụ trên /analyze: không token → cần đăng nhập MES (vi/en/ko), 0 lượt MES, khoá API "
     "không mở token dịch vụ, dich_vu chỉ lý do khai báo, /files/mes + /export 401",
     ["tests/test_b111_khong_token.py"], ""),
    # HF-B1: MES rejects the asker's token on one endpoint -> whole turn refused, no numbers, rows not kept
    ("HF-B1 — MES từ chối token người hỏi ở 1 endpoint → cả lượt dừng, câu đăng nhập lại vi/en/ko, không số, "
     "không giữ bảng, không token dịch vụ",
     ["tests/test_hf_b1_token_rejected.py"], ""),
    # gop-2610-fix: bo cua MUSE-C34/C35/C36 truoc day khong vao tang 1 -> C35 do vi B111 ma khong ai thay
    ("MUSE-C34 — tổng planner thiếu số → None, đếm thiếu N/M (_cong_tong)", ["tests/test_muse_c34.py"], ""),
    ("MUSE-C34 tester — so planner cũ 1777b95c, ca thiếu/rác, đếm N/M", ["tests/test_muse_c34_tester.py"], ""),
    ("MUSE-C35 — lịch / kế hoạch OEE thiếu không thành 0, ghi chú thiếu N/M", ["tests/test_muse_c35.py"], ""),
    ("MUSE-C35 tester 1 — so oee_service trước C35 (8c821a11), 20 bộ × 2 nhà máy, ca ác ý",
     ["tests/test_muse_c35_t1.py"], ""),
    ("MUSE-C35 tester 1 đầu-cuối — /analyze OEE thiếu lịch/kế hoạch, ghi chú qua khung_tra_loi đúng vi/en/ko",
     ["tests/test_muse_c35_t1_e2e.py"], ""),
    ("MUSE-C36 — _dau phân biệt 0 thật và thiếu số, tỷ lệ % thiếu → None", ["tests/test_muse_c36.py"], ""),
    ("MUSE-C36 tester — property _dau/compute/enrich, oracle riêng, so bản cũ bbe97b68",
     ["tests/test_muse_c36_tester.py"], ""),
    # HOTFIX 26/10: FE MES Production gui context.messToken (thua s) -> nhan nhu mesToken, che B3, van tay, nguoi_hoi
    ("HOTFIX messToken — nhận messToken như mesToken (một nguồn USER_TOKEN_KEYS), che messtoken (tập đóng _SECRET_KEYS), "
     "vân tay/chống gửi dup, người hỏi, mesToken đứng trước khi có cả hai",
     ["tests/test_hotfix_messtoken_chap_nhan.py"], ""),
    ("CT5 — canh goi_analyze: helper doc khoa token tu nguon chung USER_TOKEN_KEYS, moi file test goi /analyze "
     "qua helper, ca khoa gia monkeypatch",
     ["tests/test_canh_goi_analyze.py"], ""),

    # GOM1 (27/10): bai Muse da cham cheo sach, test moi dang ky mot lan
    ("B53c2: ghi chú vượt 100% qua _op_vuot duy nhất", ["tests/test_oee_b53c2.py"], ""),
    ("B07e/B03wb: load_raw cột nhà máy không phân biệt hoa/thường", ["tests/test_load_raw_cot_hoa.py"], "docker"),
    ("B48d: Khaosat tên file rút gọn + hash, khoá round_id", ["tests/test_khaosat_xuat_b48d.py"], ""),
    ("B10b4: chú thích wait_for theo Python 3.11 prod", ["tests/test_dw_reader_b10b4.py"], ""),
    ("B09c2b5: nxt dùng riêng mối là báo cáo, ontology", ["tests/test_b09c2b5_nxt.py"], ""),
    ("CT4e-2 A: canh nguong thoi gian do bang CPU (process_time), bat alias gio-tuong", ["tests/test_ct4e2_A_canh.py"], ""),
    ("CT4e-2 B: 28 file test dung process_time cho nguong", ["tests/test_ct4e2_B_canh.py"], ""),
    ("CT4e-2 C: canh nguong thoi gian do bang CPU, bat alias gio-tuong", ["tests/test_ct4e2_C_canh.py"], ""),
    # MHM-P0 (22/10): quet_luoc_do xuat JSON + so_sanh luoc do; du lieu gia, < 2 s
    ("MHM-P0 — quet_luoc_do: JSON và Markdown cùng một kết quả quét, so_sanh bắt đổi lược đồ, ma 6; đột biến bỏ canh/thêm bảng",
     ["tests/test_quet_luoc_do.py"], ""),
    # MHM-P0: CO Y HONG cho den P5 (docs/mo-hinh-mien-20261022.md muc 5.4) — ontology/tools/templates chua tham chieu luoc do.
    # run_all KHONG co co "da biet HONG": bo nay lam bang TONG HOP bao 1 tang HONG cho den khi P5 sua; KHONG noi test.
    ("MHM-P0 — test_luoc_do: ontology/tools/templates tham chiếu lược đồ A (JSON) + B; 3 ngôn ngữ; đột biến (HỎNG có chủ ý tới P5)",
     ["tests/test_luoc_do.py"], ""),
    # MHM-P1 (22/10): B khai tay + KG_TREE sinh tu A + B giong het ban viet tay cu; HQ ao / la_cuoi / loai tram; dot bien
    ("MHM-P1 — mo_hinh_mien.yaml (B) nạp lỗi khi tham chiếu loại không có trong A; KG_TREE sinh == bản cũ + HQ/la_cuoi/loại trạm; đột biến",
     ["tests/test_mo_hinh_mien.py"], ""),
    ("MUSE-51-G1 — frame_scope.check: chỉ số × cấp tham chiếu B (A1–A10 + đột biến + ratchet AST)",
     ["tests/test_51_frame_scope.py"], ""),
    ("MUSE-51-G3 — wiring app.py §3.5: blocked / N-run theo nhà máy / bong / tat (A16–A21)",
     ["tests/test_51_wiring.py"], ""),
    ("MUSE-51-G5 — tổng nhiều nhà máy: góp theo từng chỉ số, số cộng được, ghi chú khi không có dòng (P1–P10)",
     ["tests/test_51_g5_probe.py"], ""),
    # MHM-P1 tester doc lap: KG_TREE/KG_RELS/SQL == b10e6904 tung byte; B doi chieu tai lieu; nap_b bao loi; dot bien ma + du lieu
    ("MHM-P1 tester — KG == b10e6904 từng byte; B khớp tài liệu 2.1–2.4/4; nap_b báo lỗi; đột biến mã + dữ liệu",
     ["tests/test_mhm_p1_tester.py"], ""),
    # MHM-P1 vong 2 tester doc lap lan 2: HQ vs LIVE, ten cho MOI loai, B parse tu doc DUYET, _kiem_truc/cay/cap/canh trung, dau-cuoi /analyze, 21 dot bien
    ("MHM-P1 tester 2 — HQ==LIVE, tên mọi loại, B==tài liệu DUYỆT (parse .md), _kiem_truc/cay/cap, đầu-cuối /analyze, đột biến loader",
     ["tests/test_mhm_p1_tester2.py"], ""),
    # MHM-P1 vong 3 tester: dau vao B hong cung lop (khoa lai long sau, list rong, chuoi thay list, NFC/NFD, YAML trung khoa, LIVE moi), KG==b10e6904, dau-cuoi /analyze
    ("MHM-P1 tester 3 — B hỏng cùng lớp (khóa lạ sâu, list rỗng, chuỗi/list, NFC/NFD, YAML trùng khóa, LIVE mới), KG==b10e6904, đầu-cuối /analyze",
     ["tests/test_mhm_p1_tester3.py"], ""),
    # MHM-P1 vong 4 tester: khoa YAML trung nhieu do sau, ten_chuan Unicode, canh chua thieu/vong/tu tro, mot cho, dot bien, dau-cuoi
    ("MHM-P1 v4 tester — khóa YAML trùng nhiều độ sâu, ten_chuan Unicode, cạnh chua thiếu/vòng/tự trỏ, một chỗ, đột biến, đầu-cuối /analyze",
     ["tests/test_mhm_p1_v4_tester.py"], ""),
    # MHM-P1 vong 5 coder: yaml_chat dem trung tren value GOC (merge key hop le), mot lop loi YamlChatLoi, ten_chuan gop khoang trang/ZW
    ("MHM-P1 v5 — merge key không bị báo trùng, mọi lỗi YAML là YamlChatLoi→MoHinhMienLoi (tên tệp+dòng), ten_chuan khoảng trắng/ZWSP, đột biến, đầu-cuối /analyze",
     ["tests/test_mhm_p1_v5.py"], ""),
    # MHM-P1 vong 5 tester: merge/nguon merge/hai << /file khong UTF-8, ten_chuan bo MOI ky tu vo hinh (loai Cf), dot bien, dau-cuoi
    ("MHM-P1 v5 tester — nguồn merge trùng khoá, hai <<, BOM/không UTF-8, ten_chuan bỏ mọi ký tự vô hình (Cf), đột biến, đầu-cuối /analyze",
     ["tests/test_mhm_p1_v5_tester.py"], ""),
    # MHM-P1 vong 5b tester: ten_chuan bo vo hinh TRUOC NFKC (Cf chen giua chu va dau ket hop / jamo), luy dang, dot bien
    ("MHM-P1 v5b tester — ky tu vo hinh chen giua chu và dấu/jamo vẫn ra MỘT tên, ten_chuan lũy đẳng, đột biến thứ tự, đầu-cuối /analyze",
     ["tests/test_mhm_p1_v5b_tester.py"], ""),
    # MHM-P1 vong 5c tester: ten_chuan luy dang tren 6000 chuoi ngau nhien, casefold-khong-dong, Cf moi vi tri, dot bien thu tu
    ("MHM-P1 v5c tester — ten_chuan lũy đẳng (chuỗi ngẫu nhiên, casefold không đóng NFKC), Cf mọi vị trí, nap_b báo trùng, đột biến",
     ["tests/test_mhm_p1_v5c_tester.py"], ""),
    # BAI58 v3: config YAML loads through yaml_chat.nap_chat, check_all at startup, ratchet on yaml.safe_load/load
    ("BAI58 v3 — every config YAML file loads through yaml_chat.nap_chat (duplicate key / syntax error -> YamlChatLoi, check_all in lifespan, AST ratchet bans safe_load/load outside yaml_chat.py)",
     ["tests/test_bai58_v3.py"], ""),
    # BAI58 v3 round 2 (S2 review): dw_reader._kg_aliases must not swallow YamlChatLoi; ratchet must catch every PyYAML load entry point
    ("BAI58 v3 review — kg_aliases raises YamlChatLoi on broken alias YAML, ratchet rejects full_load / unsafe_load / *_load_all / getattr / from-import bypasses",
     ["tests/test_rv_BAI58_V3.py"], ""),
    # BAI58 v3 round 2 cross-review (M2): 11 probe cases, duplicate key / syntax error on loaders not covered by the task tests
    ("BAI58 v3 cross-review probes — registry, metrics, tra_kho schema, mes_catalog endpoints, nhan_dinh, phep_tinh, query_builder raise YamlChatLoi; valid files still load",
     ["tests/test_rv_BAI58_V3_v2.py"], ""),

    # MHM-P2a (22/10): A giu cot ma nha may cua cha + cot loai cap (final_yn); B chi tham chieu. Luat H: cau chat cham KG
    # qua /analyze ra cung SQL kho + SQL canh cay KG nhu ad542f73 (dau van tay); MHM-B1-LOC DOI CO CHU Y dau van tay
    # phan canh cay to chuc: phan nay nay loc nha may (truoc day khong loc) — xem DAU_CAY_GOC trong test_mhm_p2a_chat.py.
    ("MHM-P2a — câu chat hỏi sâu qua /analyze → hoi_sau → SQL KG giống hệt trước P2a; SQL cạnh cây KG giống hệt",
     ["tests/test_mhm_p2a_chat.py"], ""),
    # MHM-P2a tester S3 (22/10): goc re A doi chieu DDL backup (pg_restore -s) + 13 canh chep tay; tach_cot_nha_may theo
    # cot CHA; nap_b loi khi A thieu/sai/cu; job dem ma 6 dung mot lan (fixture); luat H; 14 dot bien ma + du lieu
    ("MHM-P2a tester S3 — A khớp DDL backup + cạnh chép tay; tách cột nhà máy theo cột CHA; nap_b lỗi khi A sai/cũ; job đêm mã 6 đúng một lần; đột biến",
     ["tests/test_mhm_p2a_tester.py"], ""),
    # MHM-P2a vong 2 (S3-5, 23/10): phia CHA cua FK = PK trong A (khoa/khoa_nha_may, FK lech PK -> ma 3); cot id nut KG,
    # CATALOG_UNIQUE, cot nha may cha trong SQL canh cay deu tu A; cot phai co trong A; e2e chat tren A doi ten cot PK
    ("MHM-P2a vòng 2 — phía cha FK = PK trong A; id nút KG / CATALOG_UNIQUE / cột nhà máy cha SQL cây từ A; e2e chat",
     ["tests/test_mhm_p2a_v2.py"], ""),
    # MHM-P2a vong 2 tester (23/10): hash 16b89d6c do doc lap; doi ten PK trong A -> KG_TREE / NODE_SOURCE / CATALOG / SQL
    # theo; A hong khoa -> MoHinhMienLoi; 8 dot bien ma + 1 dot bien A; e2e chat tren A that / A mat khoa
    ("MHM-P2a vòng 2 tester — đổi tên PK trong A thì KG theo; A hỏng khóa báo lỗi rõ; đột biến; e2e chat",
     ["tests/test_mhm_p2a_v2_tester.py"], ""),
    # MHM-P2a-v3 (23/10): y P2a ap len cau truc P1 cuoi (kg.to_chuc.goc, nap_chat, ten_chuan); canh A giua hai loai B dung
    # phai co vai tro (cay dut giua chung khong con lo qua cot_nha_may_cha); dot bien safe_load / .lower() / id cha theo ten; e2e
    ("MHM-P2a-v3 — cột cây KG từ A trên cấu trúc P1 cuối; cạnh A không vai trò báo lỗi; đột biến safe_load/.lower()/id cha theo tên; đầu-cuối /analyze",
     ["tests/test_mhm_p2a_v3.py"], ""),
    # MHM-P2a-v3 tester (24/10): A la nguon cot (doi cot 4 canh + PK 3 loai -> KG_TREE / NODE_SOURCE / CATALOG / SQL theo A);
    # A lech -> loi dung canh; B khai lai cot 6 cho -> loi; luat canh A khong vai tro (bo tung canh B); gom khong cot viet tay;
    # dau-cuoi /analyze (p2a_chat) + SQL canh cay theo A; 8 dot bien ma
    ("MHM-P2a-v3 tester — A là nguồn cột (đổi cột/PK → KG_TREE, SQL cây theo A); A lệch báo đúng cạnh; B khai lại cột báo lỗi; cạnh A không vai trò; đột biến",
     ["tests/test_mhm_p2a_v3_tester.py"], ""),
    # MHM-P2b1 (24/10): ~4-6 phut — 2 lan nap backup that 23/10 (TMS + DJVN) + 3 lan build; oracle FK doc tu DDL backup
    ("MHM-P2b1 — cây KG mới (Kho / Ca / Thiết bị) sinh từ A+B: oracle FK từ DDL backup, dữ liệu thật TMS+DJVN đếm nút/cạnh "
     "theo raw, lọc nhà máy (work_form DJVN1 trùng id trong DB TMS), truy vấn kho, đột biến nhà máy con",
     ["tests/test_mhm_p2b1.py"], "nang"),
    # MHM-B1-LOC (28/10): moi canh cay KG (ke ca cay to chuc) + moi nut to chuc deu loc nha may; du lieu gia 2 nha may
    # TRUNG id o moi cap cay to chuc -> KG FAC01 chi nut/canh FAC01, KG DJVN1 chi nut/canh DJVN1 (do tren goc, xanh sau sua)
    ("MHM-B1-LOC — lọc nhà máy toàn bộ cây KG: SQL cạnh cây + nút tổ chức lọc nhà máy; KG giả 2 nhà máy trùng id mỗi cấp",
     ["tests/test_mhm_b1_factory_filter.py"], "nang"),
    # MUSE-43-G1 (28/10): phan giai ten trong khung -> nut KG (ham thuan, khong I/O); KG gia nho vi/en/ko:
    # nhom/loai -> leaves, mo ho khong doan, nha may khac -> not_found + other_factory, rac khong nem loi
    ("MUSE-43-G1 — phân giải tên trong khung → nút KG: nhóm/loại → leaves, mơ hồ không đoán, nhà máy khác → not_found + other_factory",
     ["tests/test_node_resolver.py"], ""),
    # 4.3 round 1-3 (29/10): acceptance suite + AST ratchet (MUSE-43-ACC/-V2) and cross-review tests of ACC/G1/G2
    ("4.3 — node_resolver acceptance (section-7 contract)", ["tests/test_node_resolver_acceptance.py"], ""),
    ("4.3 — node_resolver AST ratchet", ["tests/test_node_resolver_ratchet.py"], ""),
    ("KHOAN-KO-MA-LATIN-RESOLVE-SUA — glued Latin|Hangul token resolves to bare code", ["tests/test_ko_ma_latin_resolve.py"], ""),
    ("KHOAN-KO-MA-LATIN-LOP-CHAN-SUA — glued code at validate + fabricated-span layers", ["tests/test_ko_ma_latin_lop_chan.py"], ""),
    ("4.3 người chấm ACC-V2", ["tests/test_rv_43_ACC_V2.py"], ""),
    ("4.3 người chấm G1-V2", ["tests/test_rv_43_G1_V2.py"], ""),
    ("4.3 người chấm G1-V3", ["tests/test_rv_43_G1_V3.py"], ""),
    ("4.3 người chấm G2-V2", ["tests/test_rv_43_G2_V2.py"], ""),
    ("MUSE-43-G3-ACC — 4.3 G3 acceptance: /analyze wiring, to_filters, MES catalog adapter, tat/bong (section-8 contract)", ["tests/test_43_g3_acceptance.py"], ""),
    # MUSE-44-ACC (29/10): acceptance for 4.4 G1 scan_compare + G2 dw_reader.raw_serials (design 4.4 sections 4, 5, 7)
    ("MUSE-44-ACC — 4.4 acceptance: scan_compare compare/split_period/merge_parts + dw_reader.raw_serials DISTINCT/half-open/unlabeled + cross-review rv cases (SQL-driven fake, split validation with cutoff None)", ["tests/test_44_acceptance.py"], ""),
    # Round 7 (group 6): rv files as separate one-file suites (see MUSE-44-G2 note above).
    ("MUSE-44-ACC rv — 4.4 acceptance cross-review cases", ["tests/test_rv_44_ACC.py"], ""),
    ("MUSE-44-ACC rv v3 — 4.4 acceptance cross-review cases round 3", ["tests/test_rv_44_ACC_V3.py"], ""),
    # MUSE-43-G3 (29/10): noi node_resolver vao _kiem_ma_go sau co HIEU_CAU_KHUNG (tat/bong/bat);
    # khung -> loc, nhieu line mot plan, catalogue MES khi kho thieu, hoi lai thay vi tra toan nha may
    ("MUSE-43-G3 — nối node_resolver vào _kiem_ma_go: khung → lọc, nhiều line một plan, catalogue MES, cờ tat/bong/bat",
     ["tests/test_43_g3_noi.py"], ""),
    ("KHOAN-DANHMUC-TEN — G3 catalogue sentences name the typed element (not-found via MES / no endpoint)", ["tests/test_g3_catalog_named.py"], ""),
    ("KHOAN-LOC-CHUA-KIEM — G3 filter key without a catalogue endpoint runs unchecked and is verified row by row (GS E249 (3))", ["tests/test_g3_unchecked_filter.py"], ""),
    ("KHOAN-LOC-CHUA-KIEM V2 — wh views filter mapped filter keys locally on normalized rows and keep the field in dims (GS E253)", ["tests/test_wh_unchecked_local_filter.py"], ""),
    ("KHOAN-3258-CHUANHAP-V1 — unreceived_docs: planned GR/GI documents with actual_qty null/0, cancelled excluded (GS E264)", ["tests/test_unreceived_docs.py"], ""),
    # MUSE-51-G2 (02/11): design 5.1 sections 3.3/3.4 - organisation frame kinds (plant/team/group/part)
    # resolve through node_resolver, frame nha_may resolved to API codes / B headquarters, flags off byte-identical
    ("MUSE-51-G2 — 5.1 frame organisation kinds + resolved factory (A11-A15)",
     ["tests/test_51_frame_factory.py"], ""),
    # MUSE-44-G1 (29/10): pure two-source scan comparison (design 4.4 section 4);
    # compare C1-C6, split_period boundaries, merge_parts sums/boundary/contiguity
    ("MUSE-44-G1 — pure two-source scan comparison: compare, split_period, merge_parts (design 4.4 section 4)",
     ["tests/test_44_g1_scan_compare.py"], ""),
    # Round 7 (group 6): rv file as a separate one-file suite (see MUSE-44-G2 note above).
    ("MUSE-44-G1 rv — scan comparison cross-review cases", ["tests/test_rv_44_G1.py"], ""),
    # MUSE-M3-LEAD-44 (31/10): 4.4 round 2 - G3 scan_count service + app routing, G4 all-process
    # scan table + scan_all_serials reader, lead acceptance (both sources, gap, axis, no-machine)
    # run_all chuan: moi bo dang ky dung MOT file (bo gop 3 file bi S2 bat o vong 4 — file sau bi bo qua)
    ("MUSE-44V2-G3 — 4.4 round 2: scan_count service + routing",
     ["tests/test_44v2_g3_scan_count.py"], ""),
    # KHOAN-E312-D-SCANCOUNT-SUA-V1 (M2): scan node/period from the ticket only (E312).
    ("KHOAN-E312-D-SCANCOUNT-SUA-V1 — scan node/period from ticket only",
     ["tests/test_e312_scan_from_ticket.py"], ""),
    # KHOAN-NHOM-0811 group 1 (08/11): harvest — C1 bare-number dates, B2 new-day
    # session factory (gio_vn), danh_muc catalogue service + guard (fake KG).
    ("KHOAN-NHOM-0811-V1 — group 1 harvest: C1 dates + B2 day/factory + danh_muc",
     ["tests/test_khoan_nhom1.py"], ""),
    # KHOAN-DANHMUC-GUARD-V1 (14/11): the LLM's danh_muc tool is kept, no
    # period is written into a catalogue turn (vi/en/ko + follow-up).
    ("KHOAN-DANHMUC-GUARD-V1 — catalogue tool kept, no period on catalogue turns",
     ["tests/test_danh_muc_tool_kept.py"], ""),
    # KHOAN-NHOM-0811 group 2 (08/11): ask back when a required piece is
    # missing — factory nowhere named, unresolvable frame period never
    # inherits, present-tense "now" resolves to today (fake LLM).
    ("KHOAN-NHOM-0811-V5 — group 2: missing factory / period ask-back",
     ["tests/test_khoan_nhom2.py"], ""),
    # KHOAN-NHOM-0811 group 3 (09/11): station output routed by tool contracts (GS E87), no code gate.
    ("KHOAN-NHOM-0811-V13 — group 3: station output by contract, no gate",
     ["tests/test_khoan_nhom3.py"], ""),
    # KHOAN-B8-HAI-NHA-MAY-V1 — group 4: a question scoping both/all factories
    # records the full scope in the plan (schema scope values + H62 prompt rule).
    ("KHOAN-B8 — group 4: two-factory scope in the plan (H62)",
     ["tests/test_khoan_nhom4.py"], ""),
    # KHOAN-B8-HAI-NHA-MAY-V2 — group 4 round 2: the combined scope runs per
    # permitted factory with separate results (fake MES, fake permission).
    ("KHOAN-B8-V2 — group 4: combined scope runs per permitted factory (H62)",
     ["tests/test_khoan_nhom4_v2.py"], ""),
    # KHOAN-B9-NHOM5-V1 — group 5: the ticket adapter completes a today
    # frame that names no start mark (working day so far) and builds the
    # tu_moc start anchor from the descriptor's start point.
    ("KHOAN-B9 — group 5: today-frame marks + tu_moc start anchor",
     ["tests/test_khoan_nhom5.py"], ""),

    # KHOAN-DANH-MUC-V3 C2 (GS E64): chart asked without a type -> `default`,
    # code picks the type from the data (time -> line, share -> pie, groups -> bar).
    ("KHOAN-DANH-MUC-V3 C2 — chart default: every metric x named/unnamed x vi/en/ko",
     ["tests/test_chart_default.py"], ""),
    ("MUSE-44V2-G4 — 4.4 round 2: fact_scan_all_process + scan_all_serials reader",
     ["tests/test_44v2_g4_scan_all.py"], ""),
    ("MUSE-44V2-CHAP-NHAN — 4.4 round 2: lead acceptance (both sources, gap, axis, no-machine)",
     ["tests/test_44v2_acceptance.py"], ""),
    # MUSE-43-FIX-L2 (30/10): ghim 4 sua ratchet cua 4.3 — LOI_KHAI_BAO noi len o node_filters (BAI 54 R4),
    # cau kg_not_in_catalog tu nguon chu chung ontology (BAI 59), nhan dw_reader ngan kieu nhan cu (BAI 56 I1),
    # danh muc khung chi them loai 4.3 khi co thoi gian khong tat (MUSE 3.2 byte goc)
    ("MUSE-43-FIX-L2 — 4 ghim hồi quy ratchet 4.3: LOI_KHAI_BAO nổi lên, câu chung ontology, nhãn dw_reader, cổng prompt theo cờ thời gian",
     ["tests/test_43_fix_l2.py"], ""),
    ("MUSE-R-43-FIX-L2 — reviewer probes for the 4.3 ratchet fixes",
     ["tests/test_rv_43_FIX_L2.py"], ""),
]
# Thoi han mac dinh (giay) theo nhom: Python thuan chi vai giay nen 5 phut da rat rong. Docker/nang 25 -> 40 phut
# (B05q): luc 113 tai nang, fact_hong_ij mat 1.495 s = 99,7% han 25 phut; moi check_db 25-36 s khi cac bo chay
# song song so voi ~9 s khi chay rieng -> cham do tranh CPU/IO chung, khong phai do bo to. 4 vong tach
# (B20b -> B20e) khong hoi tu: tach xong may ban hon la bo lai sat han. 40 phut van chan duoc bo treo vo han;
# CANH BAO o 60% (24 phut) van bao som bo nao can tach.
# B05r: 40 -> 25 phut, nguong CANH BAO 15 phut. Goc cua cham la moi --check mo ~220 `docker exec psql` (TMS 219
# tien trinh / 155,8 s tren kho that); nay check_db giu mot phien psql cho moi DB -> vai tien trinh, bo docker/nang
# het sat han. 40 phut chi la han tam cua B05q.
TIMEOUTS = {"": 5 * 60, "docker": 25 * 60, "nang": 25 * 60}
# Tran rieng tung bo (chi khi dung TIMEOUTS mac dinh; --timeout van ghi de tat ca). B65-4: test_b64_5c_tester chay
# rieng 236 s, sat tran 300 s cua nhom "" -> may tai cao la QUA GIO gia. Chi nang tran, khong doi ca.
TRAN_RIENG = {"tests/test_b64_5c_tester.py": 10 * 60,
              # 376 s solo on the merged tree 01:36 21/11, prod 319 s solo (1.18x, not a perf regression); prod also
              # timed out at 300 s under load (GS E862)
              "tests/test_bai54_v5b_tester.py": 10 * 60,
              # B98 tester: ~126 s rieng (7 dot bien, moi ban sao chay lai ca bo) -> may tai cao de QUA GIO gia
              "tests/test_b98_tester.py": 10 * 60,
              # BAI 49: 7 dot bien, moi ban sao chay lai A-C
              "tests/test_b49.py": 10 * 60,
              # BAI 49 tester S1T: 11 dot bien, moi ban sao chay lai G-A
              "tests/test_b49_tester.py": 15 * 60,
              # HOA-e470fff: B64-0 tester ~400 s CPU (user 6m39s do 71132 cau x so find cu 7c7fb58 voi moi; deploy-5676018
              # ghi 377 s/354 s rieng, da "nen tach bo"), B65-2b L2 tester5 ~270-330 s: sat/vuot tran 300 s ca khi may ranh
              "tests/test_thoi_gian_chung_tester.py": 15 * 60,
              "tests/test_b65_2b_l2_tester2.py": 10 * 60,
              # MHM-P2a tester S3: 14 dot bien x ban sao chay lai ca bo (~7 s/lan) + luat H chay test_mhm_p2a_chat
              "tests/test_mhm_p2a_tester.py": 10 * 60,
              # MHM-P2a v2 tester: 9 ban sao Backend chay lai bo con (~3 s) + e2e chat 2 lan (~50 s rieng)
              "tests/test_mhm_p2a_v2_tester.py": 10 * 60,
              # MHM-P2a-v3: 5 ban sao Backend chay lai muc 1 + 2 tien trinh e2e /analyze
              "tests/test_mhm_p2a_v3.py": 10 * 60,
              # MHM-P2a-v3 tester: 8 ban sao Backend chay lai bo con + 3 tien trinh e2e
              "tests/test_mhm_p2a_v3_tester.py": 10 * 60}
# B05t: mac dinh toi da 8 bo docker/nang cung luc (truoc: ca 60 bo cung luc). 60 bo cung initdb mot luc
# tren 113 (44 nhan, dung chung ~45 container du an khac) -> luc may tai 30, luot B05s 8 bo HONG gia
# "postgres trong sun_test_* khong san sang", ca 8 chet cung moc ~229 s; B05r v2 lan 1 cung 3 bo nhu vay.
# Tong thoi gian cac bo khi chay dong loat ~20.500-22.900 s (B05r, B05r v2, B05s) = moi bo ~450 s, trong
# khi chay rieng nhanh hon ~3 lan (check_db 9 s rieng / 25-36 s song song, ghi chu B05q) -> 8 bo cung luc
# uoc ~15-20 phut, chi dung ~8 postgres tam thay vi 60. --song-song 0 van chay nhu cu khi may ranh.
DEFAULT_SONG_SONG = 8
# TANG1-SS (chu SP 20/10): nhom Python thuan truoc day chay tuan tu 1 nhan (~27 phut/luot tren 113, 44 nhan) ->
# chay song song toi da ngan nay bo. Ghi de: --song-song-thuan N hoac bien SUN_RUN_ALL_JOBS; 1 = tuan tu nhu cu.
DEFAULT_SONG_SONG_THUAN = 8
ENV_SONG_SONG_THUAN = "SUN_RUN_ALL_JOBS"
# Bo Python thuan KHONG duoc chay chong voi bo khac -> chay SAU khi moi bo song song (thuan + docker/nang) xong,
# tung bo mot. Ly do moi muc:
#   do thoi gian   — so thoi gian tuong voi nguong (ReDoS, "< 0,5 s", perf_counter): may ban la HONG gia;
#   thu tu theo gio — dan xen luot bang sleep/han ngan: tranh CPU lam lech thu tu;
#   kho THAT       — doc sun_dw that qua `docker exec sun_dw psql` (DB chung co dinh, khong phai container tam);
#   ghi cho chung  — ghi vao tai nguyen co dinh dung chung (vd .git cua repo).
# Khoa theo file (moi file trong lenh cua bo, ke ca file thu 2, 3 cua bo gop). Khong chac -> ghi vao day.
# Ra soat 20/10: 0 bo Python thuan dung ten container / cong / file khoa co dinh (container: sun_test_<hex>,
# cong: bind 0, file tam: mkdtemp) — tim lai bang grep khi them bo.
TUAN_TU = {
    "tests/test_e915_redos_day_en.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_e917a_compare_disjoint_day.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_e938_redos_p1_p2.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b84b_v2_tester.py": "do thoi gian: ReDoS nguong giay",
    "tests/test_b84b_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b87.py": "do thoi gian: A 20k ky tu < 2 s",
    "tests/test_auth_plan_muse.py": "do thoi gian: A 100000 lan < 1 s",
    "tests/test_c28_tester.py": "do thoi gian: A 100000 lan < 1 s",
    "tests/test_b66_dem_muse_tester.py": "do thoi gian: 100k dong < 1 s",
    "tests/test_c18v2_tester.py": "do thoi gian: 100k dong < 1 s",
    "tests/test_c25_tester.py": "do thoi gian: 100k muc < 1 s",
    "tests/test_b65_7c3.py": "do thoi gian: ReDoS nguong giay",
    "tests/test_b81_tester.py": "do thoi gian: ReDoS nguong giay",
    "tests/test_b81v2_tester.py": "do thoi gian: ReDoS nguong giay",
    "tests/test_b83.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b83_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b84.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b84_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b83v2_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b84v2_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b84v3_tester.py": "do thoi gian: ReDoS < 1 s",
    # HAM-CHET V3B (GS E516): khung_vat_ngay removed, no production caller.
    # test_c16v2_tester.py deleted; test_muse_c16_tester.py no longer measures
    # timing, so both leave TUAN_TU. test_b70b keeps its YAML ReDoS timing guard.
    "tests/test_b70b_vat_ngay_muse.py": "do thoi gian: nguong giay",
    "tests/test_c23_tester.py": "do thoi gian: 100k dong < 1 s",
    "tests/test_muse_c15_v3_tester.py": "do thoi gian: ReDoS 30k ky tu < 1 s",
    "tests/test_n9_registry_cold.py": "do thoi gian: khoi dong lanh registry <= 0,8 s",
    "tests/test_muse_c15_v2_tester.py": "do thoi gian: perf-dai < 1 s",
    "tests/test_muse_c15_tester.py": "do thoi gian: 100k dong x 200 line < 1 s",
    "tests/test_b65_7b_nhieu_line_muse.py": "do thoi gian: perf < 1 s",
    "tests/test_b65_7b_tester.py": "do thoi gian: cau dai < 0,5 s, 200k dong < 2 s",
    "tests/test_moc_ngay_muse.py": "do thoi gian: rac 100k < 0,5 s",
    "tests/test_muse_c17_tester.py": "do thoi gian: rac 100k < 0,5 s",
    "tests/test_muse_c17_v2_tester.py": "do thoi gian: rac 100k < 0,5 s",
    "tests/test_b05h.py": "do thoi gian: FIFO tra ve <= 2 s",
    "tests/test_b07c1_ma_bi_cat.py": "do thoi gian: chuoi dai < 0,5 s",
    "tests/test_b07f_nhieu_ma.py": "do thoi gian: ReDoS < 2 s",
    "tests/test_b07g_ten_goi.py": "do thoi gian: 'line '*2000 < 1 s",
    "tests/test_b09d2h.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b09d4_tester.py": "kho THAT: docker exec sun_dw psql (sun_reader)",
    "tests/test_b10s2b2g_luot_quet.py": "do thoi gian: ReDoS cau 499 ky tu < 0,5 s",
    "tests/test_b11c_lop_d.py": "do thoi gian: ReDoS < 2 s",
    "tests/test_b52.py": "do thoi gian: timeout khong treo < 2 s",
    "tests/test_b52_tester.py": "do thoi gian: song song khong cong don < 1,2 s, stop < 1 s",
    "tests/test_b53a6_tester.py": "thu tu theo gio: 3 luot chong nhau nho time.sleep 0,3 s",
    "tests/test_b53b1_ngu_canh.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b53b2_chi_ra_top.py": "do thoi gian: chuoi 2000 ky tu < 3 s",
    "tests/test_b53b2b_khoang_thang.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b53b2b_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b53e234_ngu_canh.py": "do thoi gian: 2000 ky tu < 1 s",
    "tests/test_b54s2_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b54s2_tester2.py": "do thoi gian: het han < 4 s",
    "tests/test_b54s_tester3.py": "do thoi gian: ReDoS chuoi 2 MB < 2 s",
    "tests/test_b56d.py": "do thoi gian: FIFO khong treo <= 5 s (join 5 s)",
    "tests/test_b58_do_moi.py": "do thoi gian: ReDoS < 0,3 s",
    "tests/test_b58_moc_tuong_doi.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b58_tester.py": "kho THAT: docker exec sun_dw psql; do thoi gian: connect treo < 4 s",
    "tests/test_b64_1_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_1_thang_lich.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_2_tester.py": "ghi cho chung: git worktree add/remove tren .git cua repo",
    "tests/test_b64_3_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_4_rewriter.py": "do thoi gian: cau dai < 3 s",
    "tests/test_b64_4_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_5_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_5_tuan_ky.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b64_5_v3.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_5c.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b64_5c_tester.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b65_2_vong_sua.py": "do thoi gian: ReDoS < 6 s, 2000 dong < 1,2 s",
    "tests/test_b65_2b_l1.py": "do thoi gian: bang 2000 dong < 3 s",
    "tests/test_b65_2b_l1_tester.py": "do thoi gian: ReDoS < 2 s",
    "tests/test_b65_2b_l2_tester.py": "thu tu theo gio: dan xen luot bang asyncio.sleep 20-50 ms",
    "tests/test_b65_2b_l2_tester2.py": "do thoi gian: < 2 s",
    "tests/test_b65_3_tester.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b65_3e.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b65_4c.py": "do thoi gian: ReDoS < 3 s",
    "tests/test_b65_4d.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_7_luot2.py": "do thoi gian: 20.000 ky tu < 0,2 s",
    "tests/test_b65_7_luot2_tester.py": "do thoi gian: 20.000 ky tu < 1,5 s",
    "tests/test_b65_7_luot2b.py": "do thoi gian: 21.000 ky tu < 1 s",
    "tests/test_b65_7_luot4.py": "do thoi gian: cau 20k ky tu < 2 s",
    "tests/test_b65_7_luot4_tester.py": "do thoi gian: cau 20k ky tu < 3 s",
    "tests/test_b65_7_luot4_v2.py": "do thoi gian: cau dai < 2 s",
    "tests/test_b65_7_tester.py": "do thoi gian: 20.000 ky tu < 0,2 s",
    "tests/test_b65_7_thuc_the.py": "do thoi gian: cau 20.000 ky tu < 50 ms",
    "tests/test_b65_8.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8_tester.py": "do thoi gian: ReDoS < 3 s",
    "tests/test_b68b_khoa_ngu_canh.py": "thu tu theo gio: luot chong nhau dat bang time.sleep",
    "tests/test_b68b_v2_tester.py": "do thoi gian: context 4 MB < 2 s",
    "tests/test_b69_c14_muse.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b69_c14_tester.py": "do thoi gian: ReDoS > 0,5 s la loi",
    "tests/test_b69_ke_thua_ky.py": "do thoi gian: cau rat dai < 0,5 s",
    "tests/test_b69_tester.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b69_v2.py": "do thoi gian: ReDoS 100k <= 50 ms",
    "tests/test_defect_note_b57_tester.py": "do thoi gian: _run that < 5 s",
    "tests/test_dinh_tuyen_chung.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_dsn_parse_b54s2.py": "do thoi gian: asyncpg nhanh < 10 s",
    "tests/test_dw_month_b09d2_sua2.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_dw_month_b09d3.py": "kho THAT: docker exec -i sun_dw psql (sun_reader)",
    "tests/test_dw_month_b09d3_tester.py": "kho THAT: docker exec -i sun_dw psql (sun_reader)",
    "tests/test_dw_month_b09d3_tester2.py": "kho THAT: psql cua test_dw_month_b09d3_tester",
    "tests/test_dw_reader_b10b3.py": "do thoi gian: close treo cat o tran < 1 s",
    "tests/test_dw_reader_b10b3_kiemthu.py": "thu tu theo gio: semaphore + asyncio.sleep 0,05-1,1 s, han 0,1 s",
    "tests/test_dw_reader_pha.py": "do thoi gian: connect treo -> API < 3 s",
    "tests/test_dw_reader_token.py": "do thoi gian: 7 s <= tong < 8 s, cache < 1 s",
    "tests/test_dw_reader_token_pha.py": "do thoi gian: cong dong -> False < 1,5 s",
    "tests/test_fill_thang_b09d2d.py": "do thoi gian: regex khoa dai < 0,5 s",
    "tests/test_b65_5_khung_tang1.py": "do thoi gian: cau 20.000 ky tu < 1 s",
    "tests/test_b65_5_khung_tang1_tester.py": "do thoi gian: khung rat lon + cau 30.000 ky tu < 1 s",
    "tests/test_hieu_cau_chung.py": "do thoi gian: cau 20.000 ky tu < 1 s",
    "tests/test_hieu_cau_tester.py": "do thoi gian: ReDoS < 2 s",
    "tests/test_hoi_sau_chat.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_hoi_sau_dw.py": "do thoi gian: qua thoi gian < 1,5 s",
    "tests/test_khaosat_xuat.py": "do thoi gian: 320 ten x 8 o < 10 s",
    "tests/test_kiem_bi_mat.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_kiem_so_chung.py": "do thoi gian: ReDoS < 2,5 s, tach so tuyen tinh",
    "tests/test_moc_noi_tai_chung.py": "do thoi gian: 20.000 dong < 1 s",
    "tests/test_nguong_gia_dinh.py": "do thoi gian: cau dai < 1 s",
    "tests/test_nguong_gia_dinh_tester.py": "do thoi gian: ReDoS < 1 s, cau > 400 < 0,2 s",
    "tests/test_oee_scan_date.py": "do thoi gian: 84k luot quet < 5 s",
    "tests/test_phep_tinh_chung.py": "do thoi gian: cau 100k ky tu < 0,5 s",
    "tests/test_phep_tinh_noi.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_ra_soat_pha.py": "do thoi gian: che chuoi dai < 1 s",
    "tests/test_ra_soat_phan_loai.py": "do thoi gian: che chuoi dai < 1 s",
    "tests/test_ra_soat_phan_loai_pha2.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_run_all.py": "do thoi gian: bo treo dung som, song song nhanh hon tuan tu",
    "tests/test_scrub_b54s.py": "do thoi gian: 70 KB < 0,5 s",
    "tests/test_ten_goi_map.py": "do thoi gian: cau dai < 0,5 s",
    "tests/test_ten_goi_map_tester.py": "do thoi gian: 45k ky tu < 0,5 s",
    "tests/test_tester_b05h.py": "do thoi gian: json 5 MB < 3 s",
    "tests/test_tester_b05h_v2.py": "do thoi gian: mask 5 MB < 1 s",
    "tests/test_thoi_gian_chung.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_thoi_gian_chung_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_tra_kho_guard.py": "do thoi gian: cau ~3.900 ky tu < 1 s",
    "tests/test_tra_kho_khop_ky.py": "do thoi gian: < 1 s moi ca",
    "tests/test_truy_vet_chat.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b65_7b_noi.py": "do thoi gian: 30k khoang trang < 0,5 s",
    "tests/test_b65_8_l2_tester.py": "do thoi gian: ReDoS < 1 s, 20.000 ky tu < 1 s",
    "tests/test_b65_8c.py": "do thoi gian: ReDoS 30k < 0,5 s",
    "tests/test_b65_8e.py": "do thoi gian: chuoi dai < 3 s",
    "tests/test_b70a_ca.py": "do thoi gian: cau rat dai < 2 s",
    "tests/test_b73_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b76_tester.py": "do thoi gian: ReDoS 5 chuoi ~50k < 20 s",
    "tests/test_b65_8_l2.py": "do thoi gian: ReDoS < 2 s",
    "tests/test_b65_8b.py": "do thoi gian: ReDoS find/hieu < 1 s",
    "tests/test_b65_8b_b.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8b_b_tester.py": "do thoi gian: ReDoS < 3 s",
    "tests/test_b79_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b79v2_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b79v3_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b79v4.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b79v4_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b79b.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b79b_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8c_tester.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_b65_8d.py": "do thoi gian: find khong cham < 1 s",
    "tests/test_b65_8e_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8f_tester.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8f_v2.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8g.py": "do thoi gian: ReDoS < 1 s",
    "tests/test_b65_8g_tester.py": "do thoi gian: ReDoS 20k < 1 s",
    "tests/test_b66_noi_b_tester.py": "do thoi gian: ReDoS < 3 s",
    "tests/test_b66_dem_muse.py": "do thoi gian: 100k dong < 1 s, ReDoS < 0,1 s",
    "tests/test_b70a_tester3.py": "do thoi gian: ReDoS < 0,5 s",
    "tests/test_tang1_ss.py": "do thoi gian: do so bo chong nhau bang ngu 1-2 s",
    "tests/test_b65_5_schema.py": "do thoi gian: cau 60k ky tu < 0,5 s (BAI 40 SUA 4)",
    "tests/test_b65_5_schema_tester4.py": "do thoi gian: cau 60k ky tu < 2 s",
    "tests/test_b65_5_schema_tester5.py": "do thoi gian: ty le 120k/30k < 8, 120k < 2 s",
    "tests/test_b62y_tester.py": "do thoi gian: tu dem dai ty le 120k/30k < 8, 120k < 2 s",
    "tests/test_e904_day_start_wiring.py": "do thoi gian: turn cap < 15 s (slow config)",
}


def la_tuan_tu(cmd) -> bool:
    """Bo Python thuan phai chay mot minh (sau nhom song song): co file nao trong lenh nam trong TUAN_TU."""
    return any(f in TUAN_TU for f in (cmd or []))


# Sau SIGINT cho bo 60 s de finally xoa container tam; qua nua thi coi nhu treo that.
GRACE_SECS = 60
# Tran bo nho ao (RLIMIT_AS) cho MOI tien trinh cua bo (con chau thua ke). 22/09 15:54 va 23/09 01:36
# mot tien trinh python cua tang 1 phinh toi total-vm 57,5 GB, nhan giet no va keo sap ca tmux. Co tran,
# bo vuot chet rieng (MemoryError / bi giet) va bao HONG. Bo nang nhat do duoc < 1 GB -> 8 GB rat rong.
MEM_LIMIT_GB = 8
# Log moi bo chi giu phan cuoi trong RAM (dong SAI van dem tren ca file, doc tung dong)
LOG_TAIL_BYTES = 1 << 20
# B20c: khoi log in ra chi 4.000 ky tu cuoi -> ca chap chon in SAI som roi in dai (test_build_core SAI 3 lan khi
# chay song song) mat han ten ca. Bang TONG HOP in lai moi dong SAI / CO LOI cua bo HONG, toi da ngan nay dong
# moi bo, moi dong cat ngan nay ky tu (bo hong hang loat van khong lam tran man hinh)
SAI_SHOW_LINES = 40
SAI_SHOW_CHARS = 300
# B20c: bo chay qua 60% thoi han nhom (tu B05r: han 25 phut / nguong CANH BAO 15 phut; B05q la 40 -> 24) thi
# CANH BAO trong TONG HOP — may ban them mot chut la QUA GIO, tach truoc khi hong
SLOW_FRAC = 0.6
# Dat tran roi execv chinh lenh cua bo: cung pid (killpg theo nhom khong doi), khong can preexec_fn
# (khong an toan khi run_all chay nhieu luong)
_LAUNCH = ("import os, resource, sys\n"
           "n = int(sys.argv[1])\n"
           "resource.setrlimit(resource.RLIMIT_AS, (n, n))\n"
           "os.execv(sys.argv[2], sys.argv[2:])\n")


def _limited(argv: list, mem_bytes) -> list:
    if not mem_bytes or os.name == "nt":
        return argv
    return [sys.executable, "-c", _LAUNCH, str(int(mem_bytes))] + argv
EVAL = [
    ("Eval A — số liệu kỳ cũ", ["record_and_eval.py", "--mode", "replay", "--cases", "cases_a.yaml"]),
    ("Eval C — ranh giới", ["record_and_eval.py", "--mode", "replay", "--cases", "cases_c.yaml"]),
    ("Eval hội thoại", ["record_and_eval.py", "--mode", "replay", "--cases", "cases_hoithoai.yaml"]),
]
LEGACY = [
    ("Hội thoại (22)", ["tests/run_chat_tests.py", "--cases", "tests/chat_test_cases_conversational.yaml"]),
    ("Cách hỏi người dùng (54)", ["tests/run_chat_tests.py", "--cases", "tests/chat_test_cases_user_style.yaml"]),
]

# Dong ket qua cua tung loai runner
_SCORE_RES = [
    re.compile(r"(\d+)/(\d+) ca dung"),
    re.compile(r"DIEM: (\d+)/(\d+)"),
    re.compile(r"Passed: (\d+)/(\d+)"),
    # B05o: 12 bo UNIT in "HONG — n loi" o nhanh hong -> truoc day TONG HOP ghi "?" dung luc can so loi nhat
    re.compile(r"(DAT|CO LOI|HONG) [—-] (\d+) loi"),
    # E624: the turn-record suite prints the same verdict with an ASCII
    # hyphen instead of the em dash above.
    re.compile(r"(DAT|CO LOI) - (\d+) loi"),
]


def _score(out: str) -> str:
    # Dong ket qua NAM CUOI thang, bat ke regex nao: bo in "5/5 ca dung" roi "CO LOI — 2 loi" ma lay theo thu tu
    # regex thi ti so che mat so loi (B05p)
    last = None
    for rx in _SCORE_RES:
        for m in rx.finditer(out):
            if last is None or m.start() >= last.start():
                last = m
    # E624: the ticket-frame suite ends with a bare "cases=N fails=M" line;
    # it counts as the score only when it is the last score-like line.
    cases_last = None
    for m in re.finditer(r"cases=(\d+) fails=(\d+)", out):
        if cases_last is None or m.start() >= cases_last.start():
            cases_last = m
    if cases_last is not None and (last is None or cases_last.start() >= last.start()):
        return "0 lỗi" if int(cases_last.group(2)) == 0 else "%s lỗi" % cases_last.group(2)
    if last is None:
        return "?"
    if last.group(1) in ("DAT", "CO LOI", "HONG"):
        return "0 lỗi" if last.group(1) == "DAT" else "%s lỗi" % last.group(2)
    return "%s/%s" % (last.group(1), last.group(2))


# Moi bo in "SAI  <ten ca>" khi mot phep kiem hong. Bo quen cong loi vao ma thoat van phai HONG.
_SAI_RX = re.compile(r"^SAI ", re.M)


def _verdict(rc, out: str, late: bool, stopped: bool, sai=None, unit: bool = False):
    """(ok, diem). Ma 0 chua du: dong `SAI ` hay khong doc duoc diem ("?") deu la HONG.

    `sai` = so dong SAI dem tren ca log (khi `out` chi la phan cuoi); None -> dem trong `out`.
    `unit` = bo tang 1: ti so a<b cung la HONG. EVAL/LEGACY de mac dinh False vi o do ti so duoi tran la chuyen
    thuong (LLM sai vai ca), ma thoat moi la phan quyet.
    """
    if late:
        return False, "QUA GIO"
    score = _score(out)
    ok = rc == 0
    if ok:
        if sai is None:
            sai = len(_SAI_RX.findall(out))
        if sai:
            return False, "%d SAI" % sai
        if score == "?":
            return False, score  # bo chet truoc dong ket, hoac khong in ket qua theo mau nao
        # B05o: bo tu dem ra loi ma quen dua vao ma thoat ("CO LOI/HONG — 3 loi" + ma 0) van la HONG;
        # giu nguyen diem de bang TONG HOP hien dung so loi
        if re.fullmatch(r"[1-9]\d* lỗi", score):
            return False, score
        # B05p: bo UNIT in "3/5 ca dung" ma quen dua vao ma thoat -> HONG, giu diem.
        # B05q: 0/0 cung HONG — bo khong chay ca nao (vong lap rong, bo loc sai) khong phai la DAT
        ti = re.fullmatch(r"(\d+)/(\d+)", score)
        if unit and ti and (int(ti.group(1)) < int(ti.group(2)) or int(ti.group(2)) == 0):
            return False, score
    if stopped and not ok:
        return False, "DA DUNG"
    return ok, score


_PRINT = threading.Lock()


def _exited(p: subprocess.Popen) -> bool:
    """Bo da thoat chua, KHONG gat (WNOWAIT): con zombie thi pid/nhom van chac la cua bo."""
    if p.returncode is not None:
        return True
    if os.name == "nt":
        return p.poll() is not None
    try:
        return os.waitid(os.P_PID, p.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        return True  # luong khac vua gat


def _wait_exit(p: subprocess.Popen, timeout) -> bool:
    """Cho bo thoat toi `timeout` giay (None = vo han), khong gat. True neu da thoat."""
    if os.name == "nt":
        try:
            p.wait(timeout=timeout)
            return True
        except subprocess.TimeoutExpired:
            return False
    end = None if timeout is None else time.time() + timeout
    delay = 0.005
    while not _exited(p):
        if end is not None and time.time() >= end:
            return False
        time.sleep(delay)
        delay = min(delay * 2, 0.1)
    return True


def _signal_group(p: subprocess.Popen, sig) -> None:
    # Gui ca nhom (start_new_session) vi bo thuong sinh them tien trinh con (docker exec, psql).
    # Chi khi Popen CHUA gat bo: da gat thi pid (= so nhom) co the da thuoc tien trinh khac -> giet nham.
    # Giu _waitpid_lock cua Popen de luong khac khong gat giua luc kiem va luc gui.
    if os.name == "nt":
        try:
            p.kill()
        except OSError:
            pass
        return
    lk = getattr(p, "_waitpid_lock", None)
    got = lk.acquire(timeout=2) if lk is not None else False
    if lk is not None and not got:
        return  # luong khac dang gat bo -> khong chac pid con la cua bo
    try:
        if p.returncode is None:
            os.killpg(p.pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass  # nhom da het tien trinh
    finally:
        if got:
            lk.release()


# Moi bo con dang chay. start_new_session tach bo ra khoi nhom cua run_all (de killpg khong trung
# run_all), cai gia la Ctrl-C o terminal KHONG con toi bo -> run_all phai tu chuyen tiep, neu khong
# Postgres/docker cua bo mo coi toi het thoi han. _STOP bat thi khong khoi dong them bo nao.
_LIVE = set()
_LIVE_LOCK = threading.Lock()
_STOP = threading.Event()


def _stop_procs(procs: list, grace: float) -> None:
    """SIGINT ca nhom tung bo, cho toi `grace` giay cho finally chay, roi SIGKILL ca nhom."""
    for p in procs:
        _signal_group(p, signal.SIGINT)
    end = time.time() + grace
    try:
        # _exited khong gat: bo chinh thoat van la zombie -> SIGKILL nhom ben duoi van trung dung nhom
        while time.time() < end and not all(_exited(p) for p in procs):
            time.sleep(0.2)
    except KeyboardInterrupt:
        pass  # Ctrl-C lan hai: nguoi chay khong muon cho -> SIGKILL ngay
    # Giet ca nhom ke ca khi bo chinh da thoat: con chau (docker exec, psql) co the con song.
    # _signal_group bo qua bo da bi gat (pid co the da duoc cap lai).
    for p in procs:
        _signal_group(p, signal.SIGKILL)
    for p in procs:
        try:
            p.wait(timeout=5)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            pass


def _read_log(path: str, keep: int = LOG_TAIL_BYTES, lines=None):
    """(phan cuoi toi `keep` byte, so dong bat dau `SAI ` tren CA file).

    `lines` (list) -> them vao moi dong bat dau `SAI ` / `CO LOI` tren CA file (toi SAI_SHOW_LINES dong, moi dong
    cat SAI_SHOW_CHARS ky tu) de TONG HOP in lai du phan cuoi da bi cat.

    Khong doc ca file vao RAM: bo in vo han (hay chau con ghi sau khi bo thoat) lam log to tuy y.
    Dem SAI tung dong (readline co gioi han) de dong SAI o dau log dai van lam bo HONG.
    Chi doc FILE THUONG va chi toi kich thuoc luc mo: 22/09 va 23/09 ca r5 (test_b03sb_kiemthu) tro log
    vao /dev/full — doc no ra so 0 vo tan, f.read() cu phinh toi 57,5 GB va keo sap tmux.
    """
    sai = 0
    try:
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode):
                return "(log khong phai file thuong — khong doc)\n", 0
            size, done, at_start = st.st_size, 0, True
            while done < size:
                ln = f.readline(min(65536, size - done))
                if not ln:
                    break
                done += len(ln)
                # \r, \r\n, \n deu la het dong — giong _SAI_RX tren van ban doc voi newline=None
                for i, piece in enumerate(ln.split(b"\r")):
                    head = i > 0 or at_start
                    if head and piece.startswith(b"SAI "):
                        sai += 1
                    if (lines is not None and head and len(lines) < SAI_SHOW_LINES
                            and (piece.startswith(b"SAI ") or piece.startswith(b"CO LOI"))):
                        lines.append(piece.decode("utf-8", errors="replace").rstrip()[:SAI_SHOW_CHARS])
                at_start = ln.endswith(b"\n") or ln.endswith(b"\r")
            f.seek(max(0, size - keep))
            tail = f.read(min(keep, size)).decode("utf-8", errors="replace")
        if size > keep:
            tail = "...(bo %d byte dau cua log, giu %d byte cuoi)\n" % (size - keep, keep) + tail
        return tail, sai
    except OSError:
        return "", sai


def _run(title: str, cmd: list, cwd: str, extra: list, timeout=None, grace: float = GRACE_SECS,
         mem_gb=MEM_LIMIT_GB, unit: bool = False) -> dict:
    t0 = time.time()
    kw = {} if os.name == "nt" else {"start_new_session": True}
    # Log ra file thay vi ong: chau tach session (setsid) con giu fd thi ong khong bao gio EOF va
    # communicate() treo toi het han (K7, B03s) -> bo DAT bi ghi QUA GIO va mat log. Cho bang p.wait,
    # doc file sau; thu muc nay do chinh _run tao nen chi xoa dung no.
    try:
        logd = tempfile.mkdtemp(prefix="sun_run_all_log_")
    except OSError as e:
        # /tmp day hay khong ghi duoc (r6, B03sb): bo nay HONG, run_unit van chay tiep va in bang
        with _PRINT:
            print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70 + "\nHONG: khong tao duoc thu muc log: %s"
                  % e, flush=True)
        return {"title": title, "ok": False, "score": "LOI LOG", "secs": time.time() - t0}
    so_path, se_path = os.path.join(logd, "stdout.txt"), os.path.join(logd, "stderr.txt")
    try:
        with _LIVE_LOCK:
            # Kiem _STOP va dang ky trong cung khoa: khong co bo nao lot vao sau khi run_unit da chup _LIVE
            if _STOP.is_set():
                return {"title": title, "ok": False, "score": "DA DUNG", "secs": 0.0}
            with open(so_path, "wb") as fo, open(se_path, "wb") as fe:
                argv = _limited([sys.executable] + cmd + extra, (mem_gb or 0) * (1 << 30))
                p = subprocess.Popen(argv, cwd=cwd, stdout=fo, stderr=fe,
                                     env={**os.environ, "PYTHONIOENCODING": "utf-8"}, **kw)
            _LIVE.add(p)
        late = False
        try:
            if not _wait_exit(p, timeout):
                late = True
                # SIGINT truoc: bo nhan KeyboardInterrupt, finally cua no xoa container tam sun_test_*
                _signal_group(p, signal.SIGINT)
                if not _wait_exit(p, grace):
                    _signal_group(p, signal.SIGKILL)
                    _wait_exit(p, 30)
            if _STOP.is_set():
                # Dang dung vi Ctrl-C: bo da thoat nhung chua gat -> don not con chau trong nhom
                _signal_group(p, signal.SIGKILL)
            if not _exited(p):
                p.kill()
            p.wait()
        except BaseException:
            # Ctrl-C vao run_all (chi toi luong chinh): chuyen tiep cho bo roi moi thoat
            _stop_procs([p], grace)
            raise
        finally:
            with _LIVE_LOCK:
                _LIVE.discard(p)
        sai_lines = []
        (so, sai_o), (se, sai_e) = _read_log(so_path, lines=sai_lines), _read_log(se_path, lines=sai_lines)
        out, sai = so + se, sai_o + sai_e
    finally:
        shutil.rmtree(logd, ignore_errors=True)
    if late:
        out = out.rstrip() + "\n\nQUA GIO: dung sau %.0f s (thoi han %.0f s = %.1f phut)" % (
            time.time() - t0, timeout, timeout / 60)
    ok, score = _verdict(p.returncode, out, late, _STOP.is_set(), sai, unit)
    if not late and p.returncode != 0 and mem_gb and "MemoryError" in out:
        ok, score = False, "TRAN RAM"
        out = out.rstrip() + "\n\nHONG: vuot tran bo nho %s GB (RLIMIT_AS) — xem traceback MemoryError o tren" % mem_gb
    if not ok and score.endswith(" SAI"):
        out = out.rstrip() + "\n\nHONG: ma thoat 0 nhung co %s dong bat dau 'SAI '" % score.split()[0]
    elif not ok and p.returncode == 0 and score == "?":
        out = out.rstrip() + "\n\nHONG: ma thoat 0 nhung khong thay dong ket qua (DAT/CO LOI, DIEM, ...)"
    # In ca khoi mot lan, khi bo da xong: nhieu bo chay song song ma in tung dong thi log tron vao nhau
    with _PRINT:
        print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70, flush=True)
        print(out.rstrip()[-4000:], flush=True)
    return {"title": title, "ok": ok, "score": score, "secs": time.time() - t0, "limit": timeout,
            "sai_lines": sai_lines, "n_sai": sai}


def _slow_warnings(results: list, frac: float = SLOW_FRAC) -> list:
    """Dong CANH BAO cho bo xong (khong QUA GIO) nhung mat hon `frac` thoi han cua no."""
    out = []
    for r in results:
        lim = r.get("limit")
        if lim and r["score"] != "QUA GIO" and r["secs"] > frac * lim:
            # So phut tinh tu han that cua bo: han doi (25 phut, --timeout) thi chu khong con noi sai
            out.append("CANH BAO: %s chay %.0f s = %.0f%% thoi han %.0f s (> %.0f%% = %.0f phut) — tach bo truoc "
                       "khi QUA GIO (xem _fact_base.py)" % (r["title"], r["secs"], 100 * r["secs"] / lim, lim,
                                                            100 * frac, lim * frac / 60))
    return out


def _sai_summary(results: list) -> list:
    """Moi dong SAI / CO LOI cua bo HONG (doc tren ca log), de ca chap chon khong bi cat mat o 4.000 ky tu cuoi."""
    out = []
    for r in results:
        got = r.get("sai_lines")
        if r["ok"] or not got:
            continue
        out.append("  [%s]" % r["title"])
        out += ["    " + x for x in got]
        # Chi dem dong `SAI `: n_sai la so dong SAI tren ca log, `got` con lan dong `CO LOI` (dong ket) -> tru
        # dong CO LOI ra thi "con N dong SAI" moi dung. Dong CO LOI bi cat (qua SAI_SHOW_LINES) khong duoc bao o day.
        more = r.get("n_sai", 0) - sum(1 for x in got if x.startswith("SAI "))
        if more > 0:
            out.append("    ... con %d dong SAI nua (chi in %d dong dau)" % (more, SAI_SHOW_LINES))
    return out


class Interrupted(KeyboardInterrupt):
    """Ctrl-C giua chung; `results` = ket qua da co, bo chua xong ghi DA DUNG (main van in bang)."""

    def __init__(self, results):
        super().__init__()
        self.results = results


def _stopped(title: str) -> dict:
    return {"title": title, "ok": False, "score": "DA DUNG", "secs": 0.0}


def _tran(timeouts: dict, cmd: list, kind: str):
    """Han cua mot bo: han nhom, nang len TRAN_RIENG khi dang dung TIMEOUTS mac dinh (khong bao gio ha)."""
    lim = timeouts.get(kind)
    if timeouts is TIMEOUTS and lim is not None and cmd:
        lim = max(lim, TRAN_RIENG.get(cmd[0], 0))
    return lim


def run_unit(unit: list, workers=None, timeouts=None, grace: float = GRACE_SECS, cwd: str = BACKEND,
             thuan: int = 1) -> list:
    """Chay tang 1, tra ket qua dung thu tu `unit`. workers=None -> moi bo docker cung luc.

    `thuan` = so bo Python thuan cung luc. 1 (mac dinh cho noi goi truc tiep) = nhu cu: moi bo Python thuan tuan
    tu tren luong chinh truoc, roi docker/nang song song. > 1: docker/nang va Python thuan (tru TUAN_TU) chay cung
    luc o hai be rieng; xong het moi chay cac bo TUAN_TU tung bo mot (khong chong voi bo nao cua luot nay).
    Ctrl-C -> dung moi bo dang chay roi nem Interrupted (mang ket qua da co, du dong theo `unit`).
    """
    timeouts = TIMEOUTS if timeouts is None else timeouts
    _STOP.clear()
    results = {}
    futs = {}
    heavy = [u for u in unit if u[2]]
    n = workers if workers else max(1, len(heavy))
    ex = ThreadPoolExecutor(max_workers=max(1, n))
    exs = [ex]
    try:
        if not thuan or thuan <= 1:
            # Python thuan chay truoc, tuan tu (vai giay, hong thi thay ngay); docker chay song song
            for t, c, k in unit:
                if not k:
                    results[t] = _run(t, c, cwd, [], _tran(timeouts, c, k), grace, unit=True)
            futs = {t: ex.submit(_run, t, c, cwd, [], _tran(timeouts, c, k), grace, unit=True)
                    for t, c, k in heavy}
            results.update({t: f.result() for t, f in futs.items()})
        else:
            # Docker/nang nop truoc: bo dai nhat (toi 25 phut) quyet dinh thoi gian ca luot. Hai be rieng de bo
            # Python thuan khong chiem cho cua --song-song (gioi han postgres tam cung luc giu nguyen, B05t).
            ex2 = ThreadPoolExecutor(max_workers=thuan)
            exs.append(ex2)
            futs = {t: ex.submit(_run, t, c, cwd, [], _tran(timeouts, c, k), grace, unit=True)
                    for t, c, k in heavy}
            futs.update({t: ex2.submit(_run, t, c, cwd, [], _tran(timeouts, c, k), grace, unit=True)
                         for t, c, k in unit if not k and not la_tuan_tu(c)})
            results.update({t: f.result() for t, f in futs.items()})
            # Bo do thoi gian / kho that: mot minh, sau khi moi bo song song cua luot nay da xong
            for t, c, k in unit:
                if not k and la_tuan_tu(c):
                    results[t] = _run(t, c, cwd, [], _tran(timeouts, c, k), grace, unit=True)
    except KeyboardInterrupt:
        # Ctrl-C chi toi luong chinh; cac luong khac van dang cho bo -> dung het bo dang chay va huy bo
        # chua bat dau, neu khong chung chay tiep toi het thoi han sau khi run_all "da thoat"
        with _LIVE_LOCK:
            _STOP.set()
            live = list(_LIVE)
        _stop_procs(live, grace)
        for e in exs:
            while True:
                try:
                    e.shutdown(wait=True, cancel_futures=True)
                    break
                except KeyboardInterrupt:  # Ctrl-C lan nua: giet ngay nhung van cho luong xong de in bang
                    with _LIVE_LOCK:
                        live = list(_LIVE)
                    _stop_procs(live, 0)
        for t, f in futs.items():
            if t not in results and f.done() and not f.cancelled() and f.exception() is None:
                results[t] = f.result()
        raise Interrupted([results.get(t) or _stopped(t) for t, _, _ in unit])
    except BaseException:
        with _LIVE_LOCK:
            _STOP.set()
            live = list(_LIVE)
        _stop_procs(live, grace)
        for e in exs:
            e.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        # Moi luong da xong (f.result / shutdown o tren). _STOP con bat thi lan goi _run/run_unit sau trong
        # CUNG tien trinh (test goi ra.main nhieu lan) ghi DA DUNG ngay ma khong chay bo nao
        _STOP.clear()
    for e in exs:
        e.shutdown(wait=True)
    return [results[t] for t, _, _ in unit]  # bang tong hop giu dung thu tu UNIT


def _sun_test_containers():
    """Ten cac container sun_test_* hien co; None neu khong hoi duoc Docker (may khong co Docker)."""
    try:
        p = subprocess.run(["docker", "ps", "-a", "--filter", "name=sun_test_", "--format", "{{.Names}}"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return {x.strip() for x in p.stdout.splitlines() if x.strip().startswith("sun_test_")}


def _report_leftovers(before, after) -> list:
    # Chi in, khong tu xoa: container cu co the cua lan chay khac dang do (quy tac: khong xoa thu minh
    # khong chac la cua minh). Chi liet ke container MOI sinh trong luot nay.
    if before is None or after is None:
        print("\n(khong hoi duoc Docker — tu kiem: docker ps -a --filter name=sun_test_)")
        return []
    new = sorted(after - before)
    if new:
        print("\nContainer sun_test_* sinh trong luot nay con sot (bo qua gio / bi Ctrl-C khong kip don):")
        for n in new:
            print("  " + n)
        # So truoc/sau chi theo thoi gian, khong biet container la cua ai
        print("(co the gom container cua mot luot run_all khac dang chay cung luc — kiem truoc khi xoa)")
        print("Xoa khi chac khong con bo nao dung:  docker rm -fv " + " ".join(new))
    return new


# Don container tam bi bo lai (chu SP 16/10): lan run_all bi ngat / qua gio de container postgres tam song hoac
# dung ma khong xoa -> moi cai giu mot volume an danh (~820 volume rac tu 22/09). Chi don thu CHAC KHONG CON AI DUNG:
# dung roi it nhat DON_DUNG_PHUT (tranh luc `docker run` cua luot khac vua tao xong, chua kip start / test tu dung
# container de thu khoi dong lai), hoac chay qua DON_CHAY_GIO (bo docker co han 25 phut; luot tang 1 / eval khac
# chay song song van dung sun_test_* cua no — khong duoc xoa).
DON_TIEN_TO = "sun_test_"
DON_BO_QUA = ("sun_test_eval",)  # container eval tam: vong doi do tester/eval quan, khong dung
DON_DUNG_PHUT = 30
DON_CHAY_GIO = 3
_DA_DUNG = frozenset(("exited", "created", "dead"))
_DANG_CHAY = frozenset(("running", "restarting", "paused"))


def pick_stale_containers(rows, now: float, dung_phut: float = DON_DUNG_PHUT, chay_gio: float = DON_CHAY_GIO) -> list:
    """Ham thuan: rows = [(ten, trang thai docker, thoi diem tao epoch giay hoac None)] -> ten can `docker rm -fv`.

    Khong chac thi khong xoa: ten khong dung tien to, container eval, trang thai la (removing...), khong biet tuoi."""
    out = []
    for row in rows:
        try:
            name, state, created = row
        except (TypeError, ValueError):
            continue
        if not isinstance(name, str) or not name.startswith(DON_TIEN_TO) or name.startswith(DON_BO_QUA):
            continue
        if isinstance(created, bool) or not isinstance(created, (int, float)) or created != created:
            continue
        age = now - created
        st = str(state or "").strip().lower()
        if st in _DA_DUNG and age >= dung_phut * 60:
            out.append(name)
        elif st in _DANG_CHAY and age >= chay_gio * 3600:
            out.append(name)
    return sorted(set(out))


def _parse_docker_time(s: str):
    """`2026-10-16 08:46:00 +0700 +07` (CreatedAt cua docker ps) -> epoch; sai dang -> None."""
    import datetime as _dt
    try:
        return _dt.datetime.strptime(" ".join(str(s).split()[:3]), "%Y-%m-%d %H:%M:%S %z").timestamp()
    except ValueError:
        return None


def _sun_test_rows():
    try:
        p = subprocess.run(["docker", "ps", "-a", "--filter", "name=" + DON_TIEN_TO,
                            "--format", "{{.Names}}\t{{.State}}\t{{.CreatedAt}}"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    rows = []
    for ln in p.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) == 3:
            rows.append((parts[0].strip(), parts[1].strip(), _parse_docker_time(parts[2])))
    return rows


def _don_container_cu() -> list:
    """Xoa (kem volume an danh) container sun_test_* bi bo lai; khong hoi duoc Docker -> bo qua, khong loi."""
    rows = _sun_test_rows()
    if not rows:
        return []
    done = []
    for name in pick_stale_containers(rows, time.time()):
        try:
            p = subprocess.run(["docker", "rm", "-fv", name], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if p.returncode == 0:
            done.append(name)
    if done:
        print("Da don %d container sun_test_* bi bo lai (docker rm -fv): %s" % (len(done), " ".join(done)))
    return done


def _positive_float(s: str) -> float:
    # --timeout 0 hay am -> moi bo QUA GIO ngay, khong ai muon vay
    try:
        v = float(s)
    except ValueError:
        raise argparse.ArgumentTypeError("can mot so phut, nhan %r" % s)
    if not v > 0:
        raise argparse.ArgumentTypeError("phai > 0 phut, nhan %s" % s)
    return v


def _non_negative_int(s: str) -> int:
    try:
        v = int(s)
    except ValueError:
        raise argparse.ArgumentTypeError("can mot so nguyen, nhan %r" % s)
    if v < 0:
        raise argparse.ArgumentTypeError("phai >= 0 (0 = tat ca cung luc), nhan %s" % s)
    return v


def _positive_int(s: str) -> int:
    # 0 bo cung luc khong chay duoc gi; "khong gioi han" cho Python thuan (~290 bo) se dung 290 tien trinh
    try:
        v = int(str(s).strip())
    except ValueError:
        raise argparse.ArgumentTypeError("can mot so nguyen >= 1, nhan %r" % s)
    if v < 1:
        raise argparse.ArgumentTypeError("phai >= 1 (1 = tuan tu), nhan %s" % s)
    return v


def _ten_file_bo(u) -> set:
    """Ten file (khong duong, khong .py) cua cac file .py trong lenh cua bo u."""
    return {os.path.basename(x)[:-3] for x in u[1] if isinstance(x, str) and x.endswith(".py")}


# CT4e (chu SP 26/10): bo hong san nen chua sua xong trong mot luot -> CACH LY toi da 72 gio. Bo cach ly VAN CHAY va
# in ket qua o muc rieng, chi khong tinh do; qua 72 gio thi tinh do lai (khong de cach ly thanh noi cat bo vinh vien).
# Moi dong: `ten file bo | ly do | ma viec sua | YYYY-MM-DD` (ngay vao, gio VN; han = 00:00 ngay vao + 72 gio, tinh
# chat: vao luc 23:00 cung chi con 49 gio). Dong trong / bat dau `#` bo qua. Dong sai dinh dang, ten khong khop bo
# nao, trung ten, ngay tuong lai -> LOI va luot tinh do: file cach ly hong khong duoc lang le mien do cho ai.
CACH_LY_FILE = os.path.join(HERE, "cach_ly.txt")
CACH_LY_GIO = 72
_VN = __import__("datetime").timezone(__import__("datetime").timedelta(hours=7))  # VN khong co gio mua he
_NGAY_RX = re.compile(r"\d{4}-\d{2}-\d{2}")


def doc_cach_ly(path=None, unit=None, now=None):
    """-> (muc, loi, la). muc = {ten file bo: {ly_do, ma, ngay, het_han (datetime VN), het (bool), dong}};
    loi = ["dong N: ..."] (sai dinh dang / ngay tuong lai / trung -> run_all do). la = dong dung dinh dang nhung ten
    khong khop bo nao trong `unit` -> CANH BAO, khong do: dong do khong cach ly gi (bo that van tinh do binh thuong),
    va main() chay tren UNIT gia (test cua chinh run_all) khong bi file cach_ly.txt that lam do. Thieu file = khong
    cach ly bo nao. `now` = datetime co tz (mac dinh gio hien tai)."""
    from datetime import datetime, timedelta

    path = CACH_LY_FILE if path is None else path
    unit = UNIT if unit is None else unit
    now = now or datetime.now(_VN)
    co = set().union(*(_ten_file_bo(u) for u in unit)) if unit else set()
    muc, loi, la = {}, [], []
    try:
        with open(path, encoding="utf-8") as fh:
            dong = fh.read().splitlines()
    except FileNotFoundError:
        return muc, loi, la
    for i, d in enumerate(dong, 1):
        s = d.strip()
        if not s or s.startswith("#"):
            continue
        p = [x.strip() for x in s.split("|")]
        if len(p) != 4 or not all(p):
            loi.append("dong %d: can 4 truong khac rong `ten bo | ly do | ma viec | YYYY-MM-DD`: %r" % (i, s[:120]))
            continue
        ten, ly_do, ma, ngay = p
        ten = os.path.basename(ten)
        ten = ten[:-3] if ten.endswith(".py") else ten
        try:
            if not _NGAY_RX.fullmatch(ngay):
                raise ValueError
            vao = datetime.strptime(ngay, "%Y-%m-%d").replace(tzinfo=_VN)
        except ValueError:
            loi.append("dong %d: ngay vao %r khong phai YYYY-MM-DD" % (i, ngay))
            continue
        if vao > now:
            loi.append("dong %d: ngay vao %s o tuong lai (keo dai han cach ly)" % (i, ngay))
            continue
        if ten not in co:
            la.append("dong %d: %r khong khop file cua bo nao trong UNIT — dong nay khong cach ly gi" % (i, ten))
            continue
        if ten in muc:
            loi.append("dong %d: %r da cach ly o dong %d" % (i, ten, muc[ten]["dong"]))
            continue
        het_han = vao + timedelta(hours=CACH_LY_GIO)
        muc[ten] = {"ly_do": ly_do, "ma": ma, "ngay": ngay, "het_han": het_han, "het": now >= het_han, "dong": i}
    return muc, loi, la


# Gate F of 1B (one brain): suites of a removed path or flag are RETIRED, not deleted. A retired suite is not run and
# never counts red; its file stays and `--chi <file>` still runs it. Line: `suite file | reason | task | YYYY-MM-DD`.
# Bad line or duplicate -> error and the run is red. A file matching no suite is only a warning: that line retires
# nothing (the real suite still runs), and run_all's own tests call main() on a fake UNIT.
RETIRED_FILE = os.path.join(HERE, "retired.txt")


def read_retired(path=None, unit=None):
    """-> (entries, errors, unknown). entries = {suite file: {reason, task, date, line}}; errors / unknown = ["line N: ..."]."""
    path = RETIRED_FILE if path is None else path
    unit = UNIT if unit is None else unit
    known = set().union(*(_ten_file_bo(u) for u in unit)) if unit else set()
    entries, errors, unknown = {}, [], []
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except FileNotFoundError:
        return entries, errors, unknown
    for i, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        parts = [x.strip() for x in s.split("|")]
        if len(parts) != 4 or not all(parts):
            errors.append("line %d: need 4 non-empty fields `suite file | reason | task | YYYY-MM-DD`: %r" % (i, s[:120]))
            continue
        name, reason, task, date = parts
        name = os.path.basename(name)
        name = name[:-3] if name.endswith(".py") else name
        if not _NGAY_RX.fullmatch(date):
            errors.append("line %d: date %r is not YYYY-MM-DD" % (i, date))
            continue
        if name not in known:
            unknown.append("line %d: %r matches no suite in UNIT — this line retires nothing" % (i, name))
            continue
        if name in entries:
            errors.append("line %d: %r already retired on line %d" % (i, name, entries[name]["line"]))
            continue
        entries[name] = {"reason": reason, "task": task, "date": date, "line": i}
    return entries, errors, unknown


def drop_retired(unit: list, entries: dict) -> tuple:
    """-> (kept suites, retired suites). A suite is retired when any of its files is in `entries`."""
    kept, gone = [], []
    for u in unit:
        (gone if _ten_file_bo(u) & set(entries) else kept).append(u)
    return kept, gone


def _gan_cach_ly(results: list, unit: list, muc: dict) -> None:
    """Gan r["cach_ly"] (muc cach ly cua bo) cho tung ket qua, theo ten file cua bo trong `unit`."""
    theo_ten = {}
    for u in unit:
        for f in _ten_file_bo(u):
            if f in muc:
                theo_ten[u[0]] = dict(muc[f], file=f)
    for r in results:
        if r["title"] in theo_ten:
            r["cach_ly"] = theo_ten[r["title"]]


def _dang_cach_ly(r) -> bool:
    c = r.get("cach_ly")
    return bool(c) and not c["het"]


def _chon_chi(ds, ap):
    """--chi: tap ten file can chay (None = khong loc). Ten khong khop bo nao trong UNIT -> ap.error (thoat 2)."""
    ten = set()
    for muc in ds or []:
        for x in str(muc).split(","):
            x = os.path.basename(x.strip())
            if x.endswith(".py"):
                x = x[:-3]
            if x:
                ten.add(x)
    if not ds:
        return None
    if not ten:
        ap.error("--chi rong: can it nhat mot ten file")
    co = set().union(*(_ten_file_bo(u) for u in UNIT))
    thieu = sorted(ten - co)
    if thieu:
        ap.error("--chi: khong bo nao co file %s" % ", ".join(thieu))
    return ten


def main() -> int:
    ap = argparse.ArgumentParser(description="Chay toan bo kiem thu Sun")
    ap.add_argument("--eval", action="store_true", help="them eval A/C (phat lai du lieu MES da ghi)")
    ap.add_argument("--legacy", action="store_true", help="them 76 cau hoi thuc te (MES that)")
    ap.add_argument("--all", action="store_true", help="ca ba tang")
    ap.add_argument("--delay", type=float, default=0.0, help="nghi giua cac cau (giay) o tang 2, 3")
    ap.add_argument("--base-url", default=os.getenv("SUN_BASE_URL", "http://localhost:18081"))
    ap.add_argument("--api-key", default=os.getenv("SUN_API_KEY", ""))
    ap.add_argument("--nhanh", action="store_true",
                    help="bo cac bo 'nang' (dung mes_core, tren 5 phut) — dung moi lan sua; truoc commit chay day du")
    ap.add_argument("--tuan-tu", action="store_true",
                    help="chay tung bo mot (= --song-song 1; may yeu, hoac de do loi). Log: cac bo Python "
                         "thuan truoc, roi cac bo docker/nang theo thu tu UNIT")
    ap.add_argument("--song-song", type=_non_negative_int, default=DEFAULT_SONG_SONG, metavar="N",
                    help="toi da N bo docker/nang cung luc (mac dinh %d; 0 = tat ca cung luc nhu truoc B05t)"
                         % DEFAULT_SONG_SONG)
    ap.add_argument("--song-song-thuan", type=_positive_int, default=None, metavar="N",
                    help="toi da N bo Python thuan cung luc (mac dinh %s hoac %d; 1 = tuan tu nhu cu). Nhom TUAN_TU "
                         "(do thoi gian, kho that) luon chay sau, tung bo mot" % (ENV_SONG_SONG_THUAN,
                                                                                 DEFAULT_SONG_SONG_THUAN))
    ap.add_argument("--timeout", type=_positive_float, default=None, metavar="PHUT",
                    help="thoi han moi bo (phut), ghi de moi nhom; mac dinh Python thuan 5, docker/nang 25 (tinh tu "
                         "luc bo bat dau chay, khong tinh thoi gian xep hang cho --song-song)")
    ap.add_argument("--chi", action="append", default=[], metavar="FILE[,FILE...]",
                    help="B111-t1: chi chay cac bo co file khop (ten file, co/khong .py, co/khong tests/); lap lai "
                         "hoac ngan bang dau phay. Ten khong khop bo nao -> loi, ma thoat 2 (khong chay 0 bo im lang)")
    a = ap.parse_args()
    chi = _chon_chi(a.chi, ap)
    thuan = a.song_song_thuan
    if thuan is None:
        env_jobs = os.environ.get(ENV_SONG_SONG_THUAN, "").strip()
        try:
            thuan = _positive_int(env_jobs) if env_jobs else DEFAULT_SONG_SONG_THUAN
        except argparse.ArgumentTypeError as e:
            # Gia tri hong -> dung han, khong doan (0/am/chu ma lang le thanh 8 hay 1 deu sai y nguoi dat)
            ap.error("%s=%r: %s" % (ENV_SONG_SONG_THUAN, env_jobs, e))

    unit = [u for u in UNIT if not (a.nhanh and u[2] == "nang")]
    retired, retired_errors, retired_unknown = read_retired()
    retired_gone = []
    if chi is not None:
        unit = [u for u in UNIT if chi & _ten_file_bo(u)]
    else:
        unit, retired_gone = drop_retired(unit, retired)
    timeouts = TIMEOUTS if a.timeout is None else {k: a.timeout * 60 for k in TIMEOUTS}
    # --tuan-tu = moi bo mot luc, dung thu tu cu (Python thuan truoc, roi docker/nang theo UNIT)
    workers = 1 if a.tuan_tu else (a.song_song if a.song_song > 0 else None)
    if a.tuan_tu:
        thuan = 1
    net = ["--base-url", a.base_url] + (["--api-key", a.api_key] if a.api_key else [])
    if a.delay:
        net += ["--delay", str(a.delay)]
    # Tang 2, 3 goi Groq that, thoi luong phu thuoc rate-limit -> chi dat han khi nguoi chay yeu cau
    net_to = a.timeout * 60 if a.timeout is not None else None
    later = ([(t, c, os.path.join(HERE, "eval")) for t, c in EVAL] if a.eval or a.all else []) + \
            ([(t, c, BACKEND) for t, c in LEGACY] if a.legacy or a.all else [])

    _don_container_cu()
    before = _sun_test_containers()
    results = []
    interrupted = False
    try:
        n_tt = sum(1 for u in unit if not u[2] and la_tuan_tu(u[1]))
        print("run_all: %d bo; Python thuan toi da %d cung luc, docker/nang toi da %s; %s" % (
            len(unit), thuan, workers or "tat ca",
            "tuan tu nhu cu" if thuan <= 1 else "%d bo TUAN_TU chay sau, tung bo mot" % n_tt), flush=True)
        results = run_unit(unit, workers, timeouts, thuan=thuan)
        for t, c, cw in later:
            results.append(_run(t, c, cw, net, net_to))
    except KeyboardInterrupt as e:
        # Ctrl-C: van in bang voi ket qua da co (khong traceback); bo chua xong ghi DA DUNG, ma 130
        interrupted = True
        if isinstance(e, Interrupted):
            results = list(e.results)
        done = {r["title"] for r in results}
        results += [_stopped(t) for t in [u[0] for u in unit] + [x[0] for x in later] if t not in done]
    finally:
        _STOP.clear()  # nhu run_unit: khong de co dung lai cho lan goi main sau trong cung tien trinh

    if interrupted or any(r["score"] == "QUA GIO" for r in results):
        _report_leftovers(before, _sun_test_containers())
    _don_container_cu()

    cl_muc, cl_loi, cl_la = doc_cach_ly()
    _gan_cach_ly(results, UNIT, cl_muc)
    print("\n" + "=" * 70 + "\nTONG HOP\n" + "=" * 70)
    for r in results:
        if _dang_cach_ly(r):
            continue  # in o muc CACH LY ben duoi
        print("%s  %-32s %-10s %6.1fs" % ("OK  " if r["ok"] else "HONG", r["title"], r["score"], r["secs"]))
    # Bo dang cach ly: chay, in ket qua, KHONG tinh do. Het han -> da in o bang tren nhu bo thuong (tinh do)
    cl_chay = [r for r in results if r.get("cach_ly")]
    print("\nCACH LY: %d bo trong %s (%d chay luot nay; %d het han -> tinh do lai)" % (
        len(cl_muc), os.path.relpath(CACH_LY_FILE, BACKEND), len(cl_chay),
        sum(1 for r in cl_chay if r["cach_ly"]["het"])))
    for r in cl_chay:
        c = r["cach_ly"]
        print("  %s  %-32s %-10s %6.1fs | %s | %s | vao %s, het han %s%s" % (
            "OK  " if r["ok"] else "HONG", r["title"], r["score"], r["secs"], c["ly_do"], c["ma"], c["ngay"],
            c["het_han"].strftime("%Y-%m-%d %H:%M"),
            " — HET HAN, TINH DO" if c["het"] else (" — dang XANH: go khoi cach_ly.txt" if r["ok"] else "")))
    for x in cl_loi:
        print("  LOI cach_ly.txt %s" % x)
    for x in cl_la:
        print("  CANH BAO cach_ly.txt %s" % x)
    print("\nRETIRED: %d suites in %s not run (file kept; run one with --chi <file>)" % (
        len(retired_gone), os.path.relpath(RETIRED_FILE, BACKEND)))
    for u in retired_gone:
        e = next(retired[f] for f in sorted(_ten_file_bo(u)) if f in retired)
        print("  %-60s | %s | %s | %s" % (u[0][:60], e["reason"], e["task"], e["date"]))
    for x in retired_errors:
        print("  ERROR retired.txt %s" % x)
    for x in retired_unknown:
        print("  WARNING retired.txt %s" % x)
    bad = [r for r in results if not r["ok"] and not _dang_cach_ly(r)]
    if retired_errors:
        bad.append({"title": "retired.txt", "ok": False, "score": "%d LOI" % len(retired_errors), "secs": 0.0})
    if cl_loi:
        # File cach ly hong: tinh mot bo HONG de luot do (khong doan y nguoi viet dong sai)
        bad.append({"title": "cach_ly.txt", "ok": False, "score": "%d LOI" % len(cl_loi), "secs": 0.0})
    sai_block = _sai_summary(results)
    if sai_block:
        print("\nDong SAI / CO LOI cua bo HONG (tren CA log, khong chi 4.000 ky tu cuoi o tren):")
        print("\n".join(sai_block))
    slow = _slow_warnings(results)
    if slow:
        print("\n" + "\n".join(slow))
    if interrupted:
        print("\nDA DUNG (Ctrl-C) — %d bo xong, %d HONG/DA DUNG" % (len(results) - len(bad), len(bad)))
        return 130
    print("\n%s" % ("TAT CA DAT" if not bad else "%d tang HONG" % len(bad)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
