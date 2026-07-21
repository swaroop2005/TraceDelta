"""checkout-service — the customer-facing entry point.

Each POST /checkout calls payment-service over HTTP (context propagates, so SigNoz
shows one distributed trace across both services). When payment fails, checkout
returns 502 — the symptom the investigation starts from.
"""

from __future__ import annotations

import os

import httpx
from fastapi import FastAPI, Response
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

from demo.common import setup

tracer, meter, log = setup(os.getenv("OTEL_SERVICE_NAME", "checkout-service"))
app = FastAPI(title="checkout-service")
FastAPIInstrumentor.instrument_app(app)
HTTPXClientInstrumentor().instrument()

PAYMENT_URL = os.getenv("PAYMENT_URL", "http://localhost:8081")
_checkouts = meter.create_counter("checkout.requests")
_failures = meter.create_counter("checkout.failures")


@app.post("/checkout")
async def checkout(response: Response):
    _checkouts.add(1)
    with tracer.start_as_current_span("checkout.process") as span:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.post(f"{PAYMENT_URL}/charge")
            if r.status_code != 200:
                span.set_attribute("http.route", "POST /checkout")
                span.set_attribute("error", True)
                _failures.add(1, {"status_code": "502"})
                log.error("checkout failed upstream=payment-service status=%d", r.status_code)
                response.status_code = 502
                return {"status": "failed", "upstream": r.json()}
            return {"status": "ok"}
        except Exception as e:  # noqa: BLE001
            span.set_attribute("error", True)
            _failures.add(1, {"status_code": "502"})
            log.error("checkout error: %s", e)
            response.status_code = 502
            return {"status": "error"}


@app.post("/admin/deploy")
def deploy(version: str = "checkout-service@v2.4.1"):
    """Emit a deployment marker (correlation bait for the investigation)."""
    with tracer.start_as_current_span("deployment") as span:
        span.set_attribute("deployment.version", version)
    log.warning("DEPLOY marker: %s rolled out", version)
    return {"deployed": version}


@app.get("/healthz")
def healthz():
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
