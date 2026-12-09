import logging

logger = logging.getLogger(__name__)


def log_validation_error(endpoint: str, exc) -> None:
    """Log non-PII Pydantic validation failure summary (field paths and error types only)."""
    summary = [
        {
            "loc": ".".join(str(part) for part in err.get("loc", ())),
            "type": err.get("type"),
            "msg": err.get("msg"),
        }
        for err in exc.errors(include_url=False, include_input=False)[:5]
    ]
    logger.warning(
        "Backend schema validation failed: endpoint=%s errors=%s",
        endpoint,
        summary,
    )
