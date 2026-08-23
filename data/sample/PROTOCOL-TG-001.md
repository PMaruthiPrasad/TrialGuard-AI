# SYNTHETIC DEMO DATA — NOT FOR CLINICAL USE

**This document is entirely fictional.** It was written to demonstrate a software
system and contains no real study, no real site, no real investigator and no patient
information of any kind. It must never be used for any clinical purpose.

---

# CLINICAL STUDY PROTOCOL TG-001

**Protocol Title:** A Fictional Randomised Study of Investigational Compound TG-X in
Adults with Type 2 Diabetes Mellitus

**Protocol Number:** TG-001
**Version:** 3.0
**Effective Date:** 2025-11-04
**Sponsor:** TrialGuard Demo Sponsor (fictional)

## 1. SYNOPSIS

This is a synthetic protocol used to exercise a document change-impact analysis tool.
The study described is a randomised, double-blind, placebo-controlled parallel-group
study evaluating investigational compound TG-X over a 24-week treatment period.

Planned enrolment is 240 participants randomised 1:1 to TG-X or placebo across
approximately 20 fictional sites.

## 2. STUDY OBJECTIVES

### 2.1 Primary Objective

To evaluate the effect of TG-X versus placebo on glycaemic control, measured as
change from baseline in HbA1c at Week 24.

### 2.2 Secondary Objectives

- To evaluate the effect of TG-X on fasting plasma glucose at Weeks 12 and 24.
- To evaluate the proportion of participants achieving HbA1c below 7.0% at Week 24.
- To characterise the safety and tolerability profile of TG-X over 24 weeks.

## 3. STUDY DESIGN

The study consists of a 2-week screening period, a 24-week double-blind treatment
period, and a 4-week safety follow-up period. Participants attend study visits at
Screening, Baseline (Day 1), Week 4, Week 12, Week 18, Week 24, and Week 28.

Randomisation is stratified by baseline HbA1c category and by age stratum
(18–49 years, 50–65 years). The age stratification is defined against the eligible
age range specified in Section 4.1 and must be revised whenever that range changes.

## 4. PARTICIPANT ELIGIBILITY

### 4.1 Inclusion Criteria

A participant is eligible for inclusion only if all of the following apply:

1. **Age 18 to 65 years, inclusive, at the time of signing informed consent.**
2. Documented diagnosis of Type 2 Diabetes Mellitus for at least 6 months prior to
   screening.
3. HbA1c between 7.0% and 10.5% inclusive at screening.
4. Body mass index between 25.0 and 40.0 kg/m² inclusive at screening.
5. On a stable dose of metformin for at least 12 weeks prior to screening.
6. Able to provide written informed consent and willing to comply with all study
   procedures and visit schedule.
7. Estimated glomerular filtration rate of at least 60 mL/min/1.73 m² at screening.

### 4.2 Exclusion Criteria

A participant is excluded if any of the following apply:

1. Diagnosis of Type 1 Diabetes Mellitus or secondary diabetes.
2. History of severe hypoglycaemia requiring assistance within 6 months of screening.
3. Myocardial infarction, stroke, or hospitalisation for heart failure within
   6 months of screening.
4. Estimated glomerular filtration rate below 60 mL/min/1.73 m² at screening.
5. Alanine aminotransferase or aspartate aminotransferase greater than three times
   the upper limit of normal at screening.
6. Any malignancy within 5 years of screening, other than treated basal cell
   carcinoma.
7. Participation in another interventional study within 30 days of screening.
8. Pregnancy, breastfeeding, or intention to become pregnant during the study.

### 4.3 Screening and Eligibility Confirmation

Eligibility is confirmed by the investigator at the Screening visit. The site
completes the Eligibility Confirmation worksheet, which lists each inclusion and
exclusion criterion with a pass/fail determination and requires the participant's
recorded age to be checked against the age range in Section 4.1.

The Interactive Response Technology system independently enforces the age range at
randomisation and will reject an attempted randomisation for a participant whose
recorded date of birth falls outside the configured range. Both the worksheet and
the IRT configuration must be updated together with any change to Section 4.1.

## 5. STUDY PROCEDURES

### 5.1 Schedule of Assessments

| Assessment | Screening | Day 1 | Wk 4 | Wk 12 | Wk 18 | Wk 24 | Wk 28 |
|---|---|---|---|---|---|---|---|
| Informed consent | X | | | | | | |
| Eligibility review | X | X | | | | | |
| Demographics incl. age | X | | | | | | |
| Vital signs | X | X | X | X | X | X | X |
| HbA1c | X | X | | X | | X | |
| Fasting plasma glucose | X | X | X | X | X | X | |
| Renal function panel | X | | | X | | X | X |
| Hepatic function panel | X | | | X | | X | X |
| ECG | X | | | | | X | |
| Adverse event review | | X | X | X | X | X | X |
| Study drug dispensing | | X | X | X | X | | |

### 5.2 Age-Dependent Assessments

Participants aged 60 years or older at baseline undergo an additional renal function
panel at Week 18. This additional assessment is triggered by the age recorded at
Baseline and is configured as a conditional visit requirement in the electronic data
capture system. Any change to the eligible age range must be reviewed against this
conditional requirement, since a wider upper age limit increases the number of
participants meeting the trigger.

### 5.3 Safety Monitoring

Adverse events are collected from the time of informed consent until the end of the
safety follow-up period. Serious adverse events are reported to the sponsor within
24 hours of site awareness.

The Data Monitoring Committee reviews unblinded safety data every 12 weeks. The DMC
charter specifies review of safety outcomes by age stratum, using the strata defined
in Section 3.

## 6. ENDPOINTS

### 6.1 Primary Endpoint

Change from baseline in HbA1c (%) at Week 24.

### 6.2 Secondary Endpoints

- Change from baseline in fasting plasma glucose at Weeks 12 and 24.
- Proportion of participants with HbA1c below 7.0% at Week 24.
- Incidence of treatment-emergent adverse events through Week 28.

### 6.3 Exploratory Endpoints

- Change from baseline in body weight at Week 24.
- Change from baseline in estimated glomerular filtration rate at Week 24.

## 7. DATA COLLECTION

Data are recorded on electronic case report forms in a validated electronic data
capture system. The Demographics form captures date of birth and derives age at
consent. An edit check fires when the derived age falls outside the range specified
in Section 4.1, blocking form submission until resolved.

Source documentation must support every value entered on the eCRF. Data are reviewed
by the study monitor against source at each monitoring visit.

## 8. STATISTICAL CONSIDERATIONS

### 8.1 Sample Size

A sample size of 240 participants (120 per arm) provides 90% power to detect a
difference of 0.5% in change from baseline HbA1c at Week 24, assuming a common
standard deviation of 1.2% and a two-sided significance level of 0.05, allowing for
15% attrition.

### 8.2 Analysis Populations

- **Full Analysis Set:** all randomised participants, analysed as randomised.
- **Per-Protocol Set:** all participants in the Full Analysis Set without a major
  protocol deviation.
- **Safety Set:** all participants who received at least one dose of study drug.

### 8.3 Primary Analysis

The primary endpoint is analysed using a mixed model for repeated measures with
treatment, visit, treatment-by-visit interaction, baseline HbA1c and age stratum as
fixed effects. The age stratum term uses the strata defined in Section 3, which are
derived from the eligible age range in Section 4.1.

### 8.4 Subgroup Analyses

Pre-specified subgroup analyses are performed by age stratum, sex, and baseline HbA1c
category. Subgroup definitions are fixed in the Statistical Analysis Plan and must be
re-checked whenever eligibility criteria change.

## 9. PROTOCOL AMENDMENTS

Any change to this protocol requires a formal amendment. Substantial amendments
require approval by the Institutional Review Board or Independent Ethics Committee
and, where applicable, the relevant regulatory authority, before implementation.

Changes to eligibility criteria are considered substantial amendments. Following
approval, the sponsor updates the Informed Consent Form, the Eligibility Confirmation
worksheet, the IRT configuration, the eCRF edit checks and the site training
materials, and records the revision in the protocol revision history.

## 10. DOCUMENT REVISION HISTORY

| Version | Date | Summary of Change |
|---|---|---|
| 1.0 | 2024-06-12 | Original synthetic version |
| 2.0 | 2025-02-20 | Added Week 18 visit; clarified renal monitoring |
| 3.0 | 2025-11-04 | Added age-stratified randomisation; updated DMC review cadence |
