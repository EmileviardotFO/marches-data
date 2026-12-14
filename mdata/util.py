"""Outils communs : HTTP avec relances, horodatage, journal."""
import os, time, json, logging, datetime as dt
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mdata")
UA = os.environ.get("SEC_USER_AGENT", "marches-data contact@example.com")

def now_utc():
    return dt.datetime.now(dt.timezone.utc)

def today():
    return now_utc().date().isoformat()

def http_get(url, *, params=None, headers=None, tries=5, timeout=60, stream=False, backoff=5, on_attempt=None):
    """GET avec relances progressives (429 / 5xx / réseau)."""
    h = {"User-Agent": UA}
    if headers: h.update(headers)
    last = None
    for i in range(tries):
        if on_attempt: on_attempt()                                        # chaque tentative compte (quotas facturés à l'appel)
        try:
            r = requests.get(url, params=params, headers=h, timeout=timeout, stream=stream)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503, 504):
                wait = int(r.headers.get("Retry-After", 0) or 0) or backoff * (2 ** i)
                log.warning("HTTP %s sur %s — nouvel essai dans %ss", r.status_code, url, wait)
                time.sleep(min(wait, 120)); last = r; continue
            r.raise_for_status()
        except requests.RequestException as e:
            last = e; wait = backoff * (2 ** i)
            log.warning("Erreur réseau %s — nouvel essai dans %ss", e, wait); time.sleep(min(wait, 120))
    raise RuntimeError(f"Échec après {tries} essais : {url} ({last})")

def env_int(name, default):
    try: return int(os.environ.get(name, default))
    except ValueError: return default
