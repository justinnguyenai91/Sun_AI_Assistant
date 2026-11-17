entities:
  production:
    canonical: production
    synonyms:
      - sản lượng
      - sản xuất
      - năng suất
      - productivity
      - output
      - production
      - po
      - sl
      - sản lg
      - lệnh sản xuất
      - lenh san xuat
      - production order
      - work order
  defect:
    canonical: defect
    # BAI59: tu ko cho loi (chi synonyms, khong priority: de hai chu de
    # ton kho + loi van ve kho nho priority cua inventory; cong du lieu
    # da nhan manh 불량 qua mau rieng). Ban dich vi xem XONG.txt.
    synonyms:
      - lỗi
      - defect
      - ppm
      - 불량
      - 불량 현황
      - 라인별 불량
      - 불량 수량
      - 불량률
  loss_time:
    canonical: loss_time
    synonyms:
      - loss time
      - losstime
      - loss-time
      - thời gian dừng
      - thoi gian dung
      - thời gian mất
      - thoi gian mat
      - downtime
      - dừng máy
      - dung may
      - dừng line
      - dung line
  oee:
    canonical: oee
    # Kiem tra TRUOC moi entity khac: "san luong, takt, thoi gian van hanh de tinh OP"
    # can bang OEE (co phut van hanh), khong phai bang san luong.
    priority_synonyms:
      - op
      - oa
      - oq
      - availability
      - performance
      - thời gian vận hành
      - thoi gian van hanh
      - operating time
      - thời gian làm việc
      - thoi gian lam viec
      - hiệu suất vận hành
      - hieu suat van hanh
      # H40 a (chu SP 14/10): "hieu suat" tron = OP cua OEE, khong phai thuc te / ke hoach
      - hiệu suất
      - hieu suat
      # B65-2 (H40 a): "efficiency" = hieu suat = OP -> bang OEE (co phut van hanh), khong phai bang san luong
      - efficiency
      # BAI59: tu ko cho OEE (khong them 설비효율: cum do thuoc NGOAI).
      - 설비종합효율
      - 설비 종합 효율
    synonyms:
      - oee
      - overall equipment effectiveness
      - hiệu suất thiết bị tổng thể
      - hieu suat thiet bi tong the
      - hiệu suất tổng thể
      - hieu suat tong the
      - 설비종합효율
      - 설비 종합 효율
  goods_receipt:
    canonical: goods_receipt
    # BAI59: tu ko cho nhap kho (ban dich vi xem XONG.txt). priority_synonyms
    # de cong du lieu nhan strong ca dang kinh ngu / than mat (co dong tu xin).
    priority_synonyms:
      - 입고
      - 입고 현황
      - 입고량
      - 입고 내역
      - 자재 입고
      - 입하
      - 입하 현황
      - 입하량
    synonyms:
      - nhập kho
      - nhap kho
      - nhập hàng
      - nhap hang
      - goods receipt
      - kế hoạch nhập
      - ke hoach nhap
      - 입고
      - 입고 현황
      - 입고량
      - 입고 내역
      - 자재 입고
      - 입하
      - 입하 현황
      - 입하량
  goods_issue:
    canonical: goods_issue
    # BAI59: tu ko cho xuat kho / giao hang (ban dich vi xem XONG.txt).
    priority_synonyms:
      - 출고
      - 출고 현황
      - 출고량
      - 출고 내역
      - 출하
      - 출하 현황
      - 출하량
      - 납품
      - 납품 현황
      - 배송
      - 배송 현황
    synonyms:
      - xuất kho
      - xuat kho
      - xuất hàng
      - xuat hang
      - giao hàng
      - giao hang
      - goods issue
      - shipping
      - kế hoạch xuất
      - ke hoach xuat
      - 출고
      - 출고 현황
      - 출고량
      - 출고 내역
      - 출하
      - 출하 현황
      - 출하량
      - 납품
      - 납품 현황
      - 배송
      - 배송 현황
  inspection:
    canonical: inspection
    synonyms:
      - iqc
      - pqc
      - oqc
      - kiểm tra chất lượng
      - kiem tra chat luong
      - kiểm định
      - kiem dinh
      - inspection
      - kiểm hàng
      - kiem hang
  material_coverage:
    canonical: material_coverage
    # Kiem tra truoc "san luong"/"nhap kho": cau "du hang de san xuat khong"
    # co ca hai nhom tu, nhung y chinh la can doi vat tu.
    # BAI59v4: '수급' tran van giu cho cau dung doc (nhom supply cua chap
    # nhan), nhung chi khi danh tu dung ngay truoc no thuoc LOP VAT TU
    # hoac khong co danh tu chu de (dung tran / moc thoi gian / ma Latin).
    # GATE THEO LOP, khong phai danh sach chan tung tu: moi danh tu Han
    # khac dung ngay truoc (dinh lien, cach, kem '의') deu bi chan — nhan
    # su hay nang luong moi khong can them vao danh sach nao cung bi chan.
    # Danh tu moi muon ve material_coverage thi them 1 goc vao lop vat tu
    # duoi day (khong sua code); danh tu ngoai lop thi ve None.
    subject_gate:
      bare: 수급
      material:
        - 자재
        - 원자재
        - 원료
        - 부품
        - 재료
        - 제품
        - 원재료
        - 부자재
        - 포장재
        - 소모품
        - 소재
        - 철강
        - 반제품
        - 완제품
        - 원부자재
        - 자재류
    priority_synonyms:
      - đủ hàng
      - du hang
      - đủ vật tư
      - du vat tu
      - đủ nguyên vật liệu
      - du nguyen vat lieu
      - thiếu hàng
      - thieu hang
      - thiếu vật tư
      - thieu vat tu
      - thiếu nguyên vật liệu
      - cân đối vật tư
      - can doi vat tu
      - cân đối tồn
      - material coverage
      - shortage
      - đủ để sản xuất
      - du de san xuat
      - đủ để giao
      - du de giao
      - có đủ hay không
      - co du hay khong
      - có đủ không
      - co du khong
      - đủ hay không
      - du hay khong
      - còn đủ
      - con du
      - đủ dùng
      - du dung
      # BAI59: tu ko cho can doi vat tu.
      # BAI59v4: '수급' tran giu lai (cau dung doc), '인력 수급' bi chan
      # boi subject_gate (lop, khong phai tu mau); dang co '자재' giu nguyen ke ca dinh lien.
      - 수급
      - 자재 수급
      - 자재 수급 현황
      - 자재수급
      - 자재수급현황
    synonyms:
      - coverage
      - 수급
      - 자재 수급
      - 자재 수급 현황
      - 자재수급
      - 자재수급현황
  inventory:
    canonical: inventory
    # "ton kho thang 9" truoc day khong khop gi va bi mac dinh thanh san luong.
    # Uu tien: "ton tren line" co chu "line" nen bo viet lai de keo sang san luong.
    priority_synonyms:
      - tồn kho
      - ton kho
      - tồn trên line
      - ton tren line
      - tồn line
      - ton line
      - tồn ở nhà cung cấp
      - ton o nha cung cap
      - tồn ncc
      - ton ncc
      - hàng tồn
      - hang ton
      # B09c2b3: viet tat / thieu chu "ton" cua bao cao nhap-xuat-ton. Phai la tu UU TIEN: khong co thi
      # "nhap xuat kho" khop goods_receipt/goods_issue truoc, "NXT" khong khop gi.
      - nxt
      - nhập xuất kho
      - nhap xuat kho
      - xuất nhập kho
      - xuat nhap kho
      # B09c2b5: cung dang _stock_inout nhan — dao thu tu, gach noi, nhieu khoang trang,
      # gach cheo, bien dong ton. Registry khop literal (khong chuan hoa khoang trang /
      # gach noi) nen phai ghi tay tung dang; khong them dang nao _stock_inout tu choi.
      - nhập xuất tồn
      - nhap xuat ton
      - xuất nhập tồn
      - xuat nhap ton
      - nhập-xuất-tồn
      - nhap-xuat-ton
      - xuất-nhập-tồn
      - xuat-nhap-ton
      - nhập-xuất-kho
      - nhap-xuat-kho
      - xuất-nhập-kho
      - xuat-nhap-kho
      - nhập  xuất  tồn
      - nhap  xuat  ton
      - xuất  nhập  tồn
      - xuat  nhap  ton
      - nhập  xuất  kho
      - nhap  xuat  kho
      - xuất  nhập  kho
      - xuat  nhap  kho
      - nhập/xuất/tồn
      - nhap/xuat/ton
      - xuất/nhập/tồn
      - xuat/nhap/ton
      - nhập/xuất/kho
      - nhap/xuat/kho
      - xuất/nhập/kho
      - xuat/nhap/kho
      - biến động tồn
      - bien dong ton
      - biến động của tồn
      - bien dong cua ton
      # BAI59: tu ko cho ton kho.
      - 재고
      - 재고 현황
      - 재고 수량
      - 재고량
      - 창고 재고
    synonyms:
      - tồn kho
      - ton kho
      - hàng tồn
      - hang ton
      - tồn trên line
      - ton tren line
      - tồn line
      - ton line
      - tồn ở nhà cung cấp
      - ton o nha cung cap
      - tồn ncc
      - ton ncc
      - inventory
      - stock on hand
      - nhập xuất tồn
      - nhap xuat ton
      - nxt
      - nhập xuất kho
      - nhap xuat kho
      - xuất nhập kho
      - xuat nhap kho
      # B09c2b5: nhu priority_synonyms (tru dang da co o tren).
      - xuất nhập tồn
      - xuat nhap ton
      - nhập-xuất-tồn
      - nhap-xuat-ton
      - xuất-nhập-tồn
      - xuat-nhap-ton
      - nhập-xuất-kho
      - nhap-xuat-kho
      - xuất-nhập-kho
      - xuat-nhap-kho
      - nhập  xuất  tồn
      - nhap  xuat  ton
      - xuất  nhập  tồn
      - xuat  nhap  ton
      - nhập  xuất  kho
      - nhap  xuat  kho
      - xuất  nhập  kho
      - xuat  nhap  kho
      - nhập/xuất/tồn
      - nhap/xuat/ton
      - xuất/nhập/tồn
      - xuat/nhap/ton
      - nhập/xuất/kho
      - nhap/xuat/kho
      - xuất/nhập/kho
      - xuat/nhap/kho
      - biến động tồn
      - bien dong ton
      - biến động của tồn
      - bien dong cua ton
      - 재고
      - 재고 현황
      - 재고 수량
      - 재고량
      - 창고 재고
  material_demand:
    canonical: material_demand
    synonyms:
      - demand forecast
      - nhu cầu dự báo
      - nhu cau du bao
      - kế hoạch nhu cầu
      - ke hoach nhu cau
  production_schedule:
    canonical: production_schedule
    priority_synonyms:
      - lịch sản xuất
      - lich san xuat
      - tiến độ lệnh sản xuất
      - tien do lenh san xuat
      - tiến độ các lệnh
      - tien do cac lenh
      - po đang chạy
      - po dang chay
      - lệnh đang chạy
      - lenh dang chay
      - lịch chạy line
      - lich chay line
      - lịch chạy máy
      - gantt
      - production schedule
      - lệnh sản xuất đang chạy
      - lenh san xuat dang chay
      - lệnh nào đang chạy
      - lenh nao dang chay
      - lệnh nào trễ
      - lenh nao tre
    synonyms:
      - lịch chạy
      - schedule
  inbound_delivery:
    canonical: inbound_delivery
    priority_synonyms:
      - hàng đang về
      - hang dang ve
      - hàng sắp về
      - hang sap ve
      - lịch hàng về
      - lich hang ve
      - hàng về khi nào
      - hang ve khi nao
      - hàng đang trên đường
      - hang dang tren duong
      - inbound delivery
      - lô hàng về
      - lo hang ve
      - eta hàng
      - eta hang
      - hàng nhập khẩu về
      - hàng quá eta
      - hang qua eta
    synonyms:
      - inbound
      - eta
  maintenance_schedule:
    canonical: maintenance_schedule
    priority_synonyms:
      - lịch bảo trì
      - lich bao tri
      - lịch bảo dưỡng
      - lich bao duong
      - bảo trì sắp tới
      - bao tri sap toi
      - bảo trì quá hạn
      - bao tri qua han
      - máy nào chưa bảo trì
      - may nao chua bao tri
      - maintenance schedule
      - pm sắp tới
      - pm sap toi
  inspection_report:
    canonical: inspection_report
    priority_synonyms:
      - biên bản kiểm tra
      - bien ban kiem tra
      - biên bản iqc
      - bien ban iqc
      - biên bản oqc
      - bien ban oqc
      - biên bản pqc
      - bien ban pqc
      - phiếu kiểm tra
      - phieu kiem tra
      - báo cáo kiểm tra
      - bao cao kiem tra
      - file kiểm tra
      - file kiem tra
      - file đính kèm
      - file dinh kem
      - inspection report
      - tải biên bản
      - tai bien ban
      - pdf kiểm tra
    synonyms:
      - biên bản
      - bien ban
  maintenance:
    canonical: maintenance
    synonyms:
      - bảo trì
      - bao tri
      - bảo dưỡng
      - bao duong
      - maintenance
      - pm plan
      - kế hoạch bảo trì
      - ke hoach bao tri
actions:
  report:
    canonical: report
    synonyms:
      - thống kê
      - báo cáo
      - report
  statistic:
    canonical: statistic
    synonyms:
      - thống kê
      - thống kê theo
      - statistic
      - statistics
      - analytics
  query:
    canonical: query
    synonyms:
      - truy xuất
      - query
      - search
      - liệt kê
      - liet ke
      - danh sách
      - danh sach
      - list
      - chi tiết
      - chi tiet
      - detail
      - details
      - từng lệnh
      - tung lenh
      - raw data
      - dữ liệu thô
      - du lieu tho
      - dữ liệu gốc
      - du lieu goc
      - theo lệnh sản xuất
      - theo lenh san xuat

# Group-by dimensions (add synonyms here instead of changing code)
dimensions:
  line:
    canonical: line
    synonyms:
      - line
      - dây chuyền
      - dây chuyền sản xuất
      - theo line
      - by line
      - per line
      - 라인
      - 라인별
  month:
    canonical: month
    synonyms:
      - tháng
      - thang
      - theo tháng
      - theo thang
      - month
      - by month
      - per month
      # BAI59v3: bo '월' tran — '월' cung la am tiet trong '월요일' (thu Hai):
      # khong phai chieu nhom. Nhom theo thang chi con dang '월별'.
      - 월별
  year:
    canonical: year
    synonyms:
      - year
      - yearly
      - by year
      - per year
      - theo năm
      - theo nam
      - năm
      - nam
      - 년
      - 연
  quarter:
    canonical: quarter
    synonyms:
      - quarter
      - quarterly
      - by quarter
      - per quarter
      - theo quý
      - theo quy
      - quý
      - quy
      - 분기
  week:
    canonical: week
    synonyms:
      - week
      - weekly
      - by week
      - per week
      - theo tuần
      - theo tuan
      - tuần
      - tuan
      # BAI59v3: bo '주' tran — '주' cung la am tiet trong '주세요' (xin vui
      # long), '주말' (cuoi tuan), '다음 주' (tuan sau): khong phai chieu
      # nhom. Nhom theo tuan chi con dang '주별'.
      - 주별
  date:
    canonical: date
    synonyms:
      - date
      - plan date
      - planned date
      - daily
      - day
      - theo ngày
      - theo ngay
      - ngày
      - ngay
      - theo plan date
      - by date
      - per day
  shift:
    canonical: shift
    cap: shift_info
    synonyms:
      - shift
      - ca
      - theo ca
      - theo ca lam
      - ca làm
      - ca lam
      - theo shift
      - by shift
      - per shift
      - work shift
      - workshift
  prodStatus:
    canonical: prodStatus
    synonyms:
      - trạng thái
      - trạng thái sản xuất
      - status
      - production status
      - prod status
      - 생산상태
      - 상태
  model:
    canonical: model
    synonyms:
      - model
      - mã model
      - mã hàng
      - 품목
      - 모델
  processType:
    canonical: processType
    cap: process
    synonyms:
      - công đoạn
      - process
      - process type
      - theo công đoạn
      - by process
      - by process type
      - 공정

  equipment:
    canonical: equipment
    cap: equipment_id
    synonyms:
      # Tu TRAN: parse_group_by chi xet doan SAU chu "theo", nen "theo may"
      # khong bao gio khop o do. Thieu no thi "dung may ... theo may" bi gom
      # theo thang (eval A09, 18/09).
      - máy
      - may
      - theo máy
      - theo may
      - từng máy
      - tung may
      - mỗi máy
      - moi may
      - của máy
      - cua may
      - machine
      - by machine
      - per machine
      - equipment
      - thiết bị
      - thiet bi
      - theo thiết bị

  partner_type:
    canonical: partner_type
    synonyms:
      - theo loại đối tác
      - theo loai doi tac
      - loại đối tác
      - loai doi tac
      - by partner type
      - partner type
  partner:
    canonical: partner
    synonyms:
      - theo đối tác
      - theo doi tac
      - theo nhà cung cấp
      - theo nha cung cap
      - theo khách hàng
      - theo khach hang
      - by partner
      - by vendor
      - by customer
      - đối tác
      - doi tac
      - từng đối tác
      - tung doi tac
  material:
    canonical: material
    synonyms:
      - theo vật tư
      - theo vat tu
      - theo nguyên liệu
      - theo nguyen lieu
      - theo material
      - by material
      - từng vật tư
      - tung vat tu
      - vật tư
      - vat tu
      - material
  qc_type:
    canonical: qc_type
    synonyms:
      - theo loại kiểm tra
      - theo loai kiem tra
      - theo loại qc
      - theo loai qc
      - by qc type
      - iqc pqc oqc
      - loại kiểm tra
      - loai kiem tra
      - loại qc
      - loai qc
  symptom:
    canonical: symptom
    synonyms:
      - symptom
      - defect symptom
      - symptom lỗi
      - symptom loi
      - loại lỗi
      - loai loi
      - dạng lỗi
      - dang loi
      - defect type
      - defect types
      - type of defect
      - error type
      - pareto
    # B65-4d: dang HOI chieu nay tren bang vua xem ("chi tiet la loi gi?"). Tach khoi synonyms: chi E4 doc
    # (domain_registry.parse_chieu_hoi) -> cau hoi dau phien "hom qua co loi gi khong" khong bi chia theo symptom.
    dang_hoi:
      - lỗi gì
      - loi gi
      - lỗi nào
      - loi nao
      - những lỗi nào
      - nhung loi nao
      - loại lỗi nào
      - loai loi nao
      - what defects
      - which defects
      - which defect
      - what defect
      - kind of defect
      - kinds of defects
  # MUSE-42-NO-V2: the levels below were removed from dimensions on purpose.
  # A dimension key here widened the planner whitelist in hieu_cau
  # (_khoa_ontology('dimensions')), even with no synonyms, so a level with
  # no user-callable dimension must NOT live under dimensions. See
  # cap_khong_chieu below, which hieu_cau and domain_registry never read.
# Levels of A with no user-callable dimension: listed here ONLY so
# test_luoc_do can check that every required level is covered. This block
# is not a dimension source for the planner (no synonyms, no canonical
# mapping); shift_info is covered by the shift dimension above, so it is
# intentionally not listed here.
cap_khong_chieu:
  - factory
  - plant
  - team
  - group
  - part
  - work_station
  - stock
slots:
  time_range:
    type: period
    examples:
      - "1 year"
      - "6 months"

# Dimension fields for the multi-factory total row (MUSE-51-G3-CFG): a numeric
# column that is not a metric and is not listed here is dropped from the total
# row instead of splitting it; string columns stay dimensions either way.
# year is an integer in planner group rows, month is a YYYY-MM string; both
# must stay dimensions so totals split by period. productionStatus and
# processType are template aggregate / dimension names.
dimension_fields: [year, month, quarter, week, date, productionStatus, processType]

# Metric definitions are used for derived KPI computation.
# Keep formulas here so planner can compute flexibly without hardcoding.
metrics:
  # -----------------------------
  # Base metrics (directly from APIs)
  # -----------------------------
  plan_qty:
    canonical: plan_qty
    synonyms:
      - kế hoạch
      - ke hoach
      - sản lượng kế hoạch
      - sl kế hoạch
      - plan
      - planned
      - plan qty
      - planned qty
      - planned quantity
    unit: pcs
    rollup: count
    entity: production
    missing_as_zero: true
    # Raw MES field candidates (first numeric wins) — used when a computed-plan
    # step lands on a template without a matching measure block.
    # B09d2h: totalPlanQty = cot cua dong da gom (prod.stat.line/...): order_by plan_qty ghep vao day.
    source_fields: [planQty, plan_qty, targetQty, target_qty, totalPlanQty]

  unreceived_docs:
    canonical: unreceived_docs
    synonyms:
      - chưa nhập
      - chua nhap
      - chưa nhập kho lần nào
      - chua nhap kho lan nao
      - not yet received
      - not received yet
      - unreceived documents
      - 미입고
    unit: docs
    rollup: count
    entity: goods_receipt
    precision: 0
    missing_as_zero: true
    source_fields: [docs_not_received]

  actual_production_qty:
    canonical: actual_production_qty
    synonyms:
      - sản lượng thực tế
      - san luong thuc te
      - sản lượng sản xuất thực tế
      - san luong san xuat thuc te
      - sản lượng sx thực tế
      - san luong sx thuc te
      - sl thực tế
      - sl thuc te
      - actual qty
      - actual quantity
      - actual output
      - sản lượng actual
    unit: pcs
    rollup: count
    entity: production
    missing_as_zero: true
    # B09d2h: totalActualQty = cot cua dong da gom; de cuoi de khong doi thu tu uu tien cua measure cu.
    source_fields: [actualQty, actual_qty, serialQty, serial_qty, qty, quantity, totalActualQty]

  defect_count:
    canonical: defect_count
    synonyms:
      - số lỗi
      - số lượng lỗi
      - ng
      - hàng lỗi
      - hang loi
      - reject
      - reject qty
      - reject quantity
      - scrap
      - scrap qty
      - defect count
      - number of defects
      - quantity of defects
      # BAI59: 불량 수량 = so luong loi (oracle rieng cua vi).
      - 불량 수량
    unit: pcs
    rollup: count
    entity: defect
    missing_as_zero: true
    source_fields: [defectQty, totalDefectQty, defect_qty, ngQty, ng_qty, defectCount, defect_count]

  good_qty:
    canonical: good_qty
    synonyms:
      - hàng ok
      - hang ok
      - số lượng ok
      - so luong ok
      - good qty
      - good quantity
      - ok quantity
    unit: pcs
    rollup: count
    entity: production
    precision: 0
    formula: "actual_production_qty - defect_count"
    depends_on:
      - actual_production_qty
      - defect_count

  yield_rate:
    canonical: yield_rate
    synonyms:
      - yield
      - yield rate
      - good rate
      - tỷ lệ đạt chất lượng
      - ty le dat chat luong
      - tỷ lệ ok
      - ty le ok
      - quality rate
    unit: percent
    rollup: ratio
    entity: production
    precision: 2
    formula: "(good_qty / actual_production_qty) * 100"
    depends_on:
      - good_qty
      - actual_production_qty

  # -----------------------------
  # Computed KPIs (derived via formula)
  # NOTE: formulas live here so KPI logic is config-driven (no hardcoding).
  # -----------------------------
  variance_qty:
    canonical: variance_qty
    synonyms:
      - chênh lệch
      - chenhlech
      - variance
      - plan variance
      - actual minus plan
    unit: pcs
    rollup: count
    entity: production
    precision: 0
    formula: "actual_production_qty - plan_qty"
    depends_on:
      - actual_production_qty
      - plan_qty

  plan_attainment_percent:
    canonical: plan_attainment_percent
    synonyms:
      - tỷ lệ đạt kế hoạch
      - ty le dat ke hoach
      - đạt kế hoạch
      - dat ke hoach
      - plan attainment
      - plan attainment %
      - plan attainment percent
      - plan achievement
      - achievement rate
      - completion rate
    unit: percent
    rollup: ratio
    entity: production
    precision: 2
    formula: "(actual_production_qty / plan_qty) * 100"
    depends_on:
      - actual_production_qty
      - plan_qty

  defect_percent:
    canonical: defect_percent
    synonyms:
      - defect %
      - defect percent
      - defect rate
      - defect rate %
      - tỷ lệ lỗi
      - ty le loi
      - "% lỗi"
      - "% loi"
      - defect percentage
      # BAI59: 불량률 = ty le loi (oracle rieng cua vi, productionOrder).
      - 불량률
    unit: percent
    rollup: ratio
    entity: defect
    precision: 2
    formula: "(defect_count / actual_production_qty) * 100"
    depends_on:
      - defect_count
      - actual_production_qty

  defect_ppm:
    canonical: defect_ppm
    synonyms:
      - defect ppm
      - ppm
      - ppm lỗi
      - ppm defect
    unit: ppm
    rollup: ratio
    entity: defect
    precision: 2
    # defect ppm = defect_count / actual_production_qty * 1,000,000
    formula: "(defect_count / actual_production_qty) * 1000000"
    depends_on:
      - defect_count
      - actual_production_qty
  # -----------------------------
  # Productivity & Efficiency Metrics
  # -----------------------------
  productivity_per_hour:
    canonical: productivity_per_hour
    synonyms:
      - năng suất giờ
      - nang suat gio
      - productivity per hour
      - output per hour
      - hourly productivity
    unit: pcs/hour
    rollup: ratio
    entity: production
    precision: 2
    formula: "actual_production_qty / working_hours"
    depends_on:
      - actual_production_qty
      - working_hours
  
  # B65-1 (H40 a): da xoa efficiency_rate — "hieu suat" = actual / plan la ban sao cua ty le dat ke hoach
  # duoi ten khac; "hieu suat" nay la performance_rate = OP cua OEE.

  # -----------------------------
  # OEE (Overall Equipment Effectiveness)
  # -----------------------------
  availability_rate:
    canonical: availability_rate
    synonyms:
      - tỷ lệ khả dụng
      - ty le kha dung
      - availability
      - availability rate
      - uptime rate
    unit: percent
    rollup: ratio
    entity: production
    precision: 2
    missing_as_zero: false
  
  performance_rate:
    # = op_pct cua OEE (H40): phut ly thuyet / phut van hanh, tinh trong oee_service qua planner/chi_so.op.
    # Khong co formula: cong thuc cu actual / plan la ty le dat ke hoach, khong phai hieu suat.
    canonical: performance_rate
    synonyms:
      - tỷ lệ hiệu suất
      - hiệu suất
      - hieu suat
      - performance
      - performance rate
      # B65-2 (H40 a): ten tieng Anh cu cua efficiency_rate (da xoa) — nghia "hieu suat" = OP, khong phai TT / KH
      - efficiency
      - efficiency rate
      - operational efficiency
    unit: percent
    rollup: ratio
    entity: production
    precision: 2
    missing_as_zero: false

  quality_rate:
    canonical: quality_rate
    synonyms:
      - tỷ lệ chất lượng
      - ty le chat luong
      - quality rate
      - quality
    unit: percent
    rollup: ratio
    entity: production
    precision: 2
    formula: "((actual_production_qty - defect_count) / actual_production_qty) * 100"
    depends_on:
      - actual_production_qty
      - defect_count
  
  oee:
    canonical: oee
    synonyms:
      - oee
      - overall equipment effectiveness
      - hiệu suất tổng thể
      - hieu suat tong the
    unit: percent
    rollup: ratio
    entity: oee
    precision: 2
    # Served by the OEE service (adapter: oee) with approved formulas:
    # OA=(work-loss)/work, OP=sum(actual*tact/60)/operating, OQ=(actual-defect)/actual, OEE=OA*OP*OQ

  loss_minutes:
    canonical: loss_minutes
    synonyms:
      - loss minutes
      - phút dừng
      - phut dung
      - số phút loss
    unit: minutes
    rollup: count
    entity: loss_time
    missing_as_zero: true

  # -----------------------------
  # Downtime & Loss Metrics
  # -----------------------------
  downtime_hours:
    canonical: downtime_hours
    synonyms:
      - thời gian dừng
      - thoi gian dung
      - downtime
      - downtime hours
      - machine downtime
      - line downtime
    unit: hours
    rollup: count
    entity: production
    precision: 2
    missing_as_zero: true
  
  total_loss_qty:
    canonical: total_loss_qty
    synonyms:
      - tổng lượng mất
      - tong luong mat
      - total loss
      - loss quantity
      - waste quantity
    unit: pcs
    rollup: count
    entity: production
    precision: 0
    formula: "defect_count + scrap_qty"
    depends_on:
      - defect_count
      - scrap_qty
  
  scrap_qty:
    canonical: scrap_qty
    synonyms:
      - hàng phế
      - hang phe
      - scrap
      - scrap quantity
      - waste
    unit: pcs
    rollup: count
    entity: defect
    precision: 0
    missing_as_zero: true

  # -----------------------------
  # Cycle Time & Takt Time
  # -----------------------------
  avg_cycle_time:
    canonical: avg_cycle_time
    synonyms:
      - thời gian chu kỳ
      - cycle time
      - average cycle time
      - avg cycle time
    unit: seconds
    rollup: ratio
    entity: production
    precision: 2
    missing_as_zero: false
  
  takt_time:
    canonical: takt_time
    synonyms:
      - thời gian takt
      - takt time
      - tact time
      - average takt time
    unit: seconds
    rollup: ratio
    entity: production
    precision: 2
    missing_as_zero: false
    # MUSE-51-G3-CFG: aggregated column from production templates, avg(tactTime).
    # Appended at the end so existing measure priority is unchanged.
    source_fields: [avgTactTime]

# B60 — Line co san luong (luot quet / in tem) sat thuc te. Luat chu SP 07/10/2026, docs/kho-du-lieu-MES.md muc
# "Do tin cay cua chi so" (b): chi 4 line TMS nay chay dung dieu kien san xuat o muc cao; DJVN khong co line nao.
# Dung cho ghi chu khi OP > 100 %: line trong danh sach -> "hiem, co the su co he thong don quet"; line khac va
# toan bo DJVN -> "san luong co the lech gio do in tem / quet truoc hoac sau". Chu SP doi danh sach thi sua o day
# va o docs. Khoa la ma nha may MES (FAC01 / DJVN1), gia tri la ma line.
line_san_luong_sat_thuc_te:
  FAC01: [RA01, CA01, SA01, MO01]
  DJVN1: []

# B10s2b2g — chu de CHI kho ban sao co (MES API khong co chi so): so LUOT QUET / lan quet tem. Bo chon cong cu tra
# "chat" cho cau nay -> truoc day noop "Chua co du lieu" va khong hoi ky. Mau chay tren cau da bo dau + chu thuong
# (domain_registry.chu_de_chi_kho). loai_tru thang khop: "may quet hong", "quet ma loi" la thiet bi / ma loi, khong
# phai dem luot quet. Khong chac -> khong khop (giu duong cu).
chu_de_chi_kho:
  khop:
    - '\bluot\s+quet\b'
    - '\blan\s+quet\b'
    - '\bquet\s+tem\b'
    - '\b(?:moi|tung|theo)\s+ca\s+quet\b'
    - '\bquet\b.{0,30}\bbao\s+nhieu\s+(?:luot|lan)\b'
    - '\bscan\s+counts?\b'
    - '\bnumber\s+of\s+scans\b'
    - '\bhow\s+many\s+scans\b'
  loai_tru:
    - '\bmay\s+quet\b'
    - '\bquet\s+(?:ma\s+)?loi\b'
    - '\bscanners?\b'
# B65-4d luot 4 — cau hoi can CONG CU CHUA CO (luat chung tang 4/6, chu SP 15/10/2026, hoi thoai H1860).
# Moi muc la MOT LOP thu nguoi dung hoi (thuoc do / bo loc / chieu), khong phai danh sach cau. Ho tro hay khong
# xet theo tools.yaml: muc "khoa" duoc coi la DA CO khi co cong cu ghi khoa do trong group_by hoac trong "ho_tro"
# (danh sach tuy chon cua mot cong cu) -> them cong cu moi thi muc tu tat, khong sua o day. Chua co thi Sun noi
# "chua ho tro <ten>" + goi y cai lam duoc, KHONG tra so tong nha may thay the, KHONG bao nguoi dung cung cap du
# lieu. Mau chay tren cau da bo dau + chu thuong (domain_registry._bo_dau); khong chac -> loai_tru (giu duong cu).
chua_co_cong_cu:
  - khoa: dem_serial
    loai: measure
    ten_vi: "đếm số serial / số lượt sản phẩm đi qua một máy"
    ten_en: "counting serial numbers / units passing through a machine"
    ten_ko: "시리얼 개수 세기 / 기계를 통과한 제품 수 세기"
    goi_y_vi: "sản lượng ghi nhận theo line hoặc theo ngày (vd \"sản lượng line CA01 hôm nay\"), hoặc lỗi / dừng máy của line đó"
    goi_y_en: "recorded output per line or per day (e.g. \"output of line CA01 today\"), or defects / downtime of that line"
    goi_y_ko: "라인별 또는 일자별 기록 생산량 (예: \"오늘 CA01 라인 생산량\"), 또는 해당 라인의 불량 / 가동 중단"
    khop:
      - '\b(?:bao\s+nhieu|so\s+luong|dem|how\s+many|count|number\s+of)\b.{0,40}\bseri(?:al)?s?\b'
      - '\bseri(?:al)?s?\b.{0,40}\b(?:bao\s+nhieu|so\s+luong)\b'
      - '\b(?:luot|lan)\s+(?:san\s+pham\s+)?(?:di\s+)?qua\s+may\b'
      # B66-noi-b: mau ko tuong duong mau vi/en ("오늘 시리얼 몇 개"). _bo_dau chuan hoa NFD nen Hangul bi tach jamo ->
      #   viet bang \u (jamo): 시리얼=\u1109\u1175\u1105\u1175\u110b\u1165\u11af | 일련=\u110b\u1175\u11af\u1105\u1167\u11ab\u1107\u1165\u11ab\u1112\u1169 | 몇=\u1106\u1167\u11be | 개수=\u1100\u1162\u1109\u116e
      #   Cau CO may van duoc mien boi dem_serial_plan (B66-noi).
      - '(?:\u1109\u1175\u1105\u1175\u110b\u1165\u11af|\u110b\u1175\u11af\u1105\u1167\u11ab\s*\u1107\u1165\u11ab\u1112\u1169).{0,30}(?:\u1106\u1167\u11be|\u1100\u1162\u1109\u116e)'
      - '(?:\u1106\u1167\u11be|\u1100\u1162\u1109\u116e).{0,30}(?:\u1109\u1175\u1105\u1175\u110b\u1165\u11af|\u110b\u1175\u11af\u1105\u1167\u11ab\s*\u1107\u1165\u11ab\u1112\u1169)'
    loai_tru:
      - '\btruy\s*vet\b'
      - '\btrace\b'
  - khoa: khung_gio
    loai: filter
    ten_vi: "lọc theo khung giờ trong ngày (từ giờ này đến giờ kia)"
    ten_en: "filtering by a time window within a day (from one clock time to another)"
    ten_ko: "하루 중 시간대별 필터 (이 시간부터 저 시간까지)"
    goi_y_vi: "số liệu theo ngày hoặc theo ca (vd \"sản lượng theo ca hôm nay\")"
    goi_y_en: "figures per day or per shift (e.g. \"output by shift today\")"
    goi_y_ko: "일자별 또는 교대별 수치 (예: \"오늘 교대별 생산량\")"
    khop:
      - '\b\d{1,2}\s*(?:h|gio|:)\s*(?:\d{2})?\s*(?:sang|chieu|toi|am|pm)?\s*(?:-|–|—|den|toi|to|until|->)\s*(?:luc\s+)?\d{1,2}\s*(?:h|gio|:)(?:\s*\d{2})?\b'
      # B70a v3: mot dau co don vi, dau kia so tran sat ben ("7-9h", "7-9am", "7:30~9")
      #   ("line 2 - 3h" la ma line; "3h - 2 lan" la so luong -> khong khop)
      - '(?<!line\s)(?<!ca\s)(?<!may\s)(?<!lo\s)(?<![\w.,/:#])\d{1,2}\s{0,3}(?:-|–|—|~|den|toi|to|until|->)\s{0,3}\d{1,2}\s{0,2}(?:h|gio|:\d{2}|am|pm)(?![a-z0-9])'
      - '\b\d{1,2}\s{0,2}(?:h|gio|:\d{2}|am|pm)\s{0,3}(?:-|–|—|~|den|toi|to|until|->)\s{0,3}\d{1,2}(?![\d/.,:a-z%])(?!\s{0,2}(?:ngay|thang|tuan|nam|lan|cai|ca|line|phut|days?|times?)\b)'
    loai_tru:
      - '\bca\s+\d{1,2}\b'  # ca 1 / ca 06:00; khong bat ma line CA01
      - '\bca\d\b'
      - '\bca\s+(?:sang|chieu|toi|dem|ngay)\b'
      - '\btheo\s+ca\b'
      - '\bshifts?\b'
  - khoa: thong_so_may
    loai: measure
    ten_vi: "thông số vận hành của máy (nhiệt độ, áp suất, tốc độ...)"
    ten_en: "machine operating parameters (temperature, pressure, speed...)"
    ten_ko: "설비 운전 파라미터 (온도, 압력, 속도 등)"
    goi_y_vi: "thời gian dừng máy, OEE hoặc lịch bảo trì của máy / line đó"
    goi_y_en: "downtime, OEE or the maintenance schedule of that machine / line"
    goi_y_ko: "해당 설비 / 라인의 가동 중단 시간, OEE 또는 정비 일정"
    khop:
      - '\bthong\s+so\s+(?:cua\s+)?(?:may|thiet\s+bi|van\s+hanh)\b'
      - '\b(?:nhiet\s+do|ap\s+suat|toc\s+do\s+quay|do\s+rung)\b.{0,30}\b(?:may|thiet\s+bi)\b'
      - '\bmachine\s+param(?:eter)?s?\b'
    loai_tru:
      - '\bthong\s+so\s+ky\s+thuat\b'

# B65-5 L2a (khung hieu cau trong luot tool_select): danh muc cho hieu_cau.kiem_khung. LLM chi dien KHOA o day;
# gia tri ngoai danh muc bi bo. Gia tri pham_vi khop dung bo loc cua adapter (wh_service: type PURCHASE/PRODUCTION
# ~385-390, partner_type VENDOR/CUSTOMER/INTERNAL ~395-401; qc_type IQC/PQC/OQC _norm_inspection). chi_so_them: chi so
# khung duoc noi toi nhung KHONG phai metric (khong them vao metrics: parse_metrics cu se doi ket qua).
# B65-5 schema (bang go cong muc "cho schema khung chua co truong"):
#   - "dang chay" LA bo loc o adapter: views_service._schedule (~182, _RUNNING_RE) chi giu lenh co "Bat dau thuc te"
#     (lenh DA BAT DAU chay trong ky, ke ca da xong sau do) -> pham_vi.dang_chay. (Ghi chu cu "khong phai bo loc o
#     adapter nao" la sai.)
#   - ton kho: supply_service.execute view stock (~899-925): NXT = stock-closing-report (_stock_inout), tren line =
#     line-stock-report searchType line, NCC = supplier-stock-report (_stock_only); "giao hang / khach hang" doi
#     nguon nhu cau sang /shipping/search-v2 (use_shipping) cho can_doi_vat_tu / nhu_cau.
#   - ca: ma ca MES (t_md_shift_info, kho-du-lieu-MES.md muc fact_work_calendar / fact_line_workforce): luot quet ghi
#     ca 8 gio D001001-D001003, nguoi truc ghi ca 12 gio D001004 (SHIFT 1 12h) / D001005 (SHIFT 2 12h). tang_ca
#     theo lich_ca.MA_TANG_CA (D001008, hoac ten ca co "OVERTIME" — lich_ca ~248); luu y kho-du-lieu-MES.md ~50: o
#     luot quet / dung may D001008 la ma LA (nguoi dung dinh nghia sai) gom ve ca 1 -> noi dung tang_ca phai theo luat
#     lich_ca, khong loc thang ma. DJVN khong co D001003 (ca 3). "ca dem" / "ca ngay" khong noi 8h hay 12h -> null
#     (chua quy ra ma, noi dung phai hoi lai, khong doan). Nguoi dung go ma MES ("ca D001002") -> bo (khung chi nhan
#     cach noi cua nguoi, khong nhan ma). Chua co adapter nao loc theo ca (B70 phan 2) — khung chi ghi y.
#     ca_dau_hieu (BAI 40 SUA): nguyen_van phai co chu ca (tu_ca); khoa *_12h <=> nguyen_van noi 12 gio (tu_12h);
#     khoa trong "rieng" chi nhan khi nguyen_van chua mot cum cua dung khoa do. Cum chu Han / Hangul so chuoi con,
#     cum Latin so nguyen tu.
#   - sap_xep_tu: nguyen_van cua sap_xep phai chua cum chi huong DUNG chieu va khong chua cum chieu nguoc lai.
#   - lenh_nguong.so_sanh: tu so sanh — nguyen_van mot nguong co nhieu cum so ("line 2 OEE duoi 80%") chi lay cum
#     ngay sau (vi/en) / ngay truoc (ko) tu so sanh; van khong dung mot cum -> bo.
#   - doi_tuong nhan / lo / serial (null: ontology khong co chieu lo / nhan / serial): ma toan so CHI nhan khi la chuoi con nguyen van cua cau, >= so_toi_thieu chu so,
#     dung tron mot cum so (khong la manh cua so khac) — hieu_cau._ma_toan_so. Loai khac van bo ma toan so.
#   - cua_toi: tham chieu "cua toi" (ho so ca nhan, app.ca_nhan) — nguyen_van phai chua mot tu trong tham_chieu_toi.
#   - loai_cau_them: loai cau chi khung co (KHONG them vao hieu_cau.KIND / tool_selector._validate).
# 1B-G1 (S2): a phrase that names several data tools (owner: "PO" = purchase receipts or incoming deliveries).
# Patterns run on the accent-stripped lowercase question (domain_registry._bo_dau). The selector asks back,
# listing the tools, when the plan picks one of `tools` (or chats with the phrase left not understood) and the
# question holds no `pins` pattern of exactly one tool. `excluded` (how-to questions) -> no ask. Not sure -> no ask.
# 1B-G1 (S2): words that make a question a continuation of the table on screen ("còn số serial thì sao?") rather
# than a standalone question ("bao nhiêu số serial ?", owner 6314caaa). Same text form as ambiguous_phrases.
# Used only to let a requires_one tool inherit the breakdown of ANOTHER tool's table; not sure -> no marker.
follow_up_markers:
  - '^\s*(?:the\s+|vay\s+)?con\b'
  - '\bthi\s+sao\b'
  - '^\s*(?:what|how)\s+about\b'
  - '^\s*and\b'
  - '^\s*그럼'
  - '(?:은|는)요\s*\??\s*$'
  - '어때'
# 1B-G2 (S2): a follow-up whose only topic is a vague noun ("Thế còn data thì sao?") names no metric or tool ->
# ask the topic back instead of re-running the table on screen. Same text form as follow_up_markers.
vague_follow_ups:
  - '^\s*(?:the\s+|vay\s+)?con\s+(?:cac\s+|nhung\s+)?(?:data|du\s+lieu|so\s+lieu|thong\s+tin|info)\s*(?:thi\s+sao|nua|nhi|sao)?\s*\??\s*$'
  - '^\s*(?:what|how)\s+about\s+(?:the\s+)?(?:data|info(?:rmation)?|numbers)\s*\??\s*$'
  - '^\s*(?:그럼\s*)?(?:데이터|자료|정보)\s*(?:는요|은요|는|은)?\s*\??\s*$'
# 1B-G2 (S2): the whole question only asks the last answer again in another language; with a table on screen
# it is about_result, never chat (accent-stripped, lower case, whole sentence)
reply_in_language:
  - '^\s*(?:ban\s+|hay\s+)?(?:tra\s+loi|viet|noi|dich|trinh\s+bay)(?:\s+lai)?\s+(?:bang|sang|qua)\s+tieng\s+(?:anh|han|viet)(?:\s+(?:di|giup|nhe|nha|duoc\s+khong|voi))*\s*[?.!]*\s*$'
  - '^\s*(?:please\s+|can\s+you\s+)?(?:answer|reply|respond|translate(?:\s+(?:it|that))?|say\s+(?:it|that))(?:\s+again)?\s+in\s+(?:english|korean|vietnamese)(?:\s+please)?\s*[?.!]*\s*$'
  - '^\s*(?:영어|한국어|베트남어)로\s*(?:답해|대답해|말해|번역해)\s*(?:줘|주세요|요)?\s*[?.!]*\s*$'
ambiguous_phrases:
  - key: purchase_order
    tools: [nhap_kho, hang_dang_ve]
    match:
      - '\bpurchase\s+orders?\b'
      - '\bpo\s+mua\b'
      - '\bdon\s+(?:dat\s+)?(?:hang\s+)?mua(?:\s+hang)?\b'
      - '발주'
    pins:
      nhap_kho: ['\bnhap\b', '\breceipts?\b', '\breceived\b', '입고(?!\s*예정)']
      hang_dang_ve: ['\bdang\s+ve\b', '\btren\s+duong\b', '\bchua\s+ve\b', '\bqua\s+han\b', '\beta\b',
                     '\bincoming\b', '\bin\s+transit\b', '\boverdue\b', '입고\s*예정', '도착\s*예정']
    excluded: ['\blam\s+(?:sao|the\s+nao)\b', '\bcach\b', '\bhuong\s+dan\b', '\bdang\s+ky\b', '\bhow\s+(?:do|to|can)\b',
               '\bregister\b', '어떻게', '방법']
khung:
  chon:
    # KHOAN-B10-TANG1 (BAI 56 I1): short English description of every
    # tool-selection schema field, keyed by dotted field path. The select
    # schema reads its descriptions from this one source only; no
    # description is typed in code.
    mo_ta:
      loai_cau: "One sentence kind for this turn."
      tool: "The one tool whose contract describes the object asked about."
      args: "Tool arguments from the message; never a date."
      missing: "What the message leaves unidentified."
      phep_tinh: "A calculation, only when the user asks for one."
      khung: "The understood frame: spans, scope, display and time."
      "khung.thoi_gian": "Time grammar: one kind with its listed fields only."
      "khung.sap_xep": "Sort direction, only when the user asks to sort."
      "khung.hien_thi.an_cot": "Columns to hide, only when the user asks for them."
      "khung.doi_tuong.nguyen_van": "Object span copied exactly as typed."
  phieu:
    cong_cu_them: [so_man_hinh]
    doi_tuong_loai_them: [man_hinh]
    pham_vi_them: [huong_truy_vet, cung_lo]
    pham_vi_them_gia_tri:
      huong_truy_vet: [xuoi, nguoc]
      cung_lo: [co]
    y_dinh: [theo_doi, so_sanh, tim_nguyen_nhan, bao_cao, kiem_tra_ke_hoach, khac]
    tham_chieu: [khong, cau_truoc, ket_qua_tren_man]
    thieu: [chu_de, doi_tuong, nha_may]
    # KHOAN-B10-TANG1 (BAI 56 I1): header line of the generated ticket
    # format description (ticket_schema.describe_ticket_format); the
    # text lives here with the other ticket descriptions, not in code.
    dinh_dang: "Ticket: every field is required; empty means \"\" or []."
    # MUSE-B16 (KHOAN-B16-V1): short English description of every ticket
    # field, keyed by dotted field path. The ticket schema reads its
    # descriptions from this one source only; no description is typed in code.
    mo_ta:
      loai_cau: "Kind of this turn."
      cong_cu: "Tool for the object asked about."
      chi_so: "Metrics the question asks for."
      y_dinh: "Intended use of the figures."
      nha_may: "Factory scope: one or all joined by '+'"
      nha_may_nguyen_van: "Factory span, exactly as typed."
      thoi_gian: "Period of the question."
      doi_tuong: "Objects the question asks about."
      pham_vi: "Scope values stated in the message."
      chia_theo: "Split dimensions, only when asked."
      sap_xep: "Sort order, only when asked."
      phep_tinh: "Calculation, only when asked for."
      hien_thi: "Display settings, only when asked for."
      tham_chieu: "Earlier turn this message continues."
      thieu: "What the message leaves unidentified."
      nguong: "Alert threshold the user sets."
      chua_hieu: "Unmapped spans, with exact words."
      "thoi_gian.kieu": "Time kind from the time grammar; present tense and a missing period follow R3.8."
      "thoi_gian.nguyen_van": "Period phrase, exactly as typed."
      "thoi_gian.don_vi": "Unit of a counted span."
      "thoi_gian.vi_tri": "Period position relative to now."
      "thoi_gian.ngay_tuan": "Weekday inside the week (thu2..thu7, chu_nhat); only with don_vi tuan."
      "thoi_gian.so_nguyen_van": "Count number, as typed."
      "thoi_gian.ngay_nguyen_van": "Day span, as typed."
      "thoi_gian.thang_nguyen_van": "Month span, as typed."
      "thoi_gian.nam_nguyen_van": "Year span, as typed."
      "thoi_gian.bat_dau": "Start of an intraday period: current_shift is the start of the shift running now, dau_ca the start of today's first shift."
      "thoi_gian.ket_thuc": "End of an intraday period."
      "thoi_gian.gio_bat_dau_nguyen_van": "Start-hour span, as typed, with the day-part word next to the hour (sáng, chiều, tối, morning, afternoon, evening, 오전, 오후): code reads that word as AM or PM, so '7h tối' is copied whole, never as '7h'; no from/until word. If the day-part word appears only once in the range, at the start or at the end, copy it onto the other span too."
      "thoi_gian.gio_ket_thuc_nguyen_van": "End-hour span, as typed, with its day-part word, as for the start hour. If the day-part word appears only once in the range, at the start or at the end, copy it onto the other span too."
      "thoi_gian.ca_nguyen_van": "Shift span, as typed."
      "thoi_gian.tu_nguyen_van": "Range start span, as typed."
      "thoi_gian.den_nguyen_van": "Range end span, as typed."
      "doi_tuong.loai": "Kind of the object."
      "doi_tuong.nguyen_van": "Object span, exactly as typed."
      "pham_vi.khoa": "Scope key."
      "pham_vi.gia_tri": "Scope value."
      "pham_vi.nguyen_van": "Scope span, exactly as typed."
      "sap_xep.chieu": "Sort direction."
      "sap_xep.so_luong_nguyen_van": "Top-N count span, as typed."
      "phep_tinh.loai": "Calculation kind."
      "phep_tinh.muc_tieu_nguyen_van": "Target number span, as typed."
      "hien_thi.ten_ma": "Whether to show names or codes."
      "hien_thi.bieu_do": "Chart type, when asked for a chart. Use default if no type is named; code picks it."
      "hien_thi.an_cot": "Columns to hide, only when asked."
      "nguong.che_do": "Threshold mode."
      "nguong.nguyen_van": "Threshold spans, as typed."
      "chua_hieu.nguyen_van": "Unmapped span, exactly as typed."
      "chua_hieu.loai": "Kind of the unmapped span."

  doi_tuong_loai: {may: equipment_id, tram: work_station, cong_doan: process, line: line, model: model, ncc: partner, vat_tu: material,
                   nhan: null, lo: null, serial: null, cua_toi: null,
                   # MUSE-43-G1-V2: node-resolver mapping (4.3 section 7), aligned with 42-NO
                   ca: shift_info, kho: stock, bin: bin, khu: zone, nhom_may: equipment_group, loai_may: equipment_code,
                   # MUSE-51-G2: organisation levels (design 5.1 section 3.3); values are the B ten_loai node types
                   xuong: plant, to: team, nhom: group, bo_phan: part}
  # GS E118 (KHOAN-B12-VET-V5): determiner / count words per language. A frame object phrase made
  # only of these words plus a type name (mo_hinh_mien ten_loai via doi_tuong_loai above) names no
  # specific object, so a follow-up turn fills it from the session data topic (hieu_cau).
  object_reference_words: {vi: [này, đó, kia, ấy, một], en: [this, that, the, one], ko: [이, 그, 저, 한]}
  # MUSE-43-FIX-L2 item 2: shared answer sentences (vi, en, ko) whose text lives in this common
  # source; khung_tra_loi loads them from here instead of holding literals (BAI 59 ratchet).
  cau_chung:
    kg_not_in_catalog: {vi: "Phần tử này chưa có trong danh mục tới tối qua.", en: "This item was not in the catalogue as of last night.", ko: "이 항목은 어젯밤 기준으로 목록에 없었습니다."}
    kg_catalog_not_found: {vi: "Không thấy %(typed)s trong danh mục MES của nhà máy.", en: "Could not find %(typed)s in the factory MES catalogue.", ko: "공장 MES 목록에서 %(typed)s을(를) 찾을 수 없습니다."}
    kg_catalog_unchecked: {vi: "Sun chưa kiểm tra được %(typed)s trong danh mục MES.", en: "Sun has not been able to check %(typed)s in the MES catalogue.", ko: "Sun이 아직 MES 목록에서 %(typed)s을(를) 확인하지 못했습니다."}
    unchecked_filter_no_data: {vi: "Không có dữ liệu cho %(typed)s trong kỳ %(period)s.", en: "There is no data for %(typed)s in the period %(period)s.", ko: "%(period)s 기간에 %(typed)s에 대한 데이터가 없습니다."}
    unchecked_filter_unverified: {vi: "Sun chưa kiểm được bộ lọc %(typed)s trên MES nên không đưa số.", en: "Sun could not verify the %(typed)s filter on MES, so no figure is given.", ko: "Sun이 MES에서 %(typed)s 필터를 확인하지 못해 수치를 제공하지 않습니다."}
    unchecked_filter_direct_note: {vi: "%(typed)s chưa có trong danh mục Sun kiểm được; số lọc trực tiếp theo MES.", en: "%(typed)s is not in a catalogue Sun can check; the figures are filtered directly on MES.", ko: "%(typed)s은(는) Sun이 확인할 수 있는 목록에 없습니다. 수치는 MES에서 직접 필터링한 것입니다."}
    # E50: near-name suggestion and multi-match choice for the shared KG resolver (kg_station_resolver).
    kg_station_suggest: {vi: "Không có trạm %(typed)s. Có phải bạn muốn: %(suggestion)s?", en: "There is no station %(typed)s. Did you mean: %(suggestion)s?", ko: "%(typed)s 스테이션이 없습니다. 혹시 %(suggestion)s을(를) 말씀하시는 건가요?"}
    kg_ask_choose: {vi: "%(typed)s khớp nhiều trạm/máy. Bạn chọn một trong các tên sau: %(options)s", en: "%(typed)s matches several stations/machines. Please pick one: %(options)s", ko: "%(typed)s이(가) 여러 스테이션/설비와 일치합니다. 다음 중 하나를 선택해 주세요: %(options)s"}
    # KHOAN-DANH-MUC: catalogue answers (danh_muc_service) and grouped scan counts (dem_serial_service).
    dm_station_line: {vi: "Trạm %(station)s thuộc line %(line)s.", en: "Station %(station)s belongs to line %(line)s.", ko: "%(station)s 스테이션은 %(line)s 라인에 속합니다."}
    dm_station_line_grouped: {vi: "Các trạm %(stations)s cùng thuộc line %(line)s.", en: "Stations %(stations)s all belong to line %(line)s.", ko: "%(stations)s 스테이션은 모두 %(line)s 라인에 속합니다."}
    dm_line_stations: {vi: "Line %(line)s có %(n)d trạm: %(stations)s.", en: "Line %(line)s has %(n)d stations: %(stations)s.", ko: "%(line)s 라인에는 %(n)d개의 스테이션이 있습니다: %(stations)s."}
    dm_line_empty: {vi: "Line %(line)s chưa có trạm nào trong danh mục.", en: "Line %(line)s has no stations in the catalogue yet.", ko: "%(line)s 라인에는 아직 목록에 스테이션이 없습니다."}
    dm_machine_station: {vi: "Máy %(machine)s đặt ở trạm %(station)s (line %(line)s).", en: "Machine %(machine)s is placed at station %(station)s (line %(line)s).", ko: "%(machine)s 설비는 %(station)s 스테이션(%(line)s 라인)에 있습니다."}
    dm_machine_station_noline: {vi: "Máy %(machine)s đặt ở trạm %(station)s.", en: "Machine %(machine)s is placed at station %(station)s.", ko: "%(machine)s 설비는 %(station)s 스테이션에 있습니다."}
    dm_process_stations: {vi: "Công đoạn %(process)s có %(n)d trạm: %(stations)s.", en: "Process %(process)s has %(n)d stations: %(stations)s.", ko: "%(process)s 공정에는 %(n)d개의 스테이션이 있습니다: %(stations)s."}
    dm_factory_lines: {vi: "Nhà máy %(factory)s có %(n)d line: %(lines)s.", en: "Factory %(factory)s has %(n)d lines: %(lines)s.", ko: "%(factory)s 공장에는 %(n)d개의 라인이 있습니다: %(lines)s."}
    dm_no_lines: {vi: "Nhà máy %(factory)s chưa có line nào trong danh mục.", en: "Factory %(factory)s has no lines in the catalogue yet.", ko: "%(factory)s 공장에는 아직 목록에 라인이 없습니다."}
    dm_warehouse_unavailable: {vi: "Kho dữ liệu hiện không truy cập được nên tôi chưa tra được danh mục. Bạn thử lại sau giúp tôi.", en: "The data warehouse is currently unavailable, so I could not look up the catalogue yet. Please try again later.", ko: "데이터 웨어하우스에 현재 액세스할 수 없어 목록을 조회하지 못했습니다. 나중에 다시 시도해 주세요."}
    dm_missing_factory: {vi: "Bạn cho mình biết nhà máy (TMS/DJVN) nhé.", en: "Please tell me the factory (TMS/DJVN).", ko: "공장(TMS/DJVN)을 알려 주세요."}
    dm_station_noline: {vi: "Trạm %(station)s chưa gắn với line nào trong danh mục.", en: "Station %(station)s is not attached to any line in the catalogue yet.", ko: "%(station)s 스테이션은 아직 목록의 어떤 라인에도 속해 있지 않습니다."}
    dm_machine_nostation: {vi: "Máy %(machine)s chưa gắn với trạm nào trong danh mục.", en: "Machine %(machine)s is not attached to any station in the catalogue yet.", ko: "%(machine)s 설비는 아직 목록의 어떤 스테이션에도 속해 있지 않습니다."}
    dm_process_empty: {vi: "Công đoạn %(process)s chưa có trạm nào trong danh mục.", en: "Process %(process)s has no stations in the catalogue yet.", ko: "%(process)s 공정에는 아직 목록에 스테이션이 없습니다."}
    scope_ca_chua_loc: {vi: "Chưa lọc được theo ca cho số này: số trên bảng là số cả kỳ, không phải số của riêng ca đó.", en: "Could not filter this figure by shift: the table shows the whole-period figure, not that shift's figure.", ko: "이 수치를 교대별로 필터링하지 못했습니다: 표의 수치는 해당 교대의 수치가 아니라 전체 기간의 수치입니다."}
    # HF-B1: MES rejected the asker's own token (401/601, expired or invalid) -> whole turn stopped, no numbers
    token_het_han: {vi: "MES từ chối token của bạn (hết hạn hoặc không hợp lệ) nên Sun dừng, không trả số liệu. Bạn đăng nhập lại MES rồi hỏi lại.", en: "The MES rejected your token (expired or invalid), so Sun stopped and returned no figures. Please sign in to the MES again and retry.", ko: "MES가 회원님의 토큰을 거부했습니다(만료되었거나 유효하지 않음). Sun은 중단했으며 수치를 반환하지 않았습니다. MES에 다시 로그인한 후 다시 질문해 주세요."}
    # 7.2 slice C: the per-question MES call limit (3) was reached -> the screen read stopped
    screen_call_limit: {vi: "Sun đã dừng đọc thêm dữ liệu vì câu hỏi này đã dùng hết giới hạn 3 lượt gọi MES; phần chưa đọc được không được bỏ qua lặng lẽ — bạn hỏi tiếp phần còn lại trong câu mới giúp Sun.", en: "Sun stopped reading more data because this question already used its limit of 3 MES calls; the unread part was not silently skipped — please ask for the rest in a new question.", ko: "이 질문은 MES 호출 한도인 3회를 이미 사용했기 때문에 Sun은 데이터 읽기를 중단했습니다. 읽지 못한 부분을 조용히 건너뛰지 않았으니, 나머지는 새 질문으로 물어봐 주세요."}
    # KHOAN-411C (7.3): MES screen answers (layer C) — all screen sentences live here (BAI 59 ratchet: no new Hangul literals in khung_tra_loi.py).
    screen_no_permission: {vi: "Bạn không có quyền xem màn hình %(screen)s.", en: "You do not have permission to view the %(screen)s screen.", ko: "%(screen)s 화면을 볼 권한이 없습니다."}
    screen_role_unknown: {vi: "Sun chưa xác minh được quyền xem màn hình của bạn nên chưa đọc dữ liệu. Bạn đăng nhập lại MES rồi hỏi lại.", en: "Sun could not verify your screen-viewing permission, so no data was read. Please sign in to the MES again and retry.", ko: "화면 조회 권한을 확인할 수 없어 데이터를 읽지 않았습니다. MES에 다시 로그인한 후 다시 질문해 주세요."}
    screen_unknown: {vi: "Sun chưa tìm thấy màn hình %(screen)s. Bạn hỏi một trong các màn hình sau giúp Sun nhé: %(screens)s.", en: "Sun could not find the screen %(screen)s. Please ask about one of these screens: %(screens)s.", ko: "%(screen)s 화면을 찾지 못했습니다. 다음 화면 중 하나로 질문해 주세요: %(screens)s."}
    screen_ambiguous: {vi: "Có nhiều màn hình khớp với %(screen)s. Bạn chọn một màn hình giúp Sun nhé: %(screens)s.", en: "Several screens match %(screen)s. Please pick one: %(screens)s.", ko: "%(screen)s에 해당하는 화면이 여러 개 있습니다. 하나를 선택해 주세요: %(screens)s."}
    screen_missing_period: {vi: "Để đọc màn hình %(screen)s, Sun cần biết kỳ. Bạn cho Sun biết từ ngày nào đến ngày nào nhé — ví dụ %(example)s.", en: "To read the %(screen)s screen, Sun needs the period. Please tell Sun the start and end dates — for example %(example)s.", ko: "%(screen)s 화면을 읽으려면 기간이 필요합니다. 시작일과 종료일을 알려 주세요 — 예: %(example)s."}
    screen_missing_month: {vi: "Để đọc màn hình %(screen)s, Sun cần biết tháng. Bạn cho Sun biết tháng nào nhé — ví dụ %(example)s.", en: "To read the %(screen)s screen, Sun needs the month. Please tell Sun which month — for example %(example)s.", ko: "%(screen)s 화면을 읽으려면 월이 필요합니다. 어느 월인지 알려 주세요 — 예: %(example)s."}
    screen_pick_api: {vi: "Màn hình %(screen)s có nhiều đường dữ liệu nên Sun chưa biết chọn đường nào. Bạn nói rõ thêm giúp Sun nhé.", en: "The %(screen)s screen has several data paths, and Sun could not tell which one to use. Please add more detail.", ko: "%(screen)s 화면에는 데이터 경로가 여러 개 있어 Sun이 어느 것을 사용할지 알 수 없습니다. 자세한 내용을 추가해 주세요."}
    screen_blocked_masked: {vi: "Màn hình %(screen)s chưa đọc được vì đường dữ liệu của nó đang bị ẩn trên MES nên Sun chưa lấy số liệu.", en: "The %(screen)s screen cannot be read yet because its data path is hidden in MES, so Sun fetched no figures.", ko: "%(screen)s 화면은 MES에서 데이터 경로가 숨김 처리되어 있어 아직 읽을 수 없어 수치를 조회하지 않았습니다."}
    screen_blocked_period: {vi: "Kỳ bạn hỏi không dùng được cho màn hình %(screen)s (%(detail)s) nên Sun chưa lấy số liệu.", en: "The period you asked about cannot be used for the %(screen)s screen (%(detail)s), so Sun fetched no figures.", ko: "요청하신 기간은 %(screen)s 화면에 사용할 수 없어(%(detail)s) 수치를 조회하지 않았습니다."}
    screen_blocked_filter: {vi: "Bộ lọc %(detail)s không dùng được cho màn hình %(screen)s nên Sun chưa lấy số liệu.", en: "The filter %(detail)s cannot be used for the %(screen)s screen, so Sun fetched no figures.", ko: "%(detail)s 필터는 %(screen)s 화면에 사용할 수 없어 수치를 조회하지 않았습니다."}
    screen_blocked_other: {vi: "Màn hình %(screen)s hiện chưa đọc được (%(detail)s) nên Sun chưa lấy số liệu.", en: "The %(screen)s screen cannot be read right now (%(detail)s), so Sun fetched no figures.", ko: "%(screen)s 화면을 현재 읽을 수 없어(%(detail)s) 수치를 조회하지 않았습니다."}
    screen_source: {vi: "Nguồn: màn hình %(name)s (%(code)s), đường dẫn %(path)s, tham số đã gửi: %(params)s, kỳ %(period)s (giờ Việt Nam).", en: "Source: %(name)s screen (%(code)s), path %(path)s, parameters sent: %(params)s, period %(period)s (Vietnam time).", ko: "출처: %(name)s 화면(%(code)s), 경로 %(path)s, 전송한 매개변수: %(params)s, 기간 %(period)s(베트남 시간)."}
    screen_source_no_period: {vi: "Nguồn: màn hình %(name)s (%(code)s), đường dẫn %(path)s, tham số đã gửi: %(params)s.", en: "Source: %(name)s screen (%(code)s), path %(path)s, parameters sent: %(params)s.", ko: "출처: %(name)s 화면(%(code)s), 경로 %(path)s, 전송한 매개변수: %(params)s."}
    screen_why: {vi: "Các số trên lấy từ các trường %(fields)s của màn hình %(screen)s với tham số %(params)s.", en: "The figures above come from the %(fields)s fields of the %(screen)s screen with parameters %(params)s.", ko: "위 수치는 %(screen)s 화면의 %(fields)s 필드에서 가져온 것으로, 매개변수는 %(params)s입니다."}
    # KHOAN-410A (4.10a): how-to question with no knowledge source yet -> one fixed sentence, never an LLM guess.
    chua_co_tri_thuc: {vi: "Nội dung này đang được cập nhật, Sun sẽ trả lời bạn sau.", en: "This content is being updated. Sun will answer you later.", ko: "이 내용은 현재 업데이트 중입니다. Sun이 나중에 답변해 드리겠습니다."}
    # KHOAN-GAN-NHAT (GS E249): the nearest day WITH DATA (searched back at most 90 days),
    # and the empty case. %(ngay)s = ISO date of that day.
    nearest_day_with_data: {vi: "Ngày gần nhất có dữ liệu: %(day)s.", en: "Nearest day with data: %(day)s.", ko: "데이터가 있는 가장 최근 날짜: %(day)s."}
    no_matching_data_in_90_days: {vi: "Không có dữ liệu khớp trong 90 ngày gần nhất.", en: "No matching data in the last 90 days.", ko: "최근 90일 동안 일치하는 데이터가 없습니다."}
    # KHOAN-GAN-NHAT-V4 (GS E266): latest trong ky ghi ro ma trong ky rong. %(ky)s = ten ky theo nhan_ky.
    no_matching_data_in_period: {vi: "Không có dữ liệu khớp trong %(ky)s.", en: "No matching data in %(ky)s.", ko: "%(ky)s 안에 일치하는 데이터가 없습니다."}
    # B105: unsupported sentence for a plan with no route (app/planner/unsupported_reason.py
    # only reads the mismatch recorded by QueryBuilder.diagnose). %(name)s = metric label,
    # %(dimensions)s = dimension labels, %(available)s = viewable breakdowns, %(examples)s =
    # suggested metrics. Unknown reason -> do not use these sentences, use the generic one.
    unsupported_dimension: {vi: "Sun chưa hỗ trợ xem %(name)s theo %(dimensions)s nên chưa lấy dữ liệu.", en: "Sun does not support %(name)s by %(dimensions)s yet, so no data was fetched.", ko: "Sun은 아직 %(name)s을(를) %(dimensions)s 기준으로 보는 기능을 지원하지 않아 데이터를 조회하지 않았습니다."}
    unsupported_metric: {vi: "Sun chưa hỗ trợ chỉ tiêu bạn hỏi cho %(name)s nên chưa lấy dữ liệu.", en: "Sun does not support the requested figure for %(name)s yet, so no data was fetched.", ko: "Sun은 아직 %(name)s에 대해 요청하신 지표를 지원하지 않아 데이터를 조회하지 않았습니다."}
    unsupported_action: {vi: "Sun chưa hỗ trợ yêu cầu này cho %(name)s nên chưa lấy dữ liệu.", en: "Sun does not support this request for %(name)s yet, so no data was fetched.", ko: "Sun은 아직 %(name)s에 대한 이 요청을 지원하지 않아 데이터를 조회하지 않았습니다."}
    unsupported_available: {vi: " %(capitalized_name)s hiện xem được theo: %(available)s.", en: " Available breakdowns for %(name)s: %(available)s.", ko: " %(name)s은(는) 현재 다음 기준으로 볼 수 있습니다: %(available)s."}
    unsupported_missing_metric: {vi: "Mình chưa rõ bạn muốn xem chỉ số nào nên chưa lấy dữ liệu. Bạn nói rõ giúp mình chỉ số cần xem — ví dụ %(examples)s — kèm cách nhóm nếu cần (theo line, theo model…).", en: "I could not tell which metric you want, so no data was fetched. Please name the metric — for example %(examples)s — and the breakdown if needed (by line, by model…).", ko: "어떤 지표를 보실지 알 수 없어 데이터를 조회하지 않았습니다. 보실 지표를 알려 주세요 — 예: %(examples)s — 필요하면 라인별, 모델별 같은 기준도 함께 알려 주세요."}
    # B105: generic phrases used when a label is missing (never show a technical key).
    unsupported_metric_generic: {vi: "dữ liệu này", en: "this data", ko: "이 데이터"}
    unsupported_dimension_generic: {vi: "cách nhóm này", en: "this breakdown", ko: "이 기준"}
    rerun_previous: {vi: "Chạy lại câu trước: %(cau)s", en: "Re-running the previous question: %(cau)s", ko: "이전 질문을 다시 실행합니다: %(cau)s"}
    rerun_clarify_prefix: {vi: "Câu trước: %(cau)s —", en: "Previous question: %(cau)s —", ko: "이전 질문: %(cau)s —"}
  # MUSE-43-G3: filter key per node type for the new path in app._kiem_ma_go (node_filters.to_filters).
  # A non-null value must be a filter key the layers below already accept; null means the new path
  # does not handle that type and the whole sentence falls back to the old path. Knowledge-graph
  # spellings of a type share the key of the level spelling (see mo_hinh_mien kg.ten_loai_kg).
  loc_theo_cap: {line: lineCode, equipment_id: equipmentCode, equipment: equipmentCode,
                 equipment_group: null, equipment_code: equipmentCode, equipment_class: equipmentCode,
                 process: processCode, work_station: null, model: modelCode,
                 material: materialCode, material_master: materialCode, material_group: null,
                 partner: partnerCode, stock: null, zone: null, bin: null,
                 shift_info: null, work_form: null, part: null, factory: null,
                 # MUSE-51-G2: plant/team/group are null because no MES filter key exists for them
                 # (grep of tools.yaml and mes_catalog.yaml found no plantCode/teamCode/groupCode)
                 plant: null, team: null, group: null}
  doi_tuong_toan_so: {loai: [nhan, lo, serial], so_toi_thieu: 5}
  tham_chieu_toi: [tôi, mình, tớ, em, my, mine, "내", "제", "저의", "우리"]
  # BAI 40 SUA 2: cau khong dau — ban bo dau ("minh", "toi") ngay sau cac tu nay la ten / moc ("anh minh", "ca toi")
  tham_chieu_toi_khong_truoc: [anh, chi, ong, ba, chu, co, bac, ban, thay, di, ca, tuan, thang, ngay, nam, lan, dot,
                               buoi, sang, chieu, toi]
  # BAI 40 SUA 4 bo sung (S1 00:00 22/10): tro tu tieng Han viet dinh sau cum 2 am tiet ("어제는", "오늘은",
  # "어제부터는") — duoi eojeol gom toan cac tu nay (ghep duoc) thi cum van la ranh tu. Chi tro tu, khong hau to tu.
  # BAI59-dong: moc thoi gian (nguyen token) tang thoi gian chua giai thanh khoang ngay; chi dung de nhan "day la
  # moc, khong phai danh tu chu de" (time_expressions.la_moc_thoi_gian_tron). Ratchet chi cho phep Han o file nay.
  moc_thoi_gian_them: [금주, 금월, 금일, 분기, 매주, 매달, 주말, 전년, 전달, 담달, 월초, 월말, 주초, 연말, 올, 한해]
  tro_tu_han: [은, 는, 이, 가, 을, 를, 의, 에, 에서, 에게, 한테, 께, 도, 만, 로, 으로, 와, 과, 랑, 이랑, 하고, 부터,
               까지, 보다, 처럼, 마다, 밖에, 조차, 마저, 뿐, 이나, 나, 요]
  # B110-V3: tu loai tieng Han cho scope_filters._cap_scope / nhieu_line (chuyen tu code B110-V2
  # sang cau hinh theo luat BAI59; ratchet mien file nay). Them tu loai moi o day, khong them literal o code.
  tu_loai_han: {lineCode: [라인], processCode: [공정], nha_may: [공장]}
  # 4.5 LEAD-45 v4 (BAI 59 ratchet): shift-name keywords for the 4.5 shift gate, one shared
  # vocabulary source for app.py (selector) and planner/shift_frame.py (rule H69). plain lists
  # are matched against diacritic-stripped lowercase text; raw lists against the original text.
  # Add new shift words HERE, never as literals in code.
  tu_khoa_ca:
    dem_plain: [ca dem, night, graveyard, ca toi, evening shift]
    dem_raw: [야간]
    ngay_plain: [ca ngay, day shift, ca sang, ca chieu, morning shift, afternoon shift]
    ngay_raw: [주간조, 오전조, 오후조]
    sang_plain: [sang, morning]
    sang_raw: [아침]
    qua_khu_plain: [hom qua, yesterday]
    qua_khu_raw: [어제]
  # B102c1-dong: tu CHUC NANG cat ung vien "ten la" sau tu loai (line/model...). Chi liet ke tu KHONG co nguon
  # khac: gioi tu moc o time_expressions.yaml (gioi_tu_moc), tu dem/hoi _DUOI_DEM/_DAU_DEM, don vi/chi so
  # cua registry (parse_group_by/parse_metrics) va cum thoi gian (hieu_thoi_gian) da duoc dung truoc. Them
  # tu moi o DAY, khong them danh sach trong code. Khong dau, chu thuong (so khop sau _fold).
  tu_ngung_ten:
    vi: [chinh, tot, kem, tren, khac, rieng, tat, moi, tung, code, thi, con, dang, bi, hoac, phai, ve]
    en: [with, per, all]
  loai_cau_them: [khai_bao, lenh_nguong]
  lenh_nguong:
    che_do: [ke_lai, ra_lenh]
    so_sanh: [dưới, duoi, trên, tren, vượt, vuot, quá, qua, thấp hơn, thap hon, cao hơn, cao hon, nhỏ hơn, nho hon,
              lớn hơn, lon hon, ít hơn, it hon, nhiều hơn, nhieu hon, below, above, under, over, less than, more than,
              exceeds, "<", ">", "<=", ">=", "미만", "이하", "이상", "초과"]
    # BAI 40 SUA 2: tu dem giua tu so sanh va so ("dưới mức 80%", "below the 80% target")
    tu_dem: [mức, muc, ngưỡng, nguong, the, a, of, là, la]
    # BAI 40 SUA 2: don vi nhan ngay sau so -> bo nguong (khong doi "2k" thanh 2000, khong ra 2)
    # BAI 40 SUA 4 (S1 chot): "tr" / "tr." = triệu
    don_vi_nhan: [k, m, b, nghìn, nghin, ngàn, ngan, triệu, trieu, tr, tr., tỷ, tỉ, ty, ti, trăm, tram, thousand, million,
                  billion, hundred, "백", "천", "만", "억"]
  sap_xep: [tang, giam]
  sap_xep_tu:
    giam: [giảm dần, giam dan, cao nhất, cao nhat, nhiều nhất, nhieu nhat, lớn nhất, lon nhat, lâu nhất, lau nhat, top, highest, most,
           largest, descending, "가장 높은", "높은순", "많은순", "높은 순", "많은 순", "상위"]
    tang: [tăng dần, tang dan, thấp nhất, thap nhat, ít nhất, it nhat, nhỏ nhất, nho nhat, bottom, lowest, least,
           smallest, ascending, "가장 낮은", "낮은순", "적은순", "낮은 순", "적은 순", "하위"]
  # BAI 40 SUA 2: cum yeu (khong tu noi chieu khi cau co cum ro: "top 3 line thấp nhất" la tang) va cum co tu huong
  # nhung khong noi sap xep (bi bo truoc khi so)
  sap_xep_yeu: [top]
  sap_xep_khong: [at least, at most, most recent, không cao nhất, khong cao nhat, không thấp nhất, khong thap nhat,
                  chưa cao nhất, chua cao nhat]
  ca_dau_hieu:
    # BAI 40 SUA 2: bo "교대" — "2교대" / "3교대" la CHE DO 2 / 3 ca, khong phai ca so 2 / 3
    tu_ca: [ca, shift, "조"]
    tu_12h: [12h, 12 h, 12 giờ, 12 gio, 12 tiếng, 12 tieng, 12-hour, 12 hour, 12 hours, "12시간"]
    rieng:
      tang_ca: [tăng ca, tang ca, overtime, "잔업", "특근"]
      # BAI 40 SUA 2: "주간" tron la "hang tuan" (이번 주간 = tuan nay) -> chi nhan "주간조" / "주간 근무"
      ca_ngay: [ca ngày, ca ngay, day shift, "주간조", "주간 근무", "주간근무"]
      ca_dem: [ca đêm, ca dem, night shift, "야간"]
    # BAI 40 SUA 2: cum 12h ngay sau cac tu nay la MOC GIO ("ca 1 đến 12h", "8h-12h"), khong la ca 12 tieng
    moc_gio_truoc: [đến, den, tới, toi, lúc, luc, từ, tu, to, until, at, from, by, "-", "~"]
  pham_vi:
    # phrases: matched on the question when the LLM leaves the key out (hieu_cau._pham_vi); one value only
    loai_nhap:     {cong_cu: [nhap_kho], gia_tri: {mua: PURCHASE, san_xuat: PRODUCTION},
                    phrases: {mua: [mua hàng, hàng mua, nhập mua, purchase, purchasing, "구매", "구입"],
                              san_xuat: [nhập sản xuất, nhập thành phẩm, production receipt, "생산입고"]}}
    loai_doi_tac:  {cong_cu: [xuat_kho], gia_tri: {nha_cung_cap: VENDOR, khach_hang: CUSTOMER, noi_bo: INTERNAL}}
    loai_kiem_tra: {cong_cu: [kiem_tra], gia_tri: {iqc: IQC, pqc: PQC, oqc: OQC}}
    ca:            {cong_cu: [san_luong, loi, oee, dung_may],
                    gia_tri: {ca_1: D001001, ca_2: D001002, ca_3: D001003, ca_1_12h: D001004, ca_2_12h: D001005,
                              tang_ca: D001008, ca_ngay: null, ca_dem: null}}
    dang_chay:     {cong_cu: [lich_san_xuat], gia_tri: {da_bat_dau: actualStartTime},
                    phrases: {da_bat_dau: [đang chạy, dang chay, running, in process, in-process, "진행 중", "진행중"]}}
    nguon_ton:     {cong_cu: [ton_kho], multi_value: true, gia_tri: {tren_line: line-stock-report, ncc: supplier-stock-report,
                                                  nxt: stock-closing-report},
                    phrases: {tren_line: [trên line, tren line, tồn line, ton line, line stock, "라인 재고"],
                              ncc: [nhà cung cấp, nha cung cap, ncc, supplier, "협력사 재고", "공급사 재고"],
                              nxt: [tồn trong kho, ton trong kho, trong kho, warehouse stock, "창고 재고"]}}
    nguon_nhu_cau: {cong_cu: [can_doi_vat_tu, nhu_cau], gia_tri: {giao_hang: shipping},
                    phrases: {giao_hang: [giao hàng, giao hang, giao cho, khách hàng, khach hang, customer, shipping, xuất hàng, xuat hang, "납품 계획", "출하 계획"]}}
  hien_thi: {ten_ma: [ten, ma, ca_hai], bieu_do: [bar, line, pie, default]}
  chi_so_them: [so_serial, so_luot_quet]
  chua_hieu_loai: [ky, doi_tuong, pham_vi, khac, chi_so]
  max_metrics_per_question: 5
  # 3.2 G1: truc ngay theo loai so cho kieu_thoi_gian.doi_moc (H59/H67). truc: "06:00" = ngay SX
  # bat dau 06:00, "lich" = ngay lich. cat_ky_mo: ky dang mo cat tai hom nay, false = lay du ky.
  truc_ngay_loai_so:
    san_xuat: {truc: "06:00", cat_ky_mo: true, nam_thieu: qua_khu_gan_nhat}
    kho: {truc: "lich", cat_ky_mo: true, nam_thieu: qua_khu_gan_nhat}
    mua_hang: {truc: "lich", cat_ky_mo: true, nam_thieu: qua_khu_gan_nhat}
    ke_hoach: {truc: "lich", cat_ky_mo: false, nam_thieu: gan_nhat_hai_phia}
    # H60 (owner 08/11, GS E100): a maintenance schedule names the NEXT occurrence;
    # a named month whose period has fully passed this year resolves to that month next year.
    bao_tri: {truc: "lich", cat_ky_mo: false, nam_thieu: ke_tiep}
  # 3.2-Q1 (chu SP 28/10): thieu nam -> qua_khu_gan_nhat = lan gan nhat KHONG vuot hom_nay (so thuc te);
  # gan_nhat_hai_phia = lan xay ra gan hom_nay nhat xet ca qua khu va tuong lai (ke hoach); hai phia cach deu
  # nhau -> HoiLai(ly_do='nam_mo_ho'). Code doi_moc doc khoa nam_thieu, khong re nhanh theo ten loai so.
  # 3.2-G2: tap kieu thoi gian DONG cho khung.thoi_gian (thiet ke §3). Kieu -> truong rieng -> gia tri cho phep.
  # Moi truong liet ke trong bang nay deu BAT BUOC voi kieu do, TRU nguyen_van_cho_phep: danh sach cac truong
  # *_nguyen_van thuoc kieu do (chep nguyen van tu cau, kiem bang _la_chuoi_con). Truong khong co trong tap
  # truong rieng cua kieu (liet ke + khung con + nguyen_van_cho_phep) thi bo ca thoi_gian (§4.1); code chi doc
  # bang nay, khong ghi cung tap truong theo ten kieu. Khung con cua khoang / tu_moc_den_nay lay tu
  # truong khung_con cua chinh kieu do (khung_con la sieu du lieu, khong phai truong bat buoc cua khung).
  # nguyen_van la truong chung cua moi kieu (§2) nen co
  # mat trong moi danh sach; khong_co mien yeu cau nguyen_van nhu cu.
  # 3.2-R v2: tier-2 HoiLai reason -> khung_tra_loi template key, read by app._hoi_ky.
  # User-understandable reasons have their own question; broken-frame reasons share
  # hoi_ky_khong_ro (shown with the user's phrase). A reason missing here falls back
  # to hoi_ky_khong_ro in code, never to the generic period menu.
  thoi_gian_hoi_lai:
    bat_dau_la: hoi_ky_bat_dau_la
    ca_chua_co_lich: hoi_ky_ca_chua_co_lich
    ca_la: hoi_ky_ca_la
    chua_vao_ca: hoi_ky_chua_vao_ca
    don_vi_la: hoi_ky_khong_ro
    gio_la: hoi_ky_gio_la
    het_ca_la: hoi_ky_het_ca_la
    ket_thuc_la: hoi_ky_ket_thuc_la
    khoang_la: hoi_ky_khoang_la
    khong_ro: hoi_ky_khong_ro
    khung_dao: hoi_ky_khung_dao
    khung_hong: hoi_ky_khong_ro
    khung_la: hoi_ky_khong_ro
    khung_nhieu_ngay: hoi_ky_khung_nhieu_ngay
    kieu_la: hoi_ky_khong_ro
    ky_lich_la: hoi_ky_khong_ro
    loai_so_la: hoi_ky_khong_ro
    moc_la: hoi_ky_khong_ro
    nam_mo_ho: hoi_ky_nam_mo_ho
    ngay_la: hoi_ky_ngay_la
    ngay_ten_la: hoi_ky_ngay_ten_la
    so_la: hoi_ky_khong_ro
    tuong_lai: hoi_ky_tuong_lai
  # 3.2-R v3: tier-2 HoiLai reasons that only mean "tier 1 has no shift
  # calendar". Tier 1 calls doi_moc without lich, so it can never resolve
  # them; tier 4 resolves them from the MES calendar. When such a reason
  # occurs AND the frame alone builds a complete symbolic window, tier 1
  # keeps the window and sets no hoi_lai (see tool_selector). A reason
  # NOT listed here (gio_la, khung_dao, ...) still asks back as in v2.
  schedule_dependent_time_reasons: [het_ca_la]
  thoi_gian_kieu:
    ky_lich:
      don_vi: [ngay, tuan, thang, quy, nam]
      vi_tri: [nay, truoc, truoc_nua, sau, sau_nua]
      ngay_tuan: [thu2, thu3, thu4, thu5, thu6, thu7, chu_nhat]
      nguyen_van_cho_phep: [nguyen_van]
      examples:
        - {text: "sản lượng tuần trước của nhà máy", frame: {kieu: ky_lich, nguyen_van: "tuần trước", don_vi: tuan, vi_tri: truoc}}
        - {text: "output for last week", frame: {kieu: ky_lich, nguyen_van: "last week", don_vi: tuan, vi_tri: truoc}}
        - {text: "지난주 생산 실적", frame: {kieu: ky_lich, nguyen_van: "지난주", don_vi: tuan, vi_tri: truoc}}
        - {text: "sản lượng hôm kia của nhà máy", frame: {kieu: ky_lich, nguyen_van: "hôm kia", don_vi: ngay, vi_tri: truoc_nua}}
        - {text: "output the week before last at the factory", frame: {kieu: ky_lich, nguyen_van: "the week before last", don_vi: tuan, vi_tri: truoc_nua}}
        - {text: "그저께 생산 실적", frame: {kieu: ky_lich, nguyen_van: "그저께", don_vi: ngay, vi_tri: truoc_nua}}
        - {text: "sản lượng theo ca cùng kỳ năm trước", frame: {kieu: ky_lich, nguyen_van: "cùng kỳ năm trước", don_vi: nam, vi_tri: truoc}, contrast: "vi"}
        - {text: "sản lượng thứ năm tuần trước của nhà máy", frame: {kieu: ky_lich, nguyen_van: "thứ năm tuần trước", don_vi: tuan, vi_tri: truoc, ngay_tuan: thu5}, contrast: "vi"}
        - {text: "output for Thursday last week", frame: {kieu: ky_lich, nguyen_van: "Thursday last week", don_vi: tuan, vi_tri: truoc, ngay_tuan: thu5}, contrast: "en"}
        - {text: "지난주 목요일 생산 실적", frame: {kieu: ky_lich, nguyen_van: "지난주 목요일", don_vi: tuan, vi_tri: truoc, ngay_tuan: thu5}, contrast: "ko"}
    ngay_ten:
      # chot: end-of-month marker (optional); the LLM sets cuoi only when the question says the end of month N, and doi_moc reads the closing day for kho only.
      chot: [cuoi]
      nguyen_van_cho_phep: [nguyen_van, ngay_nguyen_van, thang_nguyen_van, nam_nguyen_van]
      examples:
        - {text: "sản lượng ngày 3 tháng 4 của nhà máy", frame: {kieu: ngay_ten, nguyen_van: "ngày 3 tháng 4", ngay_nguyen_van: "ngày 3", thang_nguyen_van: "tháng 4"}}
        - {text: "output on May 5 for the factory", frame: {kieu: ngay_ten, nguyen_van: "on May 5", ngay_nguyen_van: "May 5", thang_nguyen_van: "May"}}
        - {text: "5월 3일 생산 실적", frame: {kieu: ngay_ten, nguyen_van: "5월 3일", ngay_nguyen_van: "3일", thang_nguyen_van: "5월"}}
        - {text: "sản lượng ngày 14/11 của nhà máy", frame: {kieu: ngay_ten, nguyen_van: "ngày 14/11", ngay_nguyen_van: "14/11"}}
        - {text: "lỗi tháng 3 năm 2024 của nhà máy", frame: {kieu: ngay_ten, nguyen_van: "tháng 3 năm 2024", thang_nguyen_van: "tháng 3", nam_nguyen_van: "năm 2024"}}
        - {text: "output on 14/11 for the factory", frame: {kieu: ngay_ten, nguyen_van: "on 14/11", ngay_nguyen_van: "14/11"}}
        - {text: "defects in March 2024 at the factory", frame: {kieu: ngay_ten, nguyen_van: "March 2024", thang_nguyen_van: "March", nam_nguyen_van: "2024"}}
        - {text: "11월 14일 생산량", frame: {kieu: ngay_ten, nguyen_van: "11월 14일", thang_nguyen_van: "11월", ngay_nguyen_van: "14일"}}
        - {text: "3월 불량 건수", frame: {kieu: ngay_ten, nguyen_van: "3월", thang_nguyen_van: "3월"}}
        - {text: "2024년 3월 불량 건수", frame: {kieu: ngay_ten, nguyen_van: "2024년 3월", nam_nguyen_van: "2024년", thang_nguyen_van: "3월"}}
        - {text: "sản lượng tháng 9 của nhà máy", frame: {kieu: ngay_ten, nguyen_van: "tháng 9", thang_nguyen_van: "tháng 9"}, contrast: "vi"}
        - {text: "9월 생산 실적", frame: {kieu: ngay_ten, nguyen_van: "9월", thang_nguyen_van: "9월"}, contrast: "ko"}
        - {text: "vật tư còn lại trong kho vào cuối tháng 3 năm 2025", frame: {kieu: ngay_ten, nguyen_van: "cuối tháng 3 năm 2025", thang_nguyen_van: "tháng 3", nam_nguyen_van: "năm 2025", chot: cuoi}}
        - {text: "remaining materials in stock at the end of March 2025", frame: {kieu: ngay_ten, nguyen_van: "at the end of March 2025", thang_nguyen_van: "March", nam_nguyen_van: "2025", chot: cuoi}}
        - {text: "2025년 3월 말 창고에 남아 있는 자재", frame: {kieu: ngay_ten, nguyen_van: "2025년 3월 말", thang_nguyen_van: "3월", nam_nguyen_van: "2025년", chot: cuoi}}
    trong_ngay:
      bat_dau: [dau_ca, current_shift, dau_ngay_lam_viec, gio]
      ket_thuc: [bay_gio, het_ca, gio]
      ngay: {vi_tri: [nay, truoc]}
      nguyen_van_cho_phep: [nguyen_van, gio_bat_dau_nguyen_van, gio_ket_thuc_nguyen_van]
      examples:
        - {text: "sản lượng từ đầu ca tới nay", frame: {kieu: trong_ngay, nguyen_van: "từ đầu ca tới nay", ngay: {vi_tri: nay}, bat_dau: current_shift, ket_thuc: bay_gio}}
        - {text: "sản lượng từ đầu ca hôm qua tới cuối ca", frame: {kieu: trong_ngay, nguyen_van: "từ đầu ca hôm qua tới cuối ca", ngay: {vi_tri: truoc}, bat_dau: current_shift, ket_thuc: het_ca}}
        - {text: "sản lượng từ 8 giờ sáng tới giờ", frame: {kieu: trong_ngay, nguyen_van: "từ 8 giờ sáng tới giờ", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "8 giờ sáng", ket_thuc: bay_gio}}
        - {text: "output from shift start until now", frame: {kieu: trong_ngay, nguyen_van: "from shift start until now", ngay: {vi_tri: nay}, bat_dau: current_shift, ket_thuc: bay_gio}}
        - {text: "output from shift start yesterday until end of shift", frame: {kieu: trong_ngay, nguyen_van: "from shift start yesterday until end of shift", ngay: {vi_tri: truoc}, bat_dau: current_shift, ket_thuc: het_ca}}
        - {text: "output from 9 in the morning until now", frame: {kieu: trong_ngay, nguyen_van: "from 9 in the morning until now", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "9 in the morning", ket_thuc: bay_gio}}
        - {text: "오늘 교대 시작부터 지금까지 생산량", frame: {kieu: trong_ngay, nguyen_van: "교대 시작부터 지금까지", ngay: {vi_tri: nay}, bat_dau: current_shift, ket_thuc: bay_gio}}
        - {text: "어제 교대 시작부터 교대 끝까지 생산량", frame: {kieu: trong_ngay, nguyen_van: "교대 시작부터 교대 끝까지", ngay: {vi_tri: truoc}, bat_dau: current_shift, ket_thuc: het_ca}}
        - {text: "오전 9시부터 지금까지 생산량", frame: {kieu: trong_ngay, nguyen_van: "9시부터 지금까지", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "오전 9시", ket_thuc: bay_gio}}
        - {text: "sản lượng từ sáng tới giờ của nhà máy", frame: {kieu: trong_ngay, nguyen_van: "từ sáng tới giờ", ngay: {vi_tri: nay}, bat_dau: dau_ca, ket_thuc: bay_gio}}
        - {text: "sản lượng từ 7h sáng tới giờ của nhà máy", frame: {kieu: trong_ngay, nguyen_van: "từ 7h sáng tới giờ", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "7h sáng", ket_thuc: bay_gio}}
        - {text: "output since this morning at the factory", frame: {kieu: trong_ngay, nguyen_van: "since this morning", ngay: {vi_tri: nay}, bat_dau: dau_ca, ket_thuc: bay_gio}}
        - {text: "output from 7 in the morning until now", frame: {kieu: trong_ngay, nguyen_van: "from 7 in the morning until now", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "7 in the morning", ket_thuc: bay_gio}}
        - {text: "오늘 아침부터 지금까지 생산량", frame: {kieu: trong_ngay, nguyen_van: "아침부터 지금까지", ngay: {vi_tri: nay}, bat_dau: dau_ca, ket_thuc: bay_gio}}
        - {text: "오전 7시부터 지금까지 생산량", frame: {kieu: trong_ngay, nguyen_van: "7시부터 지금까지", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "오전 7시", ket_thuc: bay_gio}}
        - {text: "san luong tu 2h chieu toi gio", frame: {kieu: trong_ngay, nguyen_van: "tu 2h chieu toi gio", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "2h chieu", ket_thuc: bay_gio}}
        - {text: "output from 8 in the evening until now", frame: {kieu: trong_ngay, nguyen_van: "from 8 in the evening until now", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "8 in the evening", ket_thuc: bay_gio}}
        - {text: "오후 8시부터 지금까지 생산량", frame: {kieu: trong_ngay, nguyen_van: "오후 8시부터 지금까지", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "오후 8시", ket_thuc: bay_gio}}
        - {text: "lỗi hôm nay, 8 tới 10 giờ tối là bao nhiêu", frame: {kieu: trong_ngay, nguyen_van: "8 tới 10 giờ tối", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "8 giờ tối", ket_thuc: gio, gio_ket_thuc_nguyen_van: "10 giờ tối"}, contrast: "vi"}
        - {text: "serial count today, 9 to 11 in the morning", frame: {kieu: trong_ngay, nguyen_van: "9 to 11 in the morning", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "9 in the morning", ket_thuc: gio, gio_ket_thuc_nguyen_van: "11 in the morning"}, contrast: "en"}
        - {text: "오늘 불량 몇 건이야? 저녁 7시부터 9시까지", frame: {kieu: trong_ngay, nguyen_van: "저녁 7시부터 9시까지", ngay: {vi_tri: nay}, bat_dau: gio, gio_bat_dau_nguyen_van: "저녁 7시", ket_thuc: gio, gio_ket_thuc_nguyen_van: "저녁 9시"}, contrast: "ko"}

    ca:
      ngay: {vi_tri: [nay, truoc]}
      nguyen_van_cho_phep: [nguyen_van, ca_nguyen_van]
      examples:
        - {text: "sản lượng ca đêm qua ra sao", frame: {kieu: ca, nguyen_van: "ca đêm qua", ca_nguyen_van: "ca đêm", ngay: {vi_tri: truoc}}}
        - {text: "output for the night shift yesterday", frame: {kieu: ca, nguyen_van: "night shift yesterday", ca_nguyen_van: "night shift", ngay: {vi_tri: truoc}}}
        - {text: "어제 야간 교대 생산량", frame: {kieu: ca, nguyen_van: "어제 야간 교대", ca_nguyen_van: "야간 교대", ngay: {vi_tri: truoc}}}
    gan_day:
      don_vi: [gio, ngay, tuan, thang]
      nguyen_van_cho_phep: [nguyen_van, so_nguyen_van]
      examples:
        - {text: "số liệu 3 ngày vừa qua", frame: {kieu: gan_day, nguyen_van: "3 ngày vừa qua", so_nguyen_van: "3 ngày", don_vi: ngay}}
        - {text: "output in the last 2 days", frame: {kieu: gan_day, nguyen_van: "last 2 days", so_nguyen_van: "2 days", don_vi: ngay}}
        - {text: "최근 3일간의 생산 실적", frame: {kieu: gan_day, nguyen_van: "최근 3일간", so_nguyen_van: "3일간", don_vi: ngay}}
        - {text: "lỗi trong 4 ngày qua của nhà máy", frame: {kieu: gan_day, nguyen_van: "4 ngày qua", so_nguyen_van: "4 ngày", don_vi: ngay}}
        - {text: "defects in the last 3 weeks at the factory", frame: {kieu: gan_day, nguyen_van: "the last 3 weeks", so_nguyen_van: "3 weeks", don_vi: tuan}}
        - {text: "최근 2주간 생산 실적", frame: {kieu: gan_day, nguyen_van: "최근 2주간", so_nguyen_van: "2주간", don_vi: tuan}}
        - {text: "lỗi trong 2 tuần qua của nhà máy", frame: {kieu: gan_day, nguyen_van: "2 tuần qua", so_nguyen_van: "2 tuần", don_vi: tuan}}
        - {text: "sản lượng 9 tháng qua của nhà máy", frame: {kieu: gan_day, nguyen_van: "9 tháng qua", so_nguyen_van: "9 tháng", don_vi: thang}, contrast: "vi"}
        - {text: "최근 9개월 생산 실적", frame: {kieu: gan_day, nguyen_van: "최근 9개월", so_nguyen_van: "9개월", don_vi: thang}, contrast: "ko"}
    tu_moc_den_nay:
      nguyen_van_cho_phep: [nguyen_van]
      khung_con: [ky_lich, ngay_ten]
      examples:
        - {text: "sản lượng từ tháng trước tới nay", frame: {kieu: tu_moc_den_nay, nguyen_van: "từ tháng trước tới nay", moc: {kieu: ky_lich, nguyen_van: "tháng trước", don_vi: thang, vi_tri: truoc}}}
        - {text: "output since last month until now", frame: {kieu: tu_moc_den_nay, nguyen_van: "since last month until now", moc: {kieu: ky_lich, nguyen_van: "last month", don_vi: thang, vi_tri: truoc}}}
        - {text: "지난달부터 지금까지 생산량", frame: {kieu: tu_moc_den_nay, nguyen_van: "지난달부터 지금까지", moc: {kieu: ky_lich, nguyen_van: "지난달", don_vi: thang, vi_tri: truoc}}}
        - {text: "sản lượng từ đầu quý tới giờ của nhà máy", frame: {kieu: tu_moc_den_nay, nguyen_van: "từ đầu quý tới giờ", moc: {kieu: ky_lich, nguyen_van: "đầu quý", don_vi: quy, vi_tri: nay}}}
        - {text: "output since Tuesday at the factory", frame: {kieu: tu_moc_den_nay, nguyen_van: "since Tuesday", moc: {kieu: ky_lich, nguyen_van: "Tuesday", don_vi: tuan, vi_tri: nay}}}
        - {text: "이번 달 초부터 지금까지 출고량", frame: {kieu: tu_moc_den_nay, nguyen_van: "이번 달 초부터 지금까지", moc: {kieu: ky_lich, nguyen_van: "이번 달 초", don_vi: thang, vi_tri: nay}}}
    khoang:
      nguyen_van_cho_phep: [nguyen_van]
      khung_con: [ky_lich, ngay_ten]
      examples:
        - {text: "sản lượng từ tuần trước đến tuần này", frame: {kieu: khoang, nguyen_van: "từ tuần trước đến tuần này", tu: {kieu: ky_lich, nguyen_van: "tuần trước", don_vi: tuan, vi_tri: truoc}, den: {kieu: ky_lich, nguyen_van: "tuần này", don_vi: tuan, vi_tri: nay}}}
        - {text: "output from last week to this week", frame: {kieu: khoang, nguyen_van: "from last week to this week", tu: {kieu: ky_lich, nguyen_van: "last week", don_vi: tuan, vi_tri: truoc}, den: {kieu: ky_lich, nguyen_van: "this week", don_vi: tuan, vi_tri: nay}}}
        - {text: "지난주부터 이번 주까지 생산량", frame: {kieu: khoang, nguyen_van: "지난주부터 이번 주까지", tu: {kieu: ky_lich, nguyen_van: "지난주", don_vi: tuan, vi_tri: truoc}, den: {kieu: ky_lich, nguyen_van: "이번 주", don_vi: tuan, vi_tri: nay}}}
        - {text: "sản lượng từ 3/11 đến 9/11 của nhà máy", frame: {kieu: khoang, nguyen_van: "từ 3/11 đến 9/11", tu: {kieu: ngay_ten, nguyen_van: "3/11", ngay_nguyen_van: "3/11"}, den: {kieu: ngay_ten, nguyen_van: "9/11", ngay_nguyen_van: "9/11"}}}
        - {text: "output from March to May at the factory", frame: {kieu: khoang, nguyen_van: "from March to May", tu: {kieu: ngay_ten, nguyen_van: "March", thang_nguyen_van: "March"}, den: {kieu: ngay_ten, nguyen_van: "May", thang_nguyen_van: "May"}}}
        - {text: "3월부터 5월까지 생산량", frame: {kieu: khoang, nguyen_van: "3월부터 5월까지", tu: {kieu: ngay_ten, nguyen_van: "3월", thang_nguyen_van: "3월"}, den: {kieu: ngay_ten, nguyen_van: "5월", thang_nguyen_van: "5월"}}}
    # KHOAN-GAN-NHAT (GS E249): bare latest with no number = the nearest DAY WITH DATA
    # (search back at most 90 days; the day is picked only after data is fetched). Not a
    # counted span (gan_day needs a number) and not a calendar unit (ky_lich).
    latest_day_with_data:
      nguyen_van_cho_phep: [nguyen_van]
      examples:
        - {text: "lỗi gần nhất của line ARMA nhà máy DJVN", frame: {kieu: latest_day_with_data, nguyen_van: "gần nhất"}}
        - {text: "latest defects on line ARMA at DJVN", frame: {kieu: latest_day_with_data, nguyen_van: "latest"}}
        - {text: "DJVN 공장 ARMA 라인 최근 불량", frame: {kieu: latest_day_with_data, nguyen_van: "최근"}, contrast: "ko"}
    khong_co:
      nguyen_van_cho_phep: [nguyen_van]
      examples:
        - {text: "sản lượng theo ca cùng kỳ", frame: {kieu: khong_co, nguyen_van: "cùng kỳ"}}
        - {text: "output by shift for the same period", frame: {kieu: khong_co, nguyen_van: "the same period"}, contrast: "en"}
        - {text: "교대별 생산량 같은 기간", frame: {kieu: khong_co, nguyen_van: "같은 기간"}, contrast: "ko"}
    khong_ro: {nguyen_van_cho_phep: [nguyen_van]}
  # 3.2-G2v2: entity cua cong cu da chon -> loai_so cho tang 2 doi_moc. Chi cac entity chac chan thuoc
  # mot loai_so moi co mat; entity khong co trong bang -> khong doan, duong bat roi ve duong cu + ghi dem.
  thoi_gian_loai_so:
    production: san_xuat
    defect: san_xuat
    oee: san_xuat
    loss_time: san_xuat
    serial_count: san_xuat
    # H67: inspection lots (OK / NG), inspection reports filed and maintenance done / on time are actual figures too
    inspection: san_xuat
    inspection_report: san_xuat
    maintenance: san_xuat
    goods_receipt: kho
    goods_issue: kho
    inventory: kho
    inbound_delivery: mua_hang
    production_schedule: ke_hoach
    maintenance_schedule: bao_tri

# B105 - reader labels (vi / en / ko) for template entities and group-by
# dimensions, for the unsupported sentence (app/planner/unsupported_reason.py).
# Every entity and every dimension in templates.yaml must have a label here
# (test_b105 checks); a missing label -> the generic phrase, never a technical key.
# Add a label here when adding a template with a new entity or dimension.
# NOTE: this block must stay at the end of the file: it was once inserted in the
# middle of khung.thoi_gian_loai_so and swallowed its last three entries.
labels:
  metric:
    production: {vi: "sản lượng", en: "production output", ko: "생산량"}
    defect: {vi: "lỗi chất lượng", en: "quality defects", ko: "품질 불량"}
    oee: {vi: "OEE", en: "OEE", ko: "OEE"}
    loss_time: {vi: "thời gian dừng máy", en: "machine downtime", ko: "설비 정지 시간"}
    goods_receipt: {vi: "nhập kho", en: "goods receipt", ko: "입고"}
    goods_issue: {vi: "xuất kho", en: "goods issue", ko: "출고"}
    inventory: {vi: "tồn kho", en: "inventory", ko: "재고"}
    inspection: {vi: "kiểm tra chất lượng", en: "quality inspection", ko: "품질 검사"}
    inspection_report: {vi: "biên bản kiểm tra", en: "inspection reports", ko: "검사 보고서"}
    maintenance: {vi: "bảo trì", en: "maintenance", ko: "보전"}
    maintenance_schedule: {vi: "lịch bảo trì", en: "maintenance schedule", ko: "보전 일정"}
    material_coverage: {vi: "cân đối vật tư", en: "material coverage", ko: "자재 수급"}
    material_demand: {vi: "nhu cầu vật tư", en: "material demand", ko: "자재 수요"}
    production_schedule: {vi: "lịch sản xuất", en: "production schedule", ko: "생산 일정"}
    inbound_delivery: {vi: "hàng đang về", en: "inbound deliveries", ko: "입고 예정"}
    root_cause: {vi: "nguyên nhân gốc", en: "root cause", ko: "근본 원인"}
    warehouse_query: {vi: "tra cứu kho", en: "warehouse lookup", ko: "창고 조회"}
  dimension:
    line: {vi: "line", en: "line", ko: "라인"}
    model: {vi: "model", en: "model", ko: "모델"}
    date: {vi: "ngày", en: "day", ko: "일"}
    week: {vi: "tuần", en: "week", ko: "주"}
    month: {vi: "tháng", en: "month", ko: "월"}
    shift: {vi: "ca", en: "shift", ko: "근무조"}
    symptom: {vi: "dạng lỗi", en: "defect type", ko: "불량 유형"}
    processType: {vi: "công đoạn", en: "process", ko: "공정"}
    equipment: {vi: "máy", en: "machine", ko: "설비"}
    prodStatus: {vi: "trạng thái lệnh", en: "order status", ko: "지시 상태"}
  endpoint:
    production_order_search: {vi: "sản lượng / lệnh sản xuất", en: "production orders", ko: "생산량 / 생산 지시"}
    production_result_search: {vi: "kết quả sản xuất", en: "production results", ko: "생산 결과"}
    process_defect_search: {vi: "lỗi chất lượng", en: "quality defects", ko: "품질 불량"}
    production_line_downtime_search: {vi: "thời gian dừng theo line", en: "line downtime", ko: "라인 정지 시간"}
    machine_downtime_search: {vi: "thời gian dừng theo máy", en: "machine downtime", ko: "설비 정지 시간"}
    work_calendar_search: {vi: "lịch làm việc", en: "work calendar", ko: "근무 일정"}
    equipment_search: {vi: "danh mục thiết bị", en: "equipment master", ko: "설비 목록"}
    purchase_goods_receipt_search: {vi: "nhập kho mua hàng", en: "purchase goods receipt", ko: "구매 입고"}
    production_goods_receipt_search: {vi: "nhập kho sản xuất", en: "production goods receipt", ko: "생산 입고"}
    goods_issue_search: {vi: "xuất kho", en: "goods issue", ko: "출고"}
    inspection_search: {vi: "kiểm tra chất lượng", en: "inspection", ko: "품질 검사"}
    maintenance_search: {vi: "bảo trì", en: "maintenance", ko: "보전"}
    warehouse_stock_search: {vi: "tồn kho", en: "warehouse stock", ko: "재고"}
    line_stock_search: {vi: "tồn trên line", en: "line stock", ko: "라인 재고"}
    supplier_stock_search: {vi: "tồn ở nhà cung cấp", en: "supplier stock", ko: "공급사 재고"}
    stock_detail_search: {vi: "chi tiết tồn kho", en: "stock detail", ko: "재고 상세"}
    demand_forecast_search: {vi: "nhu cầu dự báo", en: "demand forecast", ko: "수요 예측"}
    shipping_plan_search: {vi: "kế hoạch giao hàng", en: "shipping plan", ko: "배송 계획"}
    bom_search: {vi: "định mức BOM", en: "BOM", ko: "BOM"}
    inbound_delivery_search: {vi: "hàng đang về", en: "inbound delivery", ko: "입고 예정"}
  special:
    serial_count: {vi: "số serial", en: "serial count", ko: "시리얼 수"}
    trace: {vi: "truy vết", en: "trace", ko: "추적"}
  kind:
    lineCode: {vi: "line", en: "line", ko: "라인"}
    equipmentCode: {vi: "máy", en: "machine", ko: "설비"}
    modelCode: {vi: "model", en: "model", ko: "모델"}
    materialCode: {vi: "vật tư", en: "material", ko: "자재"}
    processCode: {vi: "công đoạn", en: "process", ko: "공정"}
    partnerCode: {vi: "nhà cung cấp", en: "supplier", ko: "공급사"}
