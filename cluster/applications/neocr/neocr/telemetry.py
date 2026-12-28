import opentelemetry.metrics
import opentelemetry.trace

import neocr.context_logging

tracer = opentelemetry.trace.get_tracer("neocr")
meter = opentelemetry.metrics.get_meter("neocr")
logger = neocr.context_logging.getLogger("neocr")
