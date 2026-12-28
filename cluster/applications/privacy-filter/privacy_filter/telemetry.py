import opentelemetry.metrics
import opentelemetry.trace

import privacy_filter.context_logging

tracer = opentelemetry.trace.get_tracer("privacy-filter")
meter = opentelemetry.metrics.get_meter("privacy-filter")
logger = privacy_filter.context_logging.getLogger("privacy-filter")
