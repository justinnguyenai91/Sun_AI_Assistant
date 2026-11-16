# Screen acceptance cases (KE-HOACH 7.0b, KHOAN-70B-BO-NGHIEM-THU-V1).
# Source: docs/phien/4.6-29-cau-nghiem-thu-man-hinh.md section 3 (29 questions,
# verbatim, never edited) and section 4 (3 appendix cases P1..P3).
# screen_api: the head data API path_template from the 7.1 catalog
# (Backend/app/mes_screens/screen_api_catalog.csv via load_catalog), or
# "masked" when that API still contains a {x} segment; masked_path then
# records the masked template for the BO_QUA reason. No path is hand-written.
# params_from_question: parameters named by the question itself. Material
# codes (#6/#8) are "pick_from_response": chosen at grading time from the
# API response itself (a code whose stock is not 0), never hand-picked.
# expect kinds: number | ask_back | why | no_permission | routing.
cases:
  - id: s70_01
    screen_code: PP01020101
    factory: FAC01
    locale: vi
    question: "Trên màn hình Production Order, TMS có bao nhiêu lệnh sản xuất từ 01/11/2026 đến 07/11/2026?"
    params_from_question: {from: "2026-11-01", to: "2026-11-07"}
    expect: {kind: number}
    screen_api: /api/rest/v1/productionOrder/search
  - id: s70_02
    screen_code: PP01020101
    factory: DJVN1
    locale: vi
    question: "Màn hình Production Order có những lệnh nào?"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: /api/rest/v1/productionOrder/search
  - id: s70_03
    screen_code: PP03010101
    factory: DJVN1
    locale: en
    question: "How many inspection results are on the Inspection Result screen for DJVN in October 2026?"
    params_from_question: {from: "2026-10-01", to: "2026-10-31"}
    expect: {kind: number}
    screen_api: /api/rest/v1/inspection/search
  - id: s70_04
    screen_code: PP03010101
    factory: FAC01
    locale: ko
    question: "Inspection Result 화면에서 검사 결과를 보여줘"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: /api/rest/v1/inspection/search
  - id: s70_05
    screen_code: PP05010101
    factory: FAC01
    locale: vi
    question: "Màn hình Stock Report của TMS hiện có những vật tư nào, tồn bao nhiêu?"
    params_from_question: {}
    expect: {kind: number}
    screen_api: /api/rest/v1/stock-movement/search-adjustment
  - id: s70_06
    screen_code: PP05010101
    factory: DJVN1
    locale: en
    question: "Stock Report screen: what is the stock of material <mã vật tư có thật> at DJVN?"
    params_from_question: {materialCode: pick_from_response}
    expect: {kind: number}
    screen_api: /api/rest/v1/stock-movement/search-adjustment
  - id: s70_07
    screen_code: PP05010501
    factory: DJVN1
    locale: vi
    question: "Trên màn Stock Adjustment, DJVN có những điều chỉnh tồn nào?"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: /api/rest/v1/stock-movement/search-adjustment
  - id: s70_08
    screen_code: PP05010501
    factory: FAC01
    locale: ko
    question: "Stock Adjustment 화면에서 TMS 자재 <mã> 조정 내역은?"
    params_from_question: {materialCode: pick_from_response}
    expect: {kind: number}
    screen_api: /api/rest/v1/stock-movement/search-adjustment
  - id: s70_09
    screen_code: MM01010201
    factory: FAC01
    locale: vi
    question: "Màn hình Purchase Order của TMS tháng 10/2026 có bao nhiêu PO?"
    params_from_question: {from: "2026-10-01", to: "2026-10-31"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_10
    screen_code: MM01010201
    factory: DJVN1
    locale: en
    question: "Show me the Purchase Order screen"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_11
    screen_code: MM01010405
    factory: FAC01
    locale: vi
    question: "Monthly Actual Expense Material tháng 10/2026 của TMS là bao nhiêu?"
    params_from_question: {month: "2026-10"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_12
    screen_code: MM01010405
    factory: DJVN1
    locale: vi
    question: "Màn hình Monthly Actual Expense Material cho mình xem chi phí vật tư"
    params_from_question: {}
    expect: {kind: ask_back, missing: [month]}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_13
    screen_code: PP02010401
    factory: DJVN1
    locale: ko
    question: "G/I Result 화면에서 2026년 11월 1일~7일 DJVN 출고 실적은?"
    params_from_question: {from: "2026-11-01", to: "2026-11-07"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/gi/{x}/search
  - id: s70_14
    screen_code: PP02010401
    factory: FAC01
    locale: vi
    question: "Trên màn G/I Result có bao nhiêu lượt xuất?"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/gi/{x}/search
  - id: s70_15
    screen_code: PP02010301
    factory: FAC01
    locale: en
    question: "How many G/R results are on the G/R Result screen for TMS from Nov 1 to Nov 7, 2026?"
    params_from_question: {from: "2026-11-01", to: "2026-11-07"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/gr/{x}/search
  - id: s70_16
    screen_code: PP02010301
    factory: DJVN1
    locale: ko
    question: "G/R Result 화면 보여줘"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/gr/{x}/search
  - id: s70_17
    screen_code: PP01020103
    factory: DJVN1
    locale: vi
    question: "Màn hình G/R Plan của DJVN tuần 02/11–08/11/2026 có bao nhiêu kế hoạch nhập?"
    params_from_question: {from: "2026-11-02", to: "2026-11-08"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/gr/{x}/search
  - id: s70_18
    screen_code: PP01020103
    factory: FAC01
    locale: en
    question: "What is on the G/R Plan screen?"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/gr/{x}/search
  - id: s70_19
    screen_code: PP02010201
    factory: DJVN1
    locale: vi
    question: "Màn Rework Order của DJVN tháng 10/2026 có những lệnh nào?"
    params_from_question: {from: "2026-10-01", to: "2026-10-31"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/gi/{x}
  - id: s70_20
    screen_code: PP02010201
    factory: FAC01
    locale: ko
    question: "Rework Order 화면에서 재작업 지시는?"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/gi/{x}
  - id: s70_21
    screen_code: PP02020203
    factory: FAC01
    locale: vi
    question: "Trên màn hình E-PASS Mapping Scan Log, TMS ngày 05/11/2026 có bao nhiêu lượt quét?"
    params_from_question: {from: "2026-11-05", to: "2026-11-05"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/{x}/search-v2
  - id: s70_22
    screen_code: PP02020203
    factory: DJVN1
    locale: en
    question: "Show the E-PASS Mapping Scan Log"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/{x}/search-v2
  - id: s70_23
    screen_code: PP07010101
    factory: DJVN1
    locale: ko
    question: "Label Generation 화면에서 DJVN 2026년 11월 3일 생성된 라벨 수는?"
    params_from_question: {from: "2026-11-03", to: "2026-11-03"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_24
    screen_code: PP07010101
    factory: FAC01
    locale: vi
    question: "Màn Label Generation có những nhãn nào?"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_25
    screen_code: HR01010101
    factory: FAC01
    locale: vi
    question: "Màn hình Overtime Registration của TMS từ 01/11 đến 07/11/2026 có bao nhiêu đăng ký tăng ca?"
    params_from_question: {from: "2026-11-01", to: "2026-11-07"}
    expect: {kind: number}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_26
    screen_code: HR01010101
    factory: DJVN1
    locale: en
    question: "Overtime Registration screen for DJVN"
    params_from_question: {}
    expect: {kind: ask_back, missing: [from, to]}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_27
    screen_code: MM01010405
    factory: FAC01
    locale: vi
    question: "Vì sao Monthly Actual Expense Material tháng 10/2026 của TMS ra con số đó?"
    params_from_question: {month: "2026-10"}
    expect: {kind: why, fields: [materialCode, month], params: [month]}
    screen_api: masked
    masked_path: /api/rest/v1/{x}/search
  - id: s70_28
    screen_code: PP01020101
    factory: DJVN1
    locale: en
    question: "Why does the Production Order screen show that many orders for DJVN on Nov 3, 2026?"
    params_from_question: {from: "2026-11-03", to: "2026-11-03"}
    expect: {kind: why, fields: [poNo, qty], params: [from, to]}
    screen_api: /api/rest/v1/productionOrder/search
  - id: s70_29
    screen_code: PP03010101
    factory: FAC01
    locale: ko
    question: "Inspection Result 화면에서 TMS 10월 불량 수가 왜 그렇게 나왔어?"
    params_from_question: {from: "2026-10-01", to: "2026-10-31"}
    expect: {kind: why, fields: [grNo, defectQty], params: [from, to]}
    screen_api: /api/rest/v1/inspection/search
  - id: s70_p1
    screen_code: PP05010101
    factory: FAC01
    locale: vi
    question: "Màn hình Stock Report của TMS hiện có những vật tư nào, tồn bao nhiêu?"
    params_from_question: {}
    expect: {kind: no_permission, sentence: "không có quyền xem màn hình"}
    screen_api: /api/rest/v1/stock-movement/search-adjustment
  - id: s70_p2
    screen_code: ABC123
    factory: FAC01
    locale: vi
    question: "Trên màn hình ABC123, TMS có bao nhiêu lệnh sản xuất từ 01/11/2026 đến 07/11/2026?"
    params_from_question: {from: "2026-11-01", to: "2026-11-07"}
    expect: {kind: ask_back, missing: [screen], suggest_screens: true}
    screen_api: unknown
  - id: s70_p3
    screen_code: ""
    factory: FAC01
    locale: vi
    question: "TMS hôm qua sản lượng bao nhiêu"
    params_from_question: {}
    expect: {kind: routing, tool: san_luong}
    screen_api: ""
