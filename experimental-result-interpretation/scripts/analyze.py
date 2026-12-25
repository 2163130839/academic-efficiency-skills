#!/usr/bin/env python3
"""Deterministic, standard-library summaries for experimental readout tables."""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


FIELD_ALIASES = {
    "value": "value",
    "y": "value",
    "reading": "value",
    "x": "x",
    "time": "x",
    "index": "x",
    "metric": "metric",
    "measure": "metric",
    "measurement": "metric",
    "unit": "unit",
    "units": "unit",
    "group": "group",
    "batch": "batch",
    "channel": "channel",
    "sample": "sample",
    "condition": "condition",
    "iscontrol": "is_control",
    "control": "is_control",
    "replicate": "replicate",
    "replicateid": "replicate",
    "repeat": "replicate",
    "repeatid": "replicate",
    "sourcefile": "source_file",
    "sheet": "sheet",
    "worksheet": "sheet",
    "cell": "cell",
    "sourcecell": "cell",
    "sourcelocation": "source_locator",
    "page": "page",
    "paragraph": "paragraph",
}
GROUP_FIELDS = ("group", "batch", "channel", "sample", "condition")
UNKNOWN = "unknown"


def normalize_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).casefold())


def canonicalize_record(record: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    values: dict[str, Any] = {}
    field_names: dict[str, str] = {}
    for original_name, value in record.items():
        canonical_name = FIELD_ALIASES.get(normalize_key(original_name))
        if canonical_name is not None and canonical_name not in values:
            values[canonical_name] = value
            field_names[canonical_name] = str(original_name)
    return values, field_names


def parse_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_control(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if value is None:
        return None
    text = str(value).strip().casefold()
    if text in {"1", "true", "yes", "y", "control", "ctrl", "是", "对照"}:
        return True
    if text in {"0", "false", "no", "n", "treated", "case", "否", "实验"}:
        return False
    return None


def load_records(input_path: str | Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    path = Path(input_path)
    suffix = path.suffix.casefold()
    records: list[dict[str, Any]] = []
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as input_file:
            reader = csv.DictReader(input_file)
            if reader.fieldnames is None:
                raise ValueError("CSV 缺少表头")
            for record in reader:
                if not record or all(value is None for value in record.values()):
                    continue
                row_id = len(records) + 1
                canonical, field_names = canonicalize_record(record)
                records.append(
                    {
                        "row_id": row_id,
                        "source_location": f"{path.name}:line {reader.line_num}",
                        "raw": record,
                        "canonical": canonical,
                        "field_names": field_names,
                    }
                )
        input_format = "csv"
    elif suffix == ".json":
        with path.open("r", encoding="utf-8") as input_file:
            payload = json.load(input_file)
        if isinstance(payload, list):
            source_records = payload
            root_name = "records"
        elif isinstance(payload, dict) and isinstance(payload.get("records"), list):
            source_records = payload["records"]
            root_name = "records"
        else:
            raise ValueError('JSON 须为数组或包含数组字段 "records" 的对象')
        for record_index, record in enumerate(source_records, start=1):
            if not isinstance(record, dict):
                raise ValueError(f"JSON {root_name}[{record_index - 1}] 不是对象")
            canonical, field_names = canonicalize_record(record)
            records.append(
                {
                    "row_id": record_index,
                    "source_location": f"{path.name}:{root_name}[{record_index - 1}]",
                    "raw": record,
                    "canonical": canonical,
                    "field_names": field_names,
                }
            )
        input_format = "json"
    else:
        raise ValueError("输入文件扩展名须为 .csv 或 .json")

    if records and not any("value" in record["canonical"] for record in records):
        raise ValueError("未找到 value/y/reading 数值列")
    if not records:
        raise ValueError("输入表没有数据行")
    info = {
        "path": str(path),
        "name": path.name,
        "format": input_format,
        "row_count": len(records),
        "row_id_convention": "1-based data-record ordinal; CSV physical line is included in each locator",
    }
    return records, info


def rounded(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(value, 8)


def threshold_value(config: dict[str, Any], key: str, default: Any) -> Any:
    nested = config.get("thresholds", {})
    raw_value = nested.get(key, config.get(key, default)) if isinstance(nested, dict) else config.get(key, default)
    if isinstance(default, bool):
        return raw_value if isinstance(raw_value, bool) else default
    try:
        converted = type(default)(raw_value)
    except (TypeError, ValueError):
        return default
    if isinstance(converted, float) and not math.isfinite(converted):
        return default
    return converted


def quartiles(values: list[float]) -> tuple[float, float, float]:
    if len(values) == 1:
        return values[0], values[0], values[0]
    first, middle, third = statistics.quantiles(values, n=4, method="inclusive")
    return first, middle, third


def linear_regression(points: list[dict[str, Any]]) -> dict[str, float | None]:
    if len(points) < 2:
        return {"slope": None, "intercept": None, "r_squared": None}
    x_values = [point["x"] for point in points]
    y_values = [point["value"] for point in points]
    mean_x = statistics.fmean(x_values)
    mean_y = statistics.fmean(y_values)
    denominator = sum((value - mean_x) ** 2 for value in x_values)
    if denominator == 0:
        return {"slope": None, "intercept": rounded(mean_y), "r_squared": None}
    slope = sum((x_value - mean_x) * (y_value - mean_y) for x_value, y_value in zip(x_values, y_values)) / denominator
    intercept = mean_y - slope * mean_x
    total_sum_squares = sum((value - mean_y) ** 2 for value in y_values)
    residual_sum_squares = sum(
        (value - (intercept + slope * x_value)) ** 2 for x_value, value in zip(x_values, y_values)
    )
    r_squared = 1.0 if total_sum_squares == 0 else 1.0 - residual_sum_squares / total_sum_squares
    return {"slope": rounded(slope), "intercept": rounded(intercept), "r_squared": rounded(max(0.0, min(1.0, r_squared)))}


def window_means(points: list[dict[str, Any]]) -> dict[str, Any]:
    if not points:
        return {"window_size": 0, "head_mean": None, "tail_mean": None, "change": None, "change_rate_fraction": None}
    window_size = max(1, math.ceil(len(points) * 0.2))
    head_points = points[:window_size]
    tail_points = points[-window_size:]
    head_mean = statistics.fmean(point["value"] for point in head_points)
    tail_mean = statistics.fmean(point["value"] for point in tail_points)
    change = tail_mean - head_mean
    rate = change / abs(head_mean) if head_mean != 0 else None
    return {
        "window_size": window_size,
        "head_row_ids": [point["row_id"] for point in head_points],
        "tail_row_ids": [point["row_id"] for point in tail_points],
        "head_mean": rounded(head_mean),
        "tail_mean": rounded(tail_mean),
        "change": rounded(change),
        "change_rate_fraction": rounded(rate),
    }


def detect_turning_points(points: list[dict[str, Any]], fraction: float) -> list[dict[str, Any]]:
    if len(points) < 3:
        return []
    values = [point["value"] for point in points]
    value_range = max(values) - min(values)
    if value_range == 0:
        return []
    smoothed: list[float] = []
    for index, _point in enumerate(points):
        left = max(0, index - 1)
        right = min(len(points), index + 2)
        smoothed.append(statistics.fmean(values[left:right]))
    differences = [smoothed[index + 1] - smoothed[index] for index in range(len(smoothed) - 1)]
    minimum_change = value_range * fraction
    turning_points: list[dict[str, Any]] = []
    for index in range(len(differences) - 1):
        before = differences[index]
        after = differences[index + 1]
        if before * after < 0 and min(abs(before), abs(after)) >= minimum_change:
            point = points[index + 1]
            turning_points.append(
                {
                    "row_id": point["row_id"],
                    "x": rounded(point["x"]),
                    "smoothed_before_difference": rounded(before),
                    "smoothed_after_difference": rounded(after),
                    "minimum_change_threshold": rounded(minimum_change),
                }
            )
    return turning_points


def detect_plateaus(points: list[dict[str, Any]], window_size: int, rate_threshold: float) -> dict[str, Any]:
    if len(points) < window_size:
        return {"window_size": window_size, "rate_threshold": rate_threshold, "segments": [], "longest": None}
    qualifying: list[tuple[int, float]] = []
    for start_index in range(len(points) - window_size + 1):
        first_value = points[start_index]["value"]
        last_value = points[start_index + window_size - 1]["value"]
        denominator = max(abs(first_value), 1e-12)
        rate = abs(last_value - first_value) / denominator
        if rate <= rate_threshold:
            qualifying.append((start_index, rate))
    segments: list[dict[str, Any]] = []
    active_starts: list[int] = []
    active_rates: list[float] = []
    previous_start: int | None = None
    for start_index, rate in qualifying:
        if previous_start is not None and start_index != previous_start + 1:
            end_index = active_starts[-1] + window_size - 1
            segments.append(_plateau_segment(points, active_starts[0], end_index, active_rates))
            active_starts = []
            active_rates = []
        active_starts.append(start_index)
        active_rates.append(rate)
        previous_start = start_index
    if active_starts:
        end_index = active_starts[-1] + window_size - 1
        segments.append(_plateau_segment(points, active_starts[0], end_index, active_rates))
    longest = max(segments, key=lambda segment: segment["point_count"]) if segments else None
    return {
        "window_size": window_size,
        "rate_threshold": rate_threshold,
        "rate_definition": "abs(last-first)/max(abs(first), 1e-12)",
        "segments": segments,
        "longest": longest,
    }


def _plateau_segment(points: list[dict[str, Any]], start_index: int, end_index: int, rates: list[float]) -> dict[str, Any]:
    segment_points = points[start_index : end_index + 1]
    return {
        "start_row_id": segment_points[0]["row_id"],
        "end_row_id": segment_points[-1]["row_id"],
        "start_x": rounded(segment_points[0]["x"]),
        "end_x": rounded(segment_points[-1]["x"]),
        "point_count": len(segment_points),
        "maximum_window_rate_fraction": rounded(max(rates)),
    }


def prepare_rows(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prepared: list[dict[str, Any]] = []
    for record in records:
        canonical = record["canonical"]
        raw_value = canonical.get("value")
        numeric_value = parse_number(raw_value)
        numeric_x = parse_number(canonical.get("x")) if "x" in canonical else None
        metric_value = canonical.get("metric")
        metric = str(metric_value).strip() if metric_value is not None and str(metric_value).strip() else "value"
        unit_value = canonical.get("unit")
        unit = str(unit_value).strip() if unit_value is not None and str(unit_value).strip() else None
        prepared.append(
            {
                **record,
                "value": numeric_value,
                "raw_value": raw_value,
                "x": numeric_x if numeric_x is not None else float(record["row_id"]),
                "x_fallback": numeric_x is None,
                "metric": metric,
                "unit": unit,
                "is_control": parse_control(canonical.get("is_control")),
                "metadata": {
                    key: (
                        str(canonical[key]).strip()
                        if key in canonical and canonical[key] is not None and str(canonical[key]).strip()
                        else UNKNOWN
                    )
                    for key in (*GROUP_FIELDS, "replicate")
                },
            }
        )
    return prepared


def metric_analysis(metric: str, rows: list[dict[str, Any]], config: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    valid_rows = [row for row in rows if row["value"] is not None]
    ordered_points = sorted(
        [{"row_id": row["row_id"], "x": row["x"], "value": row["value"], "row": row} for row in valid_rows],
        key=lambda point: (point["x"], point["row_id"]),
    )
    unit_values = sorted({row["unit"] for row in rows if row["unit"] is not None})
    unit_missing_count = sum(row["unit"] is None for row in rows)
    unit_inconsistent = len(unit_values) > 1 or (bool(unit_values) and unit_missing_count > 0)
    values = [row["value"] for row in valid_rows]
    n = len(values)
    missing_count = len(rows) - n
    z_threshold = threshold_value(config, "outlier_z_threshold", 3.5)
    iqr_multiplier = threshold_value(config, "iqr_multiplier", 1.5)
    flat_threshold = threshold_value(config, "trend_flat_relative_range_threshold", 0.05)
    active_threshold = threshold_value(config, "trend_active_relative_range_threshold", 0.10)
    minimum_r_squared = threshold_value(config, "trend_min_r_squared", 0.40)
    turning_fraction = threshold_value(config, "turning_point_range_fraction", 0.10)
    plateau_window = max(2, threshold_value(config, "plateau_window", 3))
    plateau_rate_threshold = threshold_value(config, "plateau_rate_threshold", 0.02)
    computed = bool(n) and not unit_inconsistent

    summary: dict[str, Any] = {
        "metric": metric,
        "unit": unit_values[0] if len(unit_values) == 1 and unit_missing_count == 0 else UNKNOWN,
        "units_observed": unit_values,
        "unit_missing_count": unit_missing_count,
        "unit_consistent": not unit_inconsistent,
        "analysis_comparable": computed,
        "n": n,
        "missing_count": missing_count,
        "invalid_value_row_ids": [row["row_id"] for row in rows if row["value"] is None],
        "x_fallback_count": sum(row["x_fallback"] for row in valid_rows),
        "thresholds": {
            "outlier_z_threshold": z_threshold,
            "iqr_multiplier": iqr_multiplier,
            "trend_flat_relative_range_threshold": flat_threshold,
            "trend_active_relative_range_threshold": active_threshold,
            "trend_min_r_squared": minimum_r_squared,
            "turning_point_range_fraction": turning_fraction,
            "plateau_window": plateau_window,
            "plateau_rate_threshold": plateau_rate_threshold,
        },
    }
    if not computed:
        summary.update(
            {
                "mean": None,
                "median": None,
                "standard_deviation": None,
                "standard_deviation_method": "sample; undefined for n < 2",
                "min": None,
                "max": None,
                "linear_regression": {"slope": None, "intercept": None, "r_squared": None},
                "head_tail": window_means([]),
                "trend": {
                    "direction": "不确定",
                    "relative_fitted_change_over_range": None,
                    "判据": "数值缺失或单位不可比，未做跨值计算",
                },
                "turning_points": [],
                "plateau": {"window_size": plateau_window, "rate_threshold": plateau_rate_threshold, "segments": [], "longest": None},
            }
        )
        return summary, []

    mean_value = statistics.fmean(values)
    median_value = statistics.median(values)
    standard_deviation = statistics.stdev(values) if n >= 2 else None
    regression = linear_regression(ordered_points)
    head_tail = window_means(ordered_points)
    value_range = max(values) - min(values)
    slope = regression["slope"]
    x_span = max(point["x"] for point in ordered_points) - min(point["x"] for point in ordered_points)
    relative_fitted_change = (
        abs(slope * x_span) / value_range if slope is not None and value_range > 0 else (0.0 if slope == 0 else None)
    )
    if n < 3 or slope is None or relative_fitted_change is None:
        direction = "不确定"
        direction_basis = "有效点少于 3、x 无变化或相对量程无法计算"
    elif relative_fitted_change <= flat_threshold:
        direction = "平稳"
        direction_basis = f"拟合首尾变化/观测量程 <= {flat_threshold:g}；方向规则不要求高 R²"
    elif relative_fitted_change >= active_threshold and regression["r_squared"] is not None and regression["r_squared"] >= minimum_r_squared:
        direction = "上升" if slope > 0 else "下降"
        direction_basis = (
            f"拟合首尾变化/观测量程 >= {active_threshold:g} 且 R² >= {minimum_r_squared:g}；"
            "斜率符号决定方向"
        )
    else:
        direction = "不确定"
        direction_basis = (
            f"相对拟合变化未达 {active_threshold:g}，或 R² < {minimum_r_squared:g}；"
            "不把弱拟合方向写成趋势结论"
        )

    deviations = [abs(value - median_value) for value in values]
    mad = statistics.median(deviations)
    first_quartile, _, third_quartile = quartiles(values)
    interquartile_range = third_quartile - first_quartile
    lower_fence = first_quartile - iqr_multiplier * interquartile_range
    upper_fence = third_quartile + iqr_multiplier * interquartile_range
    if mad > 0:
        z_method = "MAD"
        z_values = {row["row_id"]: 0.6745 * (row["value"] - median_value) / mad for row in valid_rows}
    elif interquartile_range > 0:
        z_method = "IQR scale fallback (IQR/1.349)"
        scale = interquartile_range / 1.349
        z_values = {row["row_id"]: (row["value"] - median_value) / scale for row in valid_rows}
    else:
        z_method = "MAD=0 and IQR=0; z unavailable away from median"
        z_values = {row["row_id"]: (0.0 if row["value"] == median_value else None) for row in valid_rows}

    anomaly_rows: list[dict[str, Any]] = []
    for row in valid_rows:
        robust_z = z_values[row["row_id"]]
        outside_iqr = row["value"] < lower_fence or row["value"] > upper_fence
        over_z = robust_z is not None and abs(robust_z) > z_threshold
        if not (outside_iqr or over_z):
            continue
        control_values = [control_row["value"] for control_row in valid_rows if control_row["is_control"] is True]
        control_mean = statistics.fmean(control_values) if control_values else None
        anomaly = {
            "metric": metric,
            "unit": summary["unit"],
            "row_id": row["row_id"],
            "source_location": row["source_location"],
            "source_locator": row["canonical"].get("source_locator", UNKNOWN),
            "x": rounded(row["x"]),
            "value": rounded(row["value"]),
            "deviation_from_median": rounded(row["value"] - median_value),
            "robust_z": rounded(robust_z),
            "robust_z_method": z_method,
            "thresholds_crossed": [
                name for name, crossed in (("robust_z", over_z), ("iqr_fence", outside_iqr)) if crossed
            ],
            "iqr_fence": {"lower": rounded(lower_fence), "upper": rounded(upper_fence)},
            "group": row["metadata"]["group"],
            "batch": row["metadata"]["batch"],
            "channel": row["metadata"]["channel"],
            "sample": row["metadata"]["sample"],
            "condition": row["metadata"]["condition"],
            "control_mean": rounded(control_mean),
            "control_mean_deviation": rounded(row["value"] - control_mean) if control_mean is not None else UNKNOWN,
        }
        anomaly_rows.append(anomaly)

    declared_range = config.get("measurement_range")
    range_lower: float | None = None
    range_upper: float | None = None
    if isinstance(declared_range, dict):
        range_lower = parse_number(declared_range.get("min"))
        range_upper = parse_number(declared_range.get("max"))
    elif isinstance(declared_range, list) and len(declared_range) == 2:
        range_lower = parse_number(declared_range[0])
        range_upper = parse_number(declared_range[1])
    range_violations = [
        row["row_id"]
        for row in valid_rows
        if (range_lower is not None and row["value"] < range_lower)
        or (range_upper is not None and row["value"] > range_upper)
    ]
    observed_max = max(values)
    repeated_max_row_ids = [row["row_id"] for row in valid_rows if row["value"] == observed_max]
    summary.update(
        {
            "mean": rounded(mean_value),
            "median": rounded(median_value),
            "standard_deviation": rounded(standard_deviation),
            "standard_deviation_method": "sample standard deviation (n-1); null for n < 2",
            "min": rounded(min(values)),
            "max": rounded(observed_max),
            "linear_regression": regression,
            "head_tail": head_tail,
            "trend": {
                "direction": direction,
                "relative_fitted_change_over_range": rounded(relative_fitted_change),
                "basis": direction_basis,
                "x_order": "numeric x/time/index; missing or nonnumeric x falls back to 1-based row_id",
            },
            "turning_points": detect_turning_points(ordered_points, turning_fraction),
            "plateau": detect_plateaus(ordered_points, plateau_window, plateau_rate_threshold),
            "robust_outlier_reference": {
                "median": rounded(median_value),
                "mad": rounded(mad),
                "q1": rounded(first_quartile),
                "q3": rounded(third_quartile),
                "iqr": rounded(interquartile_range),
                "iqr_fence": {"lower": rounded(lower_fence), "upper": rounded(upper_fence)},
                "robust_z_method": z_method,
            },
            "declared_measurement_range": {
                "min": rounded(range_lower),
                "max": rounded(range_upper),
                "out_of_range_row_ids": range_violations,
            },
            "observed_max_row_ids": repeated_max_row_ids,
        }
    )
    return summary, anomaly_rows


def build_cause_candidates(
    metric: str,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    anomalies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    def add_candidate(name: str, supporting: list[str], excluding: list[str], score: float) -> None:
        if score >= 0.8:
            strength = "较强（仅候选）"
            confidence = "高（启发式排序，不是因果置信度）"
        elif score >= 0.6:
            strength = "中（仅候选）"
            confidence = "中（样本与混杂因素限制明显）"
        else:
            strength = "弱（仅候选）"
            confidence = "低（证据有限）"
        candidates.append(
            {
                "metric": metric,
                "candidate": name,
                "supporting_evidence": supporting,
                "excluding_evidence": excluding,
                "strength": strength,
                "confidence": confidence,
                "_score": score,
            }
        )

    anomaly_ids = {item["row_id"] for item in anomalies}
    valid_rows = [row for row in rows if row["value"] is not None]
    if anomalies:
        overall_rate = len(anomalies) / len(valid_rows) if valid_rows else 0.0
        for dimension in ("batch", "channel", "condition", "group"):
            values = {row["metadata"][dimension] for row in valid_rows if row["metadata"][dimension] != UNKNOWN}
            for group_value in sorted(values):
                group_rows = [row for row in valid_rows if row["metadata"][dimension] == group_value]
                group_anomaly_ids = [row["row_id"] for row in group_rows if row["row_id"] in anomaly_ids]
                if not group_anomaly_ids:
                    continue
                other_rows = [row for row in valid_rows if row["metadata"][dimension] != group_value]
                group_rate = len(group_anomaly_ids) / len(group_rows)
                other_rate = (
                    sum(row["row_id"] in anomaly_ids for row in other_rows) / len(other_rows) if other_rows else 0.0
                )
                if group_rate <= other_rate and group_rate <= overall_rate:
                    continue
                score = min(0.9, 0.57 + 0.33 * max(0.0, group_rate - other_rate))
                if len(group_rows) < 3:
                    score = min(score, 0.69)
                add_candidate(
                    f"{dimension}={group_value} 富集（关联线索）",
                    [
                        f"row_id {group_anomaly_ids} 在该组 {len(group_rows)} 行中占 {group_rate:.3f}；"
                        f"其他组异常率 {other_rate:.3f}；全体异常率 {overall_rate:.3f}。"
                    ],
                    [
                        f"该组有效行数={len(group_rows)}；小样本率差不稳定。",
                        "分组相关不能证明批次/条件导致异常，且与其他字段可能混杂。",
                    ],
                    score,
                )

        ordered = sorted(valid_rows, key=lambda row: row["row_id"])
        later_ids = [row["row_id"] for row in ordered if row["row_id"] in anomaly_ids and row["row_id"] > len(rows) / 2]
        trend = summary["trend"]
        if later_ids or (trend["direction"] in {"上升", "下降"} and summary["linear_regression"]["r_squared"] is not None):
            support = []
            if later_ids:
                support.append(f"异常 row_id {later_ids} 位于记录序列后半段。")
            if trend["direction"] in {"上升", "下降"}:
                support.append(
                    f"全序列线性拟合方向={trend['direction']}，R²={summary['linear_regression']['r_squared']}。"
                )
            add_candidate(
                "时间/序列漂移（描述性候选）",
                support,
                ["时间顺序不等同于设备漂移；缺设备日志或随机化信息时不能定位原因。"],
                0.64 if later_ids else 0.60,
            )

        controls = [row for row in valid_rows if row["is_control"] is True]
        if len(controls) >= 3 and summary["trend"]["direction"] in {"上升", "下降"}:
            control_points = sorted(
                [{"row_id": row["row_id"], "x": row["x"], "value": row["value"], "row": row} for row in controls],
                key=lambda point: (point["x"], point["row_id"]),
            )
            control_window = window_means(control_points)
            control_change = control_window["change"]
            control_direction = "上升" if control_change is not None and control_change > 0 else (
                "下降" if control_change is not None and control_change < 0 else "平稳"
            )
            if control_direction == summary["trend"]["direction"]:
                add_candidate(
                    "对照同步偏移（系统因素候选）",
                    [
                        f"对照 {len(controls)} 个有效读数首尾窗变化={control_change}，"
                        f"方向与全序列 {summary['trend']['direction']} 一致。"
                    ],
                    ["对照样本量与时间覆盖可能不足；同步变化只能提示共同偏移，不能识别具体设备或环境原因。"],
                    0.65,
                )

        sorted_ids = sorted(anomaly_ids)
        isolated_ids: list[int] = []
        all_valid_by_id = {row["row_id"]: row for row in valid_rows}
        for anomaly_id in sorted_ids:
            neighbor_ids = (anomaly_id - 1, anomaly_id + 1)
            available_neighbors = [neighbor_id for neighbor_id in neighbor_ids if neighbor_id in all_valid_by_id]
            if available_neighbors and all(neighbor_id not in anomaly_ids for neighbor_id in available_neighbors):
                isolated_ids.append(anomaly_id)
        if isolated_ids:
            add_candidate(
                "单点孤立（读数/记录问题候选）",
                [f"row_id {isolated_ids} 的相邻有效记录未触发本次异常阈值。"],
                ["邻点正常不证明本点是录入错误；真实短时变化仍可能存在。"],
                0.58,
            )
    observed_max_ids = summary.get("observed_max_row_ids", [])
    if len(observed_max_ids) >= 2:
        declared_upper = summary.get("declared_measurement_range", {}).get("max")
        exact_declared_max = declared_upper is not None and summary.get("max") == declared_upper
        add_candidate(
            "测量端点重复/可能饱和（待核验）",
            [
                f"观测最大值 {summary.get('max')} 在 row_id {observed_max_ids} 重复；"
                + ("与声明量程上限相同。" if exact_declared_max else "")
            ],
            [
                "重复最大值也可能是合法平台或离散化结果。",
                "声明量程上限缺失时，观测最大值不等于设备量程上限。",
            ],
            0.82 if exact_declared_max else 0.64,
        )
    if not candidates:
        add_candidate(
            "无明确异常模式",
            ["当前规则未发现可排序的异常原因模式。"],
            ["未检出异常不代表不存在方法学问题；检测能力受样本量、重复和阈值限制。"],
            0.25,
        )
    candidates.sort(key=lambda item: item["_score"], reverse=True)
    for rank, candidate in enumerate(candidates, start=1):
        candidate["rank"] = rank
        del candidate["_score"]
    return candidates


def scheme_from_config(config: dict[str, Any]) -> dict[str, Any]:
    field_aliases = {
        "hypothesis": ("hypothesis",),
        "variables": ("variables",),
        "controls": ("controls", "control"),
        "steps": ("steps", "procedure"),
        "parameters": ("parameters",),
        "resources": ("resources", "equipment_materials"),
        "interpretation_criteria": ("interpretation_criteria", "criteria", "reading_criteria"),
    }
    scheme: dict[str, Any] = {}
    for output_name, candidates in field_aliases.items():
        matched_name = next((candidate for candidate in candidates if candidate in config), None)
        scheme[output_name] = config[matched_name] if matched_name is not None else UNKNOWN
    scheme["source_config"] = config if config else UNKNOWN
    return scheme


def make_uncertainty(
    metrics: list[dict[str, Any]], rows: list[dict[str, Any]], config: dict[str, Any]
) -> list[str]:
    uncertainty: list[str] = []
    minimum_replicates = threshold_value(config, "minimum_replicates", 3)
    has_replicate_field = any("replicate" in row["canonical"] for row in rows)
    if not has_replicate_field:
        uncertainty.append("输入没有显式 replicate/repeat 字段；记录行数不能当作独立重复数，重复充分性未知。")
    else:
        for metric in metrics:
            metric_rows = [row for row in rows if row["metric"] == metric["metric"] and row["value"] is not None]
            replicate_ids = {row["metadata"]["replicate"] for row in metric_rows if row["metadata"]["replicate"] != UNKNOWN}
            if len(replicate_ids) < minimum_replicates:
                uncertainty.append(
                    f"指标 {metric['metric']} 显式 replicate 数 {len(replicate_ids)} 少于配置下限 {minimum_replicates}；"
                    "独立性也未由字段本身证明。"
                )
    for metric in metrics:
        name = metric["metric"]
        if metric["missing_count"]:
            uncertainty.append(
                f"指标 {name} 有 {metric['missing_count']} 个缺失/非数值读数，row_id={metric['invalid_value_row_ids']}；"
                "未插补，计算仅使用有效数值。"
            )
        if not metric["unit_consistent"]:
            uncertainty.append(
                f"指标 {name} 的单位混杂或部分缺失（units={metric['units_observed']}，missing={metric['unit_missing_count']}）；"
                "未做跨单位统计或换算。"
            )
        elif metric["unit"] == UNKNOWN:
            uncertainty.append(f"指标 {name} 未提供单位；数值量纲未知。")
        if not any(row["is_control"] is True for row in rows if row["metric"] == name):
            uncertainty.append(f"指标 {name} 没有可识别的 is_control/control 对照行；对照偏离未计算。")
        if metric["n"] < 3:
            uncertainty.append(f"指标 {name} 有效读数 n={metric['n']}；趋势/拐点/平台与异常判断受小样本限制。")
        if metric.get("x_fallback_count", 0):
            uncertainty.append(
                f"指标 {name} 有 {metric['x_fallback_count']} 个 x/time/index 缺失或非数值点，回归使用行序号代替。"
            )
        if metric.get("declared_measurement_range", {}).get("out_of_range_row_ids"):
            uncertainty.append(
                f"指标 {name} 超出已登记量程的行={metric['declared_measurement_range']['out_of_range_row_ids']}；"
                "需核对量程定义与原始读数。"
            )
        if len(metric.get("observed_max_row_ids", [])) >= 2 and metric.get("declared_measurement_range", {}).get("max") is None:
            uncertainty.append(
                f"指标 {name} 的观测最大值重复，但未提供设备量程上限；不能据此认定饱和。"
            )
    if "thresholds" not in config and not any(
        key in config
        for key in (
            "outlier_z_threshold",
            "iqr_multiplier",
            "trend_flat_relative_range_threshold",
            "trend_active_relative_range_threshold",
        )
    ):
        uncertainty.append("采用脚本默认启发式阈值；需按本实验方法预先确认，阈值变更会改变判定。")
    if not uncertainty:
        uncertainty.append("自动检查未发现显式缺失项；方法有效性、独立重复与因果解释仍需人工审阅。")
    return uncertainty


def build_review_steps(
    input_info: dict[str, Any], rows: list[dict[str, Any]], metrics: list[dict[str, Any]], anomalies: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = []
    for anomaly in anomalies:
        steps.append(
            {
                "action": (
                    f"回查 {anomaly['source_location']} 的 row_id={anomaly['row_id']}，逐字段核对原始读数、"
                    "记录时间/x 与样本/条件标签；不要只在汇总表上改值。"
                ),
                "evidence": f"metric={anomaly['metric']}; value={anomaly['value']}; threshold={anomaly['thresholds_crossed']}",
                "row_ids": [anomaly["row_id"]],
                "fields": ["value/y/reading", "x/time/index", "batch", "channel", "sample", "condition"],
            }
        )
        for dimension in ("batch", "channel"):
            label = anomaly.get(dimension, UNKNOWN)
            if label != UNKNOWN:
                steps.append(
                    {
                        "action": f"核對 {dimension}={label} 對應的設備/校準/操作日誌與原始記錄版本，確認該批次或通道標籤是否正確。",
                        "evidence": f"異常 row_id={anomaly['row_id']} 被標記為 {dimension}={label}；日志本身未隨表格提供。",
                        "row_ids": [anomaly["row_id"]],
                        "fields": [dimension, "device_log (if available)"],
                    }
                )
    for row in rows:
        if row["value"] is None:
            value_field = row["field_names"].get("value", "value/y/reading")
            steps.append(
                {
                    "action": f"打開 {row['source_location']}，查明 row_id={row['row_id']} 的字段 {value_field} 為空/非數值的原因；保留原值，不自行插補。",
                    "evidence": "該行未進入數值分析。",
                    "row_ids": [row["row_id"]],
                    "fields": [value_field],
                }
            )
    for metric in metrics:
        if not metric["unit_consistent"]:
            affected_rows = [
                row["row_id"]
                for row in rows
                if row["metric"] == metric["metric"] and (row["unit"] is None or row["unit"] in metric["units_observed"])
            ]
            steps.append(
                {
                    "action": f"逐行核對 metric={metric['metric']} 的 unit 欄與原始方法/換算記錄；先確認換算規則，再重跑分析。",
                    "evidence": f"觀測單位={metric['units_observed']}；缺單位數={metric['unit_missing_count']}。",
                    "row_ids": affected_rows,
                    "fields": ["metric", "unit"],
                }
            )
        if not any(row["metric"] == metric["metric"] and row["is_control"] is True for row in rows):
            metric_rows = [row["row_id"] for row in rows if row["metric"] == metric["metric"]]
            steps.append(
                {
                    "action": f"核對 {input_info['name']} 是否另有未匯入的對照記錄；若沒有，標記本輪無對照，不補算對照偏離。",
                    "evidence": f"metric={metric['metric']} 沒有識別為 control 的數據行。",
                    "row_ids": metric_rows,
                    "fields": ["is_control/control"],
                }
            )
    if not steps:
        steps.append(
            {
                "action": f"抽查 {input_info['name']} 的表頭映射及至少一行原始記錄，確認列名別名、單位和行序與導出來源一致。",
                "evidence": "目前未檢出可觸發逐點復核的異常/缺失。",
                "row_ids": [rows[0]["row_id"]] if rows else [],
                "fields": ["value/y/reading", "x/time/index", "metric", "unit"],
            }
        )
    return steps


def build_followups(
    metrics: list[dict[str, Any]], causes: list[dict[str, Any]], uncertainty: list[str]
) -> list[dict[str, Any]]:
    followups: list[dict[str, Any]] = []
    uncertainty_text = " ".join(uncertainty)
    if "沒有可識別" in uncertainty_text or "對照偏離未計算" in uncertainty_text:
        followups.append(
            {
                "recommendation": "按原研究問題補入或確認匹配對照；如本輪確實無對照，下一輪預先登記對照條件。",
                "purpose": "區分共同系統偏移與條件差異，而不是從無對照資料推因果。",
                "evidence_gap": "未識別 control 行，無法計算對照偏離或檢查對照同步變化。",
                "steps": ["由研究者按原方法選定適當對照", "在同一流程記錄對照標記、批次、通道、時間與單位"],
                "interpretation_criteria": "unknown；對照類型、匹配方式與可接受偏移須由方案/專家預先定義。",
            }
        )
    if "replicate/repeat" in uncertainty_text or "replicate 數" in uncertainty_text:
        followups.append(
            {
                "recommendation": "補充可追溯的獨立重複標識，並按精度/功效或既定方案決定是否增加重複。",
                "purpose": "估計重複間變異，避免把技術讀數或時間點當成獨立樣本。",
                "evidence_gap": "輸入未證明獨立重複數及其身份。",
                "steps": ["保留 replicate ID 與 sample ID 的區別", "將重複設計和排除規則在採集前登記"],
                "interpretation_criteria": "依預先登記的精度/功效或方法學標準；具體數量 unknown。",
            }
        )
    enriched = [cause for cause in causes if "富集" in cause["candidate"]]
    if enriched:
        followups.append(
            {
                "recommendation": "在可行時平衡或交叉安排被富集的批次/通道/條件，並保留隨機化或執行順序記錄。",
                "purpose": "檢查分組富集能否在控制其他因素後重現。",
                "evidence_gap": "異常與分組共現，但分組可能與時間、樣本或設備因素混雜。",
                "steps": [f"待核對候選：{cause['candidate']}" for cause in enriched],
                "interpretation_criteria": "在預先登記的同一異常閾值下比較各組異常率；組間判定閾值 unknown，需專家確認。",
            }
        )
    for metric in metrics:
        if metric["trend"]["direction"] in {"上升", "下降", "不確定"} and metric["n"] >= 3:
            followups.append(
                {
                    "recommendation": f"對 metric={metric['metric']} 在可疑變化區間加密採樣，保留原採樣方案作為可比基線。",
                    "purpose": "驗證趨勢、定位可能拐點或平台，而非把稀疏點間變化當成機制。",
                    "evidence_gap": f"趨勢方向={metric['trend']['direction']}；拐點/平台由當前離散採樣判定。",
                    "steps": ["由原方案/專家選擇加密區間和採樣間隔", "同步記錄 x/time、批次、對照和設備狀態"],
                    "interpretation_criteria": "沿用已確認的趨勢/拐點判據；採樣間隔與最小效應 unknown。",
                }
            )
            break
    if any("饱和" in cause["candidate"] or "飽和" in cause["candidate"] for cause in causes):
        followups.append(
            {
                "recommendation": "先核對設備已驗證動態範圍與原始信號；只有經方法負責人批准後才考慮擴展參數範圍。",
                "purpose": "分辨合法平台、量化截頂與真正超量程。",
                "evidence_gap": "重複觀測最大值不能單獨證明飽和。",
                "steps": ["核對量程/校準文件與設備日志", "保留未裁切的原始輸出和版本記錄"],
                "interpretation_criteria": "以設備已驗證量程及方法既定飽和判據為準；未提供則 unknown。",
            }
        )
    if not followups:
        followups.append(
            {
                "recommendation": "暫不增加具體操作；先由方法負責人確認單位、閾值與重複定義，再決定是否採集新數據。",
                "purpose": "避免在證據不足時設計不可比的後續實驗。",
                "evidence_gap": "未發現可支持特定後續改動的模式，或關鍵方案信息缺失。",
                "steps": ["確認原始方法與判讀閾值", "保存確認版本後再評估新增采樣/對照"],
                "interpretation_criteria": "unknown；待原研究方案或專家確認。",
            }
        )
    return followups


def source_locations(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    locations: list[dict[str, Any]] = []
    for record in records:
        canonical = record["canonical"]
        fields = record["field_names"]
        locations.append(
            {
                "row_id": record["row_id"],
                "locator": record["source_location"],
                "metric": canonical.get("metric", "value") or "value",
                "value_field": fields.get("value", UNKNOWN),
                "x_field": fields.get("x", UNKNOWN),
                "unit_field": fields.get("unit", UNKNOWN),
                "group_fields": {name: fields.get(name, UNKNOWN) for name in (*GROUP_FIELDS, "is_control")},
                "provided_location": {
                    name: canonical.get(name, UNKNOWN)
                    for name in ("source_file", "sheet", "cell", "source_locator", "page", "paragraph")
                },
                "field_values": record["raw"],
            }
        )
    return locations


def analyze(records: list[dict[str, Any]], input_info: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    rows = prepare_rows(records)
    by_metric: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_metric[row["metric"]].append(row)
    metrics: list[dict[str, Any]] = []
    anomalies: list[dict[str, Any]] = []
    causes: list[dict[str, Any]] = []
    for metric, metric_rows in by_metric.items():
        summary, metric_anomalies = metric_analysis(metric, metric_rows, config)
        metrics.append(summary)
        anomalies.extend(metric_anomalies)
        causes.extend(build_cause_candidates(metric, metric_rows, summary, metric_anomalies))

    uncertainty = make_uncertainty(metrics, rows, config)
    review_steps = build_review_steps(input_info, rows, metrics, anomalies)
    followups = build_followups(metrics, causes, uncertainty)
    if not any(metric["n"] for metric in metrics):
        status = "insufficient_evidence"
    elif any(metric["n"] < 2 or not metric["unit_consistent"] for metric in metrics):
        status = "partial"
    else:
        status = "complete"
    result: dict[str, Any] = {
        "case_id": config.get("case_id", UNKNOWN),
        "status": status,
        "trend": metrics,
        "anomalies": anomalies,
        "possible_causes": causes,
        "review_steps": review_steps,
        "follow_up_experiments": followups,
        "scheme": scheme_from_config(config),
        "risks": [
            "统计离群/趋势规则是筛查线索，不证明异常或原因的因果机制。",
            "小样本、非独立行、批次混杂或缺少对照会使趋势/富集不稳定。",
            "阈值、单位、方法和设备量程必须来自实验方案；脚本不替研究者补设科学条件。",
            "缺失 x 时用行序号，仅表示记录顺序，不等同真实时间或等间隔采样。",
        ],
        "confirmations": [
            "确认本实验的单位、换算关系和有效量程；未登记字段均保持 unknown。",
            "确认异常阈值、平台/拐点定义及独立重复定义是否符合原方法。",
            "确认候选原因对应的设备日志、样本记录和对照设计是否实际存在；关联不作因果结论。",
        ],
        "uncertainty": uncertainty,
        "sources": {
            "input": input_info,
            "rows": source_locations(records),
            "config": "CLI --config JSON; absent fields remain unknown",
            "numeric_method": "scripts/analyze.py; all reported numeric summaries are computed by this script",
        },
    }
    if "output_contract" in config:
        result["output_contract"] = config["output_contract"]
    return result


def markdown_report(result: dict[str, Any]) -> str:
    chunks = [
        "# 实验结果解释与异常分析",
        f"\n- case_id：`{result['case_id']}`\n- status：`{result['status']}`\n",
        "## 1. 趋势",
        "```json\n" + json.dumps(result["trend"], ensure_ascii=False, indent=2) + "\n```",
        "## 2. 异常点",
        "```json\n" + json.dumps(result["anomalies"], ensure_ascii=False, indent=2) + "\n```",
        "## 3. 可能原因（只排序候选，不作因果定论）",
        "```json\n" + json.dumps(result["possible_causes"], ensure_ascii=False, indent=2) + "\n```",
        "## 4. 复核步骤",
        "```json\n" + json.dumps(result["review_steps"], ensure_ascii=False, indent=2) + "\n```",
        "## 5. 后续实验建议",
        "```json\n" + json.dumps(result["follow_up_experiments"], ensure_ascii=False, indent=2) + "\n```",
        "## 实验方案登记",
        "```json\n" + json.dumps(result["scheme"], ensure_ascii=False, indent=2) + "\n```",
        "## 依据风险、确认项与不确定性",
        "```json\n"
        + json.dumps(
            {"risks": result["risks"], "confirmations": result["confirmations"], "uncertainty": result["uncertainty"]},
            ensure_ascii=False,
            indent=2,
        )
        + "\n```",
        "## 来源定位",
        "```json\n" + json.dumps(result["sources"], ensure_ascii=False, indent=2) + "\n```",
    ]
    return "\n\n".join(chunks) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize experimental CSV/JSON data with auditable heuristics.")
    parser.add_argument("--input", required=True, help="Input .csv or .json records")
    parser.add_argument("--config", help="Optional JSON metadata and threshold configuration")
    parser.add_argument("--format", choices=("md", "json", "both"), default="both")
    parser.add_argument("--output-prefix", default="result", help="Output basename; writes .json and/or .md")
    arguments = parser.parse_args(argv)
    try:
        records, input_info = load_records(arguments.input)
        config: dict[str, Any] = {}
        if arguments.config:
            with Path(arguments.config).open("r", encoding="utf-8") as config_file:
                config_payload = json.load(config_file)
            if not isinstance(config_payload, dict):
                raise ValueError("配置文件顶层必须为 JSON 对象")
            config = config_payload
        result = analyze(records, input_info, config)
        output_prefix = Path(arguments.output_prefix)
        output_prefix.parent.mkdir(parents=True, exist_ok=True)
        if arguments.format in {"json", "both"}:
            output_prefix.with_suffix(".json").write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        if arguments.format in {"md", "both"}:
            output_prefix.with_suffix(".md").write_text(markdown_report(result), encoding="utf-8")
        print(json.dumps({"status": result["status"], "output_prefix": str(output_prefix)}, ensure_ascii=False))
        return 0
    except (OSError, ValueError, json.JSONDecodeError, csv.Error) as error:
        print(f"analyze.py: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
