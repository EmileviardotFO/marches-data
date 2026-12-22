import io
import zipfile
import pytest
from research.trading_lab import probe_eia_mer as p

def archive(name="table.xlsx", data=b"synthetic"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(name, data)
    return out.getvalue()

def test_archive_inventory():
    assert p.inventory(archive()) == (1, 1, 9)

def test_reject_no_spreadsheet():
    with pytest.raises(ValueError):
        p.inventory(archive("readme.txt"))

def test_reject_expansion(monkeypatch):
    monkeypatch.setattr(p, "MAX_EXPANDED", 1)
    with pytest.raises(ValueError):
        p.inventory(archive())

def test_reject_non_zip():
    with pytest.raises(zipfile.BadZipFile):
        p.inventory(b"<html>not an archive</html>")
