# FastAPI Webhook Service — Shopee & TikTok Shop

Service nhận webhook đơn hàng từ **Shopee** và **TikTok Shop**, đẩy vào **RabbitMQ** để xử lý bất đồng bộ.

---

## Cài đặt

### Yêu cầu
- Python 3.10+
- RabbitMQ đang chạy (mặc định `localhost:5672`)

### Bước 1 — Tạo môi trường ảo

```bash
python -m venv venv
source venv/bin/activate        # Linux / macOS
venv\Scripts\activate           # Windows
```

### Bước 2 — Cài thư viện

```bash
pip install fastapi uvicorn pika
```

| Thư viện   | Mục đích                              |
|------------|---------------------------------------|
| `fastapi`  | Framework API                         |
| `uvicorn`  | ASGI server để chạy FastAPI           |
| `pika`     | Kết nối RabbitMQ                      |

### Bước 3 — Chạy server

```bash
uvicorn main:app --reload --port 8000
```

Server sẽ lắng nghe tại `http://localhost:8000`.

---

## Luồng hoạt động

```
Shopee / TikTok Shop
        │
        │  HTTP POST (JSON payload)
        ▼
┌─────────────────────┐
│   FastAPI Server    │
│  :8000              │
│                     │
│  POST /webhook/shopee    ──────────┐
│  POST /webhook/tiktok    ──────────┤
└─────────────────────┘             │
                                    │  publish message
                                    ▼
                        ┌─────────────────────┐
                        │      RabbitMQ        │
                        │  queue: shopee_orders│
                        │  queue: tiktok_orders│
                        └──────────┬──────────┘
                                   │  consume
                                   ▼
                        ┌─────────────────────┐
                        │   Worker / Consumer  │
                        │  (xử lý đơn hàng)   │
                        └─────────────────────┘
```

### Giải thích từng bước

1. **Shopee/TikTok gửi webhook** — Mỗi khi có thay đổi trạng thái đơn hàng, sàn sẽ POST JSON về endpoint tương ứng.
2. **FastAPI nhận & validate** — Server parse JSON, kiểm tra cấu trúc cơ bản.
3. **Publish vào RabbitMQ** — Message được đẩy vào queue riêng của từng sàn (`shopee_orders` / `tiktok_orders`).
4. **Worker tiêu thụ** — Consumer độc lập lấy message ra xử lý (cập nhật DB, gửi thông báo, v.v.).

---

## Cấu trúc JSON webhook

### Shopee — Order Status Push (code: 3)

```json
{
  "code": 3,
  "timestamp": 1660123127,
  "shop_id": 727720655,
  "data": {
    "ordersn": "220810QSK8S7BX",
    "status": "PROCESSED",
    "completed_scenario": "",
    "update_time": 1660123127,
    "items": []
  }
}
```

**Các trạng thái Shopee:** `UNPAID` → `READY_TO_SHIP` → `SHIPPED` → `TO_CONFIRM_RECEIVE` → `COMPLETED` / `CANCELLED` / `IN_CANCEL` / `RETRY_SHIP` / `TO_RETURN`

### TikTok Shop — Order Notification (type: 1)

```json
{
  "type": 1,
  "tts_notification_id": "7642290844582446869",
  "shop_id": "7494459530815702675",
  "timestamp": 1779415414,
  "data": {
    "is_on_hold_order": false,
    "order_id": "584131999323292682",
    "order_status": "UNPAID",
    "update_time": 1779359495
  }
}
```

**Các trạng thái TikTok:** `UNPAID` → `AWAITING_SHIPMENT` → `IN_TRANSIT` → `DELIVERED` → `COMPLETED` / `CANCELLED` / `RETURN_REQUESTED` / `RETURN_IN_PROGRESS`

---

## Endpoints

| Method | Path               | Mô tả                        |
|--------|--------------------|------------------------------|
| POST   | `/webhook/shopee`  | Nhận webhook từ Shopee       |
| POST   | `/webhook/tiktok`  | Nhận webhook từ TikTok Shop  |
| GET    | `/health`          | Kiểm tra server còn sống     |

---

## Test thủ công

```bash
# Test Shopee webhook
curl -X POST http://localhost:8000/webhook/shopee \
  -H "Content-Type: application/json" \
  -d '{"code":3,"timestamp":1660123127,"shop_id":727720655,"data":{"ordersn":"TEST001","status":"UNPAID","completed_scenario":"","update_time":1660123127,"items":[]}}'

# Test TikTok webhook
curl -X POST http://localhost:8000/webhook/tiktok \
  -H "Content-Type: application/json" \
  -d '{"type":1,"tts_notification_id":"123","shop_id":"456","timestamp":1779415414,"data":{"is_on_hold_order":false,"order_id":"789","order_status":"UNPAID","update_time":1779415414}}'
```