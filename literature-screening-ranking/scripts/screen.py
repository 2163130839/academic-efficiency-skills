#!/usr/bin/env python3
"""本地文献筛选与排序。仅使用标准库，分数与审计计数由代码计算。"""

import argparse
import csv
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path


UNKNOWN = "unknown"
VERSION = "1.0.0"
DIMENSIONS = (
    "keyword_relevance", "year_recency", "type_quality",
    "sample_size", "abstract_completeness",
)
FIELDS = (
    "title", "authors", "year", "doi", "abstract", "type",
    "sample_size", "venue", "keywords", "full_text_decision", "full_text_reason",
)
DEFAULT_TYPE_QUALITY = {
    "rct": 100, "systematic review": 95, "meta-analysis": 95,
    "cohort": 75, "experimental study": 75, "methods paper": 70,
    "case-control": 65, "review": 65, "cross-sectional": 60,
    "journal article": 60, "simulation": 55, "conference paper": 55,
    "case report": 40, "preprint": 35, "editorial": 15,
}
DEFAULT_CONFIG = {
    "research_question": UNKNOWN,
    "include_keywords": [], "exclude_keywords": [],
    "year_min": None, "year_max": None,
    "types_include": [], "types_exclude": [], "min_sample_size": None,
    "weights": {
        "keyword_relevance": 0.45, "year_recency": 0.15,
        "type_quality": 0.15, "sample_size": 0.15,
        "abstract_completeness": 0.10,
    },
    "thresholds": {"A": 75, "B": 50, "C": 0},
    "type_quality": DEFAULT_TYPE_QUALITY,
    "reference_year": 2026, "recency_window": 10,
    "sample_size_cap": 1000, "abstract_target_length": 600,
    "sample_size_unit": UNKNOWN, "data_notice": "用户提供数据，真实性待来源核实",
}
ALIASES = {
    "id": "source_id", "key": "source_id", "citation_key": "source_id",
    "author": "authors", "publication_year": "year", "pub_year": "year",
    "journal": "venue", "booktitle": "venue", "study_type": "type",
    "document_type": "type", "entry_type": "type",
    "n": "sample_size", "samplesize": "sample_size", "sample_count": "sample_size",
    "keyword": "keywords", "doi_url": "doi",
}
TYPE_ALIASES = {
    "randomized controlled trial": "rct", "randomised controlled trial": "rct",
    "随机对照试验": "rct", "systematic-review": "systematic review",
    "系统综述": "systematic review", "meta analysis": "meta-analysis",
    "荟萃分析": "meta-analysis", "meta分析": "meta-analysis",
    "article": "journal article", "inproceedings": "conference paper",
    "conference": "conference paper", "预印本": "preprint",
    "实验研究": "experimental study", "方法论文": "methods paper",
    "综述": "review",
}
MISSING_VALUES = {"", "unknown", "n/a", "na", "null", "none", "nan", "-"}


def as_text(value):
    if value is None:
        return UNKNOWN
    if isinstance(value, list):
        if not all(isinstance(item, str) for item in value):
            raise ValueError("authors/keywords 数组中的元素必须为字符串")
        value = "; ".join(value)
    if isinstance(value, (dict, bool)):
        raise ValueError("文献字段应为字符串、数值或字符串数组")
    value = str(value).strip()
    return UNKNOWN if value.casefold() in MISSING_VALUES else value


def normalized_text(value):
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    return re.sub(r"\s+", " ", text).strip()


def normalize_doi(value):
    value = as_text(value)
    if value == UNKNOWN:
        return UNKNOWN
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*)", "", value, flags=re.I)
    return value.strip().casefold() or UNKNOWN


def normalize_title(value):
    if value == UNKNOWN:
        return ""
    return "".join(char for char in normalized_text(value) if char.isalnum())


def normalize_type(value):
    value = normalized_text(value)
    value = value.replace("–", "-").replace("—", "-")
    return TYPE_ALIASES.get(value, value)


def canonical_field(key):
    key = re.sub(r"[\s-]+", "_", str(key).strip().casefold())
    return ALIASES.get(key, key)


def parse_integer(value, field, issues):
    text = as_text(value)
    if text == UNKNOWN:
        return UNKNOWN
    pattern = r"\d{1,9}" if field == "year" else r"\d+"
    if not re.fullmatch(pattern, text):
        issues.append(f"{field}: unknown（原值 {text!r} 无法确认为整数）")
        return UNKNOWN
    number = int(text)
    if field == "year" and not 1 <= number <= 9999:
        issues.append(f"year: unknown（原值 {text!r} 超出 1–9999）")
        return UNKNOWN
    return number


def normalize_record(raw, index):
    if not isinstance(raw, dict):
        raise ValueError(f"第 {index} 条记录必须为对象")
    canonical = {}
    for key, value in raw.items():
        if key is None:
            raise ValueError(f"第 {index} 条 CSV 记录的列数超过表头，请检查引号")
        key = canonical_field(key)
        text = as_text(value)
        if key in canonical and as_text(canonical[key]) != UNKNOWN and text != UNKNOWN:
            if as_text(canonical[key]) != text:
                raise ValueError(f"第 {index} 条记录的同义字段 {key} 内容冲突")
        elif text != UNKNOWN or key not in canonical:
            canonical[key] = value
    issues = []
    record = {field: as_text(canonical.get(field)) for field in FIELDS}
    record["year"] = parse_integer(canonical.get("year"), "year", issues)
    record["sample_size"] = parse_integer(canonical.get("sample_size"), "sample_size", issues)
    record["doi"] = normalize_doi(record["doi"])
    record["type"] = normalize_type(record["type"])
    decision = normalized_text(record["full_text_decision"])
    if decision not in {"include", "exclude", UNKNOWN}:
        raise ValueError(f"第 {index} 条 full_text_decision 应为 include/exclude/unknown")
    record["full_text_decision"] = decision
    record["record_id"] = f"R{index:04d}"
    record["source_id"] = as_text(canonical.get("source_id"))
    record["field_issues"] = issues
    record["input_fields"] = deepcopy(raw)
    return record


def skip_bib_space(text, position):
    while position < len(text):
        if text[position].isspace():
            position += 1
        elif text[position] == "%":
            end = text.find("\n", position)
            position = len(text) if end < 0 else end + 1
        else:
            break
    return position


def read_bib_value(text, position, entry_close):
    """读取花括号、引号或纯数字值，保留值内部的原始字符。"""
    if position >= len(text):
        raise ValueError("BibTeX 值缺失")
    opener = text[position]
    if opener not in {'{', '"'}:
        match = re.match(r"\d+", text[position:])
        if not match:
            raise ValueError("BibTeX 裸值仅支持数字，请为文本加花括号或引号并展开宏")
        return match.group(0), position + len(match.group(0))
    start = position + 1
    position = start
    depth = 1 if opener == "{" else 0
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            if depth == 0:
                raise ValueError("BibTeX 引号值中存在未配对的右花括号")
            depth -= 1
            if opener == "{" and depth == 0:
                return text[start:position], position + 1
        elif char == '"' and opener == '"' and depth == 0:
            return text[start:position], position + 1
        position += 1
    raise ValueError("BibTeX 花括号或引号未闭合")


def skip_bib_block(text, position):
    opener = text[position]
    closer = "}" if opener == "{" else ")"
    depth = 1
    position += 1
    while position < len(text):
        char = text[position]
        if char == "\\":
            position += 2
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return position + 1
        position += 1
    raise ValueError("BibTeX comment/preamble 未闭合")


def parse_bibtex(text):
    records = []
    position = 0
    while True:
        position = skip_bib_space(text, position)
        if position == len(text):
            return records
        match = re.match(r"@([A-Za-z]+)\s*([({])", text[position:])
        if not match:
            raise ValueError("BibTeX 条目应以 @type{key, ...} 开始")
        kind = match.group(1).casefold()
        opener_position = position + match.end() - 1
        close = "}" if match.group(2) == "{" else ")"
        if kind in {"comment", "preamble"}:
            position = skip_bib_block(text, opener_position)
            continue
        if kind == "string":
            raise ValueError("当前基础解析器不展开 @string 宏，请先导出展开后的 BibTeX")
        position = opener_position + 1
        key_start = position
        while position < len(text) and text[position] not in {",", close}:
            position += 1
        if position == len(text):
            raise ValueError("BibTeX 引用键或条目未闭合")
        key = text[key_start:position].strip()
        if not key:
            raise ValueError("BibTeX 引用键不能为空")
        fields = {"id": key}
        if text[position] == ",":
            position += 1
        while True:
            position = skip_bib_space(text, position)
            if position >= len(text):
                raise ValueError(f"BibTeX 条目 {key} 未闭合")
            if text[position] == close:
                position += 1
                break
            match = re.match(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*", text[position:])
            if not match:
                raise ValueError(f"BibTeX 条目 {key} 的字段名或等号无效")
            field = match.group(1).casefold()
            position += match.end()
            position = skip_bib_space(text, position)
            value, position = read_bib_value(text, position, close)
            if field in fields:
                raise ValueError(f"BibTeX 条目 {key} 包含重复字段 {field}")
            fields[field] = value
            position = skip_bib_space(text, position)
            if position >= len(text):
                raise ValueError(f"BibTeX 条目 {key} 未闭合")
            if text[position] == ",":
                position += 1
            elif text[position] != close:
                raise ValueError("BibTeX 值之间需要逗号，当前不支持 # 拼接表达式")
        if not any(canonical_field(field) == "type" for field in fields):
            fields["type"] = kind
        records.append(fields)


def load_records(path):
    path = Path(path)
    suffix = path.suffix.casefold()
    if suffix == ".csv":
        # 允许文件头用 # 标记数据来源，便于示例与导出文件携带诚信声明。
        csv_text = path.read_text(encoding="utf-8-sig")
        csv_text = "\n".join(line for line in csv_text.splitlines() if not line.lstrip().startswith("#"))
        raw_records = list(csv.DictReader(csv_text.splitlines()))
    elif suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        raw_records = data.get("records") if isinstance(data, dict) else data
        if not isinstance(raw_records, list):
            raise ValueError("JSON 应为文献数组或包含 records 数组的对象")
    elif suffix in {".bib", ".bibtex"}:
        raw_records = parse_bibtex(path.read_text(encoding="utf-8-sig"))
    else:
        raise ValueError("输入扩展名应为 .csv/.json/.bib/.bibtex")
    return [normalize_record(raw, index) for index, raw in enumerate(raw_records, 1)]


def finite_number(value, name, minimum=0, maximum=None, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} 必须为数值")
    if not math.isfinite(value) or value < minimum:
        raise ValueError(f"{name} 必须为不小于 {minimum} 的有限数值")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} 不得大于 {maximum}")
    if integer and int(value) != value:
        raise ValueError(f"{name} 必须为整数")


def build_config(overrides=None):
    overrides = {} if overrides is None else overrides
    if not isinstance(overrides, dict):
        raise ValueError("config JSON 顶层必须为对象")
    unknown_keys = set(overrides) - set(DEFAULT_CONFIG)
    if unknown_keys:
        raise ValueError(f"未知配置项 {', '.join(sorted(unknown_keys))}")
    config = deepcopy(DEFAULT_CONFIG)
    for key, value in overrides.items():
        if key in {"weights", "thresholds", "type_quality"}:
            if not isinstance(value, dict):
                raise ValueError(f"{key} 必须为对象")
            if key != "type_quality" and set(value) - set(config[key]):
                raise ValueError(f"{key} 包含未知分项")
            config[key].update(value)
        else:
            config[key] = value
    for key in ("include_keywords", "exclude_keywords", "types_include", "types_exclude"):
        values = config[key]
        if not isinstance(values, list) or not all(isinstance(value, str) and value.strip() for value in values):
            raise ValueError(f"{key} 应为非空字符串组成的数组，或空数组")
        normalize = normalize_type if key.startswith("types_") else normalized_text
        config[key] = list(dict.fromkeys(normalize(value) for value in values))
    for key in ("year_min", "year_max"):
        if config[key] is not None:
            finite_number(config[key], key, 1, 9999, integer=True)
    if config["year_min"] is not None and config["year_max"] is not None:
        if config["year_min"] > config["year_max"]:
            raise ValueError("year_min 不得大于 year_max")
    if config["min_sample_size"] is not None:
        finite_number(config["min_sample_size"], "min_sample_size", integer=True)
    finite_number(config["reference_year"], "reference_year", 1, 9999, integer=True)
    finite_number(config["recency_window"], "recency_window", 1, integer=True)
    finite_number(config["sample_size_cap"], "sample_size_cap", 1, integer=True)
    finite_number(config["abstract_target_length"], "abstract_target_length", 1, integer=True)
    for key in DIMENSIONS:
        finite_number(config["weights"][key], f"weights.{key}")
    total = math.fsum(config["weights"].values())
    if not math.isfinite(total) or total <= 0:
        raise ValueError("weights 总和应为正有限数值")
    config["weights"] = {key: config["weights"][key] / total for key in DIMENSIONS}
    for key, value in config["thresholds"].items():
        finite_number(value, f"thresholds.{key}", 0, 100)
    thresholds = config["thresholds"]
    if not thresholds["C"] <= thresholds["B"] <= thresholds["A"]:
        raise ValueError("阈值应满足 0 ≤ C ≤ B ≤ A ≤ 100")
    quality = {}
    for key, value in config["type_quality"].items():
        if not isinstance(key, str) or not key.strip():
            raise ValueError("type_quality 的键应为非空类型名称")
        finite_number(value, f"type_quality.{key}", 0, 100)
        quality[normalize_type(key)] = value
    config["type_quality"] = quality
    for key in ("research_question", "sample_size_unit", "data_notice"):
        if not isinstance(config[key], str):
            raise ValueError(f"{key} 应为字符串")
        config[key] = as_text(config[key])
    return config


def information_quality(record):
    count = sum(record[field] != UNKNOWN for field in FIELDS)
    abstract_length = len(record["abstract"]) if record["abstract"] != UNKNOWN else 0
    return count, abstract_length


def deduplicate(records):
    """先合并同 DOI，再合并无 DOI 冲突的同标题组。每组保留信息最全的原条目。"""
    parents = list(range(len(records)))
    dois = {index: {record["doi"]} - {UNKNOWN} for index, record in enumerate(records)}

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(first, second):
        first, second = sorted({find(first), find(second)}) if find(first) != find(second) else (find(first), find(first))
        if first != second:
            parents[second] = first
            dois[first].update(dois[second])

    by_doi = defaultdict(list)
    by_title = defaultdict(list)
    for index, record in enumerate(records):
        if record["doi"] != UNKNOWN:
            by_doi[record["doi"]].append(index)
        title = normalize_title(record["title"])
        if title:
            by_title[title].append(index)
    for indices in by_doi.values():
        for index in indices[1:]:
            union(indices[0], index)
    warnings = []
    conflict_ids = set()
    for indices in by_title.values():
        roots = {find(index) for index in indices}
        known_dois = set().union(*(dois[root] for root in roots))
        if len(known_dois) > 1:
            ids = [records[index]["record_id"] for index in indices]
            warnings.append({"record_ids": ids, "reason": "同标题存在不同 DOI，保留并待人工核实"})
            conflict_ids.update(ids)
        else:
            for index in indices[1:]:
                union(indices[0], index)
    groups = defaultdict(list)
    for index, record in enumerate(records):
        groups[find(index)].append(record)
    unique = []
    merges = []
    for group in groups.values():
        ordered = sorted(group, key=information_quality, reverse=True)
        representative = ordered[0]
        merged = deepcopy(representative)
        sources = {field: representative["record_id"] for field in FIELDS if merged[field] != UNKNOWN}
        conflicts = []
        for field in FIELDS:
            known = [item for item in ordered if item[field] != UNKNOWN]
            if merged[field] == UNKNOWN and known:
                merged[field] = known[0][field]
                sources[field] = known[0]["record_id"]
            values = list(dict.fromkeys(item[field] for item in known))
            if len(values) > 1:
                conflicts.append({"field": field, "values": values, "kept": merged[field]})
        merged["field_issues"] = list(dict.fromkeys(issue for item in group for issue in item["field_issues"]))
        merged["merged_ids"] = [item["record_id"] for item in group if item is not representative]
        merged["field_sources"] = sources
        merged["merge_conflicts"] = conflicts
        merged["deduplication_conflict"] = any(item["record_id"] in conflict_ids for item in group)
        merged["provenance"] = [
            {"record_id": item["record_id"], "source_id": item["source_id"], "input_fields": item["input_fields"]}
            for item in group
        ]
        del merged["input_fields"]
        unique.append(merged)
        if len(group) > 1:
            methods = []
            if len({item["doi"] for item in group if item["doi"] != UNKNOWN}) < sum(item["doi"] != UNKNOWN for item in group):
                methods.append("doi")
            if len({normalize_title(item["title"]) for item in group if normalize_title(item["title"])}) < sum(bool(normalize_title(item["title"])) for item in group):
                methods.append("title")
            merges.append({
                "kept_id": merged["record_id"], "merged_ids": merged["merged_ids"],
                "match_methods": methods, "field_sources": sources, "conflicts": conflicts,
            })
    return unique, merges, warnings


def contains_keyword(text, keyword):
    if text == UNKNOWN:
        return False
    keyword = normalized_text(keyword)
    pattern = re.escape(keyword)
    if re.match(r"[a-z0-9_]", keyword):
        pattern = r"(?<![a-z0-9_])" + pattern
    if re.search(r"[a-z0-9_]$", keyword):
        pattern += r"(?![a-z0-9_])"
    return re.search(pattern, normalized_text(text)) is not None


def keyword_matches(record, keywords):
    return [
        {"keyword": keyword, "fields": fields}
        for keyword in keywords
        if (fields := [field for field in ("title", "abstract", "keywords") if contains_keyword(record[field], keyword)])
    ]


def evidence_sentence(abstract, keywords):
    if abstract == UNKNOWN or not keywords:
        return UNKNOWN
    pattern = r".+?(?:[。！？]+[”’\"）)]*|[.!?]+[”’\"）)]*(?=\s|$)|$)"
    for match in re.finditer(pattern, abstract, re.S):
        sentence = match.group(0).strip()
        if any(contains_keyword(sentence, keyword) for keyword in keywords):
            return sentence
    return UNKNOWN


def evaluate_rules(record, config):
    results = []

    def add(rule, stage, status, reason):
        results.append({"rule": rule, "stage": stage, "status": status, "reason": reason})

    include = keyword_matches(record, config["include_keywords"])
    exclude = keyword_matches(record, config["exclude_keywords"])
    if config["exclude_keywords"]:
        hits = ", ".join(item["keyword"] for item in exclude)
        add("exclude_keywords", "preliminary", "excluded" if exclude else "passed",
            f"命中排除关键词 {hits}" if exclude else "排除关键词未命中")
    if config["include_keywords"]:
        if include:
            hits = "; ".join(f"{item['keyword']} ({', '.join(item['fields'])})" for item in include)
            add("include_keywords", "preliminary", "passed", f"命中纳入关键词 {hits}")
        elif record["title"] == UNKNOWN or record["abstract"] == UNKNOWN:
            add("include_keywords", "preliminary", UNKNOWN, "关键词纳入资格 unknown（标题或摘要缺失且未命中）")
        else:
            add("include_keywords", "preliminary", "excluded", "完整标题摘要未命中任何纳入关键词")
    else:
        add("include_keywords", "preliminary", "not_configured", "未配置纳入关键词，相关度计 0，主题资格 unknown")
    if config["year_min"] is not None or config["year_max"] is not None:
        year = record["year"]
        if year == UNKNOWN:
            add("year", "preliminary", UNKNOWN, "年份规则 unknown（缺失或无效年份）")
        else:
            too_old = config["year_min"] is not None and year < config["year_min"]
            too_new = config["year_max"] is not None and year > config["year_max"]
            add("year", "preliminary", "excluded" if too_old or too_new else "passed",
                f"年份 {year} 超出配置范围" if too_old or too_new else f"年份 {year} 满足范围")
    if config["types_include"] or config["types_exclude"]:
        kind = record["type"]
        if kind == UNKNOWN:
            add("type", "preliminary", UNKNOWN, "类型规则 unknown（类型缺失）")
        else:
            disallowed = kind in config["types_exclude"] or bool(config["types_include"] and kind not in config["types_include"])
            add("type", "preliminary", "excluded" if disallowed else "passed",
                f"类型 {kind} 触发硬排除" if disallowed else f"类型 {kind} 满足类型标准")
    if config["min_sample_size"] is not None:
        size = record["sample_size"]
        if size == UNKNOWN:
            add("min_sample_size", "detail", UNKNOWN, "样本量规则 unknown（未提供可确认的计数）")
        else:
            disallowed = size < config["min_sample_size"]
            add("min_sample_size", "detail", "excluded" if disallowed else "passed",
                f"样本量 {size} 低于下限 {config['min_sample_size']}" if disallowed else f"样本量 {size} 满足下限")
    decision = record["full_text_decision"]
    if decision == "exclude":
        add("full_text_decision", "detail", "excluded", f"已提供的人工全文复筛决定为排除，理由 {record['full_text_reason']}")
    elif decision == "include":
        add("full_text_decision", "detail", "passed", "已提供人工全文复筛纳入决定，保留其来源记录")
    else:
        add("full_text_decision", "detail", UNKNOWN, "全文复筛 unknown（未提供人工决定）")
    return results, include, exclude


def score_record(record, config, matches):
    title_units = {"title": 2.0, "abstract": 1.0, "keywords": 0.5}
    relevance = 0.0
    if config["include_keywords"]:
        units = math.fsum(max(title_units[field] for field in match["fields"]) for match in matches)
        relevance = 100 * units / (2 * len(config["include_keywords"]))
    year = record["year"]
    recency = 0 if year == UNKNOWN else 100 * max(0, min(1, (year - config["reference_year"] + config["recency_window"]) / config["recency_window"]))
    kind = record["type"]
    quality = 0 if kind == UNKNOWN else config["type_quality"].get(kind, 50)
    size = record["sample_size"]
    sample_score = 0 if size == UNKNOWN else 100 * math.log1p(min(size, config["sample_size_cap"])) / math.log1p(config["sample_size_cap"])
    abstract = record["abstract"]
    if abstract == UNKNOWN:
        completeness = 0
    else:
        length_ratio = min(1, len(abstract) / config["abstract_target_length"])
        available = sum(record[field] != UNKNOWN for field in ("title", "year", "type", "sample_size")) / 4
        completeness = 100 * (0.8 * length_ratio + 0.2 * available)
    raw = dict(zip(DIMENSIONS, (relevance, recency, quality, sample_score, completeness)))
    breakdown = {key: round(raw[key] * config["weights"][key], 6) for key in DIMENSIONS}
    breakdown["total"] = round(math.fsum(breakdown.values()), 6)
    return raw, breakdown


def collect_uncertainties(record, config):
    missing = [f"{field}: unknown（未提供或无效）" for field in FIELDS if record[field] == UNKNOWN]
    missing.extend(record["field_issues"])
    missing.append("doi_verification: unknown（输入 DOI 的真实性尚需来源核实）")
    if record["doi"] != UNKNOWN and not re.fullmatch(r"10\.\d{4,9}/\S+", record["doi"]):
        missing.append("doi_format: unknown（无法识别为基本 DOI 格式）")
    if record["type"] != UNKNOWN and record["type"] not in config["type_quality"]:
        missing.append("type_quality: unknown（未配置此类型，原始分使用中性锚点 50）")
    if record["merge_conflicts"]:
        fields = ", ".join(item["field"] for item in record["merge_conflicts"])
        missing.append(f"merged_field_conflicts: unknown（冲突字段 {fields} 待核实）")
    if record["deduplication_conflict"]:
        missing.append("deduplication: unknown（同标题存在不同 DOI，已保留）")
    if config["sample_size_unit"] == UNKNOWN:
        missing.append("sample_size_unit: unknown（计数单位未说明）")
    if not config["include_keywords"]:
        missing.append("topic_eligibility: unknown（未配置纳入关键词）")
    missing.extend(result["reason"] for result in record["rule_results"] if result["status"] == UNKNOWN)
    return list(dict.fromkeys(missing))


def assign_grade(score, thresholds):
    for grade in ("A", "B", "C"):
        if score >= thresholds[grade]:
            return grade
    return "excluded"


def screen_records(records, config, question=None, input_format=UNKNOWN):
    unique, merges, warnings = deduplicate(records)
    counts = Counter()
    exclusion_rules = Counter()
    for record in unique:
        rules, include, exclude = evaluate_rules(record, config)
        record["rule_results"] = rules
        record["keyword_matches"] = {"include": include, "exclude": exclude}
        raw, breakdown = score_record(record, config, include)
        record["score_raw"] = raw
        record["score_breakdown"] = breakdown
        record["score"] = breakdown["total"]
        record["evidence_sentence"] = evidence_sentence(record["abstract"], config["include_keywords"])
        record["evidence_source"] = "abstract" if record["evidence_sentence"] != UNKNOWN else UNKNOWN
        exclusions = [result for result in rules if result["status"] == "excluded"]
        if exclusions:
            primary = exclusions[0]
            stage = primary["stage"]
            record["grade"] = "excluded"
            record["primary_exclusion"] = primary["rule"]
            exclusion_rules[primary["rule"]] += 1
            counts[stage] += 1
        else:
            record["grade"] = assign_grade(record["score"], config["thresholds"])
            record["primary_exclusion"] = UNKNOWN
            if record["grade"] == "excluded":
                counts["ranking"] += 1
                exclusion_rules["score_threshold"] += 1
                record["primary_exclusion"] = "score_threshold"
                rules.append({"rule": "score_threshold", "stage": "ranking", "status": "excluded", "reason": f"得分 {record['score']:.6f} 低于 C 阈值 {config['thresholds']['C']}"})
        record["reasons"] = [result["reason"] for result in rules]
        if record["grade"] != "excluded":
            record["reasons"].append(f"得分 {record['score']:.6f}，按配置阈值分为 {record['grade']}")
        record["uncertainties"] = collect_uncertainties(record, config)
        if record["evidence_sentence"] == UNKNOWN:
            record["uncertainties"].append("evidence_sentence: unknown（摘要中未抽到含纳入关键词的原句）")
        record["review_status"] = "excluded" if record["grade"] == "excluded" else ("provided_include" if record["full_text_decision"] == "include" else UNKNOWN)
    grade_order = {"A": 0, "B": 1, "C": 2, "excluded": 3}
    unique.sort(key=lambda item: (grade_order[item["grade"]], -item["score"], normalize_title(item["title"]), item["record_id"]))
    rank = 0
    for record in unique:
        if record["grade"] != "excluded":
            rank += 1
            record["rank"] = rank
        else:
            record["rank"] = UNKNOWN
    grade_counts = {grade: sum(item["grade"] == grade for item in unique) for grade in grade_order}
    remaining = len(unique) - counts["preliminary"]
    detailed = remaining - counts["detail"]
    candidates = detailed - counts["ranking"]
    confirmed = sum(item["grade"] != "excluded" and item["full_text_decision"] == "include" for item in unique)
    steps = [
        {"step": 1, "name": "标准结构化与识别", "input_count": len(records), "removed_count": 0, "output_count": len(records)},
        {"step": 2, "name": "去重", "input_count": len(records), "removed_count": len(records) - len(unique), "output_count": len(unique)},
        {"step": 3, "name": "标题摘要初筛", "input_count": len(unique), "removed_count": counts["preliminary"], "output_count": remaining},
        {"step": 4, "name": "全文决定接收与细节复筛", "input_count": remaining, "removed_count": counts["detail"], "output_count": detailed},
        {"step": 5, "name": "评分排序", "input_count": detailed, "removed_count": counts["ranking"], "output_count": candidates, "scored_count": len(unique)},
        {"step": 6, "name": "审计与候选纳入清单", "input_count": candidates, "removed_count": 0, "output_count": candidates,
         "full_text_confirmed_count": confirmed, "full_text_pending_count": candidates - confirmed,
         "conservation_passed": len(records) == len(records) - len(unique) + grade_counts["excluded"] + candidates},
    ]
    return {
        "meta": {
            "schema_version": "1.0", "tool_version": VERSION,
            "research_question": as_text(question) if question is not None else config["research_question"],
            "input_format": input_format, "input_count": len(records),
            "duplicates_removed": len(records) - len(unique), "deduplicated_count": len(unique),
            "excluded_count": grade_counts["excluded"], "candidate_count": candidates,
            "grade_counts": grade_counts, "full_text_confirmed_count": confirmed,
            "full_text_pending_count": candidates - confirmed,
            "duplicate_merges": merges, "deduplication_warnings": warnings,
            "exclusion_reason_counts": dict(sorted(exclusion_rules.items())),
            "data_notice": config["data_notice"], "effective_config": deepcopy(config), "steps": steps,
        },
        "records": unique,
    }


def markdown_cell(value):
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;").replace("\r", "").replace("\n", "<br>")


def render_markdown(report):
    meta = report["meta"]
    lines = [
        "# 文献筛选与分级排名", "",
        f"研究问题为 {markdown_cell(meta['research_question'])}", "",
        f"数据说明为 {markdown_cell(meta['data_notice'])}", "",
        "A/B/C 表示阅读优先级。全文复筛状态随各篇记录提供，unknown 表示待核实。", "",
        f"输入 {meta['input_count']} 条，去重移除 {meta['duplicates_removed']} 条，排除 {meta['excluded_count']} 条，候选 {meta['candidate_count']} 条。", "",
        f"已提供全文纳入决定 {meta['full_text_confirmed_count']} 条，候选中全文待复核 {meta['full_text_pending_count']} 条。", "",
        "| 排名 | 级别 | 记录 ID | 标题 | 年份 | 类型 | DOI | 总分 | 全文复筛状态 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in report["records"]:
        values = [item["rank"], item["grade"], item["record_id"], item["title"], item["year"], item["type"], item["doi"], f"{item['score']:.6f}", item["review_status"]]
        lines.append("| " + " | ".join(markdown_cell(value) for value in values) + " |")
    lines.extend(["", "## 每篇理由、原文证据与不确定项", ""])
    for item in report["records"]:
        lines.extend([f"### {item['record_id']} {markdown_cell(item['title'])}", "",
                      f"分级为 {item['grade']}，总分为 {item['score']:.6f}。", ""])
        lines.extend(f"- {markdown_cell(reason)}" for reason in item["reasons"])
        lines.extend(["", f"摘要证据句为 {markdown_cell(item['evidence_sentence'])}", "",
                      f"证据来源为 {item['evidence_source']}。", "", "分项加权贡献如下。", "",
                      "| 分项 | 原始分 | 加权贡献 |", "| --- | --- | --- |"])
        for key in DIMENSIONS:
            lines.append(f"| {key} | {item['score_raw'][key]:.6f} | {item['score_breakdown'][key]:.6f} |")
        lines.extend([f"| total | — | {item['score']:.6f} |", "", "不确定项如下。", ""])
        lines.extend(f"- {markdown_cell(value)}" for value in item["uncertainties"])
        if item["merged_ids"]:
            lines.extend(["", f"合并条目为 {', '.join(item['merged_ids'])}，保留条目为 {item['record_id']}。", ""])
            for conflict in item["merge_conflicts"]:
                lines.append(f"- 字段 {conflict['field']} 存在冲突，保留 {markdown_cell(conflict['kept'])}，候选值为 {markdown_cell(json.dumps(conflict['values'], ensure_ascii=False))}")
        lines.append("")
    lines.extend(["## 审计轨迹", "", "| 步骤 | 输入 | 本步移除 | 输出 |", "| --- | --- | --- | --- |"])
    for step in meta["steps"]:
        lines.append(f"| {step['step']} {step['name']} | {step['input_count']} | {step['removed_count']} | {step['output_count']} |")
    lines.extend(["", "合并记录如下。", ""])
    if not meta["duplicate_merges"]:
        lines.append("无合并条目。")
    for merge in meta["duplicate_merges"]:
        lines.append(f"- 保留 {merge['kept_id']}，合并 {', '.join(merge['merged_ids'])}，匹配依据为 {', '.join(merge['match_methods'])}")
    if meta["deduplication_warnings"]:
        lines.extend(["", "去重待核实项如下。", ""])
        for warning in meta["deduplication_warnings"]:
            lines.append(f"- {', '.join(warning['record_ids'])} {warning['reason']}")
    lines.extend(["", "有效配置如下，可据此复跑。", "", "```json", json.dumps(meta["effective_config"], ensure_ascii=False, indent=2, allow_nan=False), "```", ""])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线文献初筛、去重与可审计优先级排名")
    parser.add_argument("--input", required=True, help="CSV/JSON/BibTeX 文献列表")
    parser.add_argument("--config", help="规则与权重 JSON")
    parser.add_argument("--question", help="研究问题，覆盖 config 中的 research_question")
    parser.add_argument("--format", choices=("md", "json", "both"), default="md")
    parser.add_argument("--output-prefix", help="输出前缀，both 默认使用 screening-results")
    args = parser.parse_args(argv)
    try:
        overrides = json.loads(Path(args.config).read_text(encoding="utf-8-sig")) if args.config else None
        config = build_config(overrides)
        records = load_records(args.input)
        report = screen_records(records, config, args.question, Path(args.input).suffix.casefold())
        outputs = {}
        if args.format in {"md", "both"}:
            outputs["md"] = render_markdown(report)
        if args.format in {"json", "both"}:
            outputs["json"] = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output_prefix or args.format == "both":
            prefix = Path(args.output_prefix or "screening-results")
            paths = [Path(str(prefix) + "." + extension) for extension in outputs]
            protected = {Path(args.input).resolve()}
            if args.config:
                protected.add(Path(args.config).resolve())
            if any(path.resolve() in protected for path in paths):
                raise ValueError("输出路径与输入或配置重合，请改用其他 output-prefix")
            prefix.parent.mkdir(parents=True, exist_ok=True)
            for extension, content in outputs.items():
                path = Path(str(prefix) + "." + extension)
                path.write_text(content, encoding="utf-8")
                print(f"已写入 {path}", file=sys.stderr)
        else:
            sys.stdout.write(outputs[args.format])
    except (OSError, ValueError, csv.Error, OverflowError) as error:
        parser.exit(2, f"错误 {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
