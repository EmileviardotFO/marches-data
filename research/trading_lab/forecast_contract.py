"""Research-only one-session forecast scoring contract v1; no orders or storage."""
from dataclasses import dataclass
from datetime import datetime
import math

TARGET = "open_to_close_return_decimal_v1"
LOSS = "squared_error_v1"

def _aware(*times):
    if any(t.tzinfo is None or t.utcoffset() is None for t in times):
        raise ValueError("Timezone-aware timestamps required")

@dataclass(frozen=True)
class Forecast:
    forecast_id: str
    asset_id: str
    issued_at: datetime
    cutoff_at: datetime
    target_start_at: datetime
    target_end_at: datetime
    model_version: str
    input_snapshot_id: str
    prediction: float
    target_id: str = TARGET

    def __post_init__(self):
        _aware(self.issued_at, self.cutoff_at, self.target_start_at, self.target_end_at)
        if not (self.cutoff_at <= self.issued_at < self.target_start_at < self.target_end_at):
            raise ValueError("Forecast chronology")
        if self.target_id != TARGET or not math.isfinite(self.prediction):
            raise ValueError("Invalid target or prediction")
        if not all((self.forecast_id, self.asset_id, self.model_version, self.input_snapshot_id)):
            raise ValueError("Missing versioned identity")

@dataclass(frozen=True)
class Actual:
    asset_id: str
    target_start_at: datetime
    target_end_at: datetime
    available_at: datetime
    version: str
    value: float
    target_id: str = TARGET

    def __post_init__(self):
        _aware(self.target_start_at, self.target_end_at, self.available_at)
        if not self.target_start_at < self.target_end_at <= self.available_at or not self.version or not math.isfinite(self.value):
            raise ValueError("Invalid outcome chronology or version")

def score(forecast: Forecast, actual: Actual | None, as_of: datetime) -> dict:
    """Pure scorer, not evidence that caller supplied correct PIT timestamps."""
    _aware(as_of)
    if as_of < forecast.issued_at:
        raise ValueError("Resolution before issue")
    if actual is not None and (actual.asset_id, actual.target_id, actual.target_start_at, actual.target_end_at) != (
            forecast.asset_id, forecast.target_id, forecast.target_start_at, forecast.target_end_at):
        raise ValueError("Outcome does not match forecast target")
    if actual is None or actual.available_at > as_of:
        return {"forecast_id":forecast.forecast_id, "status":"pending", "resolved_at":None}
    residual = actual.value - forecast.prediction
    loss = residual**2
    baseline_loss = actual.value**2
    if not all(map(math.isfinite, (residual, loss, baseline_loss))):
        raise ValueError("Non-finite score")
    return {"forecast_id":forecast.forecast_id, "status":"scored", "actual_version":actual.version,
            "actual_available_at":actual.available_at.isoformat(), "resolved_at":as_of.isoformat(),
            "target_id":forecast.target_id, "loss_id":LOSS, "residual":residual, "loss":loss,
            "baseline_loss":baseline_loss, "mae_descriptive":abs(residual)}
