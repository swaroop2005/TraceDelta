"""Load generator + incident timeline driver.

Drives realistic traffic through checkout-service and scripts the controlled
incident so SigNoz shows a clean before/after:

    1. baseline healthy traffic
    2. deployment marker (checkout-service@v2.4.1)  <- correlation bait
    3. shortly after, flip the payment provider into timeout mode
    4. sustained 502s + retries until stopped

    uv run python demo/loadgen.py
"""

from __future__ import annotations

import os
import time

import httpx

CHECKOUT = os.getenv("CHECKOUT_URL", "http://localhost:8080")
PAYMENT = os.getenv("PAYMENT_URL", "http://localhost:8081")
BASELINE_SECONDS = int(os.getenv("BASELINE_SECONDS", "20"))
DEPLOY_LEAD_SECONDS = int(os.getenv("DEPLOY_LEAD_SECONDS", "6"))
RPS = float(os.getenv("RPS", "8"))


def hit():
    try:
        r = httpx.post(f"{CHECKOUT}/checkout", timeout=8.0)
        return r.status_code
    except Exception:  # noqa: BLE001
        return 0


def main():
    interval = 1.0 / RPS
    ok = fail = 0
    print(f"[loadgen] baseline traffic for {BASELINE_SECONDS}s …")
    t0 = time.time()
    while time.time() - t0 < BASELINE_SECONDS:
        (ok, fail) = (ok + 1, fail) if hit() == 200 else (ok, fail + 1)
        time.sleep(interval)

    print("[loadgen] emitting deploy marker checkout-service@v2.4.1")
    httpx.post(f"{CHECKOUT}/admin/deploy", timeout=5.0)
    time.sleep(DEPLOY_LEAD_SECONDS)

    print("[loadgen] injecting incident: payment provider now times out")
    httpx.post(f"{PAYMENT}/admin/incident", params={"on": 1}, timeout=5.0)

    print("[loadgen] sustaining incident traffic (Ctrl-C to stop) …")
    try:
        while True:
            (ok, fail) = (ok + 1, fail) if hit() == 200 else (ok, fail + 1)
            if (ok + fail) % 20 == 0:
                print(f"[loadgen] ok={ok} fail={fail}")
            time.sleep(interval)
    except KeyboardInterrupt:
        print(f"\n[loadgen] done. ok={ok} fail={fail}")


if __name__ == "__main__":
    main()
