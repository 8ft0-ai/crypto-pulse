"""Offline descriptive baseline using only qualified immutable hourly observations.

The #660 gate is fixed before ranking; no interpolation or provider-window returns.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory

from resolve_crypto_observation_hour_adjacency import (
    ObservationHourPopulationError,
    _identity_is_consistent,
    load_observation_hour_population,
)
from validate_crypto_observation_hour import validate_observation_hour
from validate_crypto_snapshot import ValidationError

CONTRACT = "crypto-gap-aware-analysis/v1"
ASSETS = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana"}
HOUR = timedelta(hours=1)
EXPECTED = 720
MIN_COMMON = 684
MIN_DAY = 20
MIN_HOUR = 27
MAX_GAP = 3


def utc(value):
    if not isinstance(value, str):
        raise ValueError("explicit timestamp required")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if parsed.utcoffset() is None:
        raise ValueError("explicit timestamp offset required")
    return parsed.astimezone(timezone.utc)


def stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def qualified_prices(snapshot, slot):
    """Return asset-specific (price, provider timestamp) points after source validation."""
    source = snapshot.get("sources", {}).get("coingecko", {})
    if (snapshot.get("schema_version") != "0.2" or
            source.get("status") != "ok" or source.get("vs_currency") != "usd"):
        return {}
    try:
        capture = utc(snapshot["run"]["generated_at_utc"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return {}
    if capture.replace(minute=0, second=0, microsecond=0) != slot:
        return {}
    assets = snapshot.get("market", {}).get("assets")
    if not isinstance(assets, list):
        return {}
    points = {}
    for symbol, asset_id in ASSETS.items():
        rows = [row for row in assets if isinstance(row, dict)
                and (row.get("symbol") == symbol or row.get("id") == asset_id)]
        if len(rows) != 1 or rows[0].get("symbol") != symbol or rows[0].get("id") != asset_id:
            continue
        try:
            price = Decimal(str(rows[0].get("price_usd")))
            observed = utc(rows[0].get("last_updated"))
        except (ValueError, TypeError, InvalidOperation, OverflowError):
            continue
        if price.is_finite() and price > 0 and observed <= capture:
            points[symbol] = (price, observed)
    return points


def load_points(root, sha, focal, config):
    """Use the shared canonical population and pinned source configuration.

    Ambiguous, invalid, degraded and absent slots supply no points. A population
    enumeration failure is not represented as zero coverage.
    """
    population = load_observation_hour_population(
        root, sha, slot_range=(focal - (EXPECTED + 1) * HOUR, focal)
    )
    points = {}
    with TemporaryDirectory(prefix="cryptopulse-baseline-") as tmp:
        target = Path(tmp) / "source_snapshot.json"
        for offset in range(-EXPECTED - 1, 1):
            slot = focal + offset * HOUR
            items = population.get(stamp(slot), [])
            if len(items) != 1:
                continue
            path, raw, snapshot = items[0]
            if not _identity_is_consistent(path, snapshot):
                continue
            target.write_bytes(raw)
            try:
                result = validate_observation_hour(target, config)
            except (ValidationError, ValueError, TypeError, OverflowError):
                continue
            if result["quality_status"] == "valid-ok":
                points[slot] = qualified_prices(snapshot, slot)
    return points


def pair(points, end, symbol):
    """Exact adjacent slots, distinct provider observations 55–65 minutes apart."""
    first = points.get(end - HOUR, {}).get(symbol)
    last = points.get(end, {}).get(symbol)
    if first is None or last is None:
        return None
    elapsed = (last[1] - first[1]).total_seconds()
    if not 55 * 60 <= elapsed <= 65 * 60:
        return None
    return (last[0] / first[0] - Decimal(1)) * 100


def missing_ranges(slots, included):
    """Inclusive UTC ending-slot ranges, not inferred price paths."""
    runs = []
    for slot in slots:
        if slot in included:
            continue
        if runs and slot == runs[-1][1] + HOUR:
            runs[-1][1] = slot
        else:
            runs.append([slot, slot])
    return runs


def coverage(slots, included):
    runs = missing_ranges(slots, included)
    return {
        "valid": len(included),
        "expected": EXPECTED,
        "minimum_day": min(sum(s in included for s in slots[i:i + 24])
                           for i in range(0, EXPECTED, 24)),
        "minimum_hour": min(sum(s in included for s in slots if s.hour == hour)
                            for hour in range(24)),
        "max_gap": max((int((end - start) / HOUR) + 1 for start, end in runs), default=0),
        "missing": runs,
    }


def evaluate(points, focal):
    """Reference returns end in [T-720h,T); the focal return is never ranked in its own sample."""
    if focal.utcoffset() != timedelta(0) or focal != focal.replace(minute=0, second=0, microsecond=0):
        raise ValueError("canonical UTC focal hour required")
    slots = [focal - offset * HOUR for offset in range(EXPECTED, 0, -1)]
    returns = {symbol: {} for symbol in ASSETS}
    for slot in slots:
        for symbol in ASSETS:
            value = pair(points, slot, symbol)
            if value is not None:
                returns[symbol][slot] = value
    common = set.intersection(*(set(values) for values in returns.values()))
    overall = coverage(slots, common)
    adequate = (overall["valid"] >= MIN_COMMON and overall["minimum_day"] >= MIN_DAY
                and overall["minimum_hour"] >= MIN_HOUR and overall["max_gap"] <= MAX_GAP)
    assets = {}
    for symbol, values in returns.items():
        current = pair(points, focal, symbol)
        assets[symbol] = {
            **coverage(slots, set(values)),
            "focal": current,
            "at_least_as_large": (sum(abs(values[s]) >= abs(current) for s in common)
                                  if adequate and current is not None else None),
        }
    return {"common": overall, "adequate": adequate, "assets": assets}


def _ranges_text(ranges):
    if not ranges:
        return "none"
    return "; ".join(stamp(a) if a == b else f"{stamp(a)} to {stamp(b)}" for a, b in ranges)


def render_baseline(root, sha, day, config):
    # Fixed final UTC slot, even if missing; never select a favourable focal hour.
    focal = datetime(day.year, day.month, day.day, 23, tzinfo=timezone.utc)
    lines = [
        "## Hourly context — gap-aware preceding 30 days",
        "",
        f"Fixed focal return ending {stamp(focal)}; preceding 720 return slots end "
        f"from {stamp(focal - EXPECTED * HOUR)} through {stamp(focal - HOUR)} inclusive.",
        "Only original adjacent valid-ok observations with positive USD prices, consistent "
        "CoinGecko asset identity and 55–65-minute provider timestamp separation qualify.",
        "No gap bridging, interpolation, candle substitution or look-ahead.",
        "Gate: at least 684/720 common BTC/ETH/SOL pairs, at least 20/24 in each "
        "consecutive 24-hour segment, at least 27/30 for every UTC hour-of-day, "
        "and no run of more than three missing common return slots.",
        "",
    ]
    try:
        points = load_points(root, sha, focal, config)
    except ObservationHourPopulationError:
        return lines + ["Historical population could not be verified: **insufficient evidence**. "
                        "Coverage counts unavailable; no historical rank.", ""]
    result = evaluate(points, focal)
    common = result["common"]
    lines += [
        f"Common valid pairs: **{common['valid']}/{EXPECTED}**. Minimum segment: "
        f"{common['minimum_day']}/24; minimum UTC-hour stratum: {common['minimum_hour']}/30; "
        f"longest missing-pair run: {common['max_gap']}.",
        f"Baseline gate: **{'adequate for descriptive comparison' if result['adequate'] else 'insufficient evidence'}**.",
        "",
        "| Asset | Qualified prior pairs | Focal hourly move | Prior common absolute moves at least as large |",
        "| --- | ---: | --- | --- |",
    ]
    for symbol, item in result["assets"].items():
        current = item["focal"]
        if current is None:
            move = "unavailable"
        else:
            first = points[focal - HOUR][symbol][1]
            last = points[focal][symbol][1]
            move = f"{current:+.2f}% ({stamp(first)} to {stamp(last)})"
        count = item["at_least_as_large"]
        rank = "insufficient evidence" if count is None else f"{count}/{common['valid']}"
        lines.append(f"| {symbol} | {item['valid']}/{EXPECTED} | {move} | {rank} |")
    lines += ["", "Missing or unqualified return-ending UTC slots (inclusive):", ""]
    for symbol, item in result["assets"].items():
        lines.append(f"- {symbol}: {_ranges_text(item['missing'])}.")
    lines += [
        f"- Common: {_ranges_text(common['missing'])}.",
        "",
        "Missing or rejected observations can bias the comparison. Counts are descriptive "
        "only, not probabilities, significance, independent market verification or trading signals.",
        "",
    ]
    return lines
