import threading
import time
from dataclasses import dataclass
from app.domain.contracts import RateLimitConfig


@dataclass
class BucketState:
    tokens: float
    last_refill: float
    capacity: int
    refill_rate_per_sec: float


class TokenBucketLimiter:
    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._buckets: dict[str, BucketState] = {}

    def acquire(self, tool_name: str, config: RateLimitConfig) -> tuple[bool, float, float]:
        with self._lock:
            now = self._clock()
            bucket = self._buckets.get(tool_name)
            if bucket is None:
                bucket = BucketState(
                    tokens=float(config.capacity),
                    last_refill=now,
                    capacity=config.capacity,
                    refill_rate_per_sec=config.refill_rate_per_sec,
                )
                self._buckets[tool_name] = bucket

            elapsed = max(0.0, now - bucket.last_refill)
            bucket.tokens = min(
                float(bucket.capacity),
                bucket.tokens + elapsed * bucket.refill_rate_per_sec,
            )
            bucket.last_refill = now

            if bucket.tokens >= 1.0:
                bucket.tokens -= 1.0
                return True, 0.0, round(bucket.tokens, 3)

            needed = 1.0 - bucket.tokens
            retry_after = needed / bucket.refill_rate_per_sec if bucket.refill_rate_per_sec > 0 else 60.0
            return False, round(retry_after, 3), round(bucket.tokens, 3)

    def snapshot(self) -> dict[str, dict[str, float]]:
        with self._lock:
            return {
                name: {
                    "tokens": round(b.tokens, 3),
                    "capacity": b.capacity,
                    "refill_rate_per_sec": b.refill_rate_per_sec,
                }
                for name, b in self._buckets.items()
            }
