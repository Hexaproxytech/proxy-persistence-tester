"""Command-line interface for proxy-persistence-tester."""

import argparse
import sys
from urllib.parse import urlparse

from . import __version__, checks, verdict


def _redact(proxy_url: str) -> str:
    """Hide credentials in displayed proxy URLs."""
    try:
        u = urlparse(proxy_url)
        if u.username or u.password:
            netloc = f"****:****@{u.hostname}"
            if u.port:
                netloc += f":{u.port}"
            return f"{u.scheme}://{netloc}{u.path}"
    except Exception:
        pass
    return proxy_url


def _hr() -> str:
    return "─" * 50


def cmd_check(args: argparse.Namespace) -> int:
    proxy_url = args.proxy
    print(f"╭{_hr()}╮")
    print(f"│ proxy-persistence-tester v{__version__:<22}│")
    print(f"│ testing {_redact(proxy_url):<41}│")
    print(f"╰{_hr()}╯")
    print()

    # 1. ASN
    print("[1/4] ASN check")
    asn_result = checks.check_asn(proxy_url)
    if not asn_result.get("ok"):
        print(f"  FAIL: {asn_result.get('error')}")
        return 1
    print(f"  IP:        {asn_result['ip']}")
    print(f"  Org:       {asn_result['org']}")
    if asn_result.get("carrier_known"):
        print(f"  Carrier:   ✓ {asn_result['carrier_known']}")
    elif asn_result["is_mobile"]:
        print(f"  Carrier:   ~ matches mobile keyword (not in DB)")
    else:
        print(f"  Carrier:   ✗ NOT a recognized mobile carrier")
    print(f"  Country:   {asn_result.get('country', '?')}")
    print(f"  {'PASS' if asn_result['is_mobile'] else 'FAIL'}")
    print()

    # 2. Blacklist
    print("[2/4] Blacklist check (Spamhaus ZEN)")
    bl_result = checks.check_blacklist(asn_result.get("ip"))
    if not bl_result.get("ok"):
        print(f"  ERROR: {bl_result.get('error')}")
    else:
        print(f"  Listed:    {'YES on ' + ','.join(bl_result['listed_on']) if bl_result['listed'] else 'no'}")
        print(f"  {'FAIL' if bl_result['listed'] else 'PASS'}")
    print()

    # 3. Latency
    print("[3/4] Latency check")
    lat_result = checks.check_latency(proxy_url)
    if not lat_result.get("ok"):
        print(f"  FAIL: {lat_result.get('error')}")
    else:
        print(f"  Mean:      {lat_result['mean_ms']:.0f} ms over {lat_result['samples']} endpoints")
        print(f"  Min/Max:   {lat_result['min_ms']:.0f} / {lat_result['max_ms']:.0f} ms")
        verdict_lat = "PASS (mobile-grade)" if lat_result["mean_ms"] < 200 else "WARN (high)" if lat_result["mean_ms"] < 300 else "FAIL"
        print(f"  {verdict_lat}")
    print()

    # 4. Persistence
    minutes = args.persistence_minutes
    interval = args.sample_seconds
    print(f"[4/4] Persistence check ({minutes} min, sampling every {interval}s)")
    expected_samples = max(1, minutes * 60 // interval)
    print(f"  Expecting ~{expected_samples} samples...")

    progress = {"count": 0, "current_ip": None}

    def on_sample(info):
        progress["count"] += 1
        ip = info.get("ip") if info else None
        if progress["current_ip"] is None:
            progress["current_ip"] = ip
            sys.stdout.write(".")
        elif ip == progress["current_ip"]:
            sys.stdout.write(".")
        elif ip is None:
            sys.stdout.write("?")
        else:
            sys.stdout.write("!")
            progress["current_ip"] = ip
        sys.stdout.flush()

    pers_result = checks.check_persistence(
        proxy_url,
        duration_minutes=minutes,
        sample_seconds=interval,
        on_sample=on_sample,
    )
    print()
    if not pers_result.get("ok"):
        print(f"  FAIL: {pers_result.get('error')}")
    else:
        print(f"  Samples:        {pers_result['samples']}")
        print(f"  Unique IPs:     {pers_result['unique_ips']}")
        print(f"  Unique ASNs:    {pers_result['unique_asns']}")
        print(f"  Country drift:  {'YES' if pers_result['country_drift'] else 'no'}")
        if pers_result["unique_ips"] > 1:
            print(f"  IPs seen:       {', '.join(pers_result['ip_list'])}")
    print()

    # Verdict
    label, summary = verdict.compute(asn_result, bl_result, lat_result, pers_result)
    print("═" * 50)
    print(f"VERDICT: {label}")
    print(summary)
    print("═" * 50)

    return 0 if label.startswith("WARM-UP") or label.startswith("SCRAPING") else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="proxy-tester",
        description="Test if a mobile proxy is warm-up grade (ASN, blacklists, latency, persistence).",
    )
    parser.add_argument("--version", action="version", version=f"proxy-tester {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    check = sub.add_parser("check", help="Run a full check against a proxy.")
    check.add_argument("--proxy", required=True, help="HTTP proxy URL with auth, e.g. http://user:pass@host:port")
    check.add_argument("--persistence-minutes", type=int, default=60, help="Persistence sampling duration in minutes (default: 60).")
    check.add_argument("--sample-seconds", type=int, default=60, help="Interval between persistence samples in seconds (default: 60).")
    check.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
