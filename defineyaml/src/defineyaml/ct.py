"""Hard-coded CDISC-controlled terminology for ARM 1.0 (CLAUDE.md §7.1 / §8, "smart mode"
CDISC Library lookup deferred). Not enforced by the pydantic models: both `AnalysisReason`
and `AnalysisPurpose` are XSD unions of this enumerated set with unrestricted free text
(cdisc-arm-1.0/arm-ns.xsd), i.e. CDISC itself defines these as *extensible* - a sponsor value
outside this list is schema-valid, so rejecting it at parse time would be wrong. `define lint`
is where these belong: flag a value outside the set as a warning, not a build-blocking error.
"""

from __future__ import annotations

import re

ANALYSIS_REASON_CT = (
    "SPECIFIED IN PROTOCOL",
    "SPECIFIED IN SAP",
    "DATA DRIVEN",
    "REQUESTED BY REGULATORY AGENCY",
)

ANALYSIS_PURPOSE_CT = (
    "PRIMARY OUTCOME MEASURE",
    "SECONDARY OUTCOME MEASURE",
    "EXPLORATORY OUTCOME MEASURE",
)

# Closed XSD enumerations (cdisc-define-2.1/define-enumerations.xsd) - a value outside
# these makes the built define.xml schema-invalid. Kept out of the pydantic models on
# purpose: tightening a model would make an existing tree that holds an off-list value
# unloadable - and so unfixable - in the editor; the editor offers only these values,
# and the XSD check (defineyaml.xsd) reports a stray one.
STANDARD_NAMES = (  # def:Standard/@Name - StandardName
    "ADaMIG",
    "ADaMIG-MD",
    "BIMO",
    "CDISC/NCI",
    "SDTMIG",
    "SDTMIG-AP",
    "SDTMIG-MD",
    "SENDIG",
    "SENDIG-AR",
    "SENDIG-DART",
    "SENDIG-GENETOX",
)
STANDARD_PUBLISHING_SETS = ("ADaM", "CDASH", "DEFINE-XML", "SDTM", "SEND")
ITEM_GROUP_CLASSES = (  # def:Class/@Name and ItemGroupDef/@def:Class - ItemGroupClass
    "ADAM OTHER",
    "BASIC DATA STRUCTURE",
    "DEVICE LEVEL ANALYSIS DATASET",
    "EVENTS",
    "FINDINGS",
    "FINDINGS ABOUT",
    "INTERVENTIONS",
    "MEDICAL DEVICE BASIC DATA STRUCTURE",
    "MEDICAL DEVICE OCCURRENCE DATA STRUCTURE",
    "OCCURRENCE DATA STRUCTURE",
    "REFERENCE DATA STRUCTURE",
    "RELATIONSHIP",
    "SPECIAL PURPOSE",
    "STUDY REFERENCE",
    "SUBJECT LEVEL ANALYSIS DATASET",
    "TRIAL DESIGN",
)

# Closed enumerations the pydantic models *do* enforce (as Literal): each is small and
# stable, so an off-list value is a typo, not a CT update. Tested against the XSD.
STANDARD_TYPES = ("CT", "IG")  # def:Standard/@Type - StandardType
STANDARD_STATUSES = ("Final", "Draft", "Provisional")  # @Status - StandardStatus
ORIGIN_TYPES = (  # def:Origin/@Type - OriginType
    "Assigned",
    "Collected",
    "Derived",
    "Not Available",
    "Other",
    "Predecessor",
    "Protocol",
)
ORIGIN_SOURCES = ("Investigator", "Sponsor", "Subject", "Vendor")  # OriginSource

# ItemDef/@DataType. ODM 1.3.2's DataType enumeration (Define-XML doesn't restrict it) is
# what the model accepts; DEFINE_DATA_TYPES is the subset the Define-XML 2.1 spec lists
# (§4.3.1) - what the editor offers, and what lint expects.
DEFINE_DATA_TYPES = (
    "text",
    "integer",
    "float",
    "date",
    "time",
    "datetime",
    "partialDate",
    "partialTime",
    "partialDatetime",
    "incompleteDatetime",
    "durationDatetime",
    "intervalDatetime",
)
ODM_DATA_TYPES = (
    *DEFINE_DATA_TYPES,
    "string",
    "double",
    "URI",
    "boolean",
    "hexBinary",
    "base64Binary",
    "hexFloat",
    "base64Float",
    "incompleteDate",
    "incompleteTime",
)

# MethodDef/@Type. ODM MethodType is what the model accepts; Define-XML 2.1 §5.3.14
# allows only the first two (lint warns on the rest).
DEFINE_METHOD_TYPES = ("Computation", "Imputation")
ODM_METHOD_TYPES = (*DEFINE_METHOD_TYPES, "Transpose", "Other")


def is_sas_name(text: str) -> bool:
    """ODM's sasName (ODM1-3-2-foundation.xsd): 1-8 characters, no leading digit."""
    return _SAS_NAME.fullmatch(text) is not None


_SAS_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,7}")
