"""Experimental interval calibration; no orders, persistence or market-calendar inference."""
from dataclasses import dataclass
import math
from .forecast_contract import Forecast, Actual, score

@dataclass(frozen=True)
class Interval:
    forecast: Forecast
    lower: float
    upper: float
    version: str

    def __post_init__(self):
        if not self.version or not all(map(math.isfinite, (self.lower, self.upper))) or self.lower > self.upper:
            raise ValueError("Invalid interval")

def resolve(interval: Interval, actual: Actual | None, as_of):
    result = score(interval.forecast, actual, as_of)
    result["interval_version"] = interval.version
    if result["status"] == "scored":
        result["hit"] = int(interval.lower <= actual.value <= interval.upper)
        result["side"] = "lower" if actual.value < interval.lower else "upper" if actual.value > interval.upper else None
        result["width"] = interval.upper - interval.lower
        if not math.isfinite(result["width"]):
            raise ValueError("Non-finite interval width")
        # Central 95% interval loss (Gneiting & Raftery, 2007, eq. 43).
        lower_penalty = 40.0 * max(interval.lower - actual.value, 0.0)
        upper_penalty = 40.0 * max(actual.value - interval.upper, 0.0)
        interval_loss = result["width"] + lower_penalty + upper_penalty
        if not all(map(math.isfinite, (lower_penalty, upper_penalty, interval_loss))):
            raise ValueError("Non-finite interval score")
        result.update(interval_loss_id="central_95_interval_score_v1",
                      interval_alpha=0.05, lower_penalty=lower_penalty,
                      upper_penalty=upper_penalty, interval_loss=interval_loss)
    return result

def _ll(zeros, ones, p):
    return (ones * math.log(p) if ones else 0.0) + (zeros * math.log1p(-p) if zeros else 0.0)

def diagnostic(hits):
    """95% coverage; input ordered on ONE prequalified contiguous asset/horizon segment.
    None marks a missing session. Never bridge gaps; no p-values or validation threshold.
    Caller must verify calendar, PIT, fixed interval policy and absence of overlap.
    """
    hits = list(hits)
    if any(v is not None and (type(v) is not int or v not in (0, 1)) for v in hits):
        raise ValueError("Expected 0, 1 or None")
    observed = [v for v in hits if v is not None]
    n = len(observed)
    result = {"n": n, "expected": len(hits), "coverage": sum(observed)/n if n else None,
              "lr_uc": None, "lr_ind": None, "lr_cc": None}
    counts = [0]*4
    for a,b in zip(hits, hits[1:]):
        if a is not None and b is not None:
            counts[2*a+b] += 1
    result.update(dict(zip(("n00","n01","n10","n11"),counts)))
    if n != len(hits) or n < 2:
        return dict(result, status="insufficient_contiguous_data")
    n00,n01,n10,n11 = counts
    zeros,ones = n00+n10,n01+n11
    if not (zeros and ones and n00+n01 and n10+n11):
        return dict(result, status="degenerate_transitions")
    pooled = _ll(zeros,ones,ones/(zeros+ones))
    null = _ll(zeros,ones,0.95)
    markov = _ll(n00,n01,n01/(n00+n01)) + _ll(n10,n11,n11/(n10+n11))
    uc = max(0.0,2*(pooled-null))
    ind = max(0.0,2*(markov-pooled))
    return dict(result, status="descriptive_lr_only", lr_uc=uc, lr_ind=ind, lr_cc=uc+ind)
