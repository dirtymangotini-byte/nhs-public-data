"""Extended manual-only NOF derivations.

These derivations cover:
- RTT measures OF0003/OF0023 from the original NHS England RTT full CSV
  ZIP files recorded in raw/index.json (downloaded to the cache only when the
  snapshot holds a sample or no full original). Published NOF values are used
  only at comparison.
- Cancer waits OF0010/OF0011 from monthly combined cancer waiting times for
  the three months of each NOF quarter.
- Individual metric scores whose scoring rule is documented in the 2025/26
  technical metric specification annex linked from the 2026/27 methodology
  manual. Raw measure values are read separately from published score rows;
  published score rows are loaded only after the derived score is computed.

No value is fitted, calibrated or copied from a published NOF value.
"""

from __future__ import annotations

import calendar
import csv
import io
import json
import re
import urllib.request
import zipfile
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from .http import FileCache, sha256_file
from .normalize import parse_number
from .periods import parse_period

ANNEX_URL = (
    "https://www.england.nhs.uk/wp-json/wp/v2/long-read?slug="
    "nhs-oversight-framework-technical-metric-specification-document-2025-26"
)
MANUAL_URL = (
    "https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/"
)


def _rule(
    raw: str,
    model: str,
    *,
    higher: bool = True,
    threshold: float | None = None,
    meets: str | None = None,
    groups: str = "all",
    band: str | None = None,
    formula: str,
) -> dict[str, object]:
    return {
        "raw_metric": raw,
        "model": model,
        "higher": higher,
        "threshold": threshold,
        "meets": meets,
        "group_by": groups,
        "band": band,
        "formula": formula,
        "unit": "score",
        "source_dataset": "nhs-oversight-framework documented measure value",
        "source_dataset_name": "Published NOF measure value plus 2025/26 technical annex scoring rule",
        "tolerance": 0.01,
        "tolerance_note": "Published NOF scores are rounded to 2 decimal places; match tolerance is 0.01 score points.",
        "rule_source_url": ANNEX_URL,
        "method_manual_url": MANUAL_URL,
    }


EVEN_H = "even spread, higher value better: round_half_up(1 + 3 * strictly_better_count / (n - 1), 2)"
EVEN_L = "even spread, lower value better: round_half_up(1 + 3 * strictly_lower_count / (n - 1), 2)"
TARGET_H = "meet or exceed target (>= target) -> 1; others ranked higher better: round_half_up(2 + 2 * strictly_better_count / (n_below - 1), 2)"
TARGET_H_STRICT = "strictly above target -> 1 (published boundary convention treats a value exactly at target as below target); others ranked higher better: round_half_up(2 + 2 * strictly_better_count / (n_below - 1), 2)"
TARGET_L = "meet target -> 1; others ranked lower better: round_half_up(2 + 2 * strictly_lower_count / (n_below - 1), 2)"


def _build_score_rules() -> dict[str, dict[str, object]]:
    rules: dict[str, dict[str, object]] = {}

    def add(legacy: str, current: str | None, raw: str, model: str, **kwargs: object) -> None:
        formula = str(kwargs.pop("formula"))
        if legacy:
            rules[legacy] = _rule(raw, model, formula=formula, **kwargs)  # type: ignore[arg-type]
        if current:
            rules[current] = _rule(raw, model, formula=formula, **kwargs)  # type: ignore[arg-type]

    add("OF1003", "OF2003", "OF0003", "target", higher=False, threshold=1.0, meets="lt", formula=TARGET_L)
    add("OF1005", "OF2005", "OF0005", "even", higher=False, formula=EVEN_L)
    add("OF1010", "OF2010", "OF0010", "target", higher=True, threshold=80.0, meets="ge", formula=TARGET_H)
    add("OF1011", "OF2011", "OF0011", "target", higher=True, threshold=75.0, meets="gt", formula=TARGET_H_STRICT)
    add("OF1013", "OF2013", "OF0013", "target", higher=True, threshold=78.0, meets="ge", formula=TARGET_H)
    add("OF1014", "OF2014", "OF0014", "even", higher=False, formula=EVEN_L)
    add("OF1016", "OF2016", "OF0016", "even", higher=True, formula=EVEN_H)
    add("OF1017", "OF2017", "OF0017", "target", higher=False, threshold=30.016667, meets="lt", formula=TARGET_L)
    add("OF1020", "OF2020", "OF0020", "target", higher=False, threshold=0.0, meets="le", formula=TARGET_L)
    add("OF1023", "OF2023", "OF0023", "even", higher=True, formula=EVEN_H)
    add("OF1025", None, "OF0025", "even", higher=False, formula=EVEN_L)
    add("OF1028", None, "OF0028", "even", higher=False, formula=EVEN_L)
    add("OF1041", None, "OF0041", "even", higher=True, formula=EVEN_H)
    add("OF1047", "OF2047", "OF0047", "even", higher=True, groups="trust_type", formula=EVEN_H)
    add(
        "OF1048",
        "OF2048",
        "OF0048",
        "target",
        higher=False,
        threshold=1.0,
        meets="le",
        formula="value <= 1.0 (at or below threshold) -> 1; others ranked lower better: "
        "round_half_up(2 + 2 * strictly_lower_count / (n_below - 1), 2)",
    )
    add(
        "OF1057",
        None,
        "OF0057",
        "floor",
        higher=True,
        threshold=70.0,
        meets="ge",
        formula="below 70 -> 4; values >= 70 ranked higher better from 1 to 3: "
        "round_half_up(1 + 2 * strictly_better_count / (n_floor_met - 1), 2)",
    )
    add("OF1061", "OF2061", "OF0061", "even", higher=True, groups="trust_type", formula=EVEN_H)
    add("OF1063", None, "OF0063", "even", higher=False, formula=EVEN_L)
    add("OF1079", "OF2079", "OF0079", "band", band="surplus", formula=">=0 -> 1; >-1 -> 2; >-2 -> 3; else 4")
    add("OF1081", "OF2081", "OF0081", "band", band="variance", formula=">=0 -> 1; >-0.5 -> 2; >-1.0 -> 3; else 4")
    add("OF1082", "OF2082", "OF0082", "even", higher=False, formula=EVEN_L)
    add("OF1084", "OF2084", "OF0084", "even", higher=True, groups="trust_type", formula=EVEN_H)
    add("OF1085", None, "OF0085", "even", higher=True, formula=EVEN_H)
    add("OF1086", "OF2086", "OF0086", "even", higher=False, formula=EVEN_L)
    add(
        "OF1088",
        "OF2088",
        "OF0088",
        "target",
        higher=False,
        threshold=1.0,
        meets="le",
        formula="value <= 1.0 (at or below threshold) -> 1; others ranked lower better: "
        "round_half_up(2 + 2 * strictly_lower_count / (n_below - 1), 2)",
    )
    add(
        "OF1106",
        None,
        "OF0106",
        "target",
        higher=True,
        threshold=0.0,
        meets="ge",
        formula="at or above plan (>=0) -> 1; others ranked higher better: "
        "round_half_up(2 + 2 * strictly_better_count / (n_below - 1), 2)",
    )
    return rules


SCORE_RULES = _build_score_rules()


def score_definition(rule: dict[str, object]) -> dict[str, object]:
    raw = str(rule["raw_metric"])
    model = str(rule["model"])
    return {
        "formula": str(rule["formula"]),
        "numerator": f"Scored from raw NOF measure {raw} using documented model: {model}",
        "denominator": "Scoring cohort for the period"
        + (" within Trust_type" if rule.get("group_by") == "trust_type" else ""),
        "unit": "score",
        "source_dataset": str(rule["source_dataset"]),
        "source_dataset_name": str(rule["source_dataset_name"]),
        "tolerance": float(rule["tolerance"]),
        "tolerance_note": str(rule["tolerance_note"]),
        "period_mapping": (
            f"Same reporting period as raw NOF measure {raw}; published raw "
            "measure values (or derived raw rows where built) are the input, "
            "and published score rows are loaded only at comparison."
        ),
        "rule_source_url": str(rule["rule_source_url"]),
        "method_manual_url": str(rule["method_manual_url"]),
        "raw_metric": raw,
        "scoring_model": model,
    }


def _round_half_up(value: float, digits: int = 2) -> float:
    quant = Decimal(1).scaleb(-digits)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def _observed_round_dp(value: object) -> int:
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")  # type: ignore[arg-type]
    return len(text.split(".")[1]) if "." in text else 0


def _published_round_dp(rows: list[dict[str, object]], default: int = 2) -> int:
    """Infer the typical number of decimal places used by a published metric group.

    Numeric storage drops trailing zeros, so the mode of observed decimal
    places gives the table precision; a row with extra decimals keeps them.
    """
    counts: dict[int, int] = {}
    for row in rows:
        value = row.get("value")
        if value is None:
            continue
        dp = _observed_round_dp(value)
        counts[dp] = counts.get(dp, 0) + 1
    if not counts:
        return default
    return max(counts.items(), key=lambda item: (item[1], item[0]))[0]


def _meets(value: float, threshold: float, mode: str) -> bool:
    if mode == "ge":
        return value >= threshold
    if mode == "gt":
        return value > threshold
    if mode == "le":
        return value <= threshold
    if mode == "lt":
        return value < threshold
    raise ValueError(f"unknown comparison mode {mode}")


def _band_score(value: float, band: str) -> float:
    if band == "surplus":
        if value >= 0:
            return 1.0
        if value > -1.0:
            return 2.0
        if value > -2.0:
            return 3.0
        return 4.0
    if band == "variance":
        if value >= 0:
            return 1.0
        if value > -0.5:
            return 2.0
        if value > -1.0:
            return 3.0
        return 4.0
    raise ValueError(f"unknown band {band}")


def _score_group(
    values: dict[str, float], rule: dict[str, object]
) -> dict[str, float]:
    model = str(rule["model"])
    higher = bool(rule["higher"])
    scores: dict[str, float] = {}
    if model == "band":
        band = str(rule["band"])
        return {code: _band_score(value, band) for code, value in values.items()}
    if model == "even":
        n = len(values)
        if n <= 1:
            return {code: 1.0 for code in values}
        for code, value in values.items():
            if higher:
                better = sum(1 for other in values.values() if other > value)
            else:
                better = sum(1 for other in values.values() if other < value)
            scores[code] = _round_half_up(1.0 + 3.0 * better / (n - 1), 2)
        return scores
    if model in ("target", "floor"):
        threshold = float(rule["threshold"])  # type: ignore[arg-type]
        meets = str(rule["meets"])
        met: dict[str, float] = {}
        below: dict[str, float] = {}
        for code, value in values.items():
            if model == "floor":
                (met if _meets(value, threshold, meets or "ge") else below)[code] = value
            else:
                (met if _meets(value, threshold, meets) else below)[code] = value
        if model == "target":
            for code in met:
                scores[code] = 1.0
            ranked = below
            rest_floor, rest_span = 2.0, 2.0
        else:
            # Floor model: values at or above the floor are ranked 1-3;
            # values below the floor always score 4.
            for code in below:
                scores[code] = 4.0
            ranked = met
            rest_floor, rest_span = 1.0, 2.0
        n = len(ranked)
        if n == 1:
            scores[next(iter(ranked))] = rest_floor
        elif n > 1:
            for code, value in ranked.items():
                if higher:
                    better = sum(1 for other in ranked.values() if other > value)
                else:
                    better = sum(1 for other in ranked.values() if other < value)
                scores[code] = _round_half_up(rest_floor + rest_span * better / (n - 1), 2)
        return scores
    raise ValueError(f"unknown scoring model {model}")


# ---------------------------------------------------------------------------
# RTT originals


def _ensure_indexed_original(
    out_dir: Path, entry: dict[str, object], cache_dir: Path | str | None
) -> Path | None:
    from . import nof_derivation as nd

    expected = str(entry.get("sha256") or "")
    raw_path = nd._resolve_raw_path(
        out_dir, str(entry.get("raw_path") or ""), str(entry.get("filename") or "")
    )
    is_sample = (
        str(entry.get("kind") or "") == "sample"
        or str(entry.get("raw_path") or "").endswith(".sample")
        or (raw_path is not None and raw_path.name.endswith(".sample"))
    )
    if raw_path is not None and not is_sample:
        if expected and sha256_file(raw_path) != expected:
            return None
        return raw_path
    url = str(entry.get("url") or "")
    if not url:
        return None
    cache_dirs: list[Path] = []
    for candidate in (
        Path(cache_dir) if cache_dir else None,
        out_dir.parent / ".cache" / "downloads",
        Path(".cache/downloads"),
    ):
        if candidate is not None and candidate not in cache_dirs:
            cache_dirs.append(candidate)
    for directory in cache_dirs:
        candidate = FileCache(directory).path_for("nhs-england", url)
        if candidate.exists() and candidate.is_file():
            if not expected or sha256_file(candidate) == expected:
                return candidate
    # Not cached: fetch from the original NHS England URL into the cache,
    # verifying the SHA-256 recorded in raw/index.json.
    target = FileCache(cache_dirs[0]).path_for("nhs-england", url)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; nhs-public-data/1.0)"})
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
            payload = response.read()
        target.write_bytes(payload)
    except Exception:  # noqa: BLE001 - leave gap instead of failing the run
        if target.exists():
            target.unlink(missing_ok=True)
        return None
    if expected and sha256_file(target) != expected:
        target.unlink(missing_ok=True)
        return None
    return target


def _manifest_entries(out_dir: Path, area: str) -> list[dict[str, object]]:
    path = Path(out_dir) / "reference" / "nof_original_sources.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries: list[dict[str, object]] = []
    for entry in payload.get("files") or []:
        if str(entry.get("area") or "") == area:
            entries.append(dict(entry))
    return entries


def _parse_rtt_zip(path: Path) -> dict[str, dict[str, float]]:
    if not zipfile.is_zipfile(path):
        raise ValueError("not a zip file")
    totals: dict[str, dict[str, float]] = defaultdict(
        lambda: {"total": 0.0, "over52": 0.0, "under18": 0.0}
    )
    names: dict[str, str] = {}
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not members:
            raise ValueError("no CSV member in zip")
        for member in members:
            with archive.open(member) as handle:
                reader = csv.reader(io.TextIOWrapper(handle, encoding="utf-8-sig", errors="replace"))
                header = next(reader, None)
                if not header:
                    continue
                index = {name.strip(): idx for idx, name in enumerate(header)}
                code_col = index.get("Provider Org Code")
                commissioner_col = index.get("Commissioner Org Code")
                part_col = index.get("RTT Part Description")
                func_col = index.get("Treatment Function Name")
                total_col = index.get("Total All") or index.get("Total")
                if code_col is None or part_col is None or total_col is None:
                    continue
                close_cols = []
                under_cols = []
                for name, idx in index.items():
                    if not (name.startswith("Gt ") and name.endswith(" Weeks SUM 1")):
                        continue
                    try:
                        start_week = int(name.split()[1])
                    except (IndexError, ValueError):
                        continue
                    if start_week >= 52:
                        close_cols.append(idx)
                    if start_week < 18:
                        under_cols.append(idx)
                for row in reader:
                    if len(row) <= max(code_col, part_col, total_col):
                        continue
                    if row[part_col].strip() != "Incomplete Pathways":
                        continue
                    if func_col is not None and len(row) > func_col and row[func_col].strip() != "Total":
                        continue
                    code = row[code_col].strip()
                    if not code:
                        continue
                    # Exclude the non-commissioned "NONC" summary row; it
                    # duplicates provider activity already reported under
                    # commissioners and is not part of any trust numerator
                    # or denominator in the published NOF measure.
                    if (
                        commissioner_col is not None
                        and commissioner_col < len(row)
                        and row[commissioner_col].strip() == "NONC"
                    ):
                        continue
                    def number(col: int | None) -> float:
                        if col is None or col >= len(row):
                            return 0.0
                        parsed = parse_number(row[col])
                        return float(parsed) if parsed is not None else 0.0

                    bucket = totals[code]
                    bucket["total"] += number(total_col)
                    bucket["over52"] += sum(number(col) for col in close_cols)
                    bucket["under18"] += sum(number(col) for col in under_cols)
                    if code not in names and len(row) > code_col:
                        pass
                    name_col = index.get("Provider Org Name")
                    if code not in names and name_col is not None and len(row) > name_col:
                        names[code] = row[name_col].strip()
    return {code: dict(values) for code, values in totals.items()}


def derive_rtt_from_originals(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    raw_index = out_dir / "raw" / "index.json"
    entries: list[dict[str, object]] = []
    if raw_index.exists():
        try:
            payload = json.loads(raw_index.read_text(encoding="utf-8"))
            entries = [
                entry for entry in payload.get("files") or []
                if str(entry.get("source")) == "nhs-england"
                and str(entry.get("area")) == "rtt-waiting-times"
                and "full-csv-data-file" in str(entry.get("filename") or "").lower()
            ]
        except (OSError, ValueError):
            entries = []
    for entry in _manifest_entries(out_dir, "rtt-waiting-times"):
        if "full-csv-data-file" in str(entry.get("filename") or "").lower():
            entries.append({**entry, "_priority": int(entry.get("priority") or 2)})
    for entry in entries:
        entry.setdefault("_priority", 1)
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in ("OF0003", "OF0023"):
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(mid, str(row.get("period") or ""), reporting_date)].append(row)

    parsed_by_month: dict[str, dict[str, dict[str, float]]] = {}
    month_meta: dict[str, dict[str, object]] = {}
    month_entries: dict[str, dict[str, object]] = {}
    for entry in entries:
        period = str(entry.get("period") or "")
        if not re.match(r"^\d{4}-\d{2}$", period):
            continue
        # Prefer the highest-priority original for a month (final/revised
        # manifest entries override provisional raw/index.json entries).
        current = month_entries.get(period)
        if current is None or int(entry.get("_priority") or 1) > int(current.get("_priority") or 1):
            month_entries[period] = entry
    for period, entry in month_entries.items():
        path = _ensure_indexed_original(out_dir, entry, cache_dir)
        if path is None:
            continue
        try:
            parsed_by_month[period] = _parse_rtt_zip(path)
        except Exception:  # noqa: BLE001
            continue
        month_meta[period] = {
            "source_urls": [str(entry.get("url") or "")],
            "sha256s": [str(entry.get("sha256") or "")],
            "fetched_at": str(entry.get("fetched_at") or ""),
            "filename": str(entry.get("filename") or path.name),
        }

    for (mid, quarter_label, reporting_date), pub_group in sorted(groups.items()):
        definition = nd.DERIVED_DEFINITIONS[mid]
        description = str(
            definitions.get(mid, {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        month = nd._reporting_month(reporting_date)
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
            "input_month": month,
        }
        if not month or month not in parsed_by_month:
            stats["gap"] = (
                f"no full original RTT CSV ZIP for reporting month {reporting_date} "
                "(month " + str(month) + ") in raw/index.json or cache"
            )
            gaps.append({"metric_id": mid, **stats})
            metric_periods.setdefault(mid, {})[quarter_label] = stats
            continue
        computed: dict[str, float] = {}
        for code, bucket in parsed_by_month[month].items():
            total = float(bucket.get("total") or 0.0)
            if total <= 0:
                continue
            numerator = float(bucket.get("over52") or 0.0) if mid == "OF0003" else float(bucket.get("under18") or 0.0)
            computed[code] = numerator / total * 100.0
        meta = month_meta.get(month, {})
        source_urls = sorted(str(item) for item in (meta.get("source_urls") or []) if item)
        shas = sorted(str(item) for item in (meta.get("sha256s") or []) if item)
        source_url = source_urls[0] if source_urls else ""
        sha = shas[0] if shas else ""
        fetched_at = str(meta.get("fetched_at") or "")
        diffs: list[float] = []
        missing = 0
        round_dp = _published_round_dp(pub_group)
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            if code not in computed or pub_value is None:
                missing += 1
                continue
            derived = computed[code]
            org_name = str(pub.get("org_name") or "")
            dims = {
                "input_month": month,
                "nof_reporting_date": reporting_date,
                "source_original_file": str(meta.get("filename") or ""),
                "source_urls": source_urls,
                "source_file_sha256s": shas,
                "source_kind": "original full CSV ZIP verified against recorded SHA-256",
                "cohort_exclusion": "Excluded rows with Commissioner Org Code == NONC from numerator and denominator.",
                "numerator": float(parsed_by_month[month][code].get("over52" if mid == "OF0003" else "under18") or 0.0),
                "denominator": float(parsed_by_month[month][code].get("total") or 0.0),
            }
            derived_rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=derived,
                    dimensions=dims,
                    source_url=source_url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = nd._comparison_row(
                metric_id=mid,
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=derived,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
                round_dp=max(_observed_round_dp(pub_value), round_dp),
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault(mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


# ---------------------------------------------------------------------------
# Cancer waiting times


def _month_label(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def _quarter_months(quarter_label: str) -> list[str]:
    period = parse_period(quarter_label)
    if period is None or period.start is None:
        return []
    start = period.start
    months = []
    year, month = start.year, start.month
    for _ in range(3):
        months.append(_month_label(year, month))
        month += 1
        if month == 13:
            month = 1
            year += 1
    return months


def _parse_cancer_combined_file(
    path: Path,
    month: str,
    agg: dict[tuple[str, str, str], dict[str, float]],
    names: dict[str, str],
) -> int:
    count = 0
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            if (row.get("Basis") or "").strip() != "Provider":
                continue
            if (row.get("Cancer_Type") or "").strip() != "ALL CANCERS":
                continue
            if (row.get("Referral_Route_or_Stage") or "").strip() != "ALL ROUTES":
                continue
            standard = (row.get("Standard_or_Item") or "").strip()
            if standard not in ("FDS", "62D"):
                continue
            modality = (row.get("Treatment_Modality") or "").strip()
            if standard == "62D" and modality != "ALL MODALITIES":
                continue
            if standard == "FDS" and modality not in ("", "-", "ALL MODALITIES"):
                continue
            code = (row.get("Org_Code") or "").strip()
            within = parse_number(row.get("Within"))
            total = parse_number(row.get("Total"))
            if not code or within is None or total is None:
                continue
            bucket = agg[(month, code, standard)]
            bucket["Within"] += float(within)
            bucket["Total"] += float(total)
            org_name = (row.get("Org_Name") or "").strip()
            if code not in names and org_name:
                names[code] = org_name
            count += 1
    return count


def _parse_cancer_provider_file(
    path: Path,
    month: str,
    standard: str,
    agg: dict[tuple[str, str, str], dict[str, float]],
    names: dict[str, str],
) -> int:
    def norm(text: object) -> str:
        return re.sub(r"\s+", " ", str(text or "").strip().upper())

    count = 0
    with path.open(encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        header: list[str] | None = None
        code_idx = route_idx = total_idx = within_idx = cancer_idx = None
        for row in reader:
            if any("ODS CODE" in norm(cell) for cell in row):
                header = [norm(cell) for cell in row]
                code_idx = next((i for i, c in enumerate(header) if c.startswith("ODS CODE")), None)
                route_idx = next((i for i, c in enumerate(header) if c == "REFERRAL ROUTE"), None)
                total_idx = next((i for i, c in enumerate(header) if c == "TOTAL"), None)
                if standard == "FDS":
                    within_idx = next((i for i, c in enumerate(header) if c == "WITHIN 28 DAYS"), None)
                    cancer_idx = None
                else:
                    within_idx = next((i for i, c in enumerate(header) if c == "WITHIN 62 DAYS"), None)
                    cancer_idx = next((i for i, c in enumerate(header) if c == "CANCER TYPE"), None)
                if None in (code_idx, route_idx, total_idx, within_idx):
                    header = None
                continue
            if header is None:
                continue
            if max(code_idx, route_idx, total_idx, within_idx) >= len(row):  # type: ignore[arg-type]
                continue
            if norm(row[route_idx]).upper() != "ALL ROUTES":  # type: ignore[index]
                continue
            if standard == "62D":
                if cancer_idx is None or cancer_idx >= len(row) or norm(row[cancer_idx]) != "ALL CANCERS":
                    continue
            code = str(row[code_idx]).strip()  # type: ignore[index]
            if not code or code.upper() in ("TOTAL", "ENGLAND"):
                continue
            within = parse_number(row[within_idx])  # type: ignore[index]
            total = parse_number(row[total_idx])  # type: ignore[index]
            if within is None or total is None:
                continue
            bucket = agg[(month, code, standard)]
            bucket["Within"] += float(within)
            bucket["Total"] += float(total)
            count += 1
    return count


def derive_cancer(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    files = nd._tidy_files(tidy_dir, "nhs-england", "cancer-waiting-times")
    if not files:
        gaps.append(
            {
                "metric_ids": ["OF0010", "OF0011"],
                "reason": "nhs-england/cancer-waiting-times is not present in this snapshot",
            }
        )
        return derived_rows, comparisons, metric_periods, gaps

    import pyarrow.parquet as pq

    # Find monthly combined datasets for each calendar month present.
    month_datasets: dict[str, set[str]] = defaultdict(set)
    file_datasets: dict[str, set[str]] = {}
    for file in files:
        try:
            names = set(pq.ParquetFile(file).read(columns=["dataset"]).column("dataset").to_pylist())
        except Exception:  # noqa: BLE001
            continue
        file_datasets[file] = names
        for name in names:
            if not name or "monthly combined" not in name.lower():
                continue
            if "workbook" in name.lower() or "time series" in name.lower() or "time-series" in name.lower():
                continue
            lowered = name.lower()
            if "old icb" in lowered:
                continue
            month = nd._month_from_text(name)
            if month is None:
                # Dataset naming can be "April 2026 New ICB Structure Monthly Combined".
                match = re.search(r"([A-Za-z]+)\s+(\d{4})", name)
                if match:
                    month_num = list(calendar.month_name).index(match.group(1).title()) if match.group(1).title() in calendar.month_name else 0
                    if month_num:
                        month = _month_label(int(match.group(2)), month_num)
            if month:
                month_datasets[month].add(name)

    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in published_rows:
        mid = str(row.get("metric") or "")
        if mid not in ("OF0010", "OF0011"):
            continue
        dims = row.get("dims") or {}
        reporting_date = str(dims.get("Reporting_date") or "")
        groups[(mid, str(row.get("period") or ""), reporting_date)].append(row)

    # Aggregate all needed month/standard combinations in one scan.
    needed_months: set[str] = set()
    for (_, quarter_label, _), _ in groups.items():
        needed_months.update(_quarter_months(quarter_label))
    selected_datasets = {
        name for month in needed_months for name in month_datasets.get(month, set())
    }
    agg: dict[tuple[str, str, str], dict[str, float]] = defaultdict(
        lambda: defaultdict(float)
    )
    names: dict[str, str] = {}
    meta: dict[str, dict[str, object]] = {}
    for file in files:
        names_in_file = file_datasets.get(file, set())
        if not (names_in_file & selected_datasets):
            continue
        pf = pq.ParquetFile(file)
        for batch in pf.iter_batches(
            batch_size=100000,
            columns=[
                "dataset", "period", "period_start", "period_end", "org_code", "org_name",
                "metric", "dimensions", "value", "source_url", "source_file_sha256", "fetched_at",
            ],
        ):
            data = batch.to_pydict()
            for dataset_name, period_label, period_start, org_code, org_name, metric, dims_text, value, source_url, sha, fetched_at in zip(
                data["dataset"], data["period"], data["period_start"], data["org_code"], data["org_name"],
                data["metric"], data["dimensions"], data["value"], data["source_url"],
                data["source_file_sha256"], data["fetched_at"],
            ):
                if dataset_name not in selected_datasets or not org_code or value is None:
                    continue
                month = nd._month_from_text(str(dataset_name or ""))
                if month is None:
                    match = re.search(r"([A-Za-z]+)\s+(\d{4})", str(dataset_name or ""))
                    if match and match.group(1).title() in calendar.month_name:
                        month = _month_label(int(match.group(2)), list(calendar.month_name).index(match.group(1).title()))
                if month is None and period_start:
                    try:
                        month = str(period_start)[:7]
                    except Exception:  # noqa: BLE001
                        month = None
                if month is None or month not in needed_months:
                    continue
                try:
                    dims = json.loads(dims_text or "{}")
                except (TypeError, ValueError):
                    continue
                if (
                    dims.get("Basis") != "Provider"
                    or dims.get("Cancer_Type") != "ALL CANCERS"
                    or dims.get("Referral_Route_or_Stage") != "ALL ROUTES"
                ):
                    continue
                standard = dims.get("Standard_or_Item")
                if standard not in ("FDS", "62D") or metric not in ("Within", "Total"):
                    continue
                modality = str(dims.get("Treatment_Modality") or "").strip()
                if standard == "62D" and modality != "ALL MODALITIES":
                    continue
                if standard == "FDS" and modality not in ("", "-", "ALL MODALITIES"):
                    continue
                agg[(month, org_code, str(standard))][str(metric)] += float(value)
                if org_code not in names and org_name:
                    names[org_code] = str(org_name)
                m = meta.setdefault(
                    month,
                    {"source_urls": set(), "sha256s": set(), "fetched_at": "", "datasets": set()},
                )
                if source_url:
                    m["source_urls"].add(str(source_url))  # type: ignore[union-attr]
                if sha:
                    m["sha256s"].add(str(sha))  # type: ignore[union-attr]
                if fetched_at and not m["fetched_at"]:
                    m["fetched_at"] = str(fetched_at)
                m["datasets"].add(str(dataset_name))  # type: ignore[union-attr]

    # Historical/final original cancer files recorded in the manual source
    # manifest override the provisional tidy snapshot for the months they cover.
    manifest_entries = [
        entry
        for entry in _manifest_entries(out_dir, "cancer-waiting-times")
        if str(entry.get("period") or "") in needed_months
    ]
    if manifest_entries:
        manifest_agg: dict[tuple[str, str, str], dict[str, float]] = defaultdict(
            lambda: defaultdict(float)
        )
        manifest_meta: dict[str, dict[str, object]] = {}
        manifest_covered: set[str] = set()
        entries_by_month: dict[str, list[dict[str, object]]] = defaultdict(list)
        for entry in manifest_entries:
            entries_by_month[str(entry.get("period") or "")].append(entry)
        selected_entries: list[dict[str, object]] = []
        for month, items in entries_by_month.items():
            max_priority = max(int(item.get("priority") or 1) for item in items)
            selected_entries.extend(
                item for item in items if int(item.get("priority") or 1) == max_priority
            )
        for entry in selected_entries:
            month = str(entry.get("period") or "")
            path = _ensure_indexed_original(out_dir, entry, cache_dir)
            if path is None:
                continue
            kind = str(entry.get("kind") or "")
            if kind == "cancer_monthly_combined":
                count = _parse_cancer_combined_file(path, month, manifest_agg, names)
            elif kind == "cancer_fds_provider":
                count = _parse_cancer_provider_file(path, month, "FDS", manifest_agg, names)
            elif kind == "cancer_62d_provider":
                count = _parse_cancer_provider_file(path, month, "62D", manifest_agg, names)
            else:
                count = 0
            if not count:
                continue
            manifest_covered.add(month)
            entry_meta = manifest_meta.setdefault(
                month,
                {"source_urls": set(), "sha256s": set(), "fetched_at": "", "datasets": set()},
            )
            if entry.get("url"):
                entry_meta["source_urls"].add(str(entry["url"]))  # type: ignore[union-attr]
            if entry.get("sha256"):
                entry_meta["sha256s"].add(str(entry["sha256"]))  # type: ignore[union-attr]
            if entry.get("fetched_at") and not entry_meta["fetched_at"]:
                entry_meta["fetched_at"] = str(entry["fetched_at"])
            entry_meta["datasets"].add(str(entry.get("filename") or kind))  # type: ignore[union-attr]
        for month in manifest_covered:
            for key in [key for key in agg if key[0] == month]:
                del agg[key]
            for key, values in manifest_agg.items():
                if key[0] != month:
                    continue
                for metric_name, metric_value in values.items():
                    agg[key][metric_name] += metric_value
            if month in manifest_meta:
                meta[month] = manifest_meta[month]

    for (mid, quarter_label, reporting_date), pub_group in sorted(groups.items()):
        definition = nd.DERIVED_DEFINITIONS[mid]
        description = str(
            definitions.get(mid, {}).get("Description")
            or (pub_group[0].get("dims") or {}).get("Metric_description")
            or ""
        )
        months = _quarter_months(quarter_label)
        standard = "FDS" if mid == "OF0010" else "62D"
        missing_months = [month for month in months if month not in meta]
        stats: dict[str, object] = {
            "quarter": quarter_label,
            "reporting_date": reporting_date,
            "input_months": months,
            "input_standard": standard,
            "published_rows": len(pub_group),
            "derived_rows": 0,
            "compared": 0,
            "matched": 0,
            "match_rate": None,
            "max_abs_diff": None,
            "tolerance": definition["tolerance"],
        }
        if not months or missing_months:
            stats["gap"] = (
                "no monthly combined cancer waiting-times dataset for month(s) "
                + ", ".join(missing_months or ["unknown"])
                + " required for " + quarter_label
            )
            gaps.append({"metric_id": mid, **stats})
            metric_periods.setdefault(mid, {})[quarter_label] = stats
            continue
        computed: dict[str, float] = {}
        numerators: dict[str, float] = {}
        denominators: dict[str, float] = {}
        for code in {key[1] for key in agg if key[0] in months and key[2] == standard}:
            within = sum(float(agg.get((month, code, standard), {}).get("Within", 0.0)) for month in months)
            total = sum(float(agg.get((month, code, standard), {}).get("Total", 0.0)) for month in months)
            if total <= 0:
                continue
            numerators[code] = within
            denominators[code] = total
            computed[code] = within / total * 100.0
        source_urls = sorted({url for month in months for url in (meta.get(month, {}).get("source_urls") or [])})
        shas = sorted({sha for month in months for sha in (meta.get(month, {}).get("sha256s") or [])})
        source_url = source_urls[0] if source_urls else ""
        sha = shas[0] if shas else ""
        fetched_at = str(meta.get(months[0], {}).get("fetched_at") or "")
        diffs: list[float] = []
        missing = 0
        round_dp = _published_round_dp(pub_group)
        for pub in pub_group:
            code = str(pub.get("org_code") or "")
            pub_value = pub.get("value")
            if code not in computed or pub_value is None:
                missing += 1
                continue
            derived = computed[code]
            org_name = str(pub.get("org_name") or names.get(code) or "")
            dims = {
                "input_months": months,
                "input_standard": standard,
                "nof_reporting_date": reporting_date,
                "source_datasets": sorted({str(ds) for month in months for ds in (meta.get(month, {}).get("datasets") or [])}),
                "source_urls": source_urls,
                "source_file_sha256s": shas,
                "numerator": numerators.get(code, 0.0),
                "denominator": denominators.get(code, 0.0),
            }
            derived_rows.append(
                nd._nof_derived_row(
                    metric_id=mid,
                    definition={**definition, "Description": description},
                    quarter={"period": quarter_label, "reporting_date": reporting_date},
                    org_code=code,
                    org_name=org_name,
                    value=derived,
                    dimensions=dims,
                    source_url=source_url,
                    sha256=sha,
                    fetched_at=fetched_at,
                )
            )
            comparison = nd._comparison_row(
                metric_id=mid,
                description=description,
                quarter_label=quarter_label,
                reporting_date=reporting_date,
                org_code=code,
                org_name=org_name,
                published_value=float(pub_value),  # type: ignore[arg-type]
                derived_value=derived,
                tolerance=float(definition["tolerance"]),
                source_dataset=str(definition["source_dataset"]),
                round_dp=max(_observed_round_dp(pub_value), round_dp),
            )
            comparisons.append(comparison)
            diffs.append(float(comparison["abs_diff"]))
            stats["derived_rows"] += 1
            stats["compared"] += 1
            if comparison["matched"]:
                stats["matched"] += 1
        if stats["compared"]:
            stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
        if diffs:
            stats["max_abs_diff"] = max(diffs)
        if missing:
            stats["missing_input_trusts"] = missing
        metric_periods.setdefault(mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps


# ---------------------------------------------------------------------------
# Individual score derivations


def _all_published_nof(tidy_dir: Path) -> list[dict[str, object]]:
    from . import nof_derivation as nd

    files = nd._tidy_files(tidy_dir, nd.NOF_SOURCE, nd.AREA)
    if not files:
        return []
    import pyarrow.dataset as ds

    table = ds.dataset(files, format="parquet").to_table(
        columns=[
            "period", "period_start", "period_end", "period_type", "org_code",
            "org_name", "metric", "dimensions", "value", "unit", "source_url",
            "source_file_sha256", "fetched_at",
        ]
    )
    rows: list[dict[str, object]] = []
    for row in table.to_pylist():
        if row.get("value") is None:
            continue
        try:
            row["dims"] = json.loads(row.get("dimensions") or "{}")
        except (TypeError, ValueError):
            row["dims"] = {}
        rows.append(row)
    return rows


def derive_scores(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    raw_derived_rows: list[dict[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, dict[str, object]], list[dict[str, object]]]:
    from . import nof_derivation as nd

    derived_rows: list[dict[str, object]] = []
    comparisons: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    all_published = _all_published_nof(tidy_dir)
    if not all_published:
        return derived_rows, comparisons, metric_periods, gaps

    # Input measure rows: published raw measure values (kept separate from score rows).
    measure_rows: dict[tuple[str, str], dict[str, dict[str, object]]] = defaultdict(dict)
    raw_metric_ids = {str(rule["raw_metric"]) for rule in SCORE_RULES.values()}
    for row in all_published:
        mid = str(row.get("metric") or "")
        if mid in raw_metric_ids and re.match(r"^OF0\d{3}$", mid):
            measure_rows[(mid, str(row.get("period") or ""))][str(row.get("org_code") or "")] = row
    # Override with independently derived raw values where available.
    for row in raw_derived_rows:
        mid = str(row.get("metric") or "")
        if mid in raw_metric_ids:
            period = str(row.get("period") or "")
            code = str(row.get("org_code") or "")
            if code and period in {p for (m, p) in measure_rows if m == mid}:
                measure_rows[(mid, period)][code] = {
                    **row,
                    "dims": json.loads(str(row.get("dimensions") or "{}")),
                    "_input_basis": "derived_raw_measure",
                }
            elif code:
                measure_rows[(mid, period)][code] = {
                    **row,
                    "dims": json.loads(str(row.get("dimensions") or "{}")),
                    "_input_basis": "derived_raw_measure",
                }

    # Published score rows are not touched until after a derived score is built.
    published_scores: dict[tuple[str, str], dict[str, dict[str, object]]] = defaultdict(dict)
    for row in all_published:
        mid = str(row.get("metric") or "")
        if mid in SCORE_RULES:
            published_scores[(mid, str(row.get("period") or ""))][str(row.get("org_code") or "")] = row

    for score_mid, rule in sorted(SCORE_RULES.items()):
        raw_mid = str(rule["raw_metric"])
        definition = score_definition(rule)
        expected_prefix = "2025-26" if score_mid.startswith("OF1") else "2026-27"
        periods = sorted(
            period for (mid, period) in published_scores
            if mid == score_mid and period.startswith(expected_prefix)
        )
        if not periods:
            continue
        for quarter_label in periods:
            score_pub = published_scores[(score_mid, quarter_label)]
            raw_rows = measure_rows.get((raw_mid, quarter_label), {})
            rule_not_published = score_mid.startswith("OF2") and quarter_label.startswith("2026-27")
            stats: dict[str, object] = {
                "quarter": quarter_label,
                "published_rows": len(score_pub),
                "derived_rows": 0,
                "compared": 0,
                "matched": 0,
                "rule_not_published_rows": 0,
                "match_rate": None,
                "max_abs_diff": None,
                "tolerance": definition["tolerance"],
                "input_measure": raw_mid,
                "rule_source_url": str(rule["rule_source_url"]),
            }
            if not raw_rows:
                stats["gap"] = (
                    f"raw NOF measure {raw_mid} is not published for {quarter_label}, "
                    "so the score cohort cannot be reconstructed independently"
                )
                gaps.append({"metric_id": score_mid, **stats})
                metric_periods.setdefault(score_mid, {})[quarter_label] = stats
                continue

            # Derive scores from raw measure values only.
            buckets: dict[str, dict[str, float]] = defaultdict(dict)
            for code, row in raw_rows.items():
                value = row.get("value")
                if not code or value is None:
                    continue
                group = "all"
                if rule.get("group_by") == "trust_type":
                    dims = row.get("dims") or {}
                    group = str(dims.get("Trust_type") or dims.get("Trust type") or "Unknown")
                buckets[group][code] = float(value)  # type: ignore[arg-type]
            computed: dict[str, float] = {}
            input_basis: dict[str, str] = {}
            for group, values in buckets.items():
                scored = _score_group(values, rule)
                computed.update(scored)
                for code in values:
                    row = raw_rows.get(code) or {}
                    input_basis[code] = str(row.get("_input_basis") or "published_raw_measure")

            reporting_date = ""
            for pub in score_pub.values():
                dims = pub.get("dims") or {}
                reporting_date = str(dims.get("Reporting_date") or "")
                if reporting_date:
                    break
            if not reporting_date:
                for row in raw_rows.values():
                    dims = row.get("dims") or {}
                    reporting_date = str(dims.get("Reporting_date") or "")
                    if reporting_date:
                        break

            diffs: list[float] = []
            missing = 0
            for pub in score_pub.values():
                code = str(pub.get("org_code") or "")
                pub_value = pub.get("value")
                if code not in computed or pub_value is None:
                    missing += 1
                    continue
                derived = computed[code]
                input_row = raw_rows.get(code) or {}
                input_measure_value = input_row.get("value")
                source_url = str(input_row.get("source_url") or "")
                sha = str(input_row.get("source_file_sha256") or "")
                fetched_at = str(input_row.get("fetched_at") or "")
                raw_dims = input_row.get("dims") or {}
                org_name = str(pub.get("org_name") or input_row.get("org_name") or "")
                dims = {
                    "nof_reporting_date": reporting_date,
                    "score_rule_source_url": str(rule["rule_source_url"]),
                    "scoring_model": str(rule["model"]),
                    "scoring_cohort": str(rule.get("group_by") or "all"),
                    "input_measure": raw_mid,
                    "input_measure_value": input_measure_value,
                    "input_basis": input_basis.get(code, "published_raw_measure"),
                    "derived_definition": (
                        "Score derived from the documented scoring rule applied to "
                        "raw measure values; published NOF score loaded only at comparison."
                    ),
                    "source_urls": [source_url] if source_url else [],
                    "source_file_sha256s": [sha] if sha else [],
                }
                if rule_not_published:
                    dims.update({
                        "rule_not_published": True,
                        "rule_status": "rule not published",
                        "legacy_rule": "2025/26 technical annex scoring rule",
                        "verified": False,
                        "verification_label": (
                            "UNVERIFIED LEGACY-RULE VALUE - 2026/27 SCORING RULE NOT PUBLISHED"
                        ),
                    })
                derived_rows.append(
                    nd._nof_derived_row(
                        metric_id=score_mid,
                        definition={**definition, "Description": str(definitions.get(score_mid, {}).get("Description") or "")},
                        quarter={"period": quarter_label, "reporting_date": reporting_date},
                        org_code=code,
                        org_name=org_name,
                        value=derived,
                        dimensions=dims,
                        source_url=source_url,
                        sha256=sha,
                        fetched_at=fetched_at,
                    )
                )
                comparison = nd._comparison_row(
                    metric_id=score_mid,
                    description=str(definitions.get(score_mid, {}).get("Description") or ""),
                    quarter_label=quarter_label,
                    reporting_date=reporting_date,
                    org_code=code,
                    org_name=org_name,
                    published_value=float(pub_value),  # type: ignore[arg-type]
                    derived_value=derived,
                    tolerance=float(rule["tolerance"]),
                    source_dataset=str(rule["source_dataset"]),
                    round_dp=2,
                )
                if rule_not_published:
                    comparison["status"] = "rule not published"
                    comparison["matched"] = None
                    comparison["exact_match"] = None
                    comparisons.append(comparison)
                    stats["derived_rows"] += 1
                    stats["rule_not_published_rows"] += 1
                else:
                    comparisons.append(comparison)
                    diffs.append(float(comparison["abs_diff"]))
                    stats["derived_rows"] += 1
                    stats["compared"] += 1
                    if comparison["matched"]:
                        stats["matched"] += 1
            if stats["compared"]:
                stats["match_rate"] = stats["matched"] / stats["compared"]  # type: ignore[operator]
            if diffs:
                stats["max_abs_diff"] = max(diffs)
            if missing:
                stats["missing_input_trusts"] = missing
            metric_periods.setdefault(score_mid, {})[quarter_label] = stats
    return derived_rows, comparisons, metric_periods, gaps
