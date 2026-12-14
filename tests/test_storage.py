import os, pandas as pd
def test_local_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("MDATA_LOCAL", str(tmp_path)); monkeypatch.delenv("R2_ACCOUNT_ID", raising=False)
    from mdata.storage import Store
    from mdata.run import Run, write_by_year
    st = Store(); st.put_json("state/x.json", {"a": 1}); assert st.get_json("state/x.json") == {"a": 1}
    run = Run("test"); df = pd.DataFrame({"date": ["2024-12-31", "2025-01-02"], "v": [1, 2]})
    assert write_by_year(run, "ds", run.stamp(df, "u"), "date") == 2
    keys = [k for k, _ in st.list("curated/ds/")]; assert any("year=2024" in k for k in keys) and any("year=2025" in k for k in keys)
    run.finish("incremental"); assert any(k.startswith("manifests/test/") for k, _ in st.list("manifests/"))


def test_types_mixtes(tmp_path, monkeypatch):
    import pandas as pd
    from mdata.storage import _clean_types
    df = pd.DataFrame({"v": pd.Series([144552821000000000, 1.5, None], dtype=object),
                       "m": pd.Series([{"a": 1}, "x", None], dtype=object)})
    out = _clean_types(df)
    assert str(out["v"].dtype) == "float64"
    assert out["m"].tolist()[1] == "x"
