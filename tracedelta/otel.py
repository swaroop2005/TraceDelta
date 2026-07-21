"""TraceDelta self-instrumentation — emit OpenTelemetry back into SigNoz.

This closes the blueprint's loop (§15): SigNoz supplies evidence, TraceDelta
builds capsules, and TraceDelta reports its own reuse / latency / savings as
telemetry so SigNoz dashboards can show whether AI operations are getting
cheaper. If no OTLP endpoint is configured, everything degrades to a no-op so
local runs and tests need no collector.
"""

from __future__ import annotations

import os
from contextlib import contextmanager

_tracer = None
_meter = None
_counters: dict = {}


def init_telemetry(service_name: str = "tracedelta-mcp") -> None:
    global _tracer, _meter
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return
    try:
        from opentelemetry import metrics, trace
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": service_name})
        tp = TracerProvider(resource=resource)
        tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(tp)
        reader = PeriodicExportingMetricReader(OTLPMetricExporter())
        metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))
        _tracer = trace.get_tracer("tracedelta")
        _meter = metrics.get_meter("tracedelta")
    except Exception:
        # Never let telemetry setup break the product.
        _tracer = None
        _meter = None


@contextmanager
def span(name: str, **attrs):
    if _tracer is None:
        yield None
        return
    with _tracer.start_as_current_span(name) as sp:
        for k, v in attrs.items():
            try:
                sp.set_attribute(k, v)
            except Exception:
                pass
        yield sp


def counter(name: str, value: int = 1, **attrs) -> None:
    if _meter is None:
        return
    c = _counters.get(name)
    if c is None:
        c = _meter.create_counter(name)
        _counters[name] = c
    try:
        c.add(value, attrs)
    except Exception:
        pass
