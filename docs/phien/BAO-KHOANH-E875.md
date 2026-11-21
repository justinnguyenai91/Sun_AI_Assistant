# BAO-KHOANH-E875 (M3, KHOANH chi doc, 0$)

Goc: muse/M3-TICHHOP = b887014aa94a (snapshot 1 commit trong ws; commit 8254cd9).
Tai hien tren goc: `cd Backend && python3 tests/test_b65_8f_v2.py` -> HONG 1/50, dung ca de neu: 'duoi tao thanh moc' doi = 9. Probe rieng theo dung cong thuc cua test (Backend/tests/test_b65_8f_v2.py:76, nhom moc/dv_moc, tru cap CA->ASK va tru nhom phu '_kia' cho 'ngay kia' NONE->ASK o :54) liet ke duoc dung 9 ca duoi day.
Lich su: `git log --all --oneline | wc -l` = 1; `git cat-file -t c0faee0c` loi (prod khong co trong repo, nhu BAO-KHOANH-E870/E842/E866) -> khong chay lai duoc tren prod c0faee0c, khong git log -S / bisect duoc. Cot nguon ghi theo chu thich nguon trong code (so phieu/GS); muc san-co tren prod danh dau CAN-S2.

## Bang ket qua (9 ca, H = 2026-10-18 nhu test)

| ca | cau | nhom | ky vong (goc aba9a07, fixture b65_8f_goc_aba9a07.json) | thuc te tren goc goi |
|---|---|---|---|---|
| 1 | "7-9 \uc624\ub298 \uc624\uc804" | moc | CA | NONE (find=None, hieu_thoi_gian=[]) |
| 2 | "1-3 \uc624\ub298 \uc624\uc804" | moc | CA | NONE (find=None, hieu=[]) |
| 3 | "10-11 \uc624\ub298 \uc624\uc804" | moc | CA | NONE (find=None, hieu=[]) |
| 4 | "7-9 \uc624\ub298 \uc624\ud6c4" | moc | CA | NONE (find=None, hieu=[]) |
| 5 | "1-3 \uc624\ub298 \uc624\ud6c4" | moc | CA | NONE (find=None, hieu=[]) |
| 6 | "10-11 \uc624\ub298 \uc624\ud6c4" | moc | CA | NONE (find=None, hieu=[]) |
| 7 | "7-9 \uc624\ub298 \uc800\ub141" | moc | CA | NONE (find=None, hieu=[]) |
| 8 | "1-3 \uc624\ub298 \uc800\ub141" | moc | CA | NONE (find=None, hieu=[]) |
| 9 | "10-11 \uc624\ub298 \uc800\ub141" | moc | CA | NONE (find=None, hieu=[]) |

Ca 9 ca giong nhau o moi buoc duong that -> mot goc chung, khong phai 9 loi rieng.

## Duong that (chung cho ca 9 ca; vi du ca 1)

1. `phan_loai` (Backend/tests/b65_8f_corpus.py) goi te.find + te.hieu_thoi_gian. Trong hieu_thoi_gian, _khung_gio chay truoc: mau khung khop "7-9" nhung buoi KHONG sat khung (cach boi "\uc624\ub298"): _buoi_quanh (time_expressions.py:971) xet buoi_sau ngay tai en (sau "7-9" la " \uc624\ub298...", khong phai tu buoi) va buoi_truoc (khong co) -> lop=None; _khung_tu_khop tu choi gio tran (khong am/pm, khong buoi, khong phut) -> khong ra cum time_window nao, span "7-9" khong bi danh dau.
2. Vong expressions den muc today: mau khop "\uc624\ub298 \uc624\uc804" (span 4-9). Cum nay nam trong tap day_part_today (Backend/app/config/time_expressions.yaml:40-42, ko: ['\uc624\ub298 \uc624\uc804', '\uc624\ub298 \uc624\ud6c4', '\uc624\ub298 \uc544\uce68', '\uc624\ub298 \uc800\ub141']) -> guard o hieu_thoi_gian (time_expressions.py:1634-1642): _has_bare_time_window (:1250, quet mau khung o BAT KY vi tri nao trong cau -> "7-9" la du) = True -> chi _danh_dau(phu, s, en) roi continue: cum today KHONG duoc phat ra, span bi chan nen mau ngan "\uc624\ub298" cua cung muc cung khong khop lai duoc ben trong.
3. _buoi_bi_bo (:1553, chay cuoi hieu_thoi_gian) co the bien buoi roi thanh hoi_lai, nhung guard :1555 tra ve ngay khi out chua co moc ngay/ky nao (out dang rong vi today bi bo o buoc 2) -> buoi roi khong bao gio thanh hoi_lai.
4. Ket qua: out = [] -> phan_loai NONE. find(): _find co guard song song (:1355-1378, blocked + continue; khong co tu neo nen khong return None ngay, nhung khong muc nao khac khop, "\uc624\ub298" nam trong span bi chan bi bo o :1333-1334) -> None; nhanh ghep du phong trong find cung None vi hs khong co hoi_lai va khong co cum ghep.

Ca doi chung (probe, H=2026-10-18):
- "7-9 \uc624\ub298" -> CA (today); "\uc624\ub298 \uc624\uc804" dung mot minh -> CA (guard can khung tran hoac tu neo; khong co ca hai) — dung thiet ke V3: cum buoi-hom-nay dung mot minh doc la hom nay.
- "\uc624\uc804 7-9 \uc624\ub298" va "7-9 \uc624\uc804 \uc624\ub298" -> WIN 07-09: buoi sat khung nen _khung_gio gop duoc; cum today khop chi la "\uc624\ub298" tran, khong phai cum day_part_today nen guard khong kich.
- "7-9 \uc5b4\uc81c \uc624\uc804" va "7-9 \uc9c0\ub09c\uc8fc \uc624\uc804" -> ASK: key khac today (yesterday/last_week) nen guard khong ap; moc neo con lai + _buoi_bi_bo them hoi_lai cho buoi roi.
- "7-9 hom nay sang" (vi) va "7-9 today morning" (en) -> CA: chuoi khop la "hom nay"/"today", KHONG nam trong day_part_today (yaml:40-42 khong co muc vi; muc en la 'this morning/afternoon/evening', khong phai 'today morning') -> guard khong kich. Day la ly do chi tieng Han lo ra trong 9 ca: cac cum trong tap cua Han dung co thu tu 'hom nay + buoi' — dung dang cau corpus dat buoi o cuoi.
- Ngoai corpus, cung goc: "7-9 \uc624\ub298 \uc544\uce68" -> NONE; "7-9 this morning" -> NONE; "7-9 \uc624\ub298 \uc624\uc804\ubd80\ud130" (co tu neo, nhanh V5) -> NONE va hieu=[] — mac du comment o :1636-1639 ghi nhanh neo 'must ask back'.

## Phan loai

Ca 9 ca: CODE (mot goc chung). Khong phai G: ky vong CA cua fixture nhat quan voi "\uc624\ub298 \uc624\uc804" dung mot minh = today va voi luat cua chinh test (CA->ASK cung duoc mien doi theo QUYET B65-8g, test :75-76); khong co luat GS/yaml nao noi cac cau nay phai bien mat. Nguon: guard day-part-today do KHOAN-KOEN-SERIAL-GIO-V4-V1 muc 1 them (comment :1239-1243 va :1357-1362) va V5 muc 1 mo rong cho tu neo (GS E326, comment :1636-1639); fixture aba9a07 chup truoc B65-8f nen ghi CA. Tren prod c0faee0c: CHUA xac nhan duoc (prod khong co trong ws) — neu prod da chua V4/V5 thi 9 ca nay la san-co tren prod; ghi CAN-S2, khong tu khang dinh.

Muc do (cau hoi 4 cua de): KHONG phai sai so lang (khong sinh ra from/to hay gio nao ca) va cung KHONG phai hoi lai: day la MAT MOC LANG o tang time_expressions (find=None + hieu=[] — cum thoi gian bien mat khong de lai tin hieu nao). Thiet ke V4 tu ghi hanh vi nen la 'no period, ask back' (comment :1359-1361), nhung nhanh bo-qua trong hieu_thoi_gian khong phat hoi_lai va _buoi_bi_bo bi guard :1555 chan, nen ask-back khong xay ra. Uu tien: duoi sai-so-lang, tren loi hinh thuc; viec tang tren co mac dinh ky khi find=None hay khong nam ngoai file so huu — ghi CAN-S2.

Phuong an sua nho nhat (de GS chia lan, vong nay khong sua): chi trong nhanh bo-qua today/day-part cua hieu_thoi_gian (time_expressions.py:1634-1642): thay vi chi _danh_dau + continue, phat them mot cum _phan_tu(key='today', loai='hoi_lai') cho span cua cum buoi (theo dung mau phat _HOI_LAI trong cung vong lap). Dung lai tap day_part_today san co trong yaml va hai ham san co _has_bare_time_window/_has_day_part_anchor — khong regex/bang chu moi, khong luat rieng tung cau. Khi do phan_loai = ASK (CA->ASK duoc mien doi -> dong gop doi = 0), find tra None qua luat 'co hoi_lai thi None' (B64-5 v3) = hoi lai o tang tren, khop y V4. Nhanh _find giu nguyen. Phuong an kem hon (khong chon): noi guard _buoi_bi_bo :1555 — ham nay khong biet span bi chan, phai them duong truyen moi.

FILE SO HUU de GS chia lan: Backend/app/planner/time_expressions.py (chi file nay; time_expressions.yaml khong doi). Khong chong danh sach de neu: kieu_thoi_gian.py + test_32r_v4.py = M2 E872; hieu_cau.py = M1; test bai56 = M4 — time_expressions.py khong nam trong danh sach dang so huu, GS giao truc tiep.

## CAN-S2

1. Prod c0faee0c va lich su git khong co trong ws (git log --all = 1): S2 chay test_b65_8f_v2 tren cay prod de xac nhan doi=9 co san tren prod, va chay git log -S '_has_bare_time_window' + git log tren Backend/app/config/time_expressions.yaml (muc day_part_today) tu c0faee0c de gan dot V4/V5 — quyet dinh 'san-co tren prod' hay 'moi tu dot gop'.
2. GS chot huong sua: hoi_lai (ASK) theo hanh vi nen V4 tu ghi va tien le B65-8g (phuong an tren) hay khoi phuc CA ca ngay; neu chon CA thi guard chi duoc bo khi khung chua duoc gop that — thay doi lon hon, can phieu rieng.
3. Ca anh em ngoai corpus "7-9 \uc624\ub298 \uc624\uc804\ubd80\ud130" (nhanh neo V5/E326) cung ra hieu=[] trai voi comment 'must ask back': cung mot nhanh code voi phuong an tren — de xuat sua chung mot vong, GS quyet.
4. Tang tren xu ly find=None + khong hoi_lai the nao (co mac dinh ky khong) nam ngoai file so huu cua vong nay: S2 kiem; neu co mac dinh lang thi mat moc o day co the thanh sai ky lang o tang tren.


