#!/usr/bin/env python3
"""
Network Monitoring Dashboard
-----------------------------
Monitors a list of endpoints for:
  - DNS resolution (success/failure + resolution time)
  - HTTP reachability (status code + response time)
  - Uptime tracking over time (persisted to SQLite)

Usage:
    python monitor.py --targets targets.txt --once
    python monitor.py --targets targets.txt --interval 60
"""

import argparse
import socket
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

DB_PATH = Path(__file__).parent / "monitor.db"


def init_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Create the results table if it doesn't already exist."""
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            target TEXT NOT NULL,
            dns_ok INTEGER NOT NULL,
            dns_ms REAL,
            http_ok INTEGER,
            http_status INTEGER,
            http_ms REAL,
            error TEXT
        )
        """
    )
    conn.commit()
    return conn


def check_dns(hostname: str) -> tuple[bool, float | None]:
    """Resolve a hostname and time how long it takes. Returns (success, ms)."""
    start = time.perf_counter()
    try:
        socket.gethostbyname(hostname)
        elapsed_ms = (time.perf_counter() - start) * 1000
        return True, round(elapsed_ms, 2)
    except socket.gaierror:
        return False, None


def check_http(url: str, timeout: float = 5.0) -> tuple[bool, int | None, float | None, str | None]:
    """
    Make an HTTP GET request and time it.
    Returns (success, status_code, ms, error_message).
    """
    start = time.perf_counter()
    try:
        resp = requests.get(url, timeout=timeout)
        elapsed_ms = (time.perf_counter() - start) * 1000
        ok = 200 <= resp.status_code < 400
        return ok, resp.status_code, round(elapsed_ms, 2), None
    except requests.exceptions.RequestException as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return False, None, round(elapsed_ms, 2), str(exc)


def run_check(conn: sqlite3.Connection, target: str) -> dict:
    """Run DNS + HTTP checks for a single target URL and store the result."""
    parsed = urlparse(target if "://" in target else f"https://{target}")
    hostname = parsed.hostname or target

    dns_ok, dns_ms = check_dns(hostname)

    http_ok = http_status = http_ms = None
    error = None
    if dns_ok:
        url = parsed.geturl() if "://" in target else f"https://{hostname}"
        http_ok, http_status, http_ms, error = check_http(url)
    else:
        error = f"DNS resolution failed for {hostname}"

    timestamp = datetime.now(timezone.utc).isoformat()

    conn.execute(
        """
        INSERT INTO checks (timestamp, target, dns_ok, dns_ms, http_ok, http_status, http_ms, error)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (timestamp, target, int(dns_ok), dns_ms, http_ok, http_status, http_ms, error),
    )
    conn.commit()

    return {
        "timestamp": timestamp,
        "target": target,
        "dns_ok": dns_ok,
        "dns_ms": dns_ms,
        "http_ok": http_ok,
        "http_status": http_status,
        "http_ms": http_ms,
        "error": error,
    }


def print_result(result: dict) -> None:
    status_icon = "✅" if result["http_ok"] else "❌"
    dns_part = f"DNS {result['dns_ms']}ms" if result["dns_ok"] else "DNS FAILED"
    http_part = (
        f"HTTP {result['http_status']} in {result['http_ms']}ms"
        if result["http_ok"] is not None
        else "HTTP N/A"
    )
    print(f"{status_icon} {result['target']:<35} {dns_part:<15} {http_part}")
    if result["error"]:
        print(f"    ⚠ {result['error']}")


def load_targets(path: Path) -> list[str]:
    with open(path) as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


def main():
    parser = argparse.ArgumentParser(description="Network Monitoring Dashboard")
    parser.add_argument("--targets", type=Path, default=Path("targets.txt"), help="File with one hostname/URL per line")
    parser.add_argument("--interval", type=int, default=0, help="Seconds between check cycles (0 = run once)")
    parser.add_argument("--once", action="store_true", help="Run a single check cycle and exit")
    args = parser.parse_args()

    targets = load_targets(args.targets)
    if not targets:
        print(f"No targets found in {args.targets}")
        return

    conn = init_db()

    try:
        while True:
            print(f"\n--- Check cycle: {datetime.now(timezone.utc).isoformat()} ---")
            for target in targets:
                result = run_check(conn, target)
                print_result(result)

            if args.once or args.interval <= 0:
                break
            time.sleep(args.interval)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
