"""Research-only attribution of a revision: two-block Shapley decomposition."""
from dataclasses import dataclass
from datetime import datetime
import math
from .forecast_contract import Forecast, _aware

@dataclass(frozen=True)
class CrossEvaluation:
    data_id: str
    model_version: str
    value: float
    evaluated_at: datetime
    def __post_init__(self):
        _aware(self.evaluated_at)
        if not self.data_id or not self.model_version or not math.isfinite(self.value):
            raise ValueError("Invalid cross evaluation")

def attribute(old: Forecast, new: Forecast, data_only: CrossEvaluation | None,
              model_only: CrossEvaluation | None, as_of: datetime) -> dict:
    """Inputs must have independently verified provenance; no model is run here."""
    _aware(as_of)
    def target(f):
        return (f.asset_id,f.target_id,f.target_start_at,f.target_end_at)
    if target(old)!=target(new) or old.forecast_id==new.forecast_id:
        raise ValueError("Different target or forecast identity reused")
    if not old.issued_at<new.issued_at<=as_of:
        raise ValueError("Invalid revision chronology")
    base={"old_id":old.forecast_id,"new_id":new.forecast_id,"as_of":as_of.isoformat(),
          "method":"shapley_two_blocks_v1","unit":"return_decimal","delta":new.prediction-old.prediction}
    if not math.isfinite(base["delta"]):
        raise ValueError("Non-finite revision")
    if data_only is None or model_only is None:
        return {**base,"status":"cross_unavailable","data":None,"model":None}
    for x,ids in ((data_only,(new.input_snapshot_id,old.model_version)),
                  (model_only,(old.input_snapshot_id,new.model_version))):
        if (x.data_id,x.model_version)!=ids or not new.issued_at<=x.evaluated_at<=as_of:
            raise ValueError("Cross identity or evaluation time mismatch")
    p00,p10,p01,p11=old.prediction,data_only.value,model_only.value,new.prediction
    if old.input_snapshot_id==new.input_snapshot_id and (p10!=p00 or p01!=p11):
        raise ValueError("Unchanged data produced inconsistent output")
    if old.model_version==new.model_version and (p01!=p00 or p10!=p11):
        raise ValueError("Unchanged model produced inconsistent output")
    d=((p10-p00)+(p11-p01))/2
    m=((p01-p00)+(p11-p10))/2
    closure=(d+m)-base["delta"]
    if not all(map(math.isfinite,(d,m,closure))) or not math.isclose(d+m,base["delta"],rel_tol=1e-10,abs_tol=1e-12):
        raise ValueError("Attribution does not close")
    return {**base,"status":"computed","data":d,"model":m,"closure":closure,
            "p00":p00,"p10":p10,"p01":p01,"p11":p11}
