"""Individual checks performed against a proxy."""

import socket
import time
from typing import Optional

import requests


# --- ASN database (extend as needed via PRs) ----------------------------------

MOBILE_CARRIER_ASNS = {
    # France
    "AS3215": "Orange S.A. (France)",
    "AS5410": "Bouygues Telecom (France)",
    "AS15557": "Free Mobile (France)",
    "AS21502": "SFR (France)",
    # USA
    "AS21928": "T-Mobile USA",
    "AS6167": "Verizon Wireless",
    "AS20057": "AT&T Mobility",
    # Europe
    "AS12576": "EE (UK)",
    "AS12389": "Vodafone (UK)",
    "AS31655": "Vodafone Italia",
    "AS3209": "Vodafone Germany",
    "AS6730": "Sunrise (Switzerland)",
    "AS3303": "Swisscom",
    # LATAM
    "AS28573": "Claro Brasil",
    # Add more via PR.
}

MOBILE_KEYWORDS = (
    "mobile",
    "wireless",
    "cellular",
    "telecom",
    "telekom",
    "vodafone",
    "orange",
    "telefonica",
    "bouygues",
    "t-mobile",
    "verizon",
    "at&t",
)


# --- Networking helpers --------------------------------------------------------

def _proxies(proxy_url: str) -> dict:
    return {"http": proxy_url, "https": proxy_url}


# --- 1. ASN check --------------------------------------------------------------

def check_asn(proxy_url: str, timeout: int = 15) -> dict:
    """Resolve outbound IP via the proxy and classify the ASN."""
    try:
        r = requests.get(
            "https://ipinfo.io/json",
            proxies=_proxies(proxy_url),
            timeout=timeout,
        )
        r.raise_for_status()
        info = r.json()
    except requests.RequestException as e:
        return {"ok": False, "error": str(e)}

    org = info.get("org", "")
    asn = org.split()[0] if org else ""
    in_db = asn in MOBILE_CARRIER_ASNS
    keyword_match = any(kw in org.lower() for kw in MOBILE_KEYWORDS)
    is_mobile = in_db or keyword_match

    return {
        "ok": True,
        "ip": info.get("ip"),
        "org": org,
        "asn": asn,
        "carrier_known": MOBILE_CARRIER_ASNS.get(asn),
        "is_mobile": is_mobile,
        "country": info.get("country"),
        "city": info.get("city"),
    }


# --- 2. Blacklist check (Spamhaus ZEN DNSBL) ----------------------------------

DNSBLS = ("zen.spamhaus.org",)  # could add more, but more = slower


def check_blacklist(ip: Optional[str]) -> dict:
    """DNS reverse lookup against Spamhaus ZEN. No API key needed."""
    if not ip:
        return {"ok": False, "error": "no IP to check"}

    listed_on = []
    try:
        reversed_ip = ".".join(ip.split(".")[::-1])
        for bl in DNSBLS:
            query = f"{reversed_ip}.{bl}"
            try:
                socket.gethostbyname(query)
                listed_on.append(bl)
            except socket.gaierror:
                pass  # not listed
        return {"ok": True, "ip": ip, "listed": bool(listed_on), "listed_on": listed_on}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# --- 3. Latency check ----------------------------------------------------------

LATENCY_TARGETS = (
    "https://www.google.com/generate_204",
    "https://www.cloudflare.com/cdn-cgi/trace",
    "https://1.1.1.1/cdn-cgi/trace",
)


def check_latency(proxy_url: str, timeout: int = 10) -> dict:
    """Measure mean RTT against a few stable endpoints."""
    samples_ms = []
    errors = 0
    for url in LATENCY_TARGETS:
        try:
            start = time.perf_counter()
            r = requests.get(url, proxies=_proxies(proxy_url), timeout=timeout)
            r.raise_for_status()
            samples_ms.append((time.perf_counter() - start) * 1000)
        except requests.RequestException:
            errors += 1

    if not samples_ms:
        return {"ok": False, "error": "all latency probes failed"}

    return {
        "ok": True,
        "mean_ms": sum(samples_ms) / len(samples_ms),
        "min_ms": min(samples_ms),
        "max_ms": max(samples_ms),
        "samples": len(samples_ms),
        "errors": errors,
    }


# --- 4. Persistence check ------------------------------------------------------

def check_persistence(
    proxy_url: str,
    duration_minutes: int = 60,
    sample_seconds: int = 60,
    on_sample=None,
) -> dict:
    """Sample the public IP at intervals and report drift over time."""
    end = time.time() + duration_minutes * 60
    samples = []
    while time.time() < end:
        try:
            r = requests.get(
                "https://ipinfo.io/json",
                proxies=_proxies(proxy_url),
                timeout=10,
            )
            r.raise_for_status()
            info = r.json()
            samples.append(info)
            if on_sample:
                on_sample(info)
        except requests.RequestException:
            if on_sample:
                on_sample(None)
        time.sleep(sample_seconds)

    if not samples:
        return {"ok": False, "error": "no successful samples"}

    ips = {s.get("ip") for s in samples}
    asns = {s.get("org", "").split()[0] for s in samples if s.get("org")}
    countries = {s.get("country") for s in samples if s.get("country")}

    return {
        "ok": True,
        "samples": len(samples),
        "duration_minutes": duration_minutes,
        "unique_ips": len(ips),
        "unique_asns": len(asns),
        "unique_countries": len(countries),
        "asn_drift": len(asns) > 1,
        "country_drift": len(countries) > 1,
        "ip_list": sorted(ips),
        "asn_list": sorted(asns),
    }
