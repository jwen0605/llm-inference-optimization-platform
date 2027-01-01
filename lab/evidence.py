"""Read allowlisted counters from a dedicated LMCache MP reader on loopback."""
import http.client
import math
import os
import re
from pathlib import Path

COUNTERS = {
    "lookup_hit_l2": "hit_tokens",
    "lookup_requested": "requested_tokens",
    "lookup_hit_l1": "l1_tokens",
    "l2_prefetch_lookup_objects": "queried_chunks",
    "l2_prefetch_load_completed": "loaded_chunks",
    "l2_store_completed_objects": "stored_chunks",
}
LINE = re.compile(r'^lmcache_mp_(\w+)_total(\{.*\})?\s+([\d.eE+-]+)')


def parse(text):
    values = {}
    for line in text.splitlines():
        match = LINE.match(line)
        if match and match[1] in COUNTERS:
            value = float(match[3])
            if math.isfinite(value) and value >= 0:
                values.setdefault(COUNTERS[match[1]], {})[match[2] or ""] = value
    return values


def snapshot():
    conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=3)
    try:
        conn.request("GET", "/metrics")
        response = conn.getresponse()
        if response.status == 401 and os.getenv("LMCACHE_API_KEY_FILE"):
            response.read()
            key = Path(os.environ["LMCACHE_API_KEY_FILE"]).read_text().strip()
            conn.request("GET", "/metrics", headers={"Authorization": "Bearer " + key})
            response = conn.getresponse()
        return parse(response.read().decode()) if response.status == 200 else {}
    except (OSError, ValueError, http.client.HTTPException):
        return {}
    finally:
        conn.close()


def delta(before, after):
    result = {}
    for field in COUNTERS.values():
        a, b = before.get(field, {}), after.get(field, {})
        if a and a.keys() == b.keys() and all(b[k] >= a[k] for k in a):
            result[field] = sum(b[k] - a[k] for k in a)
    hits = result.get("hit_tokens")
    total = result.get("requested_tokens", 0) - result.get("l1_tokens", math.inf)
    if hits is not None and total > 0 and hits <= total:
        result["l2_token_rate"] = hits / total
        result["unserved_tokens"] = total - hits
    result["status"] = ("observed" if result.get("hit_tokens", 0) > 0 or
                        result.get("loaded_chunks", 0) > 0 else
                        "no hits" if result.get("l2_token_rate") == 0 else "unknown")
    return result


def network_rx():
    """Optional Linux interface counter. Includes unrelated traffic."""
    device = os.environ.get("CACHE_IFACE", "")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", device):
        return None
    try:
        return int((Path("/sys/class/net") / device / "statistics/rx_bytes").read_text())
    except (ValueError, OSError):
        return None
