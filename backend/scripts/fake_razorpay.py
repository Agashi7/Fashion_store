"""A tiny stand-in for Razorpay's REST API, for the frontend e2e suite only.

    python -m scripts.fake_razorpay --port 9099

Point the backend at it with RAZORPAY_API_BASE_URL=http://localhost:9099/v1
(the setting is refused in staging/production). It implements just what the
app calls: create order and refund. It never validates credentials and keeps
nothing across restarts. The e2e specs play the part of Razorpay's webhook
themselves, signing it with RAZORPAY_WEBHOOK_SECRET.
"""
import argparse
import uuid

import uvicorn
from fastapi import FastAPI, Request

app = FastAPI(title="fake-razorpay")


def _id(prefix: str) -> str:
    # Random, not a counter: a restarted fake must never reuse an id a persisted DB already holds.
    return f"{prefix}_fake{uuid.uuid4().hex[:14]}"


@app.post("/v1/orders")
async def create_order(request: Request) -> dict:
    body = await request.json()
    return {"id": _id("order"), "amount": body["amount"], "currency": body.get("currency", "INR"),
            "receipt": body.get("receipt"), "status": "created"}


@app.post("/v1/payments/{payment_id}/refund")
async def refund(payment_id: str, request: Request) -> dict:
    body = await request.json()
    return {"id": _id("rfnd"), "payment_id": payment_id, "amount": body["amount"], "status": "processed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9099)
    uvicorn.run(app, host="127.0.0.1", port=parser.parse_args().port, log_level="warning")
