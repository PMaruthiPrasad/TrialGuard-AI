"""The deterministic control layer.

These are the tests that matter most: they pin down the behaviour that stops a
model presenting an unsupported claim as a confirmed fact.
"""

from __future__ import annotations

import pytest

from app.schemas.enums import Classification, ValidationStatus
from app.validation.deterministic import (
    calculate_grounding_score,
    check_citation_completeness,
    check_document_reference,
    check_evidence_exists,
    check_required_fields,
    check_supported_confidence,
    run_deterministic_check,
    validate_findings,
)

INDEX = {"c1": {"text": "..."}, "c2": {"text": "..."}, "c3": {"text": "..."}}


def finding(**overrides):
    base = {
        "finding_id": "f1",
        "source_agent": "impact_analyst",
        "category": "eligibility",
        "finding": "The criterion must be revised.",
        "classification": "CONFIRMED",
        "evidence_chunk_ids": ["c1"],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------- unit checks
def test_required_fields_check():
    assert check_required_fields(finding()).passed is True
    result = check_required_fields(finding(category="", finding=""))
    assert result.passed is False
    assert "category" in result.detail and "finding" in result.detail


def test_evidence_exists_check():
    assert check_evidence_exists(finding()).passed is True
    assert check_evidence_exists(finding(evidence_chunk_ids=[])).passed is False


def test_document_reference_check():
    assert check_document_reference("c1", INDEX).passed is True
    missing = check_document_reference("ghost", INDEX)
    assert missing.passed is False
    assert "does not exist" in missing.detail


def test_supported_confidence_requires_full_backing():
    assert check_supported_confidence(finding(), ["c1"], []).passed is True
    # A CONFIRMED claim with an unresolvable citation is not supported.
    assert check_supported_confidence(finding(), ["c1"], ["ghost"]).passed is False
    assert check_supported_confidence(finding(), [], ["ghost"]).passed is False
    # Non-confirmed classifications make no such assertion.
    assert check_supported_confidence(finding(classification="INFERRED"), [], []).passed is True


def test_run_deterministic_check_covers_every_citation():
    checks = run_deterministic_check(finding(evidence_chunk_ids=["c1", "ghost"]), INDEX)
    names = [c.check for c in checks]
    assert names.count("document_reference") == 2
    assert "required_fields" in names
    assert "supported_confidence" in names


# ----------------------------------------------------------------- arithmetic
def test_citation_coverage():
    findings = [finding(), finding(evidence_chunk_ids=[]), finding(evidence_chunk_ids=["c2"])]
    assert check_citation_completeness(findings) == pytest.approx(2 / 3, abs=1e-4)


def test_citation_coverage_of_nothing_is_zero():
    assert check_citation_completeness([]) == 0.0


def test_grounding_score_counts_supported_findings():
    statuses = [
        ValidationStatus.VALIDATED,
        ValidationStatus.PARTIALLY_VALIDATED,
        ValidationStatus.UNSUPPORTED,
        ValidationStatus.UNSUPPORTED,
    ]
    assert calculate_grounding_score(statuses) == 0.5


def test_grounding_score_of_zero_findings_is_zero_not_one():
    """An empty analysis is not perfectly grounded; it is empty."""
    assert calculate_grounding_score([]) == 0.0


def test_grounding_score_all_supported():
    assert calculate_grounding_score([ValidationStatus.VALIDATED] * 3) == 1.0


# ------------------------------------------------------------ status and rules
def test_fully_cited_finding_is_validated():
    report = validate_findings([finding(evidence_chunk_ids=["c1", "c2"])], INDEX)
    verdict = report.findings[0]
    assert verdict.status is ValidationStatus.VALIDATED
    assert verdict.final_classification is Classification.CONFIRMED
    assert verdict.downgraded is False


def test_partially_cited_confirmed_finding_is_downgraded_to_inferred():
    report = validate_findings([finding(evidence_chunk_ids=["c1", "ghost"])], INDEX)
    verdict = report.findings[0]
    assert verdict.status is ValidationStatus.PARTIALLY_VALIDATED
    assert verdict.original_classification is Classification.CONFIRMED
    assert verdict.final_classification is Classification.INFERRED
    assert verdict.downgraded is True
    assert any("Downgraded" in n for n in verdict.notes)


def test_fabricated_citation_downgrades_confirmed_to_uncertain():
    """The core control: an invented chunk id cannot survive as a confirmed fact."""
    report = validate_findings([finding(evidence_chunk_ids=["totally-made-up"])], INDEX)
    verdict = report.findings[0]
    assert verdict.status is ValidationStatus.UNSUPPORTED
    assert verdict.original_classification is Classification.CONFIRMED
    assert verdict.final_classification is Classification.UNCERTAIN
    assert verdict.downgraded is True
    assert report.unsupported_claim_count == 1


def test_uncited_finding_is_unsupported_and_uncertain():
    report = validate_findings(
        [finding(classification="INFERRED", evidence_chunk_ids=[])], INDEX
    )
    verdict = report.findings[0]
    assert verdict.status is ValidationStatus.UNSUPPORTED
    assert verdict.final_classification is Classification.UNCERTAIN
    assert any("No evidence cited" in n for n in verdict.notes)


def test_unknown_classification_defaults_to_uncertain():
    report = validate_findings([finding(classification="TOTALLY_SURE")], INDEX)
    assert report.findings[0].original_classification is Classification.UNCERTAIN


def test_report_aggregates_are_consistent():
    findings = [
        finding(finding_id="a", evidence_chunk_ids=["c1"]),
        finding(finding_id="b", evidence_chunk_ids=["c2", "ghost"]),
        finding(finding_id="c", evidence_chunk_ids=["ghost2"]),
        finding(finding_id="d", classification="INFERRED", evidence_chunk_ids=[]),
    ]
    report = validate_findings(findings, INDEX)

    assert report.total_findings == 4
    assert report.validated_finding_count == 1
    assert report.partially_validated_count == 1
    assert report.unsupported_claim_count == 2
    assert report.downgraded_count == 3
    assert report.total_citations == 4
    assert report.resolved_citations == 2
    assert report.unresolved_citations == 2
    assert report.grounding_score == 0.5
    assert report.citation_coverage == 0.75
    assert report.evidence_validation_rate == 0.5
    assert report.no_findings is False


def test_empty_report_is_explicit_about_being_empty():
    report = validate_findings([], INDEX)
    assert report.no_findings is True
    assert report.total_findings == 0
    assert report.grounding_score == 0.0
    assert report.citation_coverage == 0.0
    assert report.evidence_validation_rate == 0.0


def test_validation_is_pure_and_repeatable():
    findings = [finding(evidence_chunk_ids=["c1", "ghost"])]
    first = validate_findings(findings, INDEX)
    second = validate_findings(findings, INDEX)
    assert first.model_dump() == second.model_dump()
