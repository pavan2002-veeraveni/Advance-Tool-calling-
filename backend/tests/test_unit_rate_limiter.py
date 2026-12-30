import concurrent.futures

from app.domain.contracts import RateLimitConfig
from app.domain.rate_limiter import TokenBucketLimiter


def test_initial_burst_allows_exact_capacity_then_throttles():
    clock = [0.0]
    limiter = TokenBucketLimiter(clock=lambda: clock[0])
    cfg = RateLimitConfig(capacity=3, refill_rate_per_sec=1.0)

    assert limiter.acquire("tool_a", cfg) == (True, 0.0, 2.0)
    assert limiter.acquire("tool_a", cfg) == (True, 0.0, 1.0)
    assert limiter.acquire("tool_a", cfg) == (True, 0.0, 0.0)
    allowed, retry_after, remaining = limiter.acquire("tool_a", cfg)
    assert allowed is False
    assert retry_after == 1.0
    assert remaining == 0.0


def test_fractional_refill_reports_accurate_retry_after():
    clock = [10.0]
    limiter = TokenBucketLimiter(clock=lambda: clock[0])
    cfg = RateLimitConfig(capacity=1, refill_rate_per_sec=0.5)  # 1 token every 2.0s

    assert limiter.acquire("write", cfg)[0] is True
    clock[0] += 0.5  # 0.25 tokens accrued; needs 0.75 more -> 1.5s wait
    allowed, retry_after, remaining = limiter.acquire("write", cfg)
    assert allowed is False
    assert retry_after == 1.5
    assert remaining == 0.25


def test_clock_moving_backward_never_removes_tokens():
    clock = [50.0]
    limiter = TokenBucketLimiter(clock=lambda: clock[0])
    cfg = RateLimitConfig(capacity=2, refill_rate_per_sec=1.0)

    assert limiter.acquire("tool", cfg) == (True, 0.0, 1.0)
    clock[0] = 10.0  # backward clock jump
    assert limiter.acquire("tool", cfg) == (True, 0.0, 0.0)


def test_refill_never_exceeds_bucket_capacity():
    clock = [0.0]
    limiter = TokenBucketLimiter(clock=lambda: clock[0])
    cfg = RateLimitConfig(capacity=2, refill_rate_per_sec=5.0)

    assert limiter.acquire("tool", cfg)[0] is True
    clock[0] += 1000.0
    snap = limiter.snapshot()
    assert snap["tool"]["tokens"] == 1.0
    assert limiter.acquire("tool", cfg) == (True, 0.0, 1.0)
    assert limiter.snapshot()["tool"]["tokens"] == 1.0


def test_zero_refill_rate_returns_60s_retry_after_fallback():
    limiter = TokenBucketLimiter(clock=lambda: 0.0)
    cfg = RateLimitConfig(capacity=1, refill_rate_per_sec=0.0)

    assert limiter.acquire("quota", cfg)[0] is True
    allowed, retry_after, remaining = limiter.acquire("quota", cfg)
    assert allowed is False
    assert retry_after == 60.0
    assert remaining == 0.0


def test_buckets_are_isolated_per_tool():
    limiter = TokenBucketLimiter(clock=lambda: 0.0)
    cfg = RateLimitConfig(capacity=1, refill_rate_per_sec=0.5)

    assert limiter.acquire("write_tool", cfg)[0] is True
    assert limiter.acquire("write_tool", cfg)[0] is False
    assert limiter.acquire("read_tool", cfg)[0] is True


def test_concurrent_acquires_respect_exact_capacity():
    limiter = TokenBucketLimiter(clock=lambda: 0.0)
    cfg = RateLimitConfig(capacity=4, refill_rate_per_sec=0.01)

    with concurrent.futures.ThreadPoolExecutor(max_workers=25) as pool:
        outcomes = list(pool.map(lambda _: limiter.acquire("shared", cfg)[0], range(25)))

    assert sum(outcomes) == 4
    assert outcomes.count(False) == 21
