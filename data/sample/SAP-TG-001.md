# SYNTHETIC DEMO DATA — NOT FOR CLINICAL USE

**Fictional document.** No real study, site, investigator or participant data.

---

# STATISTICAL ANALYSIS PLAN TG-001

**Protocol Number:** TG-001
**SAP Version:** 2.1
**Effective Date:** 2025-11-18

## 1. INTRODUCTION

This Statistical Analysis Plan describes the planned analyses for synthetic study
TG-001. It expands on Section 8 of Protocol TG-001 version 3.0 and takes precedence
over the protocol for analysis detail.

## 2. ANALYSIS POPULATIONS

### 2.1 Full Analysis Set

All randomised participants, analysed according to randomised treatment regardless of
treatment received.

### 2.2 Per-Protocol Set

Participants in the Full Analysis Set with no major protocol deviation. Enrolment of
a participant who did not meet an inclusion or exclusion criterion is classified as a
major protocol deviation and excludes that participant from the Per-Protocol Set.

### 2.3 Safety Set

All participants who received at least one dose of study drug, analysed by treatment
actually received.

## 3. STRATIFICATION AND COVARIATES

### 3.1 Age Strata

Randomisation is stratified by age stratum. Two strata are defined:

- Stratum A: 18 to 49 years inclusive
- Stratum B: 50 to 65 years inclusive

These strata partition exactly the eligible age range defined in Protocol Section
4.1. If the eligible age range is widened, the stratum definitions no longer cover
the eligible population and must be redefined, the randomisation schedule must be
regenerated, and the IRT stratification configuration must be updated.

### 3.2 Covariates in the Primary Model

The primary analysis model includes treatment, visit, treatment-by-visit interaction,
baseline HbA1c and age stratum as fixed effects, with participant as a random effect.

A change to the number of age strata changes the degrees of freedom of the primary
model and requires the sample size assumptions in Section 6 to be re-examined.

## 4. PRIMARY ANALYSIS

The primary endpoint, change from baseline in HbA1c at Week 24, is analysed with a
mixed model for repeated measures on the Full Analysis Set. Missing data are handled
under a missing-at-random assumption; no imputation is performed for the primary
analysis.

The treatment difference at Week 24 is presented as a least-squares mean difference
with a two-sided 95% confidence interval and associated p-value.

## 5. SUBGROUP ANALYSES

Pre-specified subgroups:

- Age stratum, as defined in Section 3.1
- Sex at birth as recorded on the Demographics form
- Baseline HbA1c category (below 8.5% versus 8.5% and above)
- Baseline body mass index category (below 30 versus 30 and above)

Subgroup analyses are descriptive. Forest plots present the treatment effect within
each subgroup with 95% confidence intervals.

Any change to eligibility criteria requires the subgroup definitions to be reviewed
for continued coverage of the enrolled population, and the shell tables in the
Table, Listing and Figure specification to be regenerated.

## 6. SAMPLE SIZE JUSTIFICATION

A total of 240 randomised participants provides 90% power to detect a treatment
difference of 0.5% in change from baseline HbA1c, assuming a common standard
deviation of 1.2%, a two-sided alpha of 0.05, and 15% attrition.

The power calculation assumes approximately balanced allocation across the two age
strata. Materially unbalanced strata reduce the precision of stratum-level estimates
and the reliability of the age subgroup analysis, though the overall power for the
primary comparison is largely unaffected.

## 7. HANDLING OF PROTOCOL DEVIATIONS

Protocol deviations are classified as major or minor before database lock and before
unblinding. Enrolment outside the eligible age range is a major deviation.

If the eligible age range is amended during the study, deviations are assessed
against the criteria in force at the time of the participant's enrolment. The
deviation review specification must record which protocol version applied to each
participant.

## 8. INTERIM ANALYSIS

No formal interim efficacy analysis is planned. The Data Monitoring Committee reviews
unblinded safety data every 12 weeks, including summaries by age stratum.

## 9. CHANGES FROM THE PROTOCOL

The SAP adds the baseline body mass index subgroup, which is not specified in the
protocol. All other analyses follow Protocol Section 8.

## 10. SAP REVISION HISTORY

| Version | Date | Summary of Change |
|---|---|---|
| 1.0 | 2024-07-01 | Original synthetic version |
| 2.0 | 2025-03-05 | Aligned with Protocol v2.0 |
| 2.1 | 2025-11-18 | Added age stratum covariate following Protocol v3.0 |
