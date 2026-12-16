# Where to read in a protocol

Cards name one or more of these sections (`section` in `parameters.yaml`). Headings
vary by sponsor; ICH M11-style numbers are given as a guide. Use the protocol's
table of contents to find the pages, and read the synopsis first: it usually
answers most Tier 1 parameters.

## title_page

Cover page and the first pages before the table of contents: protocol title,
protocol/trial ID, registry numbers (NCT, EudraCT, CTIS), sponsor name, phase,
investigational product.

Parameters: TITLE, SPONSOR, REGID, INDIC, THERAREA.

## synopsis

"Protocol summary", "Synopsis" or section 1. Title, rationale, objectives and
endpoints, design overview, population, number of subjects, treatment groups,
duration, and often a schema figure.

Parameters: most Tier 1 values; confirm against the detailed sections below.

## objectives

"Objectives and endpoints" (often section 3). Primary, secondary and exploratory
objectives.

Parameters: OBJPRIM, OBJSEC, and TTYPE/TINDTP from what the objectives measure.

## endpoints

Same section as objectives, or "Endpoints"/"Efficacy assessments". Primary,
secondary (confirmatory and supportive) and exploratory endpoints; response,
relapse and stable-disease definitions in oncology protocols.

Parameters: OUTMSPRI, OUTMSSEC, OUTMSEXP, CRMDUR, SDMDUR, RLPSCRIT.

## design

"Trial design"/"Study design" (often section 4): design type, randomization,
blinding, control, arms, periods, adaptive features, extension status.

Parameters: STYPE, TPHASE, TBLIND, TCNTRL, INTMODEL, INTTYPE, NARMS, NCOHORT,
ADAPT, ADDON, EXTTIND, RANDOM, RANDQT, STRATFCT, STOPRULE, LENGTH, RDIND, TTYPE,
TINDTP.

## eligibility

"Study population", "Inclusion criteria", "Exclusion criteria" (often section 5).

Parameters: AGEMIN, AGEMAX, SEXPOP, HLTSUBJI, PDSTIND, TDIGRP, CURTRT (required
background therapy).

## treatment

"Study intervention"/"Treatments" (often section 6): products, dose, frequency,
route, comparator, background therapy, dose escalation.

Parameters: TRT, COMPTRT, CURTRT, PCLAS, DOSE, DOSU, DOSFRQ, ROUTE.

## statistics

"Statistical considerations" (often section 9 or 10): sample size, analysis sets,
interim analyses, stopping boundaries, stratification.

Parameters: PLANSUB, RANDQT, STRATFCT, STOPRULE.

## schedule

"Schedule of activities"/flow chart, period and visit structure, ECG assessments.

Parameters: LENGTH (period durations) and, for QTc studies, the ECG parameters
EGBLIND, EGCTMON, EGLEADPR, EGLEADSM, EGRDMETH, EGREPLBL, EGREPLTR, EGTWVALG.

## config

Not in the protocol; from `study_config.yaml`: ACTSUB, SSTDTC, SENDTC, DCUTDTC,
DCUTDESC, ONGOSIND, PIPIND, PDPSTIND, SDTMVER, SDTIGVER, FCNTRY, CTAUG, FDATCHSP,
SPREFID, and the sponsor's D-U-N-S number.
