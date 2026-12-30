import pytest

from app.domain.redaction import SENSITIVE_KEYS, redact_payload


@pytest.mark.parametrize("key", sorted(SENSITIVE_KEYS))
def test_redacts_every_configured_sensitive_key(key):
    data = {key: "super-secret-value", "safe": "ok"}
    result = redact_payload(data)
    assert result[key] == "[REDACTED]"
    assert result["safe"] == "ok"


@pytest.mark.parametrize("variant", ["API_KEY", "Api_Key", "AUTHORIZATION", "Password", "Credit_Card"])
def test_redaction_is_case_insensitive(variant):
    assert redact_payload({variant: "secret"})[variant] == "[REDACTED]"


def test_redacts_deeply_nested_dicts_and_lists():
    payload = {
        "meta": {"request_id": "req-1", "tokens_used": 70},
        "headers": [{"authorization": "Bearer abc"}, {"x-trace": "123"}],
        "nested": {"creds": {"secret": "s1", "token": "t1"}},
    }
    redacted = redact_payload(payload)
    assert redacted["meta"]["tokens_used"] == 70  # must NOT false-positive on "tokens_used"
    assert redacted["headers"][0]["authorization"] == "[REDACTED]"
    assert redacted["headers"][1]["x-trace"] == "123"
    assert redacted["nested"]["creds"]["secret"] == "[REDACTED]"
    assert redacted["nested"]["creds"]["token"] == "[REDACTED]"


def test_does_not_mutate_original_payload():
    original = {"api_key": "raw-value", "items": [{"password": "pw"}]}
    redacted = redact_payload(original)
    assert original["api_key"] == "raw-value"
    assert original["items"][0]["password"] == "pw"
    assert redacted["api_key"] == "[REDACTED]"


@pytest.mark.parametrize("value", [None, "plain", 123, 45.6, True])
def test_primitives_pass_through_unchanged(value):
    assert redact_payload(value) == value
