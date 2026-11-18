# CAC CONG CU SUN CO THE GOI — schema chat che thay cho doan mo ta bang regex.
#
# LLM chi duoc chon MOT ten trong danh sach nay va dien tham so; moi gia tri
# deu duoc kiem lai o tool_selector.py truoc khi chay. Khong co template nao
# duoc goi neu tham so khong hop le.
#
# Moi cong cu tro ve mot "loai du lieu" (entity) da co san template trong
# templates.yaml — day chi la lop CHON, khong phai lop truy van moi.
#
# metrics: the single tool-to-metric source. A tool's metrics list names
# every metric key it can answer; tool_selector._align_tool_with_frame_metrics
# and planner.multi_metric._tool_for_metric read only this field (never a
# hard-coded list). metrics is NOT printed in the prompt (_tool_lines only
# prints desc/group_by/extra). Tools without metrics are chosen by other
# criteria and are skipped by the metric-alignment rule.

# B66 (vong sua): chu de KHAC lam cau co chu "serial" khong con la "dem serial cua may trong khung gio".
# Moi muc la regex, so tren cau da bo dau + ha chu thuong (Han giu nguyen); khop mot muc la tool_selector.dem_serial_plan
# tra None de cau di duong khac (truy vet, loi, ton kho...). Them chu de moi = them mot dong, khong sua ma.
dem_serial_loai_tru:
  - '(?<!\w)(?:loi|ng|defects?|defective|failed|fail|ko\s*dat)(?!\w)|불량'      # loi / NG
  - '(?<!\w)(?:ton\s*kho|inventory|stock)(?!\w)|재고'                           # ton kho
  - '(?<!\w)(?:po|lo|lot|lots|batch)(?!\w)'                                      # PO / lo
  - '(?<!\w)(?:truy\s*vet|trace|tracing|lich\s*su|history|may\s*nao|which\s*machines?)(?!\w)|추적|이력'  # truy vet
  - '(?<!\w)(?:oee|san\s*luong|output|yield|ty\s*le)(?!\w)'                       # OEE / san luong
  - '(?<!\w)(?:trung|duplicates?|duplicated)(?!\w)|중복'                          # serial trung

# 4.4 round 2 (G3): scan-count questions (two sources) are routed by rule to the scan_count
# service, not to dem_serial (one machine, source (i) only). Each entry is a regex matched on
# the NFC text and on the diacritic-stripped lowercase text (Korean matched on NFC). A question
# must ALSO name a node; the service resolves it against the KG index and asks again otherwise.
scan_count_triggers:
  - '(?<!\w)(?:luot\s*quet|so\s*lan\s*quet|scan\s*count|scans?\s*counted)(?!\w)|스캔\s*횟수|스캔\s*수'

common_args:
  factory: "Ma nha may: TMS | DJVN | FAC01_CLOUD | DJVN1_CLOUD"
  from: "Ngay bat dau YYYY-MM-DD"
  to: "Ngay ket thuc YYYY-MM-DD"
  line: "Ma line neu nguoi dung neu ro, vd CA01"
  model: "Ma model neu nguoi dung neu ro"
  equipment: "Ma may neu nguoi dung neu ro, vd TMS-012-0001"
  process: "Ma cong doan neu nguoi dung neu ro, vd PRC01"
  top: "So dong muon lay khi nguoi dung noi 'top N'"

tools:
  - name: san_luong
    entity: production
    metrics: [plan_qty, actual_production_qty, good_qty, yield_rate, variance_qty, plan_attainment_percent, productivity_per_hour, avg_cycle_time, takt_time, defect_count, defect_percent]
    desc: "San luong = so SAN PHAM lam ra (tong so luong): ke hoach vs thuc te, ty le dat, tact time, so luong lenh. KHONG dem so LUOT QUET / so SERIAL"
    contract: "It returns planned and actual quantities, yield, attainment, productivity, cycle time, takt time and defect counts. Use it when the question asks how much was produced, how it compares with the plan, how many lines were running, or only how the production plan of a day or a period stands without asking which orders run or when. Do not use it for serial or scan counts, or for output at a station or process, because san_luong has no station dimension; dem_serial counts serials and scans by station instead. The detail flag lists single orders; group_by splits totals by line, model, month, date, shift or process."
    group_by: [line, model, month, date, shift, process]
    extra:
      detail: "true when the user asks to list single orders (list, details, raw data)"

  - name: lich_san_xuat
    entity: production_schedule
    metrics: [plan_qty, actual_production_qty]
    desc: "Lich chay cac lenh san xuat theo line, gio bat dau/ket thuc, lenh tre (bieu do Gantt)"
    contract: "It returns the production schedule as a list of orders with line, start and end time, and whether each order runs late. Use it when the question asks which orders run on a line and when they start or finish. Do not use it for quantities already produced, or for how a plan stands, or when a follow-up only switches the factory or the period of an output question, because san_luong reports planned against actual output instead."
    group_by: []

  - name: loi
    entity: defect
    metrics: [defect_count, defect_percent, defect_ppm, scrap_qty, yield_rate, total_loss_qty]
    desc: "Loi san pham: so loi, ty le loi, PPM, top dang loi (symptom)"
    contract: "It returns defect counts, defect rates, defect parts per million, scrap quantity and total loss quantity, summed over the period. Use it when the question asks how many defects occurred or which defect type leads. Do not use it for the cause behind the defects, because hoi_sau ranks suspects with evidence instead. The group_by splits the totals by symptom, line, model, month, date or shift."
    group_by: [symptom, line, model, month, date, shift]

  - name: oee
    entity: oee
    metrics: [oee, availability_rate, performance_rate, quality_rate]
    desc: "OEE va ba thanh phan OA / OP / OQ"
    contract: "It returns the overall equipment effectiveness value with its three parts, availability, performance and quality, averaged over the period. Use it when the question asks for the effectiveness value of a line or how its three parts compare. Do not use it for the minutes lost to stoppages, because dung_may reports loss time and stop counts instead. The group_by splits the value by line, shift, month or date."
    group_by: [line, shift, month, date]

  - name: dung_may
    entity: loss_time
    metrics: [loss_minutes, downtime_hours]
    desc: "Thoi gian dung may / dung line (loss time), so lan dung"
    contract: "It returns loss minutes, downtime hours and the number of stops, summed over the period. Use it when the question asks how long a machine or a line stopped, or how often it stopped. Do not use it for the cause behind a stop, because hoi_sau ranks suspects with evidence instead. The group_by splits the totals by equipment, line, shift, month or process."
    group_by: [equipment, line, shift, month, process]

  - name: nhap_kho
    entity: goods_receipt
    metrics: [plan_qty, unreceived_docs]
    desc: "Nhap kho: ke hoach vs thuc te, theo vat tu / doi tac / ngay (mac dinh nhap mua)"
    contract: "It returns planned and actual goods receipt quantities for purchases and counts the planned receipt documents that have not been received even once, summed over the period. Use it when the question asks what was received into stock, from which partner, or against which plan. Do not use it for goods still on the way, because hang_dang_ve reports expected deliveries with their arrival time instead, or for stock on hand at a point in time, because ton_kho reports the stock quantity per material instead, or for the nightly batch job that loads MES data into the data warehouse, whatever name that data load goes by, because that job moves system data, not goods into stock. The group_by splits the quantities by material, partner, partner_type, month, date or status."
    group_by: [material, partner, partner_type, month, date, status]

  - name: xuat_kho
    entity: goods_issue
    metrics: [plan_qty]
    desc: "Xuat kho cho khach / nha cung cap / noi bo"
    contract: "It returns planned goods issue quantities for customers, suppliers and internal use, summed over the period. Use it when the question asks what left the stock, for whom, or against which plan. Do not use it for goods received into stock, because nhap_kho reports receipts with their plan instead. The group_by splits the quantities by material, partner, partner_type, month, date or status."
    group_by: [material, partner, partner_type, month, date, status]

  - name: ton_kho
    entity: inventory
    desc: "Ton kho theo vat tu: trong kho, tren line, o nha cung cap"
    contract: "It returns the stock quantity of each material in the warehouse, on the line, or at a supplier: stock on hand at a point in time, not receipts over a period. Use it when the question asks how much of a material remains in stock at a place. Do not use it for judging whether the stock covers demand, because can_doi_vat_tu compares stock with demand instead."
    group_by: []

  - name: can_doi_vat_tu
    entity: material_coverage
    desc: "Voi ton kho + hang dang ve thi co DU cho nhu cau khong, ma nao thieu"
    contract: "It returns the required quantity, the available quantity and the shortage quantity per material, so the answer shows which materials fall short. Use it when the question asks whether the stock plus incoming goods covers the demand, or which material runs short. Do not use it for the stock level alone, because ton_kho reports the stock quantity per material instead."
    group_by: []

  - name: nhu_cau
    entity: material_demand
    desc: "Ke hoach nhu cau / du kien giao hang theo thanh pham"
    contract: "It returns the planned demand quantity per finished product with its expected delivery plan. Use it when the question asks how much of a finished product is needed, or when it is due to ship. Do not use it for the stock that covers that demand, because can_doi_vat_tu compares stock with demand instead."
    group_by: []

  - name: kiem_tra
    entity: inspection
    desc: "Thong ke kiem tra chat luong IQC / PQC / OQC: so lo, dat, NG"
    contract: "It returns the number of inspected lots with the passed and failed quantities for incoming, in-process and outgoing checks, summed over the period. Use it when the question asks how many lots were checked, how many passed, or how many failed. Do not use it for the inspection report files, because bien_ban_kiem_tra lists the reports with their files instead. The group_by splits the counts by qc_type, material, month or date."
    group_by: [qc_type, material, month, date]

  - name: bien_ban_kiem_tra
    entity: inspection_report
    desc: "Danh sach BIEN BAN kiem tra kem file PDF de tai ve"
    contract: "It returns the list of inspection reports with their report file for download. Use it when the question asks for the inspection report documents themselves, rather than their totals. Do not use it for inspection totals, because kiem_tra reports the inspected, passed and failed quantities instead."
    group_by: []

  - name: bao_tri
    entity: maintenance
    desc: "Thong ke bao tri: da lam, dung han, ty le"
    contract: "It returns maintenance counts with the planned and finished jobs and their completion rate. Use it when the question asks how many jobs were planned or finished, or how the completion rate stands. Do not use it for the plan list of a period or a machine, because lich_bao_tri lists each planned job with its date and done state instead. The group_by splits the counts by equipment or month, and when the question names a machine or a station, they are limited to filters.equipmentCodes, the codes the resolver returns (a station gives all its machines); with none named, the counts cover the whole factory."
    group_by: [equipment, month]

  - name: lich_bao_tri
    entity: maintenance_schedule
    desc: "Lich bao tri tung may: ngay ke hoach, da lam chua, qua han chua lam"
    contract: "It returns the maintenance plan list: the planned jobs, each with its machine, planned date, and whether it is done or overdue. Use it when the question asks to see the plan or schedule of a period or a machine, or which jobs are overdue. Do not use it for maintenance totals or the completion rate, because bao_tri reports those figures instead. There is no grouping for this plan, and when the question names a machine or a station, the plan is limited to filters.equipmentCodes, the codes the resolver returns (a station gives all its machines); with no machine or station named, the plan covers the whole factory."
    group_by: []

  - name: hang_dang_ve
    entity: inbound_delivery
    desc: "Hang dang tren duong ve: ETA, qua han chua ve, da ve trong ky | PO mua / don dat hang mua"
    contract: "It returns incoming deliveries with the delivery quantity, the expected arrival time, and whether each one is late or already arrived in the period. Use it when the question asks which purchase orders are still on the way, or when they arrive. Do not use it for goods already received into stock, because nhap_kho reports receipts with their plan instead."
    group_by: []

  # B11b2: cau "vi sao / tai sao / nguyen nhan" loi hoac dung may cua MOT line thuong duoc nhan bang luat
  # (tool_selector._HOI_SAU_RE, 0 luot LLM); muc nay de LLM chon dung khi luat khong bat.
  - name: hoi_sau
    entity: root_cause
    desc: "VI SAO / LY DO loi (ca ten dang loi) / dung may cua MOT line tang, nhieu trong mot ky: nghi pham xep hang kem bang chung (kho ban sao)"
    contract: "It returns a ranked list of suspects for the defects or the stops of one line, each with a score and the evidence behind it. Use it when the question asks why defects or stops rose on one line in a period. Do not use it for plain defect totals, because loi reports defect counts and rates instead. The chi_so parameter says whether the question asks about defects or stops, so the ranking uses the matching evidence."
    group_by: []
    extra:
      chi_so: "loi | dung - cause of product defects or of machine stops"

  # B10b-2c: "truy vet nhan <ma>" / "lo <ma> dung vao dau" thuong duoc nhan bang luat (tool_selector.truy_vet_plan,
  # 0 luot LLM); LLM chon muc nay thi app.py doc lai ma bang luat, khong ra ma -> hoi lai.
  - name: truy_vet
    entity: trace
    desc: "TRUY VET theo MA nhan / lo: nhan san pham -> PO -> lo vat tu -> NCC (nguoc), hoac lo / nhan vat tu da dung vao PO / san pham nao (xuoi). Can ma cu the, kho ban sao"
    contract: "It returns the chain from a label or a lot back to its purchase order, material lot and supplier, or forward to the orders and products that used it. Use it when the question asks where a labelled product or a material lot came from, or where it was used. Do not use it for counting serials, because dem_serial counts serials and scans instead. For one named serial (ma) it returns its production chain: order and lot, each station and equipment it passed, and the shift and assigned workers at every station; there is no grouping."
    group_by: []

  # KHOAN-DANH-MUC: catalogue question read from the KG (no figure, no period); the LLM picks it by contract, the service reads the KG.
  - name: danh_muc
    entity: catalogue
    desc: "Danh muc KG: tram thuoc line nao, line co tram/may nao, nha may co may line, may dat o tram nao"
    contract: "It returns KG catalogue facts: a station's line, a line's stations and machines, a factory's lines, or a machine's station. Use it when the question asks about membership or listing, with no figure, quantity, period or running activity. Do not use it for production amounts, scan counts, a named period, what is running, or the rows behind an earlier answer, because san_luong reports production and dem_serial counts scans instead. When a listing is asked, write the listed level into chia_theo (line, work_station or equipment; line when lines and stations are both asked); a parent line or station named in the question is the doi_tuong, never a factory; a single specific object also goes in doi_tuong."
    group_by: [line, work_station, equipment]

  # KHOAN-SCAN-COUNT-CONG-CU-LLM-V1: scan counts at ONE named node, from two sources; the LLM picks
  # this entry by contract, the service reads the node and the period from the question (no extra
  # node_code / node_type keys: _validate drops unknown extras, and the service resolves the node
  # from the question text plus the common line arg, so no tool_selector.py change is needed).
  - name: scan_count
    entity: scan_count
    metrics: [so_serial, so_luot_quet]
    desc: "SCAN COUNT tai MOT nut: LUOT QUET 2 nguon, kem do lech"
    contract: "It returns the number of scans at one named node (line, process, station or machine) over a period, from two sources, scans at the station and raw device data, and reports how far apart they are. Use it when the question asks how many scans were counted at a named node. Do not use it for serials recorded for one machine or station in a time window, because dem_serial counts serials from production results instead; for scans grouped by shift or a closed period with no named node, because tra_kho answers those; or for total production quantity (san_luong). No grouping."
    group_by: []

  # B66: dem so serial len he thong cua MOT may trong khung gio, theo ket qua san xuat; nhan bang luat
  # (tool_selector.dem_serial_plan), muc nay de LLM chon dung khi luat khong bat. Gio / may do dich vu doc tu cau.
  - name: dem_serial
    entity: serial_count
    metrics: [so_serial, so_luot_quet, actual_production_qty]
    desc: "DEM SO SERIAL cua MOT may/tram, khung gio, ket qua san xuat"
    contract: "It returns the count of serials recorded for one machine or station in a time window, from production results. Use it when the question asks how many serials were recorded for one machine or station in a time window. Do not use it for scan counts at a named node, because scan_count counts scans at a node instead. Do not use loi, oee or dung_may for serial counts, and not for total production quantity (san_luong); there is no grouping, but when the question asks to list the serials behind the count, set detail to true: at most 1000 rows first by scan time, with the count summary unchanged."
    requires_one: [may]
    group_by: []
    extra:
      detail: "true when the user asks to list the serials behind the count"

  # B10s2b1: Sun tu viet SQL tren kho ban sao MES production (tra_kho_llm). CHI hien khi TRA_KHO_CHAT bat
  # (tool_selector.tools() loc muc nay khi tat -> danh sach / prompt y nhu truoc). Mac dinh tat.
  - name: tra_kho
    entity: warehouse_query
    desc: "So lieu KY DA DONG (thang truoc tro ve) chi kho ban sao co: so LUOT QUET / so lan quet tem (dem lan quet, khac san luong), ton cuoi ky tung thang da qua, loi theo linh kien / input_type, dung may theo tram / hop le, lenh theo ngay ke hoach + trang thai; hoac so ky da dong ma cong cu tren khong tra loi duoc. Sun tu viet truy van tren kho, tu chia theo ca / ngay / thang / line trong truy van (khong can group_by). KHONG dung cho so hom nay / thang dang chay"
    contract: "It returns rows from the replica warehouse for closed periods, such as scan counts, month-end stock, defects by part or input type, machine stops by station, and orders by planned date and state. Use it only when the question asks for a closed period (a month already ended) that no other tool describes, such as month-end stock, defects by part or input type, or machine stops by station. Do not use it for today or the running month, because san_luong reports the current production figures instead."
    group_by: []

  # KHOAN-411A: one MES screen read as a tool. Listed only while HOI_MAN_HINH is on
  # (tool_selector.tools() drops every requires_flag tool whose flag is off, so with the
  # flag off the prompt, the schemas and the registry stay byte-identical to before).
  - name: man_hinh
    entity: mes_screen
    metrics: []
    desc: "So lieu DOC TREN MOT MAN HINH MES: nguoi dung neu man hinh bang ten menu hoac ma man hinh; chi doc dung man hinh do"
    contract: "It returns values on one MES screen. Use it when a screen is named. Do not use it with no screen, because san_luong reports production instead."
    requires_flag: HOI_MAN_HINH
    extra:
      screen: "the menu name or screen code exactly as the user wrote it"
    group_by: []

  # KHOAN-MAN-HINH-DUOC-XEM-SUA-V1: list the MES screens the asking user may view.
  # The same branch also answers one-screen permission when the ticket names a screen:
  # extra.screen is kept by _validate only as a verbatim span of the question (same
  # rule as man_hinh); a missing or non-verbatim screen still answers as the list.
  - name: danh_sach_man_hinh
    entity: mes_screen
    metrics: []
    desc: "Danh sach man hinh MES nguoi hoi DUOC xem; hoi quyen 1 man hinh thi tra co/khong"
    contract: "It lists viewable screens. Use it when asked which screens may be viewed. Do not use it for numbers on a screen, because man_hinh reads it instead."
    requires_flag: HOI_MAN_HINH
    extra:
      screen: "a screen code or name"
    group_by: []
