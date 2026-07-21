"""Shared OpenTelemetry setup for the demo services.

Each service is its own process with its own OTEL_SERVICE_NAME, so SigNoz sees
distinct `checkout-service` and `payment-service` entries with distributed traces
flowing between them. Traces, metrics, and logs are exported over OTLP/HTTP to the
collector (OTEL_EXPORTER_OTLP_ENDPOINT). If no endpoint is set the SDK still runs
locally; nothing crashes.
"""

from __future__ import annotations

import logging
import os

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def setup(service_name: str):
    resource = Resource.create(
        {"service.name": service_name, "deployment.environment": os.getenv("ENV", "production")}
    )

    tp = TracerProvider(resource=resource)
    tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(tp)

    reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=5000)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))

    lp = LoggerProvider(resource=resource)
    lp.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(lp)
    handler = LoggingHandler(level=logging.INFO, logger_provider=lp)
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)

    return trace.get_tracer(service_name), metrics.get_meter(service_name), logging.getLogger(service_name)
