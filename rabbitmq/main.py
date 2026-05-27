import json
import pika
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any

app = FastAPI(title="Webhook Service")

RABBITMQ_URL = "amqp://guest:guest@localhost:5672/"
SHOPEE_QUEUE = "shopee_orders"
TIKTOK_QUEUE = "tiktok_orders"


# ── Pydantic models ──────────────────────────────────────────────

class ShopeeOrderData(BaseModel):
    ordersn: str
    status: str
    completed_scenario: str = ""
    update_time: int
    items: list = []

class ShopeeWebhook(BaseModel):
    code: int
    timestamp: int
    shop_id: int
    data: ShopeeOrderData


class TikTokOrderData(BaseModel):
    is_on_hold_order: bool
    order_id: str
    order_status: str
    update_time: int

class TikTokWebhook(BaseModel):
    type: int
    tts_notification_id: str
    shop_id: str
    timestamp: int
    data: TikTokOrderData


# ── RabbitMQ helper ──────────────────────────────────────────────

def publish_to_queue(queue_name: str, message: dict):
    connection = pika.BlockingConnection(pika.URLParameters(RABBITMQ_URL))
    channel = connection.channel()
    channel.queue_declare(queue=queue_name, durable=True)
    channel.basic_publish(
        exchange="",
        routing_key=queue_name,
        body=json.dumps(message),
        properties=pika.BasicProperties(delivery_mode=2),  # persistent
    )
    connection.close()


# ── Endpoints ────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/webhook/shopee")
def shopee_webhook(payload: ShopeeWebhook):
    try:
        publish_to_queue(SHOPEE_QUEUE, payload.model_dump())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RabbitMQ error: {e}")

    print(f"[Shopee] order={payload.data.ordersn} status={payload.data.status}")
    return {"received": True, "ordersn": payload.data.ordersn}


@app.post("/webhook/tiktok")
def tiktok_webhook(payload: TikTokWebhook):
    try:
        publish_to_queue(TIKTOK_QUEUE, payload.model_dump())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RabbitMQ error: {e}")

    print(f"[TikTok] order={payload.data.order_id} status={payload.data.order_status}")
    return {"received": True, "order_id": payload.data.order_id}