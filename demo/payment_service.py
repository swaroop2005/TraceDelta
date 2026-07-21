"""payment-service — charges an external payment provider (simulated stripe).

Normal behaviour: charges succeed fast. During the incident the external provider
times out, so the service retries up to 3× and then fails; every attempt is a
`stripe.charge` span and the failures increment timeout/retry metrics. Toggle the
incident with `POST /admin/incident?on=1`.
"""

from __future__ import annotations

import asyncio
import os
import random

from fastapi import FastAPI, Response
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

from demo.common import setup

tracer, meter, log = setup(os.getenv("OTEL_SERVICE_NAME", "payment-service"))
app = FastAPI(title="payment-service")
FastAPIInstrumentor.instrument_app(app)

_charges = meter.create_counter("payment.charge.attempts")
_timeouts = meter.create_counter("payment.stripe.timeouts")
_retries = meter.create_counter("payment.charge.retries")

STATE = {"incident": os.getenv("START_INCIDENT", "0") == "1"}
MAX_RETRIES = 3


async def _stripe_charge(attempt: int) -> bool:
    with tracer.start_as_current_span("stripe.charge") as span:
        span.set_attribute("payment.provider", "stripe")
        span.set_attribute("payment.attempt", attempt)
        if STATE["incident"]:
            # Provider hangs then times out.
            await asyncio.sleep(0.4)
            span.set_attribute("error", True)
            span.set_attribute("rpc.grpc.status_code", "DEADLINE_EXCEEDED")
            span.record_exception(TimeoutError("stripe.charge DEADLINE_EXCEEDED"))
            _timeouts.add(1, {"provider": "stripe"})
            return False
        await asyncio.sleep(0.02 + random.random() * 0.03)
        return True


@app.post("/charge")
async def charge(response: Response):
    _charges.add(1)
    with tracer.start_as_current_span("payment.charge") as span:
        for attempt in range(1, MAX_RETRIES + 1):
            ok = await _stripe_charge(attempt)
            if ok:
                span.set_attribute("payment.retries", attempt - 1)
                return {"status": "charged", "attempts": attempt}
            if attempt < MAX_RETRIES:
                _retries.add(1)
        span.set_attribute("error", True)
        span.set_attribute("payment.retries", MAX_RETRIES)
        log.error("charge failed trace=%s user=jane.doe@acme.com auth=Bearer sk-live_9fJ2kLmNQ7 "
                  "upstream=stripe err=DEADLINE_EXCEEDED attempt=%d",
                  format(trace.get_current_span().get_span_context().trace_id, "032x"), MAX_RETRIES)
        response.status_code = 502
        return {"status": "failed", "reason": "stripe timeout after retries"}


@app.post("/admin/incident")
def incident(on: int = 1):
    STATE["incident"] = bool(on)
    log.warning("incident state set to %s", STATE["incident"])
    return {"incident": STATE["incident"]}


@app.get("/healthz")
def healthz():
    return {"ok": True, "incident": STATE["incident"]}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8081")))
