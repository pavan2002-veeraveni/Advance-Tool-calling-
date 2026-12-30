import time
from typing import Any
from app.domain.contracts import (
    RateLimitConfig,
    ToolContract,
    ToolRegistry,
    TransientToolError,
)

CUSTOMER_DB: dict[str, dict[str, Any]] = {
    "CUST-1001": {
        "customer_id": "CUST-1001",
        "name": "Asha Rao",
        "tier": "gold",
        "last_invoice_id": "INV-9001",
        "last_invoice_amount": 200.0,
    },
    "CUST-2002": {
        "customer_id": "CUST-2002",
        "name": "Ravi Kumar",
        "tier": "standard",
        "last_invoice_id": "INV-9002",
        "last_invoice_amount": 100.0,
    },
}

REFUND_LEDGER: list[dict[str, Any]] = []
TRANSIENT_FAIL_COUNTER: dict[str, int] = {}


def lookup_customer_account(customer_id: str) -> dict[str, Any]:
    record = CUSTOMER_DB.get(customer_id)
    if not record:
        raise ValueError(f"Customer '{customer_id}' not found")
    return dict(record)


def calculate_refund_quote(
    customer_id: str, invoice_id: str, invoice_amount: float, tier: str
) -> dict[str, Any]:
    rate = 0.25 if tier == "gold" else 0.10
    refund_amount = round(invoice_amount * rate, 2)
    return {
        "quote_id": f"QT-{invoice_id}",
        "customer_id": customer_id,
        "invoice_id": invoice_id,
        "refund_amount": refund_amount,
        "currency": "USD",
    }


def issue_refund_credit(
    quote_id: str,
    customer_id: str,
    refund_amount: float,
    currency: str,
    simulate_transient_failures: int = 0,
    simulate_sleep_sec: float = 0.0,
    corrupt_output: bool = False,
) -> dict[str, Any]:
    if simulate_sleep_sec > 0:
        time.sleep(simulate_sleep_sec)

    if simulate_transient_failures > 0:
        seen = TRANSIENT_FAIL_COUNTER.get(quote_id, 0)
        if seen < simulate_transient_failures:
            TRANSIENT_FAIL_COUNTER[quote_id] = seen + 1
            raise TransientToolError(f"Upstream payment gateway 503 (attempt {seen + 1})")

    if corrupt_output:
        return {"unexpected_field": "bad_payload"}

    entry = {
        "refund_id": f"RF-{len(REFUND_LEDGER) + 1:04d}",
        "quote_id": quote_id,
        "customer_id": customer_id,
        "refund_amount": refund_amount,
        "currency": currency,
        "status": "credited",
    }
    REFUND_LEDGER.append(entry)
    return entry


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()

    registry.register(
        ToolContract(
            name="lookup_customer_account",
            version="1.0.0",
            description="Read customer profile, loyalty tier, and latest invoice.",
            fn=lookup_customer_account,
            input_schema={
                "type": "object",
                "properties": {"customer_id": {"type": "string", "minLength": 4}},
                "required": ["customer_id"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string"},
                    "name": {"type": "string"},
                    "tier": {"type": "string"},
                    "last_invoice_id": {"type": "string"},
                    "last_invoice_amount": {"type": "number"},
                },
                "required": ["customer_id", "name", "tier", "last_invoice_id", "last_invoice_amount"],
            },
            side_effect=False,
            timeout_sec=2.0,
            idempotency_required=False,
            rate_limit=RateLimitConfig(capacity=5, refill_rate_per_sec=1.0),
        )
    )

    registry.register(
        ToolContract(
            name="calculate_refund_quote",
            version="1.0.0",
            description="Compute tier-adjusted refund quote from invoice data.",
            fn=calculate_refund_quote,
            input_schema={
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string"},
                    "invoice_id": {"type": "string"},
                    "invoice_amount": {"type": "number", "minimum": 0.01},
                    "tier": {"type": "string", "enum": ["gold", "standard"]},
                },
                "required": ["customer_id", "invoice_id", "invoice_amount", "tier"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "quote_id": {"type": "string"},
                    "customer_id": {"type": "string"},
                    "invoice_id": {"type": "string"},
                    "refund_amount": {"type": "number"},
                    "currency": {"type": "string"},
                },
                "required": ["quote_id", "customer_id", "invoice_id", "refund_amount", "currency"],
            },
            side_effect=False,
            timeout_sec=2.0,
            idempotency_required=False,
            rate_limit=RateLimitConfig(capacity=5, refill_rate_per_sec=1.0),
        )
    )

    registry.register(
        ToolContract(
            name="issue_refund_credit",
            version="1.0.0",
            description="Write a refund credit to the customer ledger (side-effecting, requires approval).",
            fn=issue_refund_credit,
            input_schema={
                "type": "object",
                "properties": {
                    "quote_id": {"type": "string"},
                    "customer_id": {"type": "string"},
                    "refund_amount": {"type": "number", "minimum": 0.01},
                    "currency": {"type": "string"},
                    "simulate_transient_failures": {"type": "integer", "minimum": 0},
                    "simulate_sleep_sec": {"type": "number", "minimum": 0},
                    "corrupt_output": {"type": "boolean"},
                },
                "required": ["quote_id", "customer_id", "refund_amount", "currency"],
                "additionalProperties": False,
            },
            output_schema={
                "type": "object",
                "properties": {
                    "refund_id": {"type": "string"},
                    "quote_id": {"type": "string"},
                    "customer_id": {"type": "string"},
                    "refund_amount": {"type": "number"},
                    "currency": {"type": "string"},
                    "status": {"type": "string"},
                },
                "required": ["refund_id", "quote_id", "customer_id", "refund_amount", "currency", "status"],
            },
            side_effect=True,
            timeout_sec=1.0,
            idempotency_required=True,
            rate_limit=RateLimitConfig(capacity=2, refill_rate_per_sec=0.5),
        )
    )

    return registry
