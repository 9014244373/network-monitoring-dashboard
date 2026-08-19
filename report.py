#!/usr/bin/env python3
"""
Generate an uptime summary and a latency chart from monitor.db.

Usage:
    python report.py
    python report.py --chart latency.png
"""

import argparse
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "monitor.db"


def summarize(conn: sqlite3.Connection) -> list[dict]:
    cursor = conn.execute(
        """
        SELECT
            target,
            COUNT(*) AS total_checks,
            SUM(http_ok) AS successful_checks,
            AVG(dns_ms) AS avg_dns_ms,
            AVG(http_ms) AS avg_http_ms
        FROM checks
        GROUP BY target
        ORDER BY target
        """
    )
    rows = cursor.fetchall()
    summaries = []
    for target, total, successful, avg_dns, avg_http in rows:
        successful = successful or 0
        uptime_pct = (successful / total * 100) if total else 0
        summaries.append(
            {
                "target": target,
                "total_checks": total,
                "uptime_pct": round(uptime_pct, 1),
                "avg_dns_ms": round(avg_dns, 1) if avg_dns is not None else None,
                "avg_http_ms": round(avg_http, 1) if avg_http is not None else None,
            }
        )
    return summaries


def print_summary(summaries: list[dict]) -> None:
    print(f"\n{'Target':<25}{'Uptime %':<12}{'Avg DNS (ms)':<15}{'Avg HTTP (ms)':<15}{'Checks'}")
    print("-" * 80)
    for s in summaries:
        dns_display = s["avg_dns_ms"] if s["avg_dns_ms"] is not None else "-"
        http_display = s["avg_http_ms"] if s["avg_http_ms"] is not None else "-"
        print(
            f"{s['target']:<25}{s['uptime_pct']:<12}{dns_display:<15}"
            f"{http_display:<15}{s['total_checks']}"
        )


def make_chart(conn: sqlite3.Connection, out_path: Path) -> None:
    """Optional: requires matplotlib. Plots HTTP latency over time per target."""
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed — skipping chart. Run: pip install matplotlib")
        return

    cursor = conn.execute(
        "SELECT target, timestamp, http_ms FROM checks WHERE http_ms IS NOT NULL ORDER BY timestamp"
    )
    data: dict[str, list[tuple[str, float]]] = {}
    for target, ts, ms in cursor.fetchall():
        data.setdefault(target, []).append((ts, ms))

    if not data:
        print("No HTTP latency data to chart yet.")
        return

    plt.figure(figsize=(10, 5))
    for target, points in data.items():
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        plt.plot(xs, ys, marker="o", label=target)

    plt.xlabel("Check time")
    plt.ylabel("HTTP response time (ms)")
    plt.title("Endpoint Latency Over Time")
    plt.legend()
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    plt.savefig(out_path)
    print(f"Chart saved to {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Summarize monitor.db results")
    parser.add_argument("--chart", type=Path, default=None, help="Path to save a latency chart (PNG)")
    args = parser.parse_args()

    if not DB_PATH.exists():
        print(f"No database found at {DB_PATH}. Run monitor.py first.")
        return

    conn = sqlite3.connect(DB_PATH)
    summaries = summarize(conn)
    print_summary(summaries)

    if args.chart:
        make_chart(conn, args.chart)

    conn.close()


if __name__ == "__main__":
    main()
