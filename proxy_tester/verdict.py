"""Combine individual checks into a final verdict."""

from typing import Tuple


def compute(asn_result: dict, blacklist_result: dict, latency_result: dict, persistence_result: dict) -> Tuple[str, str]:
    """Return (label, summary) describing how usable the proxy is."""

    asn_ok = asn_result.get("ok") and asn_result.get("is_mobile")
    not_listed = blacklist_result.get("ok") and not blacklist_result.get("listed")
    latency_ok = (
        latency_result.get("ok")
        and latency_result.get("mean_ms", 9999) < 300
    )
    persistence_ok = persistence_result.get("ok")
    no_drift = persistence_ok and not persistence_result.get("country_drift")

    # Stability tiers based on unique IPs over the sample window
    stable = persistence_ok and persistence_result.get("unique_ips") == 1
    semi_stable = (
        persistence_ok
        and persistence_result.get("unique_ips") in (2, 3)
        and not persistence_result.get("asn_drift")
    )

    if asn_ok and not_listed and latency_ok and stable and no_drift:
        return (
            "WARM-UP GRADE",
            "Suitable for Facebook/TikTok/Google ad accounts and multi-day sessions.",
        )

    if asn_ok and not_listed and latency_ok and semi_stable and no_drift:
        return (
            "WARM-UP GRADE (with caveats)",
            "Carrier holds IP mostly stable. A few involuntary reassignments occurred but stayed in the same ASN — usable for warm-up.",
        )

    if asn_ok and not_listed and latency_ok and persistence_ok:
        return (
            "SCRAPING GRADE",
            "ASN and reputation are clean, but IP rotates too often for ad warm-up. Fine for high-volume scraping where rotation is a feature.",
        )

    if not asn_ok:
        return ("DEGRADED", "Outbound IP is not on a recognized mobile carrier ASN — likely datacenter or relabeled. Not safe for ad accounts.")

    if not not_listed:
        return ("DEGRADED", f"IP is listed on {', '.join(blacklist_result.get('listed_on', []))}. Avoid for any serious work.")

    if not latency_ok:
        return ("DEGRADED", "Latency is too high — proxy is slow or routing through extra hops.")

    if not persistence_ok:
        return ("JUNK", "Could not obtain stable readings during the sampling window. Check connectivity or credentials.")

    return ("DEGRADED", "Mixed results — review the per-check output above.")
