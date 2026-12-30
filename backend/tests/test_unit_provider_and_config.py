import pytest

from app.config import Settings
from app.infrastructure.provider import DeterministicMockProvider


class TestDeterministicMockProvider:
    def setup_method(self):
        self.provider = DeterministicMockProvider()

    def test_estimate_tokens_scales_with_words_and_floors_at_one(self):
        assert self.provider.estimate_tokens("") == 1
        assert self.provider.estimate_tokens("hello") == 2
        assert self.provider.estimate_tokens("one two three four") == 8

    def test_default_plan_builds_three_dependent_steps(self):
        plan, tokens = self.provider.plan("Process refund for CUST-1001")
        assert len(plan) == 3
        assert tokens == self.provider.estimate_tokens("Process refund for CUST-1001") + 60
        assert [s["tool_name"] for s in plan] == [
            "lookup_customer_account",
            "calculate_refund_quote",
            "issue_refund_credit",
        ]
        assert plan[0]["arguments"] == {"customer_id": "CUST-1001"}
        assert plan[1]["input_bindings"] == {
            "customer_id": "$step_0.customer_id",
            "invoice_id": "$step_0.last_invoice_id",
            "invoice_amount": "$step_0.last_invoice_amount",
            "tier": "$step_0.tier",
        }
        assert plan[2]["input_bindings"] == {
            "quote_id": "$step_1.quote_id",
            "customer_id": "$step_1.customer_id",
            "refund_amount": "$step_1.refund_amount",
            "currency": "$step_1.currency",
        }

    def test_selects_cust_2002_case_insensitively(self):
        plan, _ = self.provider.plan("refund for cust-2002 please")
        assert plan[0]["arguments"]["customer_id"] == "CUST-2002"

    def test_too_many_steps_returns_ten_steps(self):
        plan, _ = self.provider.plan("Run too many steps")
        assert len(plan) == 10
        assert [s["step_index"] for s in plan] == list(range(10))

    @pytest.mark.parametrize(
        "keyword,expected_key,expected_value",
        [
            ("transient", "simulate_transient_failures", 2),
            ("timeout", "simulate_sleep_sec", 2.0),
            ("corrupt", "corrupt_output", True),
        ],
    )
    def test_fault_injection_keywords_populate_write_step_args(
        self, keyword, expected_key, expected_value
    ):
        plan, _ = self.provider.plan(f"Process refund {keyword}")
        assert plan[2]["arguments"][expected_key] == expected_value


class TestSettingsConfig:
    def test_env_overrides_defaults(self, monkeypatch):
        monkeypatch.setenv("MAX_STEPS_PER_RUN", "7")
        monkeypatch.setenv("TOKEN_BUDGET_PER_RUN", "2500")
        monkeypatch.setenv("MODEL_PROVIDER", "mock")
        cfg = Settings(_env_file=None)
        assert cfg.max_steps_per_run == 7
        assert cfg.token_budget_per_run == 2500
        assert cfg.model_provider == "mock"
        assert cfg.external_llm_api_key == ""

    @pytest.mark.parametrize(
        "raw_url,expected",
        [
            ("postgres://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
            ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
            ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
            ("sqlite:///./local.db", "sqlite:///./local.db"),
        ],
    )
    def test_normalizes_postgres_url_to_psycopg3(self, raw_url, expected):
        cfg = Settings(_env_file=None, database_url=raw_url)
        assert cfg.database_url == expected
