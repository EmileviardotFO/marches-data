"""Bounded read-only qualification of official dated MER archives; no values or credentials logged."""
import hashlib
import io
import re
import zipfile
import requests

ROOT = "https://www.eia.gov/totalenergy/data/monthly/Zip_Excel_Month_end/"
EDITIONS = (("2026-12-22", "MER_2026_12.zip"),)
MAX_BYTES = 64 * 1024**2
MAX_EXPANDED = 256 * 1024**2

def inventory(body):
    if len(body) > MAX_BYTES:
        raise ValueError("archive exceeds download budget")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        files = [f for f in z.infolist() if not f.is_dir()]
        names = [f.filename for f in files]
        if len(set(names)) != len(names) or len(files) > 2000:
            raise ValueError("ambiguous archive")
        if sum(f.file_size for f in files) > MAX_EXPANDED:
            raise ValueError("archive exceeds expansion budget")
        if any(f.flag_bits & 1 for f in files):
            raise ValueError("encrypted archive")
        books = [f for f in files if f.filename.lower().endswith((".xls", ".xlsx", ".csv"))]
        if not books:
            raise ValueError("no supported spreadsheet files")
        if z.testzip() is not None:
            raise ValueError("CRC failure")
        return len(files), len(books), sum(f.file_size for f in files)

def main():
    passed = 0
    for date, filename in EDITIONS:
        try:
            with requests.get(ROOT + filename, stream=True, timeout=(10, 30),
                              allow_redirects=False) as response:
                print(f"edition={date} HTTP={response.status_code}")
                if response.status_code != 200:
                    continue
                body = bytearray()
                for chunk in response.iter_content(65536):
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise ValueError("download budget exceeded")
                    body.extend(chunk)
            count, books, expanded = inventory(body)
            print(f"edition={date} bytes={len(body)} sha256={hashlib.sha256(body).hexdigest()} "
                  f"members={count} spreadsheets={books} expanded_bytes={expanded}")
            # Only public member-name schema metadata, no observation values.
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                candidates = [f.filename for f in z.infolist()
                              if re.search(r"(?i)(?:^|[^0-9])0?1[._ -]0?1(?:[^0-9]|$)", f.filename)
                              and f.filename.lower().endswith((".xls", ".xlsx", ".csv"))]
            print(f"edition={date} table_1_1_candidates={len(candidates)}")
            for name in candidates[:10]:
                print(f"table_candidate={name!r}")
            passed += 1
        except (requests.RequestException, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
            print(f"edition={date} failure={type(exc).__name__}")
    print(f"qualified_archives={passed}/{len(EDITIONS)}; no storage or observation values")
    if passed != len(EDITIONS):
        raise SystemExit(1)

if __name__ == "__main__":
    main()
