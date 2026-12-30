from typing import Any


class DeterministicMockProvider:
    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text.split()) * 2)

    def plan(self, goal: str) -> tuple[list[dict[str, Any]], int]:
        tokens = self.estimate_tokens(goal) + 60
        lower = goal.lower()

        if "too many steps" in lower:
            steps = [
                {
                    "step_index": i,
                    "tool_name": "lookup_customer_account",
                    "arguments": {"customer_id": "CUST-1001"},
                    "input_bindings": {},
                }
                for i in range(10)
            ]
            return steps, tokens

        customer_id = "CUST-2002" if "cust-2002" in lower else "CUST-1001"
        extra_write_args: dict[str, Any] = {}
        if "transient" in lower:
            extra_write_args["simulate_transient_failures"] = 2
        if "timeout" in lower:
            extra_write_args["simulate_sleep_sec"] = 2.0
        if "corrupt" in lower:
            extra_write_args["corrupt_output"] = True

        plan = [
            {
                "step_index": 0,
                "tool_name": "lookup_customer_account",
                "arguments": {"customer_id": customer_id},
                "input_bindings": {},
            },
            {
                "step_index": 1,
                "tool_name": "calculate_refund_quote",
                "arguments": {},
                "input_bindings": {
                    "customer_id": "$step_0.customer_id",
                    "invoice_id": "$step_0.last_invoice_id",
                    "invoice_amount": "$step_0.last_invoice_amount",
                    "tier": "$step_0.tier",
                },
            },
            {
                "step_index": 2,
                "tool_name": "issue_refund_credit",
                "arguments": extra_write_args,
                "input_bindings": {
                    "quote_id": "$step_1.quote_id",
                    "customer_id": "$step_1.customer_id",
                    "refund_amount": "$step_1.refund_amount",
                    "currency": "$step_1.currency",
                },
            },
        ]
        return plan, tokens
