"""Conservation de la précision après écriture puis relecture Parquet."""
from decimal import Decimal
import pandas as pd, pytest
pa = pytest.importorskip("pyarrow")

def roundtrip(tmp_path, monkeypatch, df, schema=None):
    monkeypatch.setenv("MDATA_LOCAL", str(tmp_path)); monkeypatch.delenv("R2_ACCOUNT_ID", raising=False)
    from mdata.storage import Store
    st = Store(); st.put_parquet("t/x.parquet", df, schema=schema)
    assert st.size("t/x.parquet") > 0
    return pd.read_parquet(tmp_path / "t/x.parquet")

def test_sec_valeurs_exactes(tmp_path, monkeypatch):
    from collectors.sec_facts import exact, schema
    vals = [144552821000000000, 9007199254740993, -1.23456789, 0.1, None]          # > 2^53, négatif, décimal non binaire
    row = {c: "x" for c in ["cik", "entity", "taxonomy", "concept", "unit", "start", "end", "fp", "form", "filed", "accn", "frame",
                            "source", "source_url", "published_at", "collected_at", "run_id"]}
    df = pd.DataFrame([{**row, "value": exact(v), "fy": 2025} for v in vals])
    out = roundtrip(tmp_path, monkeypatch, df, schema())
    assert out["value"].tolist()[:4] == [Decimal("144552821000000000"), Decimal("9007199254740993"), Decimal("-1.23456789"), Decimal("0.1")]
    assert out["value"].isna().tolist()[4]

def test_float64_ne_perd_pas_les_cours(tmp_path, monkeypatch):
    df = pd.DataFrame({"close": [123.456789012345, 0.000012345678], "volume": [1.5e12, 3.0]})
    out = roundtrip(tmp_path, monkeypatch, df)
    assert out["close"].tolist() == df["close"].tolist() and out["volume"].tolist() == df["volume"].tolist()

def test_schema_crypto(tmp_path, monkeypatch):
    from collectors.coingecko import typed, schema, NUM_MARKETS, TXT_MARKETS
    raw = pd.DataFrame([{"id": "btc", "symbol": "btc", "name": "Bitcoin", "fully_diluted_valuation": 1288131705655672320, "current_price": 1.5,
                         "date": "2026-12-14", "source": "s", "source_url": "u", "published_at": "p", "collected_at": "c", "run_id": "r"}])
    out = roundtrip(tmp_path, monkeypatch, typed(raw, NUM_MARKETS, TXT_MARKETS), schema(NUM_MARKETS, TXT_MARKETS))
    assert out["fully_diluted_valuation"].dtype == "float64" and out["current_price"][0] == 1.5
