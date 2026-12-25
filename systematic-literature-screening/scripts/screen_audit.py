#!/usr/bin/env python3
"""Deterministic title/abstract screening audit for a supplied literature snapshot."""

import argparse
import json
import re
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

DECISIONS = {"include", "exclude", "maybe"}
CONFLICT_TYPES = {
    frozenset(("include", "exclude")): "include_vs_exclude",
    frozenset(("include", "maybe")): "include_vs_maybe",
    frozenset(("exclude", "maybe")): "exclude_vs_maybe",
}


def normalize_doi(value):
    """Normalize a DOI for exact duplicate matching."""
    if value is None:
        return ""
    text = str(value).strip().lower()
    text = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", text)
    return re.sub(r"\s+", "", text)


def normalize_title(value):
    """Normalize a title by lowercasing, removing punctuation, and folding spaces."""
    if value is None:
        return ""
    text = str(value).lower()
    text = "".join(character if character.isalnum() or character.isspace() else " " for character in text)
    return re.sub(r"\s+", " ", text, flags=re.UNICODE).strip()


def _record_completeness(record):
    """Prefer abstract/DOI-bearing records, then the record with more fields."""
    has_abstract = bool(isinstance(record.get("abstract"), str) and record["abstract"].strip())
    has_doi = bool(normalize_doi(record.get("doi")))
    populated = sum(bool(record.get(field)) for field in (
        "title", "abstract", "doi", "year", "language", "source", "version_type",
    ))
    return (int(has_abstract) + int(has_doi), int(has_abstract), int(has_doi), populated)


def _new_group(index, record):
    return {
        "members": [index],
        "representative_index": index,
        "match_bases": set(),
        "member_bases": {},
        "doi_keys": {normalize_doi(record.get("doi"))} - {""},
        "active": True,
    }


def _add_to_group(group, index, record, match_basis):
    group["members"].append(index)
    group["member_bases"][index] = match_basis
    doi_key = normalize_doi(record.get("doi"))
    if doi_key:
        group["doi_keys"].add(doi_key)
    if match_basis:
        group["match_bases"].add(match_basis)


def _merge_group_into(target, source, records, key_to_group):
    for index in source["members"]:
        target["members"].append(index)
        target["member_bases"][index] = source["member_bases"].get(index)
    target["match_bases"].update(source["match_bases"])
    target["doi_keys"].update(source["doi_keys"])
    target_record = records[target["representative_index"]]
    source_record = records[source["representative_index"]]
    if _record_completeness(source_record) > _record_completeness(target_record):
        target["representative_index"] = source["representative_index"]
    for key, group_index in list(key_to_group.items()):
        if group_index is source:
            key_to_group[key] = target


def deduplicate_records(records):
    """Deduplicate by DOI first and title second, preserving every input index."""
    groups = []
    key_to_group = {}
    for index, original in enumerate(records):
        record = deepcopy(original)
        doi_key = normalize_doi(record.get("doi"))
        title_key = normalize_title(record.get("title"))
        candidates = []
        if doi_key and ("doi", doi_key) in key_to_group:
            candidates.append((key_to_group[("doi", doi_key)], "doi_match"))
        if title_key and ("title", title_key) in key_to_group:
            candidates.append((key_to_group[("title", title_key)], "title_match"))
        unique_candidates = []
        for group, basis in candidates:
            if group not in (item[0] for item in unique_candidates):
                unique_candidates.append((group, basis))
        if not unique_candidates:
            group = _new_group(index, record)
            groups.append(group)
        else:
            group, match_basis = unique_candidates[0]
            for other, _ in unique_candidates[1:]:
                if other is not group:
                    _merge_group_into(group, other, records, key_to_group)
                    other["active"] = False
            _add_to_group(group, index, record, match_basis)
        if doi_key:
            key_to_group[("doi", doi_key)] = group
        if title_key:
            key_to_group[("title", title_key)] = group

    output_records = []
    dedup_groups = []
    active_groups = [group for group in groups if group["active"]]
    for group_index, group in enumerate(active_groups):
        representative_index = group["representative_index"]
        representative = deepcopy(records[representative_index])
        member_records = [records[index] for index in group["members"]]
        variants = sorted({
            str(item.get("version_type"))
            for item in member_records
            if item.get("version_type") not in (None, "")
        })
        warning = None
        if len(group["doi_keys"]) > 1:
            warning = (
                "doi_conflict: same normalized title has different DOI values; "
                "title-match deduplication applied"
            )
        representative["version_variants"] = variants
        representative["merge_basis"] = sorted(group["match_bases"])
        if warning:
            representative["warning"] = warning
        representative["_dedup_rep_index"] = representative_index
        representative["_dedup_member_indices"] = list(group["members"])
        representative["_dedup_match_bases"] = sorted(group["match_bases"])
        output_records.append(representative)
        duplicate_indices = [index for index in group["members"] if index != representative_index]
        dedup_groups.append({
            "group_id": f"dedup-{group_index + 1}",
            "representative_id": records[representative_index].get("id", "unknown"),
            "member_ids": [records[index].get("id", "unknown") for index in group["members"]],
            "match_basis": sorted(group["match_bases"]),
            "duplicate_ids": [records[index].get("id", "unknown") for index in duplicate_indices],
            "version_variants": variants,
            "warning": warning,
        })
    return output_records, dedup_groups


def _criterion_match(criterion, text):
    any_terms = [str(item).lower() for item in criterion.get("keywords_any", []) if str(item)]
    all_terms = [str(item).lower() for item in criterion.get("keywords_all", []) if str(item)]
    any_match = bool(any_terms) and any(term in text for term in any_terms)
    all_match = bool(all_terms) and all(term in text for term in all_terms)
    return any_match or all_match, any_match, all_match


def _matching_terms(criterion, text):
    terms = [str(item).lower() for item in (
        criterion.get("keywords_any", []) + criterion.get("keywords_all", [])
    )]
    return list(dict.fromkeys(term for term in terms if term and term in text))


def _evidence_sentence(abstract, terms):
    if not abstract or not terms:
        return "unknown"
    sentences = re.split(r"(?<=[.!?])\s+", abstract.strip())
    for sentence in sentences:
        if any(term in sentence.lower() for term in terms):
            return sentence
    return "unknown"


def _parse_year(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def classify_record(record, protocol, include_criteria, exclude_criteria):
    title = record.get("title") if isinstance(record.get("title"), str) else ""
    abstract = record.get("abstract") if isinstance(record.get("abstract"), str) else ""
    text = f"{title} {abstract}".lower()
    uncertainties = []
    reason_codes = []
    matched_terms = []

    year = _parse_year(record.get("year"))
    date_from = _parse_year(protocol.get("date_from"))
    date_to = _parse_year(protocol.get("date_to"))
    if year is None:
        uncertainties.append(
            "year_missing" if record.get("year") in (None, "") else "year_unknown"
        )
    elif (date_from is not None and year < date_from) or (date_to is not None and year > date_to):
        reason_codes.append("EXC-DATE")

    languages = protocol.get("languages", [])
    language = record.get("language")
    if not language:
        uncertainties.append("language_missing")
    elif languages and str(language).lower() not in {str(item).lower() for item in languages}:
        reason_codes.append("EXC-LANG")
    if not abstract:
        uncertainties.append("abstract_missing")
    if not normalize_doi(record.get("doi")):
        uncertainties.append("doi_missing")
    for field in ("title", "source", "version_type"):
        if not record.get(field):
            uncertainties.append(f"{field}_missing")

    if reason_codes:
        decision = "exclude"
    else:
        matched_exclude = []
        for criterion in exclude_criteria:
            matched, _, _ = _criterion_match(criterion, text)
            if matched:
                matched_exclude.append(criterion)
        if matched_exclude:
            decision = "exclude"
            for criterion in matched_exclude:
                reason_codes.append(str(criterion.get("code", "unknown")))
                matched_terms.extend(_matching_terms(criterion, text))
        else:
            missing = []
            matched_include = []
            for criterion in include_criteria:
                matched, _, _ = _criterion_match(criterion, text)
                if matched:
                    matched_include.append(criterion)
                    matched_terms.extend(_matching_terms(criterion, text))
                else:
                    missing.append(criterion)
            if not missing:
                decision = "include"
                reason_codes.extend(str(item.get("code", "unknown")) for item in matched_include)
            elif not abstract:
                decision = "manual_review"
                reason_codes.append("NEED-ABSTRACT")
            else:
                decision = "exclude"
                reason_codes.extend(f"MISS-{item.get('code', 'unknown')}" for item in missing)

    return (
        decision,
        reason_codes or ["unknown"],
        _evidence_sentence(abstract, matched_terms),
        sorted(set(uncertainties)),
    )


def _normalise_reviewer(value):
    return value if value in DECISIONS else None


def compute_agreement(records):
    pairs = []
    for record in records:
        first = _normalise_reviewer(record.get("reviewer_a"))
        second = _normalise_reviewer(record.get("reviewer_b"))
        if first is not None and second is not None:
            pairs.append((first, second))
    n = len(pairs)
    if n == 0:
        return {
            "n": 0,
            "agreement_rate": None,
            "kappa": None,
            "note": "No record had two valid reviewer judgments; agreement metrics are null.",
        }
    agreements = sum(first == second for first, second in pairs)
    observed = agreements / n
    first_counts = Counter(first for first, _ in pairs)
    second_counts = Counter(second for _, second in pairs)
    expected = sum(
        (first_counts[label] / n) * (second_counts[label] / n)
        for label in DECISIONS
    )
    denominator = 1 - expected
    if denominator == 0:
        return {
            "n": n,
            "agreement_rate": observed,
            "kappa": None,
            "note": "Cohen's kappa is null because the expected-agreement denominator is zero.",
        }
    return {"n": n, "agreement_rate": observed, "kappa": (observed - expected) / denominator}


def _conflict_for_record(record):
    first = _normalise_reviewer(record.get("reviewer_a"))
    second = _normalise_reviewer(record.get("reviewer_b"))
    if first is None or second is None or first == second:
        return None
    arbitration = _normalise_reviewer(record.get("arbitration"))
    return {
        "record_id": record.get("id", "unknown"),
        "reviewer_a": first,
        "reviewer_b": second,
        "conflict_type": CONFLICT_TYPES.get(frozenset((first, second)), "unknown"),
        "arbitration": arbitration,
        "status": "resolved" if arbitration else "pending_arbitration",
    }


def _validate_input(data):
    if not isinstance(data, dict):
        raise ValueError("input JSON must be an object")
    if not isinstance(data.get("protocol"), dict):
        raise ValueError("protocol must be an object")
    for key in ("include_criteria", "exclude_criteria", "records"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"{key} must be a list")
    protocol = data["protocol"]
    if "languages" in protocol and not isinstance(protocol["languages"], list):
        raise ValueError("protocol.languages must be a list")
    for index, record in enumerate(data["records"]):
        if not isinstance(record, dict):
            raise ValueError(f"records[{index}] must be an object")
        if not record.get("id"):
            raise ValueError(f"records[{index}] is missing id")
        for field in ("reviewer_a", "reviewer_b"):
            if field in record and record[field] is not None and record[field] not in DECISIONS:
                raise ValueError(f"records[{index}].{field} must be include, exclude, maybe, or null")
        if "arbitration" in record and record["arbitration"] not in (None, "include", "exclude"):
            raise ValueError(f"records[{index}].arbitration must be include, exclude, or null")
    for name in ("include_criteria", "exclude_criteria"):
        for index, criterion in enumerate(data[name]):
            if not isinstance(criterion, dict) or not criterion.get("code"):
                raise ValueError(f"{name}[{index}] must be an object with code")
            for field in ("keywords_any", "keywords_all"):
                if field in criterion and not isinstance(criterion[field], list):
                    raise ValueError(f"{name}[{index}].{field} must be a list")


def _screened_output(record, classification, conflict, duplicate_of=None, merge_basis=None):
    decision, reason_codes, evidence, uncertainties = classification
    output = {
        key: deepcopy(value)
        for key, value in record.items()
        if not key.startswith("_")
    }
    output.update({
        "id": record.get("id", "unknown"),
        "decision": decision,
        "final_decision": decision,
        "reason_codes": reason_codes,
        "evidence_sentence": evidence,
        "duplicate_of": duplicate_of,
        "reviewer_a": record.get("reviewer_a", "unknown"),
        "reviewer_b": record.get("reviewer_b", "unknown"),
        "arbitration": record.get("arbitration") if "arbitration" in record else "unknown",
        "conflict": conflict,
        "uncertainties": uncertainties,
        "screened": True,
    })
    if merge_basis is not None:
        output["merge_basis"] = merge_basis
    return output


def audit_snapshot(data):
    _validate_input(data)
    protocol = deepcopy(data["protocol"])
    input_records = data["records"]
    deduped, dedup_groups = deduplicate_records(input_records)
    representative_outputs = {}
    group_by_member_index = {}
    for representative, group in zip(deduped, dedup_groups):
        for member_index in representative["_dedup_member_indices"]:
            group_by_member_index[member_index] = (representative, group)
    conflicts = []
    for record in deduped:
        classification = classify_record(
            record,
            protocol,
            data["include_criteria"],
            data["exclude_criteria"],
        )
        conflict = _conflict_for_record(record)
        arbitration = _normalise_reviewer(record.get("arbitration"))
        final_decision = arbitration or classification[0]
        if conflict:
            conflicts.append(conflict)
            if not arbitration:
                final_decision = "pending_arbitration"
        output = _screened_output(record, classification, conflict)
        output["final_decision"] = final_decision
        if conflict and not arbitration:
            output["uncertainties"].append("pending_arbitration")
        output["uncertainties"] = sorted(set(output["uncertainties"]))
        representative_outputs[record["_dedup_rep_index"]] = output

    output_records = []
    for index, input_record in enumerate(input_records):
        if index in representative_outputs:
            output_records.append(representative_outputs[index])
            continue
        representative, group = group_by_member_index[index]
        representative_id = group["representative_id"]
        duplicate_output = {
            key: deepcopy(value)
            for key, value in input_record.items()
            if not key.startswith("_")
        }
        duplicate_output.update({
            "id": input_record.get("id", "unknown"),
            "decision": "duplicate",
            "final_decision": "duplicate",
            "reason_codes": ["DUPLICATE"],
            "evidence_sentence": "unknown",
            "duplicate_of": representative_id,
            "reviewer_a": input_record.get("reviewer_a", "unknown"),
            "reviewer_b": input_record.get("reviewer_b", "unknown"),
            "arbitration": input_record.get("arbitration") if "arbitration" in input_record else "unknown",
            "conflict": None,
            "uncertainties": ["duplicate_record_not_screened_independently"],
            "screened": False,
            "merge_basis": group["match_basis"],
            "version_variants": group["version_variants"],
        })
        for field in ("title", "abstract", "year", "language", "source", "version_type"):
            if not input_record.get(field):
                duplicate_output["uncertainties"].append(f"{field}_missing")
        if not normalize_doi(input_record.get("doi")):
            duplicate_output["uncertainties"].append("doi_missing")
        duplicate_output["uncertainties"] = sorted(set(duplicate_output["uncertainties"]))
        if group["warning"]:
            duplicate_output["warning"] = group["warning"]
        output_records.append(duplicate_output)

    screened_records = list(representative_outputs.values())
    included = sum(item["final_decision"] == "include" for item in screened_records)
    excluded = sum(item["final_decision"] == "exclude" for item in screened_records)
    pending = sum(item["final_decision"] == "pending_arbitration" for item in screened_records)
    manual = sum(item["final_decision"] == "manual_review" for item in screened_records) + pending
    duplicates_removed = len(input_records) - len(deduped)
    audit = {
        "input_count": len(input_records),
        "duplicates_removed": duplicates_removed,
        "after_dedup": len(deduped),
        "included": included,
        "excluded": excluded,
        "manual_review": manual,
        "conflicts": len(conflicts),
        "pending_arbitration": pending,
        "closure_check": (
            len(input_records) == duplicates_removed + len(deduped)
            and len(deduped) == included + excluded + manual
        ),
        "closure_note": (
            "manual_review includes pending_arbitration under final_decision accounting; "
            "duplicate rows are displayed but not counted after_dedup."
        ),
    }
    global_uncertainty = []
    missing_doi = sum(not normalize_doi(item.get("doi")) for item in input_records)
    missing_abstract = sum(
        not isinstance(item.get("abstract"), str) or not item.get("abstract", "").strip()
        for item in input_records
    )
    if missing_doi:
        global_uncertainty.append(f"{missing_doi} input record(s) lack DOI")
    if missing_abstract:
        global_uncertainty.append(f"{missing_abstract} input record(s) lack abstract")
    if pending:
        global_uncertainty.append(f"{pending} conflict(s) await arbitration")
    return {
        "protocol": protocol,
        "records": output_records,
        "dedup_groups": dedup_groups,
        "conflicts": conflicts,
        "agreement": compute_agreement(deduped),
        "audit": audit,
        "uncertainty": global_uncertainty,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Audit title/abstract screening from a JSON snapshot")
    parser.add_argument("--input", required=True, help="input JSON file")
    parser.add_argument("--output", help="output JSON file; defaults to stdout")
    args = parser.parse_args(argv)
    try:
        with Path(args.input).open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        result = audit_snapshot(data)
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            Path(args.output).write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as error:
        print(f"screen_audit: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
