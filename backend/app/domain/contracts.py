import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable
import jsonschema


class ToolContractError(Exception):
    """Permanent validation or contract error (do not retry)."""


class TransientToolError(Exception):
    """Transient downstream error eligible for bounded exponential backoff."""


class ToolTimeoutError(Exception):
    """Raised when a tool exceeds its configured per-call timeout."""


class RateLimitExceededError(Exception):
    def __init__(self, tool_name: str, retry_after: float):
        self.tool_name = tool_name
        self.retry_after = round(retry_after, 3)
        super().__init__(f"Rate limit exceeded for '{tool_name}'. Retry after {self.retry_after}s.")


class ApprovalRequiredError(Exception):
    """Raised when a side-effecting tool lacks exact-action approval."""


@dataclass(frozen=True)
class RateLimitConfig:
    capacity: int = 5
    refill_rate_per_sec: float = 1.0


@dataclass
class ToolContract:
    name: str
    version: str
    description: str
    fn: Callable[..., dict[str, Any]]
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    side_effect: bool = False
    timeout_sec: float = 5.0
    idempotency_required: bool = False
    rate_limit: RateLimitConfig = field(default_factory=RateLimitConfig)

    def validate_input(self, args: dict[str, Any]) -> None:
        try:
            jsonschema.validate(instance=args, schema=self.input_schema)
        except jsonschema.ValidationError as exc:
            raise ToolContractError(f"Invalid arguments for '{self.name}': {exc.message}") from exc

    def validate_output(self, output: Any) -> dict[str, Any]:
        if not isinstance(output, dict):
            raise ToolContractError(f"Tool '{self.name}' returned non-object output (quarantined).")
        try:
            jsonschema.validate(instance=output, schema=self.output_schema)
        except jsonschema.ValidationError as exc:
            raise ToolContractError(
                f"Output validation failed for '{self.name}' (quarantined): {exc.message}"
            ) from exc
        return output


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolContract] = {}

    def register(self, contract: ToolContract) -> None:
        if contract.timeout_sec <= 0:
            raise ToolContractError(f"Tool '{contract.name}' must declare timeout_sec > 0.")
        if contract.rate_limit.capacity < 1:
            raise ToolContractError(f"Tool '{contract.name}' must declare rate_limit.capacity >= 1.")
        if contract.rate_limit.refill_rate_per_sec < 0:
            raise ToolContractError(f"Tool '{contract.name}' must declare rate_limit.refill_rate_per_sec >= 0.")
        self._tools[contract.name] = contract

    def get(self, name: str) -> ToolContract:
        if name not in self._tools:
            raise ToolContractError(f"Unknown or unallowlisted tool: '{name}'")
        return self._tools[name]

    def list_all(self) -> list[ToolContract]:
        return list(self._tools.values())


def compute_action_digest(tool_name: str, args: dict[str, Any]) -> str:
    canonical = json.dumps({"tool": tool_name, "args": args}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
