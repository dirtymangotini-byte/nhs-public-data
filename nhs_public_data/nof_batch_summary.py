"""Derive NOF domain, segment and overall summary metrics.

The inputs are the published individual NOF metric scores from the NHS England
NOF trust CSV files (already in the tidy layer) plus the published summary
formulas:

* 2025/26: NHS England public Oversight Framework scoring repository snapshot
  (commit d0d6612, ``parameters.py`` and ``scoring_rules.py``).  Metric-to-domain
  membership, combined HCAI score, combined finance matrix, domain averages,
  quartile segments and the average metric score follow that public code.
* 2026/27: NHS England 2026/27 methodology manual.  Domains use unweighted
  averages except the three infection rates are one combined score (each
  weighted one-third); combined finance replaces the individual finance scores;
  temporary staffing bank/agency scores are excluded from the domain and
  average scores; summary averages are translated to segments with the manual
  thresholds (below 1.94, 1.94-2.33, 2.34-2.77, above 2.77).

The published summary value is never used as an input.  It is loaded only after
the derivation for comparison.  Pre-supplied flags (financial override and
Recovery Support Programme) are not public source files; metrics that need them
are left in ``BATCH_UNBUILT`` with the checked sources and missing items.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

REPO_URL = "https://github.com/nhsengland/Oversight-Framework"
REPO_COMMIT = "d0d6612dd000b9db9fb4263cc9f0e79f1f8840da"
MANUAL_URL = "https://www.england.nhs.uk/long-read/nhs-oversight-framework-2026-27-methodology-manual/"
ANNEX_URL = "https://www.england.nhs.uk/long-read/nhs-oversight-framework-technical-metric-specification-document-2025-26/"
SOURCE_DATASET = "nof-inputs/batch-summary/nof-summary-components"
SOURCE_DATASET_NAME = "NHS England published NOF individual metric scores and public NOF summary formulas"
SUMMARY_IDS = (
    "OF4000", "OF4002", "OF4003", "OF4004", "OF4005",
    "OF4100", "OF4102", "OF4103", "OF4104", "OF4105",
    "OF5000", "OF5002", "OF5003", "OF5004", "OF5005", "OF5007",
    "OF4200", "OF4202", "OF4203", "OF4204", "OF4205", "OF4209",
    "OF4300", "OF4302", "OF4303", "OF4304", "OF4305", "OF4309",
    "OF5200", "OF5202", "OF5203", "OF5204",
)

# 2025/26 domain membership and HCAI/finance composites from the public repo.
DOMAINS_25: dict[str, dict[str, object]] = {
    "OF4000": {
        "domain": "Access to services",
        "segment": "OF4100",
        "components": [
            "OF1003", "OF1005", "OF1010", "OF1011", "OF1013",
            "OF1014", "OF1017", "OF1023", "OF1041", "OF1106",
        ],
    },
    "OF4002": {
        "domain": "Patient safety",
        "segment": "OF4102",
        "components": ["OF1016", "OF1061", "OF1067"],
        "hcai": True,
    },
    "OF4003": {
        "domain": "Finance and productivity",
        "segment": "OF4103",
        "components": ["OF1080", "OF1085", "OF1086"],
    },
    "OF4004": {
        "domain": "People and workforce",
        "segment": "OF4104",
        "components": ["OF1082", "OF1084"],
    },
    "OF4005": {
        "domain": "Effectiveness and experience",
        "segment": "OF4105",
        "components": [
            "OF1025", "OF1028", "OF1035", "OF1046", "OF1047",
            "OF1057", "OF1063", "OF1069",
        ],
    },
}
HCAI_25 = ("OF1020", "OF1048", "OF1088")
EXCLUDED_FROM_AVERAGE_25 = ("OF1020", "OF1048", "OF1088", "OF1079", "OF1081")
HCAI_MARKER_25 = "OF5006"

# 2026/27 scoring metric membership from the published NOF rows and Annex B.
DOMAINS_26: dict[str, dict[str, object]] = {
    "OF4200": {
        "domain": "Access to services",
        "segment": "OF4300",
        "components": [
            "OF2001", "OF2003", "OF2004", "OF2005", "OF2008", "OF2010",
            "OF2011", "OF2013", "OF2014", "OF2017", "OF2023", "OF2029",
            "OF2036",
        ],
    },
    "OF4202": {
        "domain": "Patient safety",
        "segment": "OF4302",
        "components": ["OF2016", "OF2061", "OF2097"],
        "hcai": True,
    },
    "OF4203": {
        "domain": "Finance, productivity and innovation",
        "segment": "OF4303",
        "components": ["OF2080", "OF2086", "OF2094", "OF2096"],
    },
    "OF4204": {
        "domain": "People",
        "segment": "OF4304",
        "components": [
            "OF2082", "OF2084", "OF2101", "OF2102", "OF2108", "OF2120",
        ],
    },
    "OF4205": {
        "domain": "Experience of care",
        "segment": "OF4305",
        "components": [
            "OF2035", "OF2047", "OF2069", "OF2077", "OF2093", "OF2095",
        ],
    },
    "OF4209": {
        "domain": "Effectiveness of care and population health",
        "segment": "OF4309",
        "components": [
            "OF2015", "OF2043", "OF2045", "OF2046", "OF2060", "OF2113",
            "OF2116",
        ],
    },
}
HCAI_26 = ("OF2020", "OF2048", "OF2088")
HCAI_MARKER_26 = "OF5006"
EXCLUDED_FROM_AVERAGE_26 = (
    "OF2020", "OF2048", "OF2088", "OF2079", "OF2081", "OF2207", "OF2208",
)
AVERAGE_26_COMPONENTS = sorted({
    str(mid)
    for spec in DOMAINS_26.values()
    for mid in spec["components"]  # type: ignore[union-attr]
})

BASE = {
    "unit": "score",
    "source_dataset": SOURCE_DATASET,
    "source_dataset_name": SOURCE_DATASET_NAME,
    "tolerance": 0.01,
    "tolerance_note": (
        "Published NOF summary values are rounded to 2 decimal places; match "
        "tolerance is 0.01 score points. Component rows are published NOF "
        "individual metric scores; the published summary row is loaded only for "
        "comparison. Rounding differences at .xx5 are kept as findings."
    ),
}

BATCH_DEFINITIONS: dict[str, dict[str, object]] = {}


def _add_definition(metric_id: str, *, formula: str, numerator: str, denominator: str,
                    unit: str, period_mapping: str, rule_source_url: str,
                    tolerance_note: str | None = None) -> None:
    BATCH_DEFINITIONS[metric_id] = {
        **BASE,
        "formula": formula,
        "numerator": numerator,
        "denominator": denominator,
        "unit": unit,
        "period_mapping": period_mapping,
        "rule_source_url": rule_source_url,
        "tolerance_note": tolerance_note or str(BASE["tolerance_note"]),
    }


_ADD_2025 = (
    "Published 2025/26 quarters: Q1 2025/26 to Q4 2025/26. Input is the published "
    "individual OF1xxx metric scores for the same quarter and trust; published "
    "summary rows are used only for comparison."
)
_ADD_2026 = (
    "Published 2026/27 quarters: Q1 2026/27 and Q2 2026/27. Input is the published "
    "individual OF2xxx metric scores for the same quarter and trust; published "
    "summary rows are used only for comparison."
)

for _domain_id, _spec in DOMAINS_25.items():
    _seg_id = str(_spec["segment"])
    _domain = str(_spec["domain"])
    _comps = ", ".join(_spec["components"])  # type: ignore[arg-type]
    _extra = " plus combined HCAI score OF5006 (mean of OF1020, OF1048 and OF1088)" if _spec.get("hcai") else ""
    _add_definition(
        _domain_id,
        formula=(
            f"Unweighted mean of published individual OF1xxx scores in the {_domain} "
            f"domain for the trust and quarter: {_comps}{_extra}. Matches the public "
            "2025/26 Oversight Framework scoring code (create_domain_summary_scores)."
        ),
        numerator=f"Mean of published OF1xxx component scores in {_domain}{_extra}",
        denominator="Number of available component metric scores for the trust in the domain",
        unit="score",
        period_mapping=_ADD_2025,
        rule_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
    )
    _add_definition(
        _seg_id,
        formula=(
            f"Quartile segment (1-4) of the {_domain} domain score: domain scores are "
            "rounded to 2dp, then compared with the 25th, 50th and 75th linear "
            "percentiles across trusts: <=Q1 ->1, (Q1,Q2] ->2, (Q2,Q3] ->3, >Q3 ->4."
        ),
        numerator=f"{_domain} domain score ({_domain_id})",
        denominator="Quartiles (25th, 50th, 75th percentiles) of domain scores across trusts in the quarter",
        unit="segment",
        period_mapping=_ADD_2025,
        rule_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
        tolerance_note="Integer segment 1-4; exact match required (difference 1 is a mismatch).",
    )

_add_definition(
    "OF5002",
    formula=(
        "Unweighted mean of all published individual OF1xxx scores plus combined HCAI "
        "score OF5006 (mean of OF1020/OF1048/OF1088); OF1020, OF1048, OF1088, "
        "OF1079 and OF1081 are excluded. Matches create_average_metric_score in the "
        "public 2025/26 scoring repository."
    ),
    numerator="Mean of published OF1xxx component scores (with OF5006 combined HCAI)",
    denominator="Number of available component metric scores for the trust",
    unit="score",
    period_mapping=_ADD_2025,
    rule_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
)
_add_definition(
    "OF5003",
    formula=(
        "Unadjusted segment 1-4 from the average metric score OF5002 rounded to 2dp "
        "using linear 25th/50th/75th percentiles across trusts: <=Q1 ->1, "
        "(Q1,Q2] ->2, (Q2,Q3] ->3, >Q3 ->4."
    ),
    numerator="Average metric score OF5002 rounded to 2dp",
    denominator="Quartiles of average metric scores across trusts in the quarter",
    unit="segment",
    period_mapping=_ADD_2025,
    rule_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
    tolerance_note="Integer segment 1-4; exact match required (difference 1 is a mismatch).",
)
_add_definition(
    "OF5000",
    formula=(
        "Adjusted segment: cap the published OF5003 unadjusted segment at 3 when it is "
        "segment 1 or 2 and the published financial override flag OF5004 is 1; otherwise "
        "keep OF5003. Matches create_adjusted_segment_score in the public 2025/26 code."
    ),
    numerator="Derived OF5003 unadjusted segment and published OF5004 financial override flag",
    denominator="Segment cap logic (segments 1-2 with flag 1 become segment 3)",
    unit="segment",
    period_mapping=_ADD_2025,
    rule_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
    tolerance_note="Integer segment 1-5; exact match required.",
)
_add_definition(
    "OF5005",
    formula=(
        "Final segment score override: equals derived adjusted segment OF5000, set to "
        "segment 5 where the published Recovery Support Programme flag OF5007 is 1. "
        "Matches the public 2025/26 scoring repository rule."
    ),
    numerator="Derived OF5000 adjusted segment and published OF5007 RSP flag",
    denominator="Segment override logic (flag 1 becomes segment 5)",
    unit="segment",
    period_mapping="Published 2025/26 quarters: Q1 2025/26 to Q2 2025/26 (the published NOF trust CSV has no OF5005 rows for Q3-Q4).",
    rule_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
    tolerance_note="Integer segment 1-5; exact match required.",
)

for _domain_id, _spec in DOMAINS_26.items():
    _seg_id = str(_spec["segment"])
    _domain = str(_spec["domain"])
    _comps = ", ".join(_spec["components"])  # type: ignore[arg-type]
    if _spec.get("hcai"):
        _body = (
            f"Unweighted mean of published OF2xxx scores in {_domain}: {_comps}, "
            "plus one combined HCAI score (mean of OF2020/OF2048/OF2088, so each "
            "infection rate is weighted one-third)."
        )
    elif _domain == "Finance, productivity and innovation":
        _body = (
            f"Unweighted mean of published OF2xxx scores in {_domain}: {_comps}. "
            "Combined finance OF2080 replaces individual finance scores OF2079/OF2081."
        )
    elif _domain == "People":
        _body = (
            f"Unweighted mean of published OF2xxx scores in {_domain}: {_comps}. "
            "Temporary staffing bank/agency scores OF2207/OF2208 are excluded."
        )
    else:
        _body = f"Unweighted mean of published OF2xxx scores in {_domain}: {_comps}."
    _add_definition(
        _domain_id,
        formula=_body,
        numerator=f"Mean of published OF2xxx component scores in {_domain}",
        denominator="Number of available component metric scores for the trust in the domain",
        unit="score",
        period_mapping=_ADD_2026,
        rule_source_url=MANUAL_URL,
    )
    _add_definition(
        _seg_id,
        formula=(
            f"Quartile band 1-4 of the {_domain} domain score: domain scores rounded "
            "to 2dp, compared with linear 25th/50th/75th percentiles across trusts "
            "(<=Q1 ->1, (Q1,Q2] ->2, (Q2,Q3] ->3, >Q3 ->4)."
        ),
        numerator=f"{_domain} domain score ({_domain_id}) rounded to 2dp",
        denominator="Quartiles of domain scores across trusts in the quarter",
        unit="segment",
        period_mapping=_ADD_2026,
        rule_source_url=MANUAL_URL,
        tolerance_note="Integer segment 1-4; exact match required (difference 1 is a mismatch).",
    )

_add_definition(
    "OF5202",
    formula=(
        "Unweighted mean of individual scoring metric scores across the 40-component "
        "cohort: all published OF2xxx scores except OF2020/OF2048/OF2088 (replaced "
        "by one combined infection score average, each weighted one-third), "
        "OF2079/OF2081 (replaced by combined finance OF2080), and temporary staffing "
        "bank/agency scores OF2207/OF2208 (excluded)."
    ),
    numerator="Mean of published OF2xxx component scores (with combined infection average)",
    denominator="Number of available component metric scores for the trust in the 40-component cohort",
    unit="score",
    period_mapping=_ADD_2026,
    rule_source_url=MANUAL_URL,
)
_add_definition(
    "OF5203",
    formula=(
        "Unadjusted segment 1-4 from the average metric score OF5202 using the "
        "published 2026/27 thresholds: below 1.94 ->1; 1.94-2.33 ->2; 2.34-2.77 ->3; "
        "above 2.77 ->4."
    ),
    numerator="Average metric score OF5202",
    denominator="Fixed 2026/27 segment thresholds (1.94, 2.33, 2.77)",
    unit="segment",
    period_mapping=_ADD_2026,
    rule_source_url=MANUAL_URL,
    tolerance_note="Integer segment 1-4; boundary differences caused by published 2dp component rounding are kept as findings.",
)
_add_definition(
    "OF5200",
    formula=(
        "2026/27 adjusted segment: cap the published OF5203 unadjusted segment at 3 "
        "when it is segment 1 or 2 and the published 2026/27 financial override flag "
        "OF5204 is 1; otherwise keep OF5203."
    ),
    numerator="Derived OF5203 unadjusted segment and published OF5204 financial override flag",
    denominator="Segment cap logic (segments 1-2 with flag 1 become segment 3)",
    unit="segment",
    period_mapping=_ADD_2026,
    rule_source_url=MANUAL_URL,
    tolerance_note="Integer segment 1-4; exact match required.",
)

# Metrics whose required pre-supplied flag inputs are not public.
_UNBUILT_REASON_BASE = (
    "Checked NHS England Oversight Framework public scoring repository "
    f"({REPO_URL}, commit {REPO_COMMIT}), the 2026/27 methodology manual "
    f"({MANUAL_URL}) and the 2025/26 technical annex ({ANNEX_URL}) on 2026-12-19. "
)
_UNBUILT: dict[str, dict[str, object]] = {
    "OF5004": {
        "formula": "Financial override flag (1 when the trust is in financial deficit; pre-supplied NHS England input).",
        "missing": (
            "Published flag, no base data: "
                        "The financial override flag is a pre-supplied NOF input in the public "
            "scoring code (pre_processing.py keeps OF5004 as an input value); the "
            "technical annex states finance plan/variance returns are not currently "
            "published. No public trust-level source for the flag or the underlying "
            "deficit determination was found."
        ),
        "pages": [f"{REPO_URL}/blob/{REPO_COMMIT}/src/data_ingestion/pre_processing.py", ANNEX_URL],
    },
    "OF5007": {
        "formula": "Recovery Support Programme flag (1 if the organisation is in the Recovery Support Programme; pre-supplied NHS England input).",
        "missing": (
            "Published flag, no base data: "
                        "The public scoring code treats OF5007 as a pre-supplied input and the "
            "RSP override step is commented out; no public dated trust-level RSP "
            "flag file was found for the 2025/26 quarters."
        ),
        "pages": [f"{REPO_URL}/blob/{REPO_COMMIT}/parameters.py", ANNEX_URL],
    },
    "OF5204": {
        "formula": "2026/27 financial override flag (pre-supplied NHS England input; 1 for financial deficit).",
        "missing": (
            "Published flag, no base data: "
                        "No public source for the 2026/27 pre-supplied financial override flag; "
            "the 2026/27 technical annex (which would define the flag and finance "
            "inputs) is not published, and finance plan/variance returns are not "
            "currently published."
        ),
        "pages": [MANUAL_URL, ANNEX_URL, f"{REPO_URL}/blob/{REPO_COMMIT}/parameters.py"],
    },
}
for _mid, _item in _UNBUILT.items():
    _unit = "segment" if _mid in ("OF5000", "OF5005", "OF5200") else "flag"
    _tolerance = 0.01
    _note = "Integer segment 1-5; exact match required." if _unit == "segment" else "Flag 0/1."
    BATCH_DEFINITIONS[_mid] = {
        **BASE,
        "formula": str(_item["formula"]),
        "numerator": "Pre-supplied NHS England flag input" if _unit == "flag" else "Derived segment input",
        "denominator": "Not applicable" if _unit == "flag" else "Segment cap logic",
        "unit": _unit,
        "period_mapping": _ADD_2025 if _mid.startswith("OF5") else _ADD_2026,
        "rule_source_url": REPO_URL if _mid.startswith("OF5") else MANUAL_URL,
        "tolerance_note": _note,
    }
BATCH_UNBUILT: dict[str, str] = {
    mid: (
        ("Published flag, no base data. " if mid in ("OF5004", "OF5007", "OF5204") else "")
        + _UNBUILT_REASON_BASE
        + str(item["missing"])
    )
    for mid, item in _UNBUILT.items()
}


def _round_half_up(value: float, digits: int = 2) -> float:
    quant = Decimal(1).scaleb(-digits)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    n = len(ordered)
    if n == 1:
        return ordered[0]
    rank = (n - 1) * pct / 100.0
    lower = math.floor(rank)
    upper = math.ceil(rank)
    frac = rank - lower
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * frac


def _quartile_assignments(values: dict[str, float]) -> dict[str, float]:
    rounded = {code: _round_half_up(value) for code, value in values.items()}
    series = list(rounded.values())
    if not series:
        return {}
    q1 = _percentile(series, 25)
    q2 = _percentile(series, 50)
    q3 = _percentile(series, 75)
    result: dict[str, float] = {}
    for code, value in rounded.items():
        if value <= q1:
            result[code] = 1.0
        elif value <= q2:
            result[code] = 2.0
        elif value <= q3:
            result[code] = 3.0
        else:
            result[code] = 4.0
    return result


def _row_dims(row: dict[str, object]) -> dict[str, object]:
    dims = row.get("dims")
    if isinstance(dims, dict):
        return dims
    raw = row.get("dimensions")
    if isinstance(raw, str) and raw:
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _index_published(published_rows: list[dict[str, object]]) -> dict[str, dict[str, dict[str, dict[str, object]]]]:
    by: dict[str, dict[str, dict[str, dict[str, object]]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for row in published_rows:
        period = str(row.get("period") or "")
        metric = str(row.get("metric") or row.get("metric_id") or "")
        code = str(row.get("org_code") or "")
        if not period or not metric or not code:
            continue
        if row.get("value") is None:
            continue
        by[period][metric][code] = row
    return by


def _period_rows(pub_period: dict[str, dict[str, dict[str, object]]]) -> dict[str, dict[str, dict[str, object]]]:
    return {mid: rows for mid, rows in pub_period.items() if rows}


def _score_values(period_rows: dict[str, dict[str, dict[str, object]]], metric_id: str) -> dict[str, float]:
    values: dict[str, float] = {}
    for code, row in (period_rows.get(metric_id) or {}).items():
        try:
            values[code] = float(row.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
    return values


def _combined_hcai(period_rows: dict[str, dict[str, dict[str, object]]], ids: tuple[str, ...]) -> dict[str, tuple[float, list[str], list[dict[str, object]]]]:
    result: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
    codes: set[str] = set()
    for mid in ids:
        codes.update((period_rows.get(mid) or {}).keys())
    for code in codes:
        vals: list[float] = []
        used: list[str] = []
        src_rows: list[dict[str, object]] = []
        for mid in ids:
            row = (period_rows.get(mid) or {}).get(code)
            if row is None:
                continue
            try:
                vals.append(float(row.get("value")))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            used.append(mid)
            src_rows.append(row)
        if vals:
            result[code] = (sum(vals) / len(vals), used, src_rows)
    return result


def _mean_components(
    period_rows: dict[str, dict[str, dict[str, object]]],
    components: list[str],
    *,
    hcai: dict[str, tuple[float, list[str], list[dict[str, object]]]] | None = None,
    hcai_marker: str = "",
) -> dict[str, tuple[float, list[str], list[dict[str, object]]]]:
    """Mean of available published component scores for each trust."""
    codes: set[str] = set()
    for mid in components:
        codes.update((period_rows.get(mid) or {}).keys())
    if hcai:
        codes.update(hcai.keys())
    result: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
    for code in sorted(codes):
        vals: list[float] = []
        used: list[str] = []
        src_rows: list[dict[str, object]] = []
        for mid in components:
            row = (period_rows.get(mid) or {}).get(code)
            if row is None:
                continue
            try:
                vals.append(float(row.get("value")))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            used.append(mid)
            src_rows.append(row)
        if hcai and code in hcai:
            value, used_ids, hcai_rows = hcai[code]
            vals.append(value)
            used.append(hcai_marker or "combined_hcai")
            src_rows.extend(hcai_rows)
        if vals:
            result[code] = (sum(vals) / len(vals), used, src_rows)
    return result


def _row_source_meta(rows: list[dict[str, object]]) -> tuple[str, str, str, list[str], list[str]]:
    urls = sorted({str(row.get("source_url") or "") for row in rows if row.get("source_url")})
    shas = sorted({str(row.get("source_file_sha256") or "") for row in rows if row.get("source_file_sha256")})
    fetched = sorted({str(row.get("fetched_at") or "") for row in rows if row.get("fetched_at")})
    first_url = urls[0] if urls else ""
    first_sha = shas[0] if shas else ""
    first_fetched = fetched[0] if fetched else ""
    return first_url, first_sha, first_fetched, urls, shas


def _emit_metric(
    *,
    nd: object,
    out_rows: list[dict[str, object]],
    out_comps: list[dict[str, object]],
    periods: dict[str, dict[str, object]],
    period: str,
    reporting_date: str,
    metric_id: str,
    values: dict[str, tuple[float, list[str], list[dict[str, object]]]],
    pub_rows: dict[str, dict[str, object]],
    definition: dict[str, object],
    description: str,
    input_basis: str,
    formula_source_url: str,
    component_metrics: list[str],
    round_dp: int,
    extra_dims: dict[str, object] | None = None,
) -> None:
    stats: dict[str, object] = {
        "quarter": period,
        "reporting_date": reporting_date,
        "published_rows": len(pub_rows),
        "derived_rows": 0,
        "compared": 0,
        "matched": 0,
        "rule_not_published_rows": 0,
        "match_rate": None,
        "max_abs_diff": None,
        "tolerance": definition["tolerance"],
        "component_metrics": sorted(component_metrics),
        "input_basis": input_basis,
    }
    diffs: list[float] = []
    missing = 0
    unit = str(definition.get("unit") or "")
    for code in sorted(values):
        value, used, src_rows = values[code]
        url, sha, fetched, urls, shas = _row_source_meta(src_rows)
        dims = {
            "nof_reporting_date": reporting_date,
            "input_basis": input_basis,
            "component_metrics": sorted(component_metrics),
            "components_used": used,
            "component_count_used": len(used),
            "formula_source_url": formula_source_url,
            "derived_definition": (
                "Derived from published individual metric score rows using the "
                "published summary formula; published summary value loaded only "
                "for comparison."
            ),
            "source_urls": urls,
            "source_file_sha256s": shas,
        }
        if extra_dims:
            dims.update(extra_dims)
        out_rows.append(
            nd._nof_derived_row(  # type: ignore[attr-defined]
                metric_id=metric_id,
                definition={**definition, "Description": description},
                quarter={"period": period, "reporting_date": reporting_date},
                org_code=code,
                org_name=str(
                    (pub_rows.get(code) or {}).get("org_name")
                    or (src_rows[0].get("org_name") if src_rows else "")
                    or ""
                ),
                value=value,
                dimensions=dims,
                source_url=url,
                sha256=sha,
                fetched_at=fetched,
            )
        )
        stats["derived_rows"] = int(stats["derived_rows"]) + 1
    for code, pub in sorted(pub_rows.items()):
        pub_value = pub.get("value")
        if code not in values or pub_value is None:
            missing += 1
            continue
        derived_value = values[code][0]
        comparison = nd._comparison_row(  # type: ignore[attr-defined]
            metric_id=metric_id,
            description=description,
            quarter_label=period,
            reporting_date=reporting_date,
            org_code=code,
            org_name=str(pub.get("org_name") or ""),
            published_value=float(pub_value),  # type: ignore[arg-type]
            derived_value=derived_value,
            tolerance=float(definition["tolerance"]),
            source_dataset=str(definition["source_dataset"]),
            round_dp=round_dp,
        )
        out_comps.append(comparison)
        diffs.append(float(comparison["abs_diff"]))
        stats["compared"] = int(stats["compared"]) + 1
        if comparison["matched"]:
            stats["matched"] = int(stats["matched"]) + 1
    if stats["compared"]:
        stats["match_rate"] = int(stats["matched"]) / int(stats["compared"])
    if diffs:
        stats["max_abs_diff"] = max(diffs)
    if missing:
        stats["missing_input_trusts"] = missing
    assert unit is not None
    periods.setdefault(metric_id, {})[period] = stats


def _reporting_date(pub_rows: dict[str, dict[str, object]], fallback: str = "") -> str:
    for row in pub_rows.values():
        value = str(_row_dims(row).get("Reporting_date") or "")
        if value:
            return value
    return fallback


def _derive_2025_period(
    nd: object,
    period: str,
    pub_period: dict[str, dict[str, dict[str, object]]],
    definitions: dict[str, dict[str, object]],
    out_rows: list[dict[str, object]],
    out_comps: list[dict[str, object]],
    periods: dict[str, dict[str, object]],
) -> None:
    period_rows = _period_rows(pub_period)
    hcai = _combined_hcai(period_rows, HCAI_25)
    domain_values: dict[str, dict[str, tuple[float, list[str], list[dict[str, object]]]]] = {}
    for domain_id, spec in DOMAINS_25.items():
        pub = pub_period.get(domain_id) or {}
        if not pub:
            continue
        components = list(spec["components"])  # type: ignore[arg-type]
        values = _mean_components(
            period_rows,
            components,
            hcai=hcai if spec.get("hcai") else None,
            hcai_marker=HCAI_MARKER_25,
        )
        domain_values[domain_id] = values
        reporting_date = _reporting_date(pub)
        description = str(
            definitions.get(domain_id, {}).get("Description")
            or next(iter(pub.values())).get("dims", {}).get("Metric_description", "")
            or ""
        )
        _emit_metric(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            period=period,
            reporting_date=reporting_date,
            metric_id=domain_id,
            values=values,
            pub_rows=pub,
            definition=BATCH_DEFINITIONS[domain_id],
            description=description,
            input_basis=(
                "published NOF individual OF1xxx metric scores from the NHSE NOF trust CSV; "
                "combined HCAI score OF5006 is the mean of OF1020/OF1048/OF1088; published summary row used only for comparison"
            ),
            formula_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
            component_metrics=components + (["OF5006"] if spec.get("hcai") else []),
            round_dp=2,
        )
        seg_id = str(spec["segment"])
        pub_seg = pub_period.get(seg_id) or {}
        if pub_seg:
            seg_values = _quartile_assignments({code: item[0] for code, item in values.items()})
            seg_tuples = {
                code: (val, ["quartile"], [])
                for code, val in seg_values.items()
            }
            # Keep source metadata from the domain component rows for the segment rows.
            for code in list(seg_tuples):
                seg_val = seg_tuples[code][0]
                _, used, src_rows = values.get(code, (seg_val, [], []))
                seg_tuples[code] = (seg_val, [domain_id], src_rows)
            _emit_metric(
                nd=nd,
                out_rows=out_rows,
                out_comps=out_comps,
                periods=periods,
                period=period,
                reporting_date=_reporting_date(pub_seg),
                metric_id=seg_id,
                values=seg_tuples,
                pub_rows=pub_seg,
                definition=BATCH_DEFINITIONS[seg_id],
                description=str(
                    definitions.get(seg_id, {}).get("Description")
                    or (next(iter(pub_seg.values())).get("dims") or {}).get("Metric_description", "")
                    or ""
                ),
                input_basis=(
                    f"quartile bands of derived {domain_id} domain score; domain score derived from published "
                    "NOF individual OF1xxx metric scores; published segment row used only for comparison"
                ),
                formula_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
                component_metrics=[domain_id],
                round_dp=0,
                extra_dims={"input_metric": domain_id},
            )
    # Average metric score OF5002 and unadjusted segment OF5003.
    pub_avg = pub_period.get("OF5002") or {}
    if pub_avg:
        all_scores = [
            mid for mid in period_rows
            if re.match(r"^OF1\d{3}$", mid) and mid not in EXCLUDED_FROM_AVERAGE_25
        ]
        avg_values = _mean_components(
            period_rows,
            sorted(all_scores),
            hcai=hcai,
            hcai_marker=HCAI_MARKER_25,
        )
        reporting_date = _reporting_date(pub_avg)
        _emit_metric(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            period=period,
            reporting_date=reporting_date,
            metric_id="OF5002",
            values=avg_values,
            pub_rows=pub_avg,
            definition=BATCH_DEFINITIONS["OF5002"],
            description=str(
                definitions.get("OF5002", {}).get("Description")
                or (next(iter(pub_avg.values())).get("dims") or {}).get("Metric_description", "")
                or ""
            ),
            input_basis=(
                "published NOF individual OF1xxx metric scores from the NHSE NOF trust CSV; "
                "OF1020/OF1048/OF1088/OF1079/OF1081 excluded and combined HCAI OF5006 included; published summary row used only for comparison"
            ),
            formula_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
            component_metrics=sorted(all_scores) + ["OF5006"],
            round_dp=2,
        )
        pub_seg = pub_period.get("OF5003") or {}
        of5003_values: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
        if pub_seg:
            seg_values = _quartile_assignments({code: item[0] for code, item in avg_values.items()})
            seg_tuples = {}
            of5003_values = seg_tuples
            for code, val in seg_values.items():
                _, used, src_rows = avg_values.get(code, (val, [], []))
                seg_tuples[code] = (val, ["OF5002"], src_rows)
            _emit_metric(
                nd=nd,
                out_rows=out_rows,
                out_comps=out_comps,
                periods=periods,
                period=period,
                reporting_date=_reporting_date(pub_seg),
                metric_id="OF5003",
                values=seg_tuples,
                pub_rows=pub_seg,
                definition=BATCH_DEFINITIONS["OF5003"],
                description=str(
                    definitions.get("OF5003", {}).get("Description")
                    or (next(iter(pub_seg.values())).get("dims") or {}).get("Metric_description", "")
                    or ""
                ),
                input_basis=(
                    "quartile bands of derived OF5002 average metric score; average derived from published "
                    "NOF individual OF1xxx metric scores; published segment row used only for comparison"
                ),
                formula_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
                component_metrics=["OF5002"],
                round_dp=0,
                extra_dims={"input_metric": "OF5002"},
            )

    # Adjusted segment OF5000 and final override OF5005 use the published flags
    # OF5004 and OF5007 from the NOF trust CSV as supplied inputs.
    pub_adj = pub_period.get("OF5000") or {}
    of5000_values: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
    flags_5004 = period_rows.get("OF5004") or {}
    base_5003_rows = period_rows.get("OF5003") or {}
    if pub_adj and base_5003_rows and flags_5004:
        for code, base_row in base_5003_rows.items():
            flag_row = flags_5004.get(code)
            if flag_row is None or base_row.get("value") is None or flag_row.get("value") is None:
                continue
            base_value = float(base_row.get("value"))  # type: ignore[arg-type]
            flag_value = float(flag_row.get("value"))  # type: ignore[arg-type]
            adjusted = 3.0 if round(base_value) in (1, 2) and round(flag_value) == 1 else base_value
            of5000_values[code] = (adjusted, ["OF5003", "OF5004"], [base_row, flag_row])
        _emit_metric(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            period=period,
            reporting_date=_reporting_date(pub_adj),
            metric_id="OF5000",
            values=of5000_values,
            pub_rows=pub_adj,
            definition=BATCH_DEFINITIONS["OF5000"],
            description=str(
                definitions.get("OF5000", {}).get("Description", "")
                or (next(iter(pub_adj.values())).get("dims") or {}).get("Metric_description", "")
                or ""
            ),
            input_basis=(
                "published OF5003 unadjusted segment plus published OF5004 financial override flag from the "
                "NHSE NOF trust CSV; published OF5000 row used only for comparison"
            ),
            formula_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
            component_metrics=["OF5003", "OF5004"],
            round_dp=0,
            extra_dims={"input_metrics": "OF5003;OF5004", "flag_override": "OF5004=1 and OF5003 in 1-2 -> 3"},
        )
    pub_final = pub_period.get("OF5005") or {}
    flags_5007 = period_rows.get("OF5007") or {}
    if pub_final and of5000_values and flags_5007:
        final_values: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
        for code, item in of5000_values.items():
            flag_row = flags_5007.get(code)
            if flag_row is None or flag_row.get("value") is None:
                continue
            base_value = float(item[0])
            flag_value = float(flag_row.get("value"))  # type: ignore[arg-type]
            final_value = 5.0 if round(flag_value) == 1 else base_value
            src_rows = list(item[2])
            if flag_row not in src_rows:
                src_rows.append(flag_row)
            final_values[code] = (final_value, ["OF5000", "OF5007"], src_rows)
        _emit_metric(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            period=period,
            reporting_date=_reporting_date(pub_final),
            metric_id="OF5005",
            values=final_values,
            pub_rows=pub_final,
            definition=BATCH_DEFINITIONS["OF5005"],
            description=str(
                definitions.get("OF5005", {}).get("Description", "")
                or (next(iter(pub_final.values())).get("dims") or {}).get("Metric_description", "")
                or ""
            ),
            input_basis=(
                "derived OF5000 adjusted segment plus published OF5007 Recovery Support Programme flag from the "
                "NHSE NOF trust CSV; published OF5005 row used only for comparison"
            ),
            formula_source_url=f"{REPO_URL}/blob/{REPO_COMMIT}/src/processing/definitions/scoring_rules.py",
            component_metrics=["OF5000", "OF5007"],
            round_dp=0,
            extra_dims={"input_metrics": "OF5000;OF5007", "flag_override": "OF5007=1 -> 5"},
        )

def _derive_2026_period(
    nd: object,
    period: str,
    pub_period: dict[str, dict[str, dict[str, object]]],
    definitions: dict[str, dict[str, object]],
    out_rows: list[dict[str, object]],
    out_comps: list[dict[str, object]],
    periods: dict[str, dict[str, object]],
) -> None:
    period_rows = _period_rows(pub_period)
    hcai = _combined_hcai(period_rows, HCAI_26)
    domain_values: dict[str, dict[str, tuple[float, list[str], list[dict[str, object]]]]] = {}
    for domain_id, spec in DOMAINS_26.items():
        pub = pub_period.get(domain_id) or {}
        if not pub:
            continue
        components = list(spec["components"])  # type: ignore[arg-type]
        values = _mean_components(
            period_rows,
            components,
            hcai=hcai if spec.get("hcai") else None,
            hcai_marker=HCAI_MARKER_26,
        )
        domain_values[domain_id] = values
        reporting_date = _reporting_date(pub)
        description = str(
            definitions.get(domain_id, {}).get("Description")
            or (next(iter(pub.values())).get("dims") or {}).get("Metric_description", "")
            or ""
        )
        basis = (
            "published NOF individual OF2xxx metric scores from the NHSE NOF trust CSV; "
            "published summary row used only for comparison"
        )
        if spec.get("hcai"):
            basis = (
                "published NOF individual OF2xxx metric scores from the NHSE NOF trust CSV; "
                "combined infection score is mean of OF2020/OF2048/OF2088 (each weighted one-third); "
                "published summary row used only for comparison"
            )
        _emit_metric(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            period=period,
            reporting_date=reporting_date,
            metric_id=domain_id,
            values=values,
            pub_rows=pub,
            definition=BATCH_DEFINITIONS[domain_id],
            description=description,
            input_basis=basis,
            formula_source_url=MANUAL_URL,
            component_metrics=components + (["OF5006"] if spec.get("hcai") else []),
            round_dp=2,
        )
        seg_id = str(spec["segment"])
        pub_seg = pub_period.get(seg_id) or {}
        if pub_seg:
            seg_values = _quartile_assignments({code: item[0] for code, item in values.items()})
            seg_tuples = {}
            for code, val in seg_values.items():
                _, used, src_rows = values.get(code, (val, [], []))
                seg_tuples[code] = (val, [domain_id], src_rows)
            _emit_metric(
                nd=nd,
                out_rows=out_rows,
                out_comps=out_comps,
                periods=periods,
                period=period,
                reporting_date=_reporting_date(pub_seg),
                metric_id=seg_id,
                values=seg_tuples,
                pub_rows=pub_seg,
                definition=BATCH_DEFINITIONS[seg_id],
                description=str(
                    definitions.get(seg_id, {}).get("Description")
                    or (next(iter(pub_seg.values())).get("dims") or {}).get("Metric_description", "")
                    or ""
                ),
                input_basis=(
                    f"quartile bands of derived {domain_id} domain score; domain score derived from published "
                    "NOF individual OF2xxx metric scores; published segment row used only for comparison"
                ),
                formula_source_url=MANUAL_URL,
                component_metrics=[domain_id],
                round_dp=0,
                extra_dims={"input_metric": domain_id},
            )
    pub_avg = pub_period.get("OF5202") or {}
    if pub_avg:
        avg_values = _mean_components(
            period_rows,
            AVERAGE_26_COMPONENTS,
            hcai=hcai,
            hcai_marker=HCAI_MARKER_26,
        )
        _emit_metric(
            nd=nd,
            out_rows=out_rows,
            out_comps=out_comps,
            periods=periods,
            period=period,
            reporting_date=_reporting_date(pub_avg),
            metric_id="OF5202",
            values=avg_values,
            pub_rows=pub_avg,
            definition=BATCH_DEFINITIONS["OF5202"],
            description=str(
                definitions.get("OF5202", {}).get("Description")
                or (next(iter(pub_avg.values())).get("dims") or {}).get("Metric_description", "")
                or ""
            ),
            input_basis=(
                "published NOF individual OF2xxx metric scores from the NHSE NOF trust CSV; "
                "combined infection average included (each infection weighted one-third); OF2079/OF2081 replaced by OF2080; "
                "OF2207/OF2208 excluded; published summary row used only for comparison"
            ),
            formula_source_url=MANUAL_URL,
            component_metrics=AVERAGE_26_COMPONENTS + ["OF5006"],
            round_dp=2,
        )
        pub_seg = pub_period.get("OF5203") or {}
        of5203_values: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
        if pub_seg:
            seg_tuples = {}
            of5203_values = seg_tuples
            for code, item in avg_values.items():
                value = _round_half_up(item[0])
                if value < 1.94:
                    segment = 1.0
                elif value <= 2.33:
                    segment = 2.0
                elif value <= 2.77:
                    segment = 3.0
                else:
                    segment = 4.0
                seg_tuples[code] = (segment, ["OF5202"], item[2])
            _emit_metric(
                nd=nd,
                out_rows=out_rows,
                out_comps=out_comps,
                periods=periods,
                period=period,
                reporting_date=_reporting_date(pub_seg),
                metric_id="OF5203",
                values=seg_tuples,
                pub_rows=pub_seg,
                definition=BATCH_DEFINITIONS["OF5203"],
                description=str(
                    definitions.get("OF5203", {}).get("Description")
                    or (next(iter(pub_seg.values())).get("dims") or {}).get("Metric_description", "")
                    or ""
                ),
                input_basis=(
                    "fixed 2026/27 segment thresholds applied to derived OF5202 average metric score; "
                    "average derived from published NOF individual OF2xxx metric scores; published segment row used only for comparison"
                ),
                formula_source_url=MANUAL_URL,
                component_metrics=["OF5202"],
                round_dp=0,
                extra_dims={"input_metric": "OF5202", "segment_thresholds": "1.94; 2.33; 2.77"},
            )

    base_5203_rows = period_rows.get("OF5203") or {}
    if pub_period.get("OF5200") and base_5203_rows:
        pub_adj26 = pub_period.get("OF5200") or {}
        flags_5204 = period_rows.get("OF5204") or {}
        of5200_values: dict[str, tuple[float, list[str], list[dict[str, object]]]] = {}
        if flags_5204:
            for code, base_row in base_5203_rows.items():
                flag_row = flags_5204.get(code)
                if flag_row is None or base_row.get("value") is None or flag_row.get("value") is None:
                    continue
                base_value = float(base_row.get("value"))  # type: ignore[arg-type]
                flag_value = float(flag_row.get("value"))  # type: ignore[arg-type]
                adjusted = 3.0 if round(base_value) in (1, 2) and round(flag_value) == 1 else base_value
                of5200_values[code] = (adjusted, ["OF5203", "OF5204"], [base_row, flag_row])
        if of5200_values:
            _emit_metric(
                nd=nd,
                out_rows=out_rows,
                out_comps=out_comps,
                periods=periods,
                period=period,
                reporting_date=_reporting_date(pub_adj26),
                metric_id="OF5200",
                values=of5200_values,
                pub_rows=pub_adj26,
                definition=BATCH_DEFINITIONS["OF5200"],
                description=str(
                    definitions.get("OF5200", {}).get("Description", "")
                    or (next(iter(pub_adj26.values())).get("dims") or {}).get("Metric_description", "")
                    or ""
                ),
                input_basis=(
                    "published OF5203 unadjusted segment plus published OF5204 financial override flag from the "
                    "NHSE NOF trust CSV; published OF5200 row used only for comparison"
                ),
                formula_source_url=MANUAL_URL,
                component_metrics=["OF5203", "OF5204"],
                round_dp=0,
                extra_dims={"input_metrics": "OF5203;OF5204", "flag_override": "OF5204=1 and OF5203 in 1-2 -> 3"},
            )

def _ensure_definitions(out_dir: Path, definitions: dict[str, dict[str, object]]) -> dict[str, dict[str, object]]:
    if definitions:
        return definitions
    path = out_dir / "reference" / "nof_metrics.json"
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            return {
                str(item.get("Metric_ID")): {
                    "Metric_ID": item.get("Metric_ID"),
                    "Description": item.get("Description", ""),
                    "Domain": item.get("Domain", ""),
                    "Sub-domain": item.get("Sub-domain", ""),
                    "Units": item.get("Units", ""),
                }
                for item in payload.get("metrics") or []
                if item.get("Metric_ID")
            }
        except (OSError, ValueError):
            return definitions
    return definitions


def derive_batch(
    out_dir: Path,
    tidy_dir: Path,
    definitions: dict[str, dict[str, object]],
    published_rows: list[dict[str, object]],
    cache_dir: Path | str | None = None,
) -> tuple[
    list[dict[str, object]],
    list[dict[str, object]],
    dict[str, dict[str, object]],
    list[dict[str, object]],
]:
    """Derive 2025/26 and 2026/27 NOF summary metrics from published component scores."""
    del cache_dir, tidy_dir
    from . import nof_derivation as nd

    out_dir = Path(out_dir)
    definitions = _ensure_definitions(out_dir, definitions)
    by_period = _index_published(published_rows)
    out_rows: list[dict[str, object]] = []
    out_comps: list[dict[str, object]] = []
    metric_periods: dict[str, dict[str, object]] = {}
    gaps: list[dict[str, object]] = []
    for period in sorted(by_period):
        pub_period = by_period[period]
        if period.startswith("2025-26 "):
            _derive_2025_period(
                nd, period, pub_period, definitions, out_rows, out_comps, metric_periods
            )
        elif period.startswith("2026-27 "):
            _derive_2026_period(
                nd, period, pub_period, definitions, out_rows, out_comps, metric_periods
            )
    for mid, item in _UNBUILT.items():
        gaps.append(
            {
                "metric_id": mid,
                "reason": BATCH_UNBUILT[mid],
                "publisher_pages_checked": list(item["pages"]),
                "date_checked": "2026-12-19",
                "missing": str(item["missing"]),
            }
        )
    return out_rows, out_comps, metric_periods, gaps
