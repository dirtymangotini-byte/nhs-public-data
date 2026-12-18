"""OHID Fingertips profiles through the public Fingertips API.

Five profiles are collected at a useful local geography: mortality, obesity and
physical activity, sexual health, wider determinants, and National GP Profiles.
Only the latest data point for each indicator and area is kept. The API JSON is
stored as a raw file, and every value is mapped into the shared long schema.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from ..core import Collector
from ..http import FetchError
from ..normalize import FileResult, clean, format_number, parse_number
from ..periods import Period, parse_period

API_BASE = "https://fingertips.phe.org.uk/api"
PROFILES: tuple[dict[str, object], ...] = (
    {
        "key": "mortality-profile",
        "id": 125,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Mortality Profile",
    },
    {
        "key": "obesity-physical-activity-nutrition",
        "id": 32,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Obesity, physical activity and nutrition",
    },
    {
        "key": "sexualhealth",
        "id": 45,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Sexual and Reproductive Health Profiles",
    },
    {
        "key": "wider-determinants",
        "id": 130,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Wider Determinants of Health",
    },
    {
        "key": "general-practice",
        "id": 20,
        "area_type_id": 221,
        "geography_level": "icb",
        "label": "National General Practice Profiles",
    },
    {
        "key": "public-health-outcomes-framework",
        "id": 19,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Public Health Outcomes Framework",
    },
    {
        "key": "adult-mental-health-wellbeing",
        "id": 50,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Adult mental health and wellbeing",
    },
    {
        "key": "child-health-profiles",
        "id": 105,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Child and Maternal Health",
    },
    {
        "key": "local-alcohol-profiles",
        "id": 87,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Alcohol Profile",
    },
    {
        "key": "tobacco-control",
        "id": 18,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Smoking Profile",
    },
    {
        "key": "learning-disabilities",
        "id": 58,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Learning Disability Profiles",
    },
    {
        "key": "end-of-life",
        "id": 95,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Palliative and End of Life Care Profiles",
    },
    {
        "key": "perinatal-cyp-mental-health",
        "id": 159,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Perinatal, children and young people's mental health",
    },
    {
        "key": "local-health",
        "id": 143,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Local health",
    },
    {
        "key": "nhs-health-check-detailed",
        "id": 65,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "NHS Health Check",
    },
    {
        "key": "cardiovascular",
        "id": 135,
        "area_type_id": 502,
        "geography_level": "local_authority",
        "label": "Cardiovascular Disease",
    },
    {
        "key": "amr-local-indicators",
        "id": 101,
        "area_type_id": 15,
        "geography_level": "national",
        "label": "AMR local indicators",
    },
    {
        "key": "cancerservices",
        "id": 92,
        "area_type_id": 15,
        "geography_level": "national",
        "label": "Cancer Services",
    },
)


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "group"


def _api_url(path: str, params: dict[str, object] | None = None) -> str:
    from urllib.parse import urlencode

    query = f"?{urlencode(params)}" if params else ""
    return API_BASE + path + query


def _period_from_data(item: dict) -> Period | None:
    data_date = clean(item.get("DataDate"))
    if data_date:
        period = parse_period(data_date)
        if period is not None:
            return period
    try:
        year = int(item.get("Year"))
    except (TypeError, ValueError):
        return None
    try:
        quarter = int(item.get("Quarter") or -1)
    except (TypeError, ValueError):
        quarter = -1
    try:
        month = int(item.get("Month") or -1)
    except (TypeError, ValueError):
        month = -1
    try:
        year_range = int(item.get("YearRange") or 1)
    except (TypeError, ValueError):
        year_range = 1
    if quarter > 0:
        return parse_period(f"{year} Q{quarter}")
    if month > 0:
        return parse_period(f"{year}-{month:02d}")
    if year_range > 1:
        end_year = year + year_range - 1
        period = parse_period(f"{year}-{end_year}")
        if period is not None:
            return period
        return Period("range", f"{year}-{end_year}", date(year, 1, 1), date(end_year, 12, 31))
    return parse_period(str(year))


def _dimension_value(value: object) -> str:
    number = parse_number(value)
    if number is not None:
        return format_number(number)
    return clean(value)


def parse_latest_data(
    payload: list[dict],
    *,
    profile_key: str,
    profile_name: str,
    group_name: str,
    area_names: dict[str, str],
    geography_level: str,
    summaries: dict[str, dict],
    source_url: str,
    sha256: str,
    fetched_at: str,
    emit,
) -> tuple[FileResult, Counter[str]]:
    """Map one Fingertips latest-data response into tidy rows."""
    result = FileResult(path=source_url)
    period_counts: Counter[str] = Counter()
    seen: set[tuple[object, ...]] = set()
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        indicator_id = str(entry.get("IID") or "")
        summary = summaries.get(indicator_id) or {}
        indicator_name = clean(summary.get("IndicatorName")) or f"Indicator {indicator_id}"
        unit = clean((summary.get("Unit") or {}).get("Label")) if isinstance(summary.get("Unit"), dict) else ""
        value_type = clean((summary.get("ValueType") or {}).get("Name")) if isinstance(summary.get("ValueType"), dict) else ""
        sex = clean((entry.get("Sex") or {}).get("Name")) if isinstance(entry.get("Sex"), dict) else ""
        age = clean((entry.get("Age") or {}).get("Name")) if isinstance(entry.get("Age"), dict) else ""
        category = clean((entry.get("Category") or {}).get("Name")) if isinstance(entry.get("Category"), dict) else ""
        sex_id = (entry.get("Sex") or {}).get("Id") if isinstance(entry.get("Sex"), dict) else None
        age_id = (entry.get("Age") or {}).get("Id") if isinstance(entry.get("Age"), dict) else None
        category_id = (entry.get("Category") or {}).get("Id") if isinstance(entry.get("Category"), dict) else None
        for item in entry.get("Data") or []:
            if not isinstance(item, dict):
                continue
            result.rows_in += 1
            area_code = clean(item.get("AreaCode"))
            if not area_code:
                result.gaps["no area code"] = result.gaps.get("no area code", 0) + 1
                continue
            period = _period_from_data(item)
            if period is None:
                result.gaps["no period"] = result.gaps.get("no period", 0) + 1
                continue
            key = (indicator_id, sex_id, age_id, category_id, area_code, period.label)
            if key in seen:
                result.gaps["duplicate indicator/area/period"] = result.gaps.get("duplicate indicator/area/period", 0) + 1
                continue
            seen.add(key)
            number = parse_number(item.get("Val"))
            if number is None:
                number = parse_number(item.get("ValF"))
            if number is None:
                result.gaps["blank or non-numeric value"] = result.gaps.get("blank or non-numeric value", 0) + 1
                continue
            dimensions: dict[str, str] = {
                "profile": profile_name,
                "group": group_name,
                "indicator_id": indicator_id,
            }
            for label, value in (
                ("sex", sex),
                ("age", age),
                ("category", category),
                ("value_type", value_type),
                ("count", _dimension_value(item.get("Count"))),
                ("denominator", _dimension_value(item.get("Denom"))),
                ("lower_ci_95", _dimension_value(item.get("LoCI"))),
                ("upper_ci_95", _dimension_value(item.get("UpCI"))),
            ):
                if value:
                    dimensions[label] = value
            row = {
                "source": "ohid-fingertips",
                "area": profile_key,
                "dataset": _slug(group_name),
                "period": period.label,
                "period_start": period.start.isoformat() if period.start else "",
                "period_end": period.end.isoformat() if period.end else "",
                "period_type": period.kind,
                "org_code": area_code,
                "org_name": area_names.get(area_code, area_code),
                "geography_level": geography_level,
                "metric": indicator_name,
                "dimensions": json.dumps(dimensions, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                "value": format_number(number),
                "value_text": "",
                "unit": unit,
                "source_url": source_url,
                "source_file_sha256": sha256,
                "fetched_at": fetched_at,
            }
            if emit(row) is False:
                result.gaps["row cap reached"] = result.gaps.get("row cap reached", 0) + 1
                return result, period_counts
            result.rows_out += 1
            result.metrics.add(indicator_name)
            period_counts[period.label] += 1
    return result, period_counts


def _area_names(fetcher, area_type_id: int, profile_id: int) -> dict[str, str]:
    try:
        payload = fetcher.get_json(
            _api_url("/areas/by_area_type", {"area_type_id": area_type_id, "profile_id": profile_id})
        )
    except FetchError:
        return {}
    names: dict[str, str] = {}
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict) and item.get("Code"):
                names[str(item["Code"])] = clean(item.get("Name")) or str(item["Code"])
    return names


def _summaries(fetcher, profile_id: int, area_type_id: int) -> dict[str, dict]:
    try:
        payload = fetcher.get_json(
            _api_url(
                "/grouproot_summaries/by_profile_id",
                {"profile_id": profile_id, "area_type_id": area_type_id},
            )
        )
    except FetchError:
        return {}
    summaries: dict[str, dict] = {}
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict) and item.get("IID") is not None:
                summaries.setdefault(str(item["IID"]), item)
    return summaries


def collect(collector: Collector) -> dict[str, object]:
    report: dict[str, object] = {
        "source": "ohid-fingertips",
        "status": "failed",
        "url": API_BASE,
        "profiles": [],
        "files": [],
        "rows": 0,
        "notes": [],
        "error": None,
    }
    rows_total = 0
    ok_profiles = 0
    failed_profiles = 0
    area_cache: dict[tuple[int, int], dict[str, str]] = {}
    for profile in PROFILES:
        profile_key = str(profile["key"])
        profile_id = int(profile["id"])
        area_type_id = int(profile["area_type_id"])
        geography_level = str(profile["geography_level"])
        profile_entry: dict[str, object] = {
            "profile": profile_key,
            "profile_id": profile_id,
            "area_type_id": area_type_id,
            "status": "empty",
            "groups": [],
            "files": [],
            "rows": 0,
            "notes": [],
            "error": None,
        }
        if collector.cap_reached("ohid-fingertips"):
            profile_entry["notes"].append("row cap reached before this profile")
            report["profiles"].append(profile_entry)  # type: ignore[union-attr]
            continue
        try:
            profile_payload = collector.fetcher.get_json(
                _api_url("/profile", {"profile_id": profile_id})
            )
        except FetchError as error:
            profile_entry["status"] = "failed"
            profile_entry["error"] = str(error)
            failed_profiles += 1
            report["profiles"].append(profile_entry)  # type: ignore[union-attr]
            collector.log(f"ohid {profile_key}: FAILED {error}")
            continue
        profile_name = clean(profile_payload.get("Name")) or str(profile["label"])
        groups = profile_payload.get("GroupMetadata") or []
        if not isinstance(groups, list) or not groups:
            profile_entry["notes"].append("no profile groups returned")
            report["profiles"].append(profile_entry)  # type: ignore[union-attr]
            continue
        if (area_type_id, profile_id) not in area_cache:
            area_cache[(area_type_id, profile_id)] = _area_names(collector.fetcher, area_type_id, profile_id)
        area_names = area_cache[(area_type_id, profile_id)]
        summaries = _summaries(collector.fetcher, profile_id, area_type_id)
        profile_rows = 0
        profile_ok = False
        profile_failed = False
        for group in groups:
            if collector.cap_reached("ohid-fingertips"):
                profile_entry["notes"].append("row cap reached during this profile")  # type: ignore[union-attr]
                break
            if not isinstance(group, dict) or group.get("Id") is None:
                continue
            group_id = int(group["Id"])
            group_name = clean(group.get("Name")) or f"Group {group_id}"
            group_slug = _slug(group_name)
            group_entry: dict[str, object] = {
                "group": group_name,
                "group_id": group_id,
                "status": "empty",
                "rows": 0,
                "periods": [],
                "notes": [],
                "error": None,
            }
            url = _api_url(
                "/latest_data/all_indicators_in_profile_group_for_child_areas",
                {
                    "profile_id": profile_id,
                    "group_id": group_id,
                    "area_type_id": area_type_id,
                    "parent_area_code": "E92000001",
                },
            )
            try:
                payload_bytes = collector.fetcher.get(url, accept="application/json")
                payload = json.loads(payload_bytes.decode("utf-8"))
            except (FetchError, json.JSONDecodeError) as error:
                group_entry["status"] = "failed"
                group_entry["error"] = str(error)
                profile_failed = True
                profile_entry["notes"].append(f"{group_name}: failed, {error}")  # type: ignore[union-attr]
                profile_entry["groups"].append(group_entry)  # type: ignore[union-attr]
                collector.log(f"ohid {profile_key}/{group_slug}: FAILED {error}")
                continue
            if not isinstance(payload, list):
                group_entry["notes"].append("latest-data response was not a list")
                profile_entry["groups"].append(group_entry)  # type: ignore[union-attr]
                continue
            # Find the newest period in this response for the raw folder label.
            periods: list[Period] = []
            for entry in payload:
                if isinstance(entry, dict):
                    for item in entry.get("Data") or []:
                        if isinstance(item, dict):
                            period = _period_from_data(item)
                            if period is not None:
                                periods.append(period)
            latest = max(periods, key=lambda item: item.sort_key()) if periods else None
            raw = collector.store_raw_bytes(
                source="ohid-fingertips",
                url=url,
                payload=payload_bytes,
                filename=f"{profile_key}-{group_slug}.json",
                area=profile_key,
                period=latest.label if latest else "",
            )
            result, period_counts = parse_latest_data(
                payload,
                profile_key=profile_key,
                profile_name=profile_name,
                group_name=group_name,
                area_names=area_names,
                geography_level=geography_level,
                summaries=summaries,
                source_url=url,
                sha256=str(raw["sha256"]),
                fetched_at=str(raw["fetched_at"]),
                emit=collector.emit,
            )
            profile_rows += result.rows_out
            rows_total += result.rows_out
            if result.rows_out > 0:
                profile_ok = True
            if result.error:
                profile_failed = True
            group_entry["rows"] = result.rows_out
            group_entry["periods"] = sorted(period_counts)
            group_entry["gaps"] = result.gaps
            group_entry["status"] = "ok" if result.rows_out > 0 else ("failed" if result.error else "empty")
            group_entry["file"] = {
                "url": url,
                "file_name": Path(urlparse(url).path).name or f"{profile_key}-{group_slug}.json",
                "format": "json",
                "status": group_entry["status"],
                "sha256": raw["sha256"],
                "bytes": raw["bytes"],
                "rows": result.rows_out,
                "rows_in": result.rows_in,
                "gaps": result.gaps,
                "metrics": len(result.metrics),
                "note": "latest data point per indicator and area",
                "error": result.error,
            }
            profile_entry["files"].append(group_entry["file"])  # type: ignore[union-attr]
            report["files"].append(group_entry["file"])  # type: ignore[union-attr]
            # Record one dataset stat per period so the manifest periods are real.
            latest_label = max(period_counts, key=lambda label: label) if period_counts else ""
            for period_label, count in sorted(period_counts.items()):
                period_result = FileResult(
                    rows_in=count,
                    rows_out=count,
                    metrics=set(result.metrics),
                    gaps=result.gaps if period_label == latest_label else {},
                )
                collector.record_file(
                    source="ohid-fingertips",
                    area=profile_key,
                    dataset=group_slug,
                    period_label=period_label,
                    url=url,
                    area_url=_api_url("/profile", {"profile_id": profile_id}),
                    sha256=str(raw["sha256"]),
                    result=period_result,
                    note="latest data point per indicator and area",
                )
            if not period_counts:
                collector.record_file(
                    source="ohid-fingertips",
                    area=profile_key,
                    dataset=group_slug,
                    period_label="",
                    url=url,
                    area_url=_api_url("/profile", {"profile_id": profile_id}),
                    sha256=str(raw["sha256"]),
                    status="empty",
                    note="; ".join(result.notes) or "no numeric rows",
                )
            profile_entry["groups"].append(group_entry)  # type: ignore[union-attr]
            collector.log(
                f"ohid {profile_key}/{group_slug}: {group_entry['status']} {result.rows_out:,} rows"
            )
        profile_entry["rows"] = profile_rows
        if profile_ok:
            profile_entry["status"] = "ok"
            ok_profiles += 1
        elif profile_failed:
            profile_entry["status"] = "failed"
            failed_profiles += 1
        report["profiles"].append(profile_entry)  # type: ignore[union-attr]

    report["rows"] = rows_total
    report["profiles_ok"] = ok_profiles
    report["profiles_failed"] = failed_profiles
    if ok_profiles:
        report["status"] = "ok"
    elif failed_profiles:
        report["status"] = "failed"
    else:
        report["status"] = "empty"
    if collector.capped_rows.get("ohid-fingertips"):
        report["notes"].append(
            f"row cap reached; {collector.capped_rows['ohid-fingertips']:,} rows were not added"
        )  # type: ignore[union-attr]
    return report
