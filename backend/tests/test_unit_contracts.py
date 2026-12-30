import pytest

from app.domain.contracts import (
    RateLimitConfig,
    RateLimitExceededError,
    ToolContract,
    ToolContractError,
    ToolRegistry,
    TransientToolError,
    compute_action_digest,
)
from app.tools.builtin_tools import (
    REFUND_LEDGER,
    TRANSIENT_FAIL_COUNTER,
    build_default_registry,
    calculate_refund_quote,
    issue_refund_credit,
    lookup_customer_account,
)


class TestToolContractAndRegistry:
    def test_builtin_registry_exposes_expected_tools(self):
        reg = build_default_registry()
        assert [t.name for t in reg.list_all()] == [
            "lookup_customer_account",
            "calculate_refund_quote",
            "issue_refund_credit",
        ]

    def test_unregistered_tool_raises_contract_error(self):
        reg = build_default_registry()
        with pytest.raises(ToolContractError, match="Unknown or unallowlisted"):
            reg.get("shell_exec")

    @pytest.mark.parametrize(
        "timeout_sec,capacity,refill_rate,expected_msg",
        [
            (0.0, 1, 1.0, "timeout_sec"),
            (-2.5, 1, 1.0, "timeout_sec"),
            (1.0, 0, 1.0, "capacity"),
            (1.0, -3, 1.0, "capacity"),
            (1.0, 1, -0.1, "refill_rate_per_sec"),
        ],
    )
    def test_register_rejects_invalid_contract_bounds(
        self, timeout_sec, capacity, refill_rate, expected_msg
    ):
        reg = ToolRegistry()
        contract = ToolContract(
            name="invalid_tool",
            version="1.0.0",
            description="Invalid metadata",
            fn=lambda: {},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            timeout_sec=timeout_sec,
            rate_limit=RateLimitConfig(capacity=capacity, refill_rate_per_sec=refill_rate),
        )
        with pytest.raises(ToolContractError, match=expected_msg):
            reg.register(contract)

    def test_register_accepts_zero_refill_rate(self):
        reg = ToolRegistry()
        contract = ToolContract(
            name="fixed_quota_tool",
            version="1.0.0",
            description="Static bucket with zero refill",
            fn=lambda: {},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            timeout_sec=0.5,
            rate_limit=RateLimitConfig(capacity=1, refill_rate_per_sec=0.0),
        )
        reg.register(contract)
        assert reg.get("fixed_quota_tool").rate_limit.refill_rate_per_sec == 0.0

    @pytest.mark.parametrize(
        "bad_args",
        [
            {},
            {"customer_id": "ABC"},  # minLength: 4
            {"customer_id": 12345},  # wrong type
            {"customer_id": "CUST-1001", "extra": True},  # additionalProperties: False
        ],
    )
    def test_lookup_input_schema_rejects_invalid_payloads(self, bad_args):
        tool = build_default_registry().get("lookup_customer_account")
        with pytest.raises(ToolContractError, match="Invalid arguments"):
            tool.validate_input(bad_args)

    @pytest.mark.parametrize("bad_output", [None, "text", 42, True, ["list"]])
    def test_output_validation_quarantines_non_dict_values(self, bad_output):
        tool = build_default_registry().get("lookup_customer_account")
        with pytest.raises(ToolContractError, match="non-object output"):
            tool.validate_output(bad_output)

    def test_output_validation_quarantines_missing_required_field(self):
        tool = build_default_registry().get("issue_refund_credit")
        with pytest.raises(ToolContractError, match="quarantined"):
            tool.validate_output({"unexpected_field": "bad_payload"})

    def test_action_digest_is_canonical_and_collision_sensitive(self):
        a = compute_action_digest("issue_refund_credit", {"currency": "USD", "amount": 50.0})
        b = compute_action_digest("issue_refund_credit", {"amount": 50.0, "currency": "USD"})
        c = compute_action_digest("issue_refund_credit", {"amount": 50.01, "currency": "USD"})
        d = compute_action_digest("other_tool", {"amount": 50.0, "currency": "USD"})
        assert len(a) == 64
        assert a == b
        assert a != c
        assert a != d

    def test_rate_limit_exceeded_error_rounds_retry_after(self):
        err = RateLimitExceededError("issue_refund_credit", 1.23456)
        assert err.tool_name == "issue_refund_credit"
        assert err.retry_after == 1.235
        assert "1.235s" in str(err)


class TestBuiltinToolFunctions:
    def setup_method(self):
        REFUND_LEDGER.clear()
        TRANSIENT_FAIL_COUNTER.clear()

    def test_lookup_customer_account_returns_copy_not_reference(self):
        rec = lookup_customer_account("CUST-1001")
        rec["tier"] = "tampered"
        fresh = lookup_customer_account("CUST-1001")
        assert fresh["tier"] == "gold"

    def test_lookup_customer_account_unknown_raises_value_error(self):
        with pytest.raises(ValueError, match="not found"):
            lookup_customer_account("CUST-9999")

    @pytest.mark.parametrize(
        "tier,amount,expected",
        [
            ("gold", 200.0, 50.0),
            ("gold", 99.99, 25.0),
            ("standard", 100.0, 10.0),
            ("standard", 33.33, 3.33),
        ],
    )
    def test_calculate_refund_quote_tier_rates(self, tier, amount, expected):
        quote = calculate_refund_quote("CUST-1", "INV-1", amount, tier)
        assert quote["quote_id"] == "QT-INV-1"
        assert quote["refund_amount"] == expected
        assert quote["currency"] == "USD"

    def test_issue_refund_credit_appends_sequential_ids(self):
        r1 = issue_refund_credit("QT-1", "CUST-1001", 50.0, "USD")
        r2 = issue_refund_credit("QT-2", "CUST-2002", 10.0, "USD")
        assert r1["refund_id"] == "RF-0001"
        assert r2["refund_id"] == "RF-0002"
        assert len(REFUND_LEDGER) == 2

    def test_issue_refund_credit_transient_fault_simulation(self):
        with pytest.raises(TransientToolError, match="attempt 1"):
            issue_refund_credit("QT-TR", "CUST-1001", 50.0, "USD", simulate_transient_failures=2)
        with pytest.raises(TransientToolError, match="attempt 2"):
            issue_refund_credit("QT-TR", "CUST-1001", 50.0, "USD", simulate_transient_failures=2)
        result = issue_refund_credit("QT-TR", "CUST-1001", 50.0, "USD", simulate_transient_failures=2)
        assert result["status"] == "credited"
        assert len(REFUND_LEDGER) == 1

    def test_issue_refund_credit_corrupt_output_does_not_mutate_ledger(self):
        out = issue_refund_credit("QT-BAD", "CUST-1001", 50.0, "USD", corrupt_output=True)
        assert "unexpected_field" in out
        assert len(REFUND_LEDGER) == 0
