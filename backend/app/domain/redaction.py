from typing import Any

SENSITIVE_KEYS = {
    "api_key",
    "token",
    "secret",
    "password",
    "authorization",
    "ssn",
    "credit_card",
}


def redact_payload(data: Any) -> Any:
    if isinstance(data, dict):
        return {
            k: ("[REDACTED]" if k.lower() in SENSITIVE_KEYS else redact_payload(v))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [redact_payload(item) for item in data]
    return data
