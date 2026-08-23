"""Deterministic validation - the control layer.

Nothing in this module calls a language model. Every function is pure: given the
same findings and the same set of resolvable chunks it always returns the same
verdict. That is deliberate. A model is allowed to *propose* that a finding is
confirmed; only this code decides whether it may be *reported* as confirmed.

The rule that does the work:

    a finding may keep CONFIRMED only if it cites at least one chunk and every
    chunk it cites resolves to a stored chunk.

Anything else is downgraded here, in Python - not by asking the model to be careful.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from app.schemas.enums import Classification, ValidationStatus
from app.schemas.validation import CheckResult, FindingValidation, ValidationReport

REQUIRED_FINDING_FIELDS = ("category", "finding", "classification")


# --------------------------------------------------------------------- checks
def check_required_fields(
    finding: Mapping[str, Any], required: Iterable[str] = REQUIRED_FINDING_FIELDS
) -> CheckResult:
    """Every finding must carry the fields the report depends on."""
    missing = [
        field
        for field in required
        if finding.get(field) in (None, "", [])
    ]
    return CheckResult(
        check="required_fields",
        passed=not missing,
        detail="all required fields present" if not missing else f"missing: {', '.join(missing)}",
    )


def check_evidence_exists(finding: Mapping[str, Any]) -> CheckResult:
    """A finding must cite something to be checkable at all."""
    cited = finding.get("evidence_chunk_ids") or []
    return CheckResult(
        check="evidence_exists",
        passed=bool(cited),
        detail=f"{len(cited)} citation(s)" if cited else "no evidence cited",
    )


def check_document_reference(chunk_id: str, chunk_index: Mapping[str, Any]) -> CheckResult:
    """A cited chunk id must resolve to a chunk that is actually stored."""
    exists = chunk_id in chunk_index
    return CheckResult(
        check="document_reference",
        passed=exists,
        detail=f"{chunk_id} resolves to a stored chunk"
        if exists
        else f"{chunk_id} does not exist in the indexed corpus",
    )


def check_supported_confidence(
    finding: Mapping[str, Any], resolved: list[str], unresolved: list[str]
) -> CheckResult:
    """A CONFIRMED claim must be fully backed by resolvable evidence."""
    classification = str(finding.get("classification") or Classification.UNCERTAIN)
    if classification != Classification.CONFIRMED:
        return CheckResult(
            check="supported_confidence",
            passed=True,
            detail=f"classification {classification} does not assert confirmation",
        )
    passed = bool(resolved) and not unresolved
    return CheckResult(
        check="supported_confidence",
        passed=passed,
        detail="confirmed claim is fully supported"
        if passed
        else "confirmed claim cites evidence that does not resolve",
    )


def check_citation_completeness(findings: Sequence[Mapping[str, Any]]) -> float:
    """Fraction of findings that cite at least one piece of evidence."""
    if not findings:
        return 0.0
    with_citations = sum(1 for f in findings if (f.get("evidence_chunk_ids") or []))
    return round(with_citations / len(findings), 4)


def calculate_grounding_score(statuses: list[ValidationStatus]) -> float:
    """supported findings / total findings.

    Zero findings yields 0.0, not 1.0: an analysis that produced nothing is not
    perfectly grounded, it is empty.
    """
    if not statuses:
        return 0.0
    supported = sum(
        1
        for s in statuses
        if s in (ValidationStatus.VALIDATED, ValidationStatus.PARTIALLY_VALIDATED)
    )
    return round(supported / len(statuses), 4)


def run_deterministic_check(
    finding: Mapping[str, Any], chunk_index: Mapping[str, Any]
) -> list[CheckResult]:
    """Run every check against a single finding."""
    cited = [str(c) for c in (finding.get("evidence_chunk_ids") or [])]
    resolved = [c for c in cited if c in chunk_index]
    unresolved = [c for c in cited if c not in chunk_index]

    checks = [check_required_fields(finding), check_evidence_exists(finding)]
    checks.extend(check_document_reference(c, chunk_index) for c in cited)
    checks.append(check_supported_confidence(finding, resolved, unresolved))
    return checks


# ------------------------------------------------------------------ validation
def _classify_status(cited: list[str], resolved: list[str]) -> ValidationStatus:
    if not cited or not resolved:
        return ValidationStatus.UNSUPPORTED
    if len(resolved) == len(cited):
        return ValidationStatus.VALIDATED
    return ValidationStatus.PARTIALLY_VALIDATED


def _final_classification(
    original: Classification, status: ValidationStatus
) -> tuple[Classification, list[str]]:
    """Apply the downgrade rules. This is where an unsupported claim loses its status."""
    notes: list[str] = []

    if status is ValidationStatus.UNSUPPORTED:
        if original is not Classification.UNCERTAIN:
            notes.append(
                f"Downgraded from {original} to UNCERTAIN: no cited evidence resolved "
                "to a stored chunk."
            )
        return Classification.UNCERTAIN, notes

    if status is ValidationStatus.PARTIALLY_VALIDATED and original is Classification.CONFIRMED:
        notes.append(
            "Downgraded from CONFIRMED to INFERRED: some cited evidence did not resolve, "
            "so the claim is not fully supported."
        )
        return Classification.INFERRED, notes

    return original, notes


def validate_findings(
    findings: Sequence[Mapping[str, Any]], chunk_index: Mapping[str, Any]
) -> ValidationReport:
    """Validate every finding and compute the analysis-level grounding metrics.

    ``chunk_index`` maps chunk_id -> anything truthy; only membership is used, so a
    dict of chunk records or a plain set-backed mapping both work.
    """
    validations: list[FindingValidation] = []
    total_citations = 0
    resolved_citations = 0

    for position, finding in enumerate(findings):
        cited = [str(c) for c in (finding.get("evidence_chunk_ids") or [])]
        resolved = [c for c in cited if c in chunk_index]
        unresolved = [c for c in cited if c not in chunk_index]

        total_citations += len(cited)
        resolved_citations += len(resolved)

        status = _classify_status(cited, resolved)
        try:
            original = Classification(str(finding.get("classification")))
        except ValueError:
            original = Classification.UNCERTAIN

        final, notes = _final_classification(original, status)
        checks = run_deterministic_check(finding, chunk_index)

        if not cited:
            notes.append("No evidence cited; reported as uncertain.")
        for missing in unresolved:
            notes.append(f"Cited chunk {missing} does not exist in the indexed corpus.")

        validations.append(
            FindingValidation(
                finding_id=str(finding.get("finding_id") or position),
                source_agent=str(finding.get("source_agent") or "unknown"),
                finding=str(finding.get("finding") or ""),
                status=status,
                original_classification=original,
                final_classification=final,
                downgraded=final is not original,
                cited_evidence_ids=cited,
                resolved_evidence_ids=resolved,
                unresolved_evidence_ids=unresolved,
                checks=checks,
                notes=notes,
            )
        )

    statuses = [v.status for v in validations]
    report = ValidationReport(
        findings=validations,
        total_findings=len(validations),
        validated_finding_count=sum(1 for s in statuses if s is ValidationStatus.VALIDATED),
        partially_validated_count=sum(
            1 for s in statuses if s is ValidationStatus.PARTIALLY_VALIDATED
        ),
        unsupported_claim_count=sum(1 for s in statuses if s is ValidationStatus.UNSUPPORTED),
        downgraded_count=sum(1 for v in validations if v.downgraded),
        total_citations=total_citations,
        resolved_citations=resolved_citations,
        unresolved_citations=total_citations - resolved_citations,
        grounding_score=calculate_grounding_score(statuses),
        citation_coverage=check_citation_completeness(findings),
        evidence_validation_rate=(
            round(resolved_citations / total_citations, 4) if total_citations else 0.0
        ),
        no_findings=not validations,
    )
    return report
