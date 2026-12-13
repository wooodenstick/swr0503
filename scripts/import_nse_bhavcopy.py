"""One-time free NSE bhavcopy importer for SWR0503.

This is a data-acquisition helper, deliberately separate from the offline engine.
It downloads official NSE UDiFF cash-market bhavcopy zip files, filters the current
NIFTY 50 constituents, and writes one canonical OHLCV CSV that `swr0503 run` can
read.

Network use is limited to NSE archive files. No paid data, API keys or broker
access are involved. Prices are raw/unadjusted: corporate actions are not applied.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

NIFTY50_LIST_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv"
BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{yyyymmdd}_F_0000.csv.zip"
)
CORPORATE_ACTIONS_URL = (
    "https://www.nseindia.com/api/corporates-corporateActions"
    "?index=equities&symbol={symbol}"
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/",
}
REPO = Path(__file__).resolve().parents[1]
DEFAULT_CACHE = REPO / "data" / "incoming" / ".cache" / "nse_bhavcopy"


def _get(url: str, *, timeout: int = 30, attempts: int = 3) -> bytes:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code in {403, 404, 502, 503}:
                time.sleep(1.0 + attempt)
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
            time.sleep(1.0 + attempt)
    assert last is not None
    raise last


def fetch_index_symbols(cache_dir: Path) -> list[str]:
    path = cache_dir / "ind_nifty50list.csv"
    if not path.exists() or path.stat().st_size == 0:
        path.write_bytes(_get(NIFTY50_LIST_URL))
    symbols: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            symbol = (row.get("Symbol") or "").strip()
            series = (row.get("Series") or "EQ").strip().upper()
            if symbol and series == "EQ":
                symbols.append(symbol)
    if not symbols:
        raise SystemExit("NIFTY 50 list contained no EQ symbols")
    return sorted(set(symbols))


def _session_url(session: date) -> str:
    return BHAVCOPY_URL.format(yyyymmdd=session.strftime("%Y%m%d"))


def download_sessions(
    end: date, count: int, cache_dir: Path, *, refresh: bool = False
) -> list[tuple[date, Path]]:
    sessions: list[tuple[date, Path]] = []
    cursor = end
    floor = end - timedelta(days=260)
    while len(sessions) < count and cursor >= floor:
        if cursor.weekday() < 5:
            path = cache_dir / f"BhavCopy_NSE_CM_{cursor:%Y%m%d}.csv.zip"
            if refresh or not path.exists() or path.stat().st_size == 0:
                try:
                    payload = _get(_session_url(cursor))
                except Exception as exc:  # holiday, not published, or transient
                    print(f"  skip {cursor}: {type(exc).__name__}", file=sys.stderr)
                else:
                    path.write_bytes(payload)
            if path.exists() and path.stat().st_size > 0:
                sessions.append((cursor, path))
                if len(sessions) % 10 == 0:
                    print(f"  {len(sessions)}/{count} sessions downloaded")
        cursor -= timedelta(days=1)
    if len(sessions) != count:
        raise SystemExit(
            f"only {len(sessions)} sessions available back to {floor}; need {count}"
        )
    return sorted(sessions)


def parse_zip_date(value: str) -> date:
    value = value.strip()
    for pattern in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(value[:11].strip(), pattern).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised bhavcopy date: {value!r}")


def read_bhavcopy(path: Path, symbols: set[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    with zipfile.ZipFile(path) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(names) != 1:
            raise SystemExit(f"{path.name}: expected one CSV, found {names}")
        with archive.open(names[0]) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            for row in csv.DictReader(text):
                if (row.get("SctySrs") or "").strip().upper() != "EQ":
                    continue
                symbol = (row.get("TckrSymb") or "").strip()
                if symbol not in symbols:
                    continue
                try:
                    open_price = float(row["OpnPric"])
                    high = float(row["HghPric"])
                    low = float(row["LwPric"])
                    close = float(row["ClsPric"])
                    volume = int(float(row["TtlTradgVol"] or 0))
                except (KeyError, TypeError, ValueError) as exc:
                    raise SystemExit(f"{path.name}: bad row for {symbol}: {exc}") from exc
                rows.append(
                    {
                        "symbol": symbol,
                        "exchange": "NSE",
                        "date": parse_zip_date(row["TradDt"]).isoformat(),
                        "open": open_price,
                        "high": high,
                        "low": low,
                        "close": close,
                        "volume": volume,
                        "series": "EQ",
                    }
                )
    return rows


def _parse_corporate_action(subject: str) -> tuple[float, str] | None:
    """Return (price factor, kind) for a bonus/split, or None if not applicable."""
    lower = subject.lower()
    if "demerger" in lower or "scheme" in lower:
        return None
    match = re.search(r"bonus\s+(\d+)\s*:\s*(\d+)", lower)
    if match:
        new, held = int(match.group(1)), int(match.group(2))
        return held / (new + held), "bonus"
    match = re.search(
        r"(?:face\s*value\s*split|stock\s*split).*?"
        r"from\s*(?:rs\.?|re\.?)?\s*([\d.]+).*?"
        r"to\s*(?:rs\.?|re\.?)?\s*([\d.]+)",
        lower,
    )
    if match:
        old, new = float(match.group(1)), float(match.group(2))
        if old > 0:
            return new / old, "split"
    return None


def fetch_corporate_actions(
    symbols: Iterable[str], cache_dir: Path, *, refresh: bool = False
) -> dict[str, list[dict[str, object]]]:
    path = cache_dir / "corporate_actions.json"
    if path.exists() and not refresh:
        cached = json.loads(path.read_text(encoding="utf-8"))
    else:
        cached = {}
        for symbol in sorted(symbols):
            data = json.loads(_get(CORPORATE_ACTIONS_URL.format(symbol=symbol)))
            cached[symbol] = data
            time.sleep(0.15)
        path.write_text(json.dumps(cached, indent=2) + "\n", encoding="utf-8")
    return cached


def apply_corporate_actions(
    rows: list[dict[str, object]],
    actions: dict[str, list[dict[str, object]]],
    sessions: list[date],
) -> list[dict[str, object]]:
    """Back-adjust prices/volumes for bonus and split events inside the window.

    Prices before an ex-date are multiplied by the factor and volumes divided by
    it, so returns and indicators are not distorted by the mechanical gap.
    Unhandled events (e.g. demergers) stop the import rather than silently
    producing corrupted history.
    """
    if not sessions:
        return []
    first, last = sessions[0], sessions[-1]
    by_symbol: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        by_symbol.setdefault(str(row["symbol"]), []).append(row)

    applied: list[dict[str, object]] = []
    for symbol, items in by_symbol.items():
        for action in actions.get(symbol, []):
            ex_raw = action.get("exDate") or ""
            try:
                ex_date = datetime.strptime(str(ex_raw), "%d-%b-%Y").date()
            except ValueError:
                continue
            if not (first < ex_date <= last):
                continue
            subject = str(action.get("subject") or "")
            lower = subject.lower()
            if not any(
                keyword in lower
                for keyword in ("bonus", "split", "sub-division", "demerger", "scheme")
            ):
                continue
            parsed = _parse_corporate_action(subject)
            if parsed is None:
                raise SystemExit(
                    f"unhandled corporate action for {symbol} on {ex_date}: {subject!r}"
                )
            factor, kind = parsed
            if not 0 < factor < 1:
                raise SystemExit(
                    f"unexpected {kind} factor {factor} for {symbol} on {ex_date}"
                )
            for row in items:
                if date.fromisoformat(str(row["date"])) >= ex_date:
                    continue
                for field in ("open", "high", "low", "close"):
                    row[field] = round(float(row[field]) * factor, 4)
                row["volume"] = int(round(float(row["volume"]) / factor))
            applied.append(
                {
                    "symbol": symbol,
                    "ex_date": ex_date.isoformat(),
                    "subject": subject,
                    "kind": kind,
                    "price_factor": factor,
                }
            )
    return applied


def find_large_gaps(rows: Iterable[dict[str, object]], threshold: float = 0.35):
    grouped: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        grouped.setdefault(str(row["symbol"]), []).append(row)
    gaps = []
    for symbol, items in grouped.items():
        ordered = sorted(items, key=lambda item: str(item["date"]))
        for previous, current in zip(ordered, ordered[1:]):
            prev_close = float(previous["close"])
            close = float(current["close"])
            if prev_close <= 0:
                continue
            move = close / prev_close - 1.0
            if abs(move) >= threshold:
                gaps.append(
                    {
                        "symbol": symbol,
                        "date": current["date"],
                        "move_pct": round(move * 100.0, 2),
                        "note": "probable corporate action or data discontinuity",
                    }
                )
    return sorted(gaps, key=lambda item: (item["symbol"], item["date"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--end", required=True, help="Last session, YYYY-MM-DD")
    parser.add_argument("--sessions", type=int, default=72)
    parser.add_argument("--out", required=True, help="Canonical CSV output path")
    parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument(
        "--no-adjust",
        action="store_true",
        help="Keep raw prices (unsafe if a bonus/split falls inside the window).",
    )
    args = parser.parse_args(argv)

    end = date.fromisoformat(args.end)
    if args.sessions < 25:
        raise SystemExit("--sessions must be at least 25 for discovery")
    cache_dir = Path(args.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)

    print(f"Fetching NIFTY 50 constituents ...")
    symbols = fetch_index_symbols(cache_dir)
    print(f"  {len(symbols)} symbols")

    print(f"Downloading {args.sessions} sessions ending {end} ...")
    sessions = download_sessions(end, args.sessions, cache_dir, refresh=args.refresh)
    print(f"  sessions: {sessions[0][0]} -> {sessions[-1][0]}")

    symbol_set = set(symbols)
    rows: list[dict[str, object]] = []
    for session, path in sessions:
        rows.extend(read_bhavcopy(path, symbol_set))

    rows.sort(key=lambda item: (str(item["symbol"]), str(item["date"])))
    if not rows:
        raise SystemExit("no rows matched the NIFTY 50 symbols")

    adjustments: list[dict[str, object]] = []
    if not args.no_adjust:
        print("Fetching corporate actions for bonus/split adjustments ...")
        actions = fetch_corporate_actions(symbols, cache_dir, refresh=args.refresh)
        adjustments = apply_corporate_actions(
            rows, actions, [session for session, _ in sessions]
        )
        print(f"  {len(adjustments)} adjustment(s) applied")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "symbol",
                "exchange",
                "date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "series",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)

    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["symbol"])] = counts.get(str(row["symbol"]), 0) + 1
    missing = {
        symbol: args.sessions - counts.get(symbol, 0)
        for symbol in symbols
        if counts.get(symbol, 0) != args.sessions
    }
    gaps = find_large_gaps(rows)
    metadata = {
        "source": "NSE UDiFF cash-market bhavcopy (official archive)",
        "index": "NIFTY 50",
        "index_list_url": NIFTY50_LIST_URL,
        "sessions_requested": args.sessions,
        "sessions": [session.isoformat() for session, _ in sessions],
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "output_csv": str(out_path),
        "symbols": len(symbols),
        "rows": len(rows),
        "missing_session_counts": missing,
        "corporate_action_adjustments": adjustments,
        "large_close_to_close_moves": gaps,
        "notes": [
            (
                "Prices are back-adjusted for bonus/split events inside the window; "
                "dividends are not adjusted."
            )
            if not args.no_adjust
            else "Raw unadjusted prices; corporate actions are not applied.",
            "NSE archive availability is not guaranteed; verify before relying on a run.",
        ],
    }
    provenance = out_path.with_name(out_path.stem + "_provenance.json")
    provenance.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {len(rows)} rows for {len(symbols)} symbols")
    print(f"  data:       {out_path}")
    print(f"  provenance: {provenance}")
    if missing:
        print(f"  incomplete symbols: {missing}", file=sys.stderr)
    if gaps:
        print(f"  {len(gaps)} large move(s) flagged; see provenance", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
