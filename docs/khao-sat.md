# Khảo sát người dùng Sun — vận hành container `sun_khaosat` (B47)

Một container phục vụ cả API (`Khaosat/api.py`) lẫn giao diện (bản build `Frontend/src/khaosat`). Dữ liệu nằm trong schema `khaosat` của `sun_postgres` (không dùng `sun_dw`).

| Mục | Giá trị |
|---|---|
| Service compose | `khaosat` → container `sun_khaosat`, image `dthausdockerhub/aichatbox:sun-khaosat` |
| Cổng | **18082** (chủ SP duyệt 27/09) — `18082:18082` |
| Kiểm sống | `GET /health` → `{"ok": true, "version": 1}` (healthcheck compose 30 s/lần) |
| Link người trả lời | `http://113.161.32.179:18082/` — link trơn, vào **vòng đang mở mở sau cùng** (B49b). Link cũ `?k=<link_key>` vẫn chạy, vào đúng vòng đó. Sau này: `https://khaosat.dthaus.ai/` (DNS + vhost chủ SP tự làm) |
| Cấu hình | `Backend/.env.khaosat` — **không commit** (đã nằm trong `.gitignore`) |
| Log | stdout → `docker logs sun_khaosat` (json-file 50 MB × 3). Log truy cập **đã bỏ query string**: không có `k=` hay `token=` |

## 1. File cấu hình `Backend/.env.khaosat`

```
KHAOSAT_DATABASE_URL=postgresql://<POSTGRES_USER>:<POSTGRES_PASSWORD>@sun_postgres:5432/<POSTGRES_DB>
KHAOSAT_ADMIN_TOKEN=<chuỗi ngẫu nhiên dài, ví dụ: python3 -c "import secrets; print(secrets.token_urlsafe(32))">
# KHAOSAT_RATE_LIMIT=300          # request / phút / IP, mặc định 300
# FORWARDED_ALLOW_IPS=<IP proxy>  # chỉ khi có reverse proxy phía trước — xem mục 6
```

- `sun_postgres:5432` là tên container trong mạng nội bộ của compose (`-p sun`) — **không** mở thêm cổng DB nào.
- `KHAOSAT_ADMIN_TOKEN` chỉ nằm trong file này trên server 113. Ai có token là tải được toàn bộ câu trả lời (tên người trả lời có trong file xuất) → không dán vào chat/Zalo/BACKLOG, không đưa vào link.
- Compose khai `required: false` cho file này: thiếu file thì các lệnh `docker compose` khác (deploy `sun_backend`...) vẫn chạy bình thường; riêng `sun_khaosat` vẫn lên nhưng không có cấu hình (xem dòng dưới).
- Thiếu `KHAOSAT_DATABASE_URL`: API chạy, `/health` vẫn OK nhưng mọi đường cần DB trả 503. Thiếu `KHAOSAT_ADMIN_TOKEN`: `/xuat.*` trả 503 (không bao giờ mở tự do).

## 2. Build và chạy

Luôn ghi tên service, luôn `-p sun`, luôn `--no-deps` (service không `depends_on` nhưng giữ thói quen: `up` không được kéo theo tạo lại `sun_postgres`/`sun_redis`).

```bash
cd /home/sun_agent/sun
docker compose -p sun build khaosat
docker compose -p sun up -d --no-deps khaosat
docker compose -p sun ps khaosat            # STATUS phải là (healthy) sau ~10-40 s
curl -s http://127.0.0.1:18082/health       # {"ok":true,"version":1}
```

Cập nhật sau khi sửa `Khaosat/cau-hoi.yaml` hoặc giao diện: chạy lại hai lệnh `build` + `up -d --no-deps khaosat`. YAML lỗi → container không lên (uvicorn thoát, xem `docker logs sun_khaosat`) — bộ câu hỏi cũ không bị phục vụ nửa vời.

Image: stage 1 `node:18` chạy `npm ci && npm run build:khaosat` (Vite 7 in cảnh báo "Node.js 20.19+" nhưng vẫn build được — đổi image node là việc phải hỏi chủ SP); stage 2 `python:3.11-slim` + `Khaosat/requirements.txt` (cùng phiên bản ghim với `Backend/requirements.txt`), chạy bằng user không phải root. Context build là gốc repo nhưng `.dockerignore` gốc là danh sách trắng: chỉ `Khaosat/` và phần `Frontend/` cần cho `build:khaosat` được gửi vào (không `_data/`, không `Backend/.env.*`).

## 3. Tạo schema (một lần, chạy lại vô hại)

```bash
docker exec sun_khaosat python -m Khaosat.quan_tri tao-schema
```

`CREATE ... IF NOT EXISTS` — chạy lại không mất dữ liệu. API không tự tạo bảng.

## 4. Mở / xem / đóng vòng

```bash
docker exec sun_khaosat python -m Khaosat.quan_tri mo-vong vong-1   # in link trơn + link_key + link ?k= riêng
docker exec sun_khaosat python -m Khaosat.quan_tri ds-vong          # id, tên, mở/đóng lúc, số người, link_key
docker exec sun_khaosat python -m Khaosat.quan_tri dong-vong <id>   # bài của vòng đó trả 403 ngay
```

**Quy tắc vòng (B49b):**
- Link trơn (không `?k=`) → bài mới vào vòng **đang mở, mở sau cùng** (`opened_at` mới nhất, trùng thì `id` lớn hơn). Hai vòng cùng mở (quên đóng vòng cũ) → bài mới vào vòng mở sau. Muốn một vòng cụ thể thì gửi link `?k=<link_key>` của vòng đó.
- Không có vòng nào mở → trang báo "Khảo sát hiện chưa mở" (vi/en/ko), API trả 403 `"chua mo vong"`.
- Làm tiếp bài (`/tra-loi`) theo **token**, không theo `k`: mở vòng 2 không cắt bài đang làm dở của vòng 1; đóng vòng 1 thì bài vòng 1 mới trả 403.
- Trình duyệt giữ token theo vòng (`localStorage` khoá `khaosat:phien:r<round_id>`). Bài đang làm dở lưu theo khoá cũ `khaosat:phien:<link_key>` được chuyển sang khoá mới khi mở lại **đúng link `?k=` cũ**. Mở link trơn thì không biết `k` cũ → không chuyển được, người đó bắt đầu bài mới.
- Người bắt đầu bằng link trơn ở vòng 1: khi vòng 2 mở, mở lại link trơn sẽ vào **vòng 2 và làm bài mới** (trình duyệt tìm phiên theo vòng mở sau cùng). Bài vòng 1 vẫn còn nguyên trên server và vẫn nằm trong file xuất của vòng 1.

- `mo-vong` với tên đã có một vòng **đang mở** → in lại `link_key` cũ, không tạo vòng thứ hai (hai link cùng tên vòng làm bài tách đôi). Vòng cùng tên đã đóng → tạo vòng mới, key mới.
- Link trơn ai biết địa chỉ cũng vào làm được (không còn "mật khẩu" trong link) — gửi qua kênh nội bộ; giới hạn tần suất theo IP vẫn chạy.
- Token của từng người trả lời chỉ nằm trong localStorage trên máy người đó (không trên URL, không trong file xuất, không trong log truy cập).

## 5. Xuất kết quả

```bash
cd /home/sun_agent/sun
TOKEN=$(grep '^KHAOSAT_ADMIN_TOKEN=' Backend/.env.khaosat | cut -d= -f2-)
curl -s -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:18082/xuat.csv?round_id=<id>" -o khaosat-vong-<id>.csv
curl -s -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:18082/xuat.json?round_id=<id>"
```

CSV UTF-8 có BOM (Excel mở đúng tiếng Việt/Hàn), mỗi câu trả lời một dòng; người đã vào mà chưa trả lời câu nào vẫn có một dòng (để đếm người bỏ giữa chừng). Không có cột token, email, SĐT. Bỏ `round_id` = mọi vòng. Không header → 401, token sai → 403.

Cột `factory` (B49b): người trả lời chọn một hoặc cả hai nhà máy → ô chứa `TMS`, `DJVN` hoặc `TMS,DJVN` (luôn theo thứ tự trong `cau-hoi.yaml`, dù chọn DJVN trước). Bài cũ chỉ có một nhà máy giữ nguyên. Đếm theo nhà máy thì tách ô theo dấu phẩy — người chọn cả hai được tính cho cả hai.

Gọi từ chính server (127.0.0.1) để token không đi qua mạng ngoài.

### Xuất báo cáo vòng (B48)

Biến JSON xuất thành một file Markdown đọc được: số người, bảng vai trò × cấp × nhà máy, phân bố từng câu, trích dẫn chữ tự do (đã che), câu nghiệp vụ xếp hạng theo từng vai trò kèm trạng thái / cạnh trong `docs/cau-hoi-theo-vai-tro.md`, và các câu "Rất cần" mà dữ liệu chưa sẵn sàng (❌/🔶). Chạy **trên server, ngoài container** (cần `docs/`).

Token đi qua **file header** (quyền 600, trong thư mục tạm 700), không nằm trên dòng lệnh (`ps` thấy được) và không nằm trong lịch sử shell:

```bash
cd /home/sun_agent/sun
docker exec sun_khaosat python -m Khaosat.quan_tri ds-vong | cut -f1-5     # lấy id vòng (bỏ cột link_key)
D=$(mktemp -d) && chmod 700 "$D"
( umask 077; printf 'Authorization: Bearer %s\n' "$(grep '^KHAOSAT_ADMIN_TOKEN=' Backend/.env.khaosat | cut -d= -f2-)" > "$D/h" )
curl -s -H @"$D/h" 'http://127.0.0.1:18082/xuat.json?round_id=<id>' -o "$D/vong.json"
.venv/bin/python -m Khaosat.bao_cao --json "$D/vong.json" --ra Khaosat/ket-qua
rm -r -- "$D"      # chỉ xoá đúng thư mục tạm vừa tạo, qua biến
```

- File ra: `Khaosat/ket-qua/<round_name>.md` nếu tên vòng chỉ gồm `a-z 0-9 -` (vd `vong-1.md`), không thì `vong-<id>.md`. Nhiều vòng trong một file: `nhieu-vong-<các id tăng dần nối bằng ->.md` (vd `nhieu-vong-1-9.md`); quá 5 vòng hoặc tên dài quá 100 byte thì rút gọn thành `nhieu-vong-<nhỏ nhất>-den-<lớn nhất>-<số vòng>vong.md` (vd `nhieu-vong-1-den-119-119vong.md` — tên đủ mọi id vượt 255 byte từ ~84 vòng); có id không phải số nguyên thì `nhieu-vong-<YYYYmmdd-HHMM giờ VN>.md` — để lần xuất sau không ghi đè lần trước. Thư mục `Khaosat/ket-qua/` nằm trong `.gitignore` và `.dockerignore` — có trích dẫn của người trả lời, **không commit, không đưa vào image**.
- **Không có họ tên người trả lời** trong file: trích dẫn chỉ ghi vai trò + cấp; **họ tên đầy đủ** của mọi người trả lời trong vòng (kể cả khi tự gõ vào ô chữ) thay bằng `[ten]`; email (kể cả phần có dấu trước `@`; tên miền phải là chữ và đuôi ≥ 2 chữ cái — "5pcs@1.200đ", "QA@2025.10", "a@b.c", "lỗi@chuyền.A2" không bị coi là email) / SĐT che lại. Luật che tên (B48 vòng 3 + B48b, đơn giản hoá):
  - **Tên đăng ký ≥ 2 chữ:** chỉ che khi khớp **đủ họ tên**, ở mọi dạng: có/không dấu, hoa/thường. Nếu họ tên ghép không dấu **≥ 8 ký tự**: giữa **mọi cặp chữ** là dấu cách, `-`, `.`, `_` hoặc viết liền, trộn tuỳ ý (`Nguyen-Van-Hung`, `nguyen_van_hung`, `nguyenvanhung`, `Nguyễn VănHùng`, `Kim Chulsoo` với tên đăng ký `Kim Chul-soo`). Ngắn hơn 8: bắt buộc có dấu tách — âm tiết Việt dài tới 7 ký tự, tên "Chu Yến" viết liền = "chuyen" sẽ che nhầm "chuyền", "chuyển"; "Hồ An" → "hoan", "Lê An" → "lean". Biên chỉ xét chữ cái nên tên dính số (`NguyenVanHung88`) vẫn bị che.
  - **Tên có chữ Hàn (B48b):** khớp **viết liền** đúng như lúc đăng ký, không đặt biên (`팀장김철수`, `김철수입니다` vẫn bị che). Chỉ tại **đúng chỗ tên đăng ký có dấu cách** mới chấp nhận thêm mọi loại khoảng trắng (cả NBSP, U+3000) hoặc viết liền: đăng ký `김 철수` → che `김 철수`, `김철수`; đăng ký `Kim 철수` → che `kim철수`. Dạng có dấu tách phải có **biên chữ cái phía trước** (tên `이 지원` không che "시스템이 지원하지…" vì trước "이" là chữ "템"); dạng viết liền không đặt biên (`팀장이지원`, `이지원입니다` vẫn bị che). Phần La-tinh của tên trộn luôn có biên chữ cái (`Park 지원` không che "carpark 지원", `Lee 지원` không che "employee 지원"). Không cho khoảng trắng giữa mọi ký tự vì họ 이 trùng trợ từ chủ ngữ "이": tên `이지연` sẽ che nhầm "생산이 지연되었습니다".
  - **Tên đăng ký 1 chữ:** che đúng chữ đó, chỉ khi chữ đầu không viết thường (viết hoa, hoặc chữ Hàn).
  - Tên đăng ký tách chữ theo dấu cách, `-`, `.`, `_`, `,`.
  - **Giới hạn chấp nhận — KHÔNG che:** tên gọi riêng ("Hùng", "철수") hoặc họ + tên đệm; tên đệm viết tắt ("Nguyen V. Hung"); họ tên đảo thứ tự ("Hùng Nguyễn Văn"); họ tên chen ký tự vô hình (U+200B…); tên có dấu nháy ("O'Brien" gõ "OBrien", "Hùng's"); **họ tên Hàn gõ khoảng trắng khác lúc đăng ký** (đăng ký `김철수`, gõ `김 철수` hoặc "저는 이 지연입니다" với tên `이지연`); họ tên **gõ** ngăn cách bằng dấu phẩy ("Nguyễn, Văn Hùng" — dấu phẩy chỉ dùng để tách tên đăng ký).
  - **Gặp lỗ mới:** ghi thêm vào danh sách "Giới hạn chấp nhận" ở trên, **không** thêm nhánh regex (điều phối chốt 29/09 theo reviewer B48) — mỗi nhánh thêm là một nguồn che nhầm mới. Không đổi logic che.
  - **Chiều ngược lại (che thừa, chấp nhận):** chuỗi trùng **đúng họ tên đầy đủ** đã đăng ký thì vẫn bị che dù là câu thường — vd tên `이 지원` và câu "이 지원 요청은…" ở đầu câu; tên "Thanh Toán" và "Thanh Toán" viết hoa đầu câu; tên `정 해진` và "정해진 시간"; tên `나 지원` và "나 지원했어". Ngoài ra **chữ số hoặc `_` dính liền trước họ Hàn** không chặn dạng có dấu tách (biên chỉ xét chữ cái): tên `이 지원` vẫn che "라인3이 지원 안 됨" → "라인3[ten] 안 됨", "LOT_이 지원" → "LOT_[ten]". Đây là che thừa, không làm lọt tên.
  - Che một phần tên / đoán dạng biến thể là nguồn che nhầm ("an toàn", "hoàn thành", "chuyền"…); chấp nhận vì báo cáo chỉ chủ SP đọc và trích dẫn đã ghi vai trò + cấp thay cho tên.
  - Ô vai trò × cấp × nhà máy dưới 3 người được cảnh báo ở đầu file (dễ đoán ra ai).
- Luật trong file: xếp hạng = **Rất cần** ↓ → **Có thì tốt** ↓ → số lần vào top 3 ↓; người chọn `TMS,DJVN` đếm vào cả hai cột; "bỏ giữa chừng" = đã vào nhưng chưa trả lời câu bắt buộc nào của khối 4 (khối cuối). Trạng thái một câu lấy mức nặng nhất trong ô tình trạng (❌ > 🔶 > ✅, vd "✅ TMS · 🔶 DJVN" tính 🔶).
- Câu không còn trong `cau-hoi.yaml`, lựa chọn lạ, nhà máy lạ → mục "Không khớp" ở cuối file (không bỏ im).
- Kiểm thử: `cd Backend && ../.venv/bin/python tests/test_khaosat_xuat.py` (dữ liệu giả 30 người, không cần Docker).

## 6. Giới hạn tần suất và reverse proxy (`FORWARDED_ALLOW_IPS`)

Giới hạn `KHAOSAT_RATE_LIMIT` (mặc định 300 request/phút) tính **theo IP** mà uvicorn thấy (`request.client`).

- **Vòng 1 — truy cập thẳng cổng 18082:** IP thật của từng người → không cần cấu hình gì.
- **Khi có `nginx-reverse-proxy` phía trước** (`khaosat.dthaus.ai`): mọi request đến từ IP của proxy → cả nhà máy chung một hạn mức 300/phút. Khi đó thêm vào `.env.khaosat`:
  ```
  FORWARDED_ALLOW_IPS=<IP của nginx-reverse-proxy nhìn từ sun_khaosat>
  ```
  uvicorn chỉ tin `X-Forwarded-For` từ đúng IP đó và thay `request.client` bằng IP người dùng. Proxy phải đặt `X-Forwarded-For` (vhost nginx thường có `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`).
- **Không bao giờ đặt `FORWARDED_ALLOW_IPS=*`**: cổng 18082 mở thẳng ra ngoài, ai cũng tự gõ `X-Forwarded-For` được để né giới hạn. Cách khác nếu chưa biết IP proxy: nâng `KHAOSAT_RATE_LIMIT` (tính như trần chung).

## 7. Kiểm thử (tầng 1, không tốn quota)

```bash
cd Backend
../.venv/bin/python tests/test_khaosat_trien_khai.py   # compose/Dockerfile/.dockerignore, mount giao diện, log bỏ query, quan_tri trên Postgres tạm
../.venv/bin/python tests/test_khaosat_api.py          # API (Postgres tạm)
../.venv/bin/python tests/test_khaosat_ui.py           # giao diện (node --test + bản build nếu có)
```
