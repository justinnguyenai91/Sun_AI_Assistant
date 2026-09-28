# Danh sách API MES đã cung cấp cho Sun

Tính đến **16/09/2026**: **21 endpoint**, tất cả đều đã đấu nối và đang chạy thật.

⭐ = API dùng cho tính năng **cân đối vật tư** (“với lượng hàng còn lại có đủ hay không?”).

Đã kiểm chứng ngày 16/09/2026: cả 21 endpoint gọi vào TMS (production, qua tunnel) bằng **token dịch vụ của Sun** (`EXTERNAL_API_TOKEN`, không hết hạn) đều trả `httpStatusCode: 200` — không cần token admin.

## Thông tin dùng chung

| Mục | Giá trị |
|---|---|
| Base path | `/api/rest/v1` |
| Xác thực | `Authorization: Bearer <EXTERNAL_API_TOKEN>` (token `REAL_TIME_SERVICE`, không hết hạn) |
| Header bắt buộc | `ScreenId` + `FeatureCode` — **mỗi endpoint một giá trị riêng**, sai thì MES trả HTTP 601 `unauthorized_missing_feature_code` |
| Tham số nhà máy | `factoryCode` + `factoryPks` (TMS → `FAC01` / `FAC01-6`, DJVN → `DJVN1` / `DJVN1-13`) |
| Phân trang | `page` + `size` (Sun dùng `size=500`, quét tối đa `MES_MAX_PAGES=40` trang) |
| Khoảng thời gian | `from` + `to` dạng `YYYY-MM-DD` |

Địa chỉ theo nhà máy:

| Tên gọi trong Sun | Máy chủ MES | Ghi chú |
|---|---|---|
| `TMS` | `172.17.0.1:19083` | production FAC01, qua reverse tunnel |
| `DJVN` | `172.17.0.1:19084` | production DJVN1, qua reverse tunnel |
| `FAC01_CLOUD` | `113.161.32.179:9082` | MES Test trên 113 |
| `DJVN1_CLOUD` | `113.161.32.179:9083` | MES Test trên 113 |

---

## 1. Sản xuất (4 API)

### 1.1 `/productionOrder/search`
- **ScreenId** `PP01010101` · **Method** GET
- **Dùng cho**: sản lượng kế hoạch / thực tế, tỷ lệ đạt, tact time, danh sách lệnh sản xuất, và là nguồn tính **OP** trong OEE.
- **Tham số**: `from`, `to`, `factoryCode`, `factoryPks`, `factoryPk`, `linePks`, `modelId`, `prodStatus`, `processType`, `state`
- **Trường Sun đọc**: `planQty`, `actualQty`, `tactTime`, `planDate`, `line.code`, `line.name`, `model`, `productionStatus`, `processType`
- **Là endpoint dùng nhiều nhất** — gần như mọi câu hỏi về sản lượng đều đi qua đây.
- **Lịch sản xuất (Gantt)** đọc thêm: `prodOrderNo`, `startTime`, `endTime`, `actualStartTime` (giờ **UTC**, Sun đổi sang +07:00), `prodStatus.name` (PLANNED / IN-PROCESSING / COMPLETED / PENDING / DELETED), `modelId.parentCode.code/name`, `lotNo`.

### 1.2 `/production-result/details/search`
- **ScreenId** `PP01010101` · **Method** GET
- **Dùng cho**: sản lượng thực tế chi tiết **theo ca / theo ngày** (template `prod.result.actual.daily`, `prod.result.actual.daily_shift`) và, từ B08d, **sản lượng theo ngày quét cho OEE ngắn ngày** (`oee_service`).
- **Tham số**: `from`, `to`, `factoryCode`, `factoryPks`, `displayType=actual`, `finalYn=Y`, `reflect=Y`, `state=RUNNING` (+ `poNo`, `linePks`, `processPks`… theo `templates.yaml`)
- **Thăm dò B08d (27/09/2026, MES production, 2 lượt chủ SP duyệt + 1 lượt điều phối duyệt)** — TMS `2026-08-01..2026-08-02`, DJVN `2026-07-01..2026-07-02`, `page=0&size=5000`:
  - **HTTP 200**; `data` là **LIST trơn** — **không có** `content` / `totalElements` / `totalPages` / `number` / `size`. TMS **4.295** dòng (5,9 MB), DJVN **2.721** dòng (3,7 MB), ~1,5 KB/dòng. **Lượt 3** (điều phối duyệt): TMS cùng khoảng, `page=0&size=1000` → vẫn **4.295** dòng, cùng 5,9 MB → **MES BỎ QUA `page`/`size`**, trả toàn bộ trong một phản hồi (không phân trang được, không bị cắt; khoảng dài = một phản hồi rất nặng). Tổng lượt thăm dò B08d: **3**.
  - **Không phải dạng tổng hợp**: **mỗi dòng = một lượt quét** (`serialNo`, `boxLabel`, `productionTime`). Với `finalYn=Y` mọi dòng đều `process = FINAL INSPECTION`, `finalYn = Y`, `reflect = Y` (TMS 3 line CA01/RA01/SA01, DJVN 13 line).
  - ✅ **Từ 28/09/2026 (MES sửa theo đề nghị chủ SP): `displayType=actual` lọc `from`/`to` theo `actualDate` (ngày quét); `displayType=plan` lọc theo `planDate`.** Điều phối kiểm trên MES thật TMS `from=to=2026-08-03`, `state=RUNNING`: `plan` → 16.518 dòng, `planDate` toàn 08-03; `actual` → 18.964 dòng, `actualDate` toàn 08-03 (`planDate` 08-01/03/04/07). `oee_service` gọi `displayType=actual` với **đúng kỳ hỏi** (bỏ lùi ngày), vẫn lọc lại `actualDate` phòng thủ — dòng lệch ngày bị đếm (log) và không tính.
  - *(Trước 28/09, số đo thăm dò 27/09 — nay không còn đúng với `actual`)* **`from`/`to` lọc theo `planDate` của lệnh, KHÔNG theo ngày quét**: TMS mọi dòng `planDate = 2026-08-01` nhưng `actualDate` 07-31 / 08-01 / 08-03; DJVN `planDate` 07-01..07-02 nhưng `actualDate` tới 07-31. Độ trễ quét − kế hoạch (theo sản lượng): TMS 0 % trễ > 2 ngày; DJVN **3,1 %** trễ > 7 ngày (dài nhất 30 ngày); **quét SỚM hơn `planDate` 1 ngày**: TMS 4,4 %, DJVN 1,1 %. (Cách lùi 7 ngày / +1 ngày của vòng 1 đã bỏ ở vòng 2.)
  - **Trường mỗi dòng**: `actualDate` (**ngày quét = ngày sản xuất**, `YYYY-MM-DD`; lượt quét 00:00–05:59 giờ VN ghi về **ngày hôm trước** — kiểm 649 dòng TMS, 603 dòng DJVN), `productionTime` (giờ quét, **UTC**), `planDate` (của lệnh), `prodOrderNo` (**poNo**), `lineCode`, `lineName`, `process`, `workstation`, `finalYn`, `reflect`, `modelID`, `modelCode`, `modelName`, `modelDesc`, `serialQty` (**qty**; TMS = 1, DJVN 20/25/36/100… mỗi lượt), `tactTime` (**tact của lệnh**, giây/sp — có ở mọi dòng mẫu), `actTacTime`, `shift` (mã, vd `D001001`) + `commonCodeShift` (`code`, `name`; **có email người sửa** trong `usrLogU` — không lưu), `cancelReason`, `cancelDetail`, `factoryCode`, `factoryName`. Luôn `null` trong mẫu: `planQty`, `actualQty`, `status`, `prodStatus`, `poType`, `plant`, `processType`, `workStationPk`, `productionOrderPk`… 
  - Mẫu: ca (`shift`) của **mọi** dòng cả hai nhà máy đều `D001001` kể cả lượt quét đêm → nghi là ca của lệnh, **chưa dùng** cho OEE theo ca.
  - Fixture đã che (cắt 14 + 40 dòng, bỏ `commonCodeShift` người sửa, `serialNo`, `boxLabel`): `Backend/tests/fixtures/mes_production_result_b08d.json`.

### 1.3 `/production/search-v2`
- **ScreenId** `PP02030101` · **Method** GET
- **Dùng cho**: **thời gian dừng theo LINE** → dùng tính **OA** (availability).
- **Trường Sun đọc**: `workStation.process.line.code`, `lossDate`, `shift.name`, `lossTime` (giây), `lossCause.productivity`, `lossCause.lossMaster.classification`, `reason`

### 1.4 `/loss-time/machine/search-v2`
- **ScreenId** `PP04010201` · **Method** GET
- **Dùng cho**: **thời gian dừng theo MÁY** (bảng loss time từng máy, theo ca).
- **Trường Sun đọc**: `equipmentID.code`, `equipmentID.name`, `lossDate`, `shift.name`, `lossTime` (giây)
- **Lưu ý**: loss máy **không** cộng vào loss line khi tính OA — tránh trừ trùng.

## 2. Chất lượng (2 API)

### 2.1 `/process-defect/search-v2`
- **ScreenId** `PP03020304` · **Method** GET
- **Dùng cho**: số lỗi, tỷ lệ lỗi %, ppm, top dạng lỗi (symptom), và **OQ** trong OEE.
- **Trường Sun đọc**: `processDefect.workStation.process.line.code`, `defectDate`, `defectQty`, dạng lỗi

### 2.2 `/inspection/search`
- **ScreenId** `PP03010101` · **FeatureCode** `user.create` · **Method** GET
- **Dùng cho**: IQC / PQC / OQC.
- **Trường Sun đọc**: `goodReceiptPlan.goodReceiptPlanType`, `goodReceiptPlan.material.materialType`, `qty`, `ngQty`, `sampleQty`, `qcResult`, `planDate`
- **Quy ước phân loại**: `PURCHASE` → **IQC**; `PRODUCTION` + vật tư `FINISHED GOOD` → **OQC**; còn lại → **PQC**
- **Biên bản kiểm tra (PDF)** đọc thêm: `attachedFiles[].fileName`, `attachedFiles[].relativePath` (`uploads/...`), `action.name` (vd. SORTING), `productionDate` (ngày SX của NCC — **không** phải ngày kiểm), `goodReceiptPlan.planDate`.
- **Lưu ý**: `ngQty` là tổng lỗi kể cả khi sort cả lô → có thể **lớn hơn** `sampleQty`. Tỷ lệ NG tính trên `qty` (lô).
- **Tải file**: `GET /file-storage/static/download?filePath=uploads/...` — `url`/`downloadUrl` MES trả về dùng IP nội bộ `172.16.1.20`, nên Sun tải qua đường riêng và cấp lại cho FE ở `/files/mes`. ⚠️ Endpoint này của MES **không yêu cầu token**.

## 3. Dữ liệu nền (2 API)

### 3.1 `/work-calendar/search`
- **ScreenId** `MD01010203` · **Method** GET
- **Dùng cho**: lịch làm việc — **mẫu số của OA**, và là điều kiện bắt buộc để tính được OEE.
- **Trường Sun đọc**: `workCalendarSummaryItem[].process.code`, `.process.line.code`, `.shift.name`, `.workDate`, `.workTime` (phút)
- **Lưu ý**: line nào khai thiếu ngày trong lịch sẽ làm **OP/OEE vọt trên 100%** (đã gặp: BA00 297%, PR01 1673%). Sun vẫn hiện số thật kèm cảnh báo.

### 3.2 `/equipment-id/search-v2`
- **ScreenId** `MD01040102` · **Method** GET
- **Dùng cho**: danh mục thiết bị — map máy → line → công đoạn.
- **Tham số riêng**: `state=RUNNING`
- **Trường Sun đọc**: `code`, `name`, `equipmentLine.code`, `equipmentProcess.code`

## 4. Kho vận (3 API)

### 4.1 `/gr/purchase/search` — nhập kho từ mua hàng
### 4.2 `/gr/production/search` — nhập kho từ sản xuất
- **ScreenId** `PP01020103` · **FeatureCode** `user.get` · **Method** GET
- **Tham số riêng**: `grStatuses = [D019001, D019002, D019003, D019004, D019005, D019007]`
- **Trường Sun đọc**: `planId`, `grNo`, `material.code/name`, `supplier.code`, `supplier.type`, `planDate`, `planQty`, `actualQty`, `grStatus`

### 4.3 `/gi/shipping/search` — xuất kho
- **ScreenId** `PP01020104` · **FeatureCode** `user.get` · **Method** GET
- **Tham số riêng**: `giStatuses` (cùng bộ mã như trên)
- **Trường Sun đọc**: `giNo`, `material`, `supplier.type` → phân loại **VENDOR / CUSTOMER / INTERNAL**, `planDate`, `planQty`, `actualQty`, `giStatus`

## 5. Bảo trì (1 API)

### 5.1 `/pm-result/search`
- **ScreenId** `PP04040102` · **FeatureCode** `user.create` · **Method** GET
- **Tham số riêng**: `approvalStatuses = [D018001, D018002, D018003, D018004]`
- **Trường Sun đọc**: `pmNo`, `maintenanceEquipment.equipmentID.code/name`, `pmSchedule.pmType`, `pmSchedule.pmCycle`, `pmplanDate`, `actualPMDate`, `approvalStatus`
- **Quy ước**: `done` = có `actualPMDate`; `on_time` = `actualPMDate <= pmplanDate`
- **Lịch bảo trì**: chưa có `actualPMDate` mà `pmplanDate` < hôm nay → *Quá hạn chưa làm*. Dữ liệu TMS hiện có kế hoạch đến tháng 8/2026.

## 6. Tồn kho (5 API)

Tất cả đều theo **tháng** (`month=YYYY-MM`) và theo nguyên tắc chốt sổ: số liệu tháng đã chốt là số cuối cùng, tháng đang chạy là số đang biến động.

### 6.1 `/stock-movement/search-adjustment` — tồn chi tiết trong kho
- **ScreenId** `PP05010101` · **FeatureCode** `user.create` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `stockStatusDisplay`, `lotNoDisplay`, `supplierDisplay`, `labelDisplay`, `binDisplay`, `pageName=stock`, `expiryDateFrom`, `expiryDateTo`
- **Trả về**: từng nhãn/lot — `label`, `bin`, `stockStatus`, `stockQty`, `grQty`, `totalGiQty`, `sumStockQty`, `grDate`, `expiryDate`
- Dùng khi cần soi **từng lot/nhãn**; TMS ~5.267 dòng.

### 6.2 `/stock-closing-report/search` — nhập xuất tồn trong kho ⭐
- **ScreenId** `PP05010103` · **FeatureCode** `user.create` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `month`, (tuỳ chọn) `materialCode`, `supplier`, `storage`, `bin`, `lotNo`
- **Trả về**: `material.code/name`, `monthStartQty`, `grToWH`, `giToLine`, `adjustIncrease/Decrease`, **`currentQty`**, `closingQty`, `gap`
- **Sun dùng `currentQty` làm tồn kho khả dụng.**

### 6.3 `/line-stock-report/search` — tồn đang ở line ⭐
- **ScreenId** `PP05010102` · **FeatureCode** `user.create` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `month`, `searchType=line`
- **Trả về**: `line.code/name`, `material.code/name`, `grToLine`, `backFlush`, `productionIncrease`, **`currentQty`**, `closingQty`, `gap`
- **Lưu ý**: có dòng `currentQty` **âm** (TMS tháng 9: 15/77 dòng) — backflush nhiều hơn lượng cấp xuống line.

### 6.4 `/supplier-stock-report/search` — tồn ở nhà cung cấp
- **ScreenId** `PP05010106` · **FeatureCode** `user.get` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `month`, `materialCode`, `supplierCode`, `searchType`
- **Trả về**: `material`, `monthStartQty`, `issueIncrease`, `receiptDecrease`, **`currentQty`**, `closingQty`
- **Quy ước Sun**: **không** tính vào "khả dụng" — hàng chưa về đến nhà máy.

### 6.5 `/period-closing/get-final-closing-month` — tháng đã chốt sổ
- **ScreenId** `PP05010102` · **FeatureCode** `user.create` · GET
- **Tham số**: `factoryCode`, `factoryPks` · **Trả về**: một giá trị (tháng chốt gần nhất)
- Dùng để biết số liệu tháng nào là số chốt, tháng nào còn đang chạy.

## 7. Nhu cầu & giao hàng (2 API)

### 7.1 `/demand/detail/search-v2` — nhu cầu dự báo ⭐
- **ScreenId** `PP01020101` · **FeatureCode** `user.get` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `month`, `oldDemandVersion=false`, `state=RUNNING`, (tuỳ chọn) `materialCode`, `customer`, `aprStatus`
- **Trả về**: `month`, `week`, `partnerCode.code` (khách), **`bom.parentCode.code` = mã thành phẩm**, `qty`, `aprStatus`, `demandVersion`
- **Quy ước**: chia theo version — **chỉ version mới nhất đã `APPROVED`** mới là bản chính thức, còn lại là nháp (`SAVED`).
- Đại diện cho nhu cầu **sản xuất + mua hàng**.

### 7.2 `/shipping/search-v2` — kế hoạch giao cho khách ⭐
- **ScreenId** `PP01010104` · **FeatureCode** `user.create` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `from`/`to` dạng **`YYYY-MM`**, `materialCode`, `customer`, `state`
- **Trả về**: `month`, `date`, `partnerCode.code`, **`bom.parentCode.code`**, `qty`, `shippingNo`, `fcType` (`FIRM` / dự báo)
- **Không cần duyệt** — dùng được ngay.

## 8. BOM (1 API)

### 8.1 `/bom/flatting-bom/search` — BOM trải phẳng ⭐
- **ScreenId** `MD01020104` · **FeatureCode** `user.create` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `searchBy=flatting-bom`, `from`, `to`, `bomStatus=APPROVED`, `state=RUNNING`, (tuỳ chọn) `materialCode`
- **Trả về**: `level` (1–7), `topCode` (thành phẩm gốc), `parentCode`, `childCode` (+ `materialType`: RAW MATERIAL / SEMI FINISHED GOOD), **`standQty`**, `loss`, `testQty`, `scrapQty`, `validFrom`, `bomVersion`
- **Cách đọc**: bảng đã trải phẳng sẵn — `standQty` là **số lượng con trên 1 đơn vị Top Model**, đã nhân dồn qua các cấp. Dùng thẳng: nhu cầu con = nhu cầu Top × `standQty`. **Không** được nhân tiếp theo đường đi (sẽ nhân đôi).
- Quy mô: TMS 738 dòng / 53 thành phẩm; DJVN 11.467 dòng.
- **Hiện `loss` và `testQty` = 0 trên toàn bộ dữ liệu** nên Sun chưa đưa hao hụt vào công thức.

## 9. Hàng đang về (1 API)

### 9.1 `/inbound-delivery/search` — hàng đang đi đường ⭐
- **ScreenId** `MM01010601` · **FeatureCode** `user.get` · GET
- **Tham số**: `factoryCode`, `factoryPks`, `from`/`to`, `etaDateFrom`/`etaDateTo`
- **Trả về**: `inboundNo`, `inboundDocNo`, `material`, `deliveryQty`, `inboundDate`, **`etaDate`**, `poEtaDate`, `actualEtaDate`, **`inboundStatus`** (`D105001` IN_TRANSIT / `D105002` ARRIVED), `partnerCode`
- **BẪY QUAN TRỌNG**: `from`/`to` lọc theo **`inboundDate` = ngày tạo chứng từ**, không phải ngày về. Trên TMS có chứng từ tạo **19/08 nhưng ETA 04/11**. → **Phải quét rộng rồi lọc bằng `etaDate`**, tuyệt đối không lọc bằng khoảng ngày của API.
- Số liệu TMS: 123 chứng từ, trong đó **12 IN_TRANSIT**.

### Dòng chảy hàng về (theo mô tả của anh/chị)

```
PO + supplier báo   →  Inbound Delivery      100   (purchaser)   IN_TRANSIT → ARRIVED
                    →  Kế hoạch nhập kho      90   (planner)
                    →  Phiếu nhập kho     50 + 40  (warehouse, có thể tách sáng/chiều)
                    →  Thực nhập              70   (sau issue / sorting)
```

Sun dùng: **IN_TRANSIT** (chưa về) + **phiếu nhập chưa đóng** (`planQty − actualQty`) = hàng sắp về.
Đã kiểm chứng không cộng đôi: tháng 9 trên TMS có 65 `planId`, mỗi cái đúng 1 `grNo`.

## Tổng hợp nhanh

| # | Endpoint | ScreenId | Nhóm |
|---|---|---|---|
| 1 | `/productionOrder/search` | PP01010101 | Sản xuất |
| 2 | `/production-result/details/search` | PP01010101 | Sản xuất |
| 3 | `/production/search-v2` | PP02030101 | Sản xuất (loss line) |
| 4 | `/loss-time/machine/search-v2` | PP04010201 | Sản xuất (loss máy) |
| 5 | `/process-defect/search-v2` | PP03020304 | Chất lượng |
| 6 | `/inspection/search` | PP03010101 | Chất lượng |
| 7 | `/work-calendar/search` | MD01010203 | Dữ liệu nền |
| 8 | `/equipment-id/search-v2` | MD01040102 | Dữ liệu nền |
| 9 | `/gr/purchase/search` | PP01020103 | Kho |
| 10 | `/gr/production/search` | PP01020103 | Kho |
| 11 | `/gi/shipping/search` | PP01020104 | Kho |
| 12 | `/pm-result/search` | PP04040102 | Bảo trì |
| 13 | `/stock-movement/search-adjustment` | PP05010101 | Tồn kho (chi tiết lot) |
| 14 | `/stock-closing-report/search` | PP05010103 | Tồn kho ⭐ |
| 15 | `/line-stock-report/search` | PP05010102 | Tồn trên line ⭐ |
| 16 | `/supplier-stock-report/search` | PP05010106 | Tồn ở NCC |
| 17 | `/period-closing/get-final-closing-month` | PP05010102 | Tháng chốt sổ |
| 18 | `/demand/detail/search-v2` | PP01020101 | Nhu cầu ⭐ |
| 19 | `/shipping/search-v2` | PP01010104 | Giao hàng ⭐ |
| 20 | `/bom/flatting-bom/search` | MD01020104 | BOM ⭐ |
| 21 | `/inbound-delivery/search` | MM01010601 | Hàng đang về ⭐ |

---

## Tính năng đã dựng từ các API mới: cân đối vật tư

Câu hỏi: **"với lượng hàng còn lại thì có đủ hay không?"**

Cách Sun tính:

1. **Nhu cầu tháng** → gom theo thành phẩm (`bom.parentCode.code`).
   Ưu tiên `/demand/detail/search-v2` (chỉ lấy dòng **APPROVED**); nhà máy nào không lập bản nhu cầu thì tự chuyển sang `/shipping/search-v2`. Bảng kết quả có cột **"Nguồn nhu cầu"** ghi rõ đã dùng nguồn nào.
2. **Nhân định mức** → `standQty` trong bảng flatting BOM **đã được quy về Top Model**, nên chỉ nhân **một lần** với nhu cầu thành phẩm; một vật tư nằm dưới nhiều cha thì cộng các dòng lại.
   *Ví dụ:* A→B tỉ lệ 2, B→C tỉ lệ 3 thì bảng ghi `top=A, parent=B, child=C, standQty=6` (đã nhân sẵn). Kiểm chứng trên TMS: dưới top `T695201`, `PKPB16` ghi `0.11575` = `0.00463 × 25`, trong khi cây riêng của `T695201-PK0` ghi `25`.
3. **Khả dụng** = `currentQty` kho + `currentQty` line. Tồn ở NCC để riêng, **không** tính vào khả dụng (hàng vẫn nằm ở kho nhà cung cấp).
4. **Sắp về** = **Đang trên đường** (inbound `IN_TRANSIT` có **ETA rơi vào kỳ**) + **Chờ nhập kho** (`planQty − actualQty` của phiếu nhập chưa đóng). Phiếu `COMPLETED` không tính.
   Hàng `IN_TRANSIT` có **ETA sau kỳ hoặc chưa có ETA** → cột riêng **"Về sau kỳ"**, **không** tính là đủ.
5. **Thiếu** = Cần dùng − Khả dụng; **Thiếu sau khi hàng về** = trừ thêm phần Sắp về.
   Kết luận tách 3 mức: **Đủ** / **Đủ nếu hàng về đúng hẹn** (chỉ cần giục giao) / **Thiếu** (phải mua thêm).

Kết quả thật ngày 16/09/2026:

| Nhà máy | Nguồn nhu cầu | Số mã | Thiếu so với tồn | Có hàng sắp về | **Vẫn thiếu** |
|---|---|---|---|---|---|
| TMS | Nhu cầu đã duyệt | 115 | 49 | 4 đang trên đường + 16 chờ nhập | **44** |
| DJVN | Kế hoạch giao hàng | 83 | 38 | — | 38 |

Cách hỏi: *"với lượng hàng còn lại thì tháng 9 có đủ hay không, nhà máy TMS"*, *"vật tư có đủ để sản xuất tháng 9 không bên DJVN"*, *"đủ hàng để giao cho khách tháng này không"*.

**Hai giới hạn hiện tại — cần API bổ sung để khép kín:**

- **Phiếu nhập kho chỉ quét trong tháng đang hỏi** (hàng IN_TRANSIT thì đã quét toàn bộ). Phiếu quá hạn từ tháng trước mà chưa đóng chưa được cộng — nói nếu cần mở rộng.
- **Chưa trừ tồn bán thành phẩm**: bảng liệt kê cả BTP lẫn linh kiện của nó; tồn BTP chưa được trừ khỏi nhu cầu linh kiện nên vài mã có thể tính hơi dư.
- **Chưa trừ hao hụt**: `loss`, `testQty`, `scrapQty` trong BOM đang để 0 nên chưa dùng. Nếu thực tế có hao hụt, cho biết trường nào mang số đó và đơn vị (% hay số lượng).

---

## Chỗ ghi thêm API mới

Anh/chị điền vào mẫu dưới, càng đủ càng đỡ phải hỏi lại. Tối thiểu cần **đường dẫn + ScreenId + FeatureCode + một mẫu JSON trả về**.

### API mới #1

- **Đường dẫn**: `/...`
- **Method**: GET / POST
- **ScreenId**: `...`
- **FeatureCode**: `user.get` / `user.create`
- **Tham số**:
- **Trả về (dán một bản ghi mẫu)**:
  ```json

  ```
- **Dùng để trả lời câu hỏi kiểu**:
- **Ghi chú** (đơn vị tính, mã trạng thái, quy ước riêng):

### API mới #2

- **Đường dẫn**: `/...`
- **Method**:
- **ScreenId**:
- **FeatureCode**:
- **Tham số**:
- **Trả về (dán một bản ghi mẫu)**:
  ```json

  ```
- **Dùng để trả lời câu hỏi kiểu**:
- **Ghi chú**:

---

## Những thứ hiện Sun **chưa** có API

Ghi lại để biết vì sao có câu hỏi Sun chưa trả lời được:

- **Sản lượng thực tế theo từng ngày của một phiếu nhập/xuất** — hiện chỉ có tổng theo *ngày kế hoạch*; số theo ngày thực nằm ở `/detail-stock/search` (phải gọi theo từng `grNo`/`giNo`, chưa đấu nối).
- **Nhân sự / chấm công theo line** — chưa có, nên chưa tính được năng suất theo đầu người.
- **Tiêu hao năng lượng** — chưa có.
- **Định mức tact chuẩn theo model** — hiện Sun lấy `tactTime` ghi trên lệnh sản xuất, không có bảng định mức riêng để đối chiếu.
