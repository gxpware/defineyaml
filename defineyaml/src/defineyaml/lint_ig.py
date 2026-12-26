"""`define lint` rules from the implementation guides that metadata alone can decide.

Sources: ADaMIG 1.3 and the ADaM Conformance Rules v4.0 (check numbers in brackets
below), SDTMIG 3.4 §4.2.1 and §4.5.3. Rules needing the data are the CDISC rules
engine's job (DEFINEXML.md §4). Class-specific ADaM rules skip non-standard datasets.

A plain limit or a missing required variable is an error. Rules that guess a variable's
meaning from its name's suffix are warnings: a sponsor variable can end in DT by chance.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import NamedTuple

LABEL_MAX = 40
TEXT_MAX = 200
_V5_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,7}")
# --TESTCD and QNAM "cannot start with a number"; a leading underscore is allowed there.
_TEST_CODE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,7}")

_ADSL = "SUBJECT LEVEL ANALYSIS DATASET"
_BDS = "BASIC DATA STRUCTURE"
_OCCDS = "OCCURRENCE DATA STRUCTURE"

# "X>Y": X present needs Y present. y, zz, xx are the IG's index letters (§3.1.1), the
# same value on both sides. [66 70 97 111 113 163-167 201 335-338 346 349 499 522-569]
_COMPANIONS = {
    (_ADSL,): """
        TRTxxAN>TRTxxA TRTxxPN>TRTxxP TRTxxA>TRTxxP TRxxPGyN>TRxxPGy TRxxAGyN>TRxxAGy
        TRTSEQPN>TRTSEQP TRTSEQAN>TRTSEQA DTHCAUSN>DTHCAUS REGIONyN>REGIONy
        TSEQPGyN>TSEQPGy TSEQAGyN>TSEQAGy TRCMPGyN>TRCMPGy STRATARN>STRATAR
        STRATAVN>STRATAV""",
    (_BDS,): """
        TRTPGyN>TRTPGy TRTAGyN>TRTAGy ARELTM>ARELTMU ARELTMU>ARELTM BTOXGR>ATOXGR
        BTOXGR>ABLFL BNRIND>ANRIND BNRIND>ABLFL CRITyFL>CRITy CRITy>CRITyFL
        MCRITyML>MCRITy MCRITy>MCRITyML R2AyLO>AyLO R2AyHI>AyHI BTOXGRN>BTOXGR
        ATOXGRLN>ATOXGRL ATOXGRHN>ATOXGRH ABLFN>ABLFL AVALCAyN>AVALCATy
        BASECAyN>BASECATy CHGCATyN>CHGCATy PCHGCAyN>PCHGCATy PARCATyN>PARCATy
        BTOXGRHN>BTOXGRH BTOXGRLN>BTOXGRL BCHGCAyN>BCHGCATy PBCHGCyN>PBCHGCAy""",
    (_BDS, _OCCDS): """
        ASPER>APERIOD ANLzzFN>ANLzzFL APERIODC>APERIOD APHASEN>APHASE ASPERC>ASPER
        ATPTN>ATPT AVISITN>AVISIT MCRITyMN>MCRITyML SHIFTyN>SHIFTy TRTAN>TRTA
        TRTPN>TRTP CRITyFN>CRITyFL ONTRTFN>ONTRTFL LVOTFN>LVOTFL""",
    (_OCCDS,): """
        AESEVN>AESEV ASEVN>ASEV SEVGRyN>SEVGRy AERELN>AEREL ARELN>AREL RELGRyN>RELGRy
        AETOXGRN>AETOXGR ATOXGRN>ATOXGR TOXGGRyN>TOXGGRy SMQzzSCN>SMQzzSC""",
}
_INDEX = {"xx": r"(?P<xx>\d\d)", "zz": r"(?P<zz>\d\d)", "y": r"(?P<y>[1-9]\d?)"}


class _Companion(NamedTuple):
    classes: tuple[str, ...]
    present: re.Pattern[str]
    needs: str  # str.format template over the index letters


def _companions() -> list[_Companion]:
    rules = []
    for classes, text in _COMPANIONS.items():
        for pair in text.split():
            present, needs = pair.split(">")
            for letter, pattern in _INDEX.items():
                present = present.replace(letter, pattern, 1)
                needs = needs.replace(letter, f"{{{letter}}}")
            rules.append(_Companion(classes, re.compile(present), needs))
    return rules


COMPANIONS = _companions()

# What a label must mention, by name suffix [503-505, 509-517, §3.1.6]. Only the words the
# IG's own labels always have: the rules' longer phrases ("Start Date" for *SDT) contradict
# standard labels such as TRTSDT's "Date of First Exposure to Treatment".
_DATE_SUFFIXES = (("DTM", ("Date", "Time")), ("DT", ("Date",)), ("TM", ("Time",)))

Add = Callable[[str, str, str], None]  # severity, rule, message
Items = list[tuple[str, object]]  # variable name, the Variable holding its ItemDef


def check_label(add: Add, where: str, label: str, source: str) -> None:
    if len(label) > LABEL_MAX:
        add(
            "error",
            "label-length",
            f"{where}: label: is {len(label)} characters, more than {LABEL_MAX} ({source})",
        )


def check_items(add: Add, ds, family: str | None, items: Items) -> None:
    """Names, labels and lengths of a tabulation or analysis dataset's variables."""
    if family is None:
        return
    adam = family == "ADAM"
    guide = "ADaMIG §3.1.1" if adam else "SDTMIG §4.2.1"
    for name, var in items:
        where = f"{ds.name}.{name}"
        if not _V5_NAME.fullmatch(name):
            add(
                "error",
                "variable-name",
                f"{where}: a variable name is 1-8 letters, digits or underscores, "
                f"starting with a letter ({'ADaMIG §3.1.1' if adam else 'SAS v5 transport'})",
            )
        check_label(add, where, var.label, guide)
        if var.type in ("text", "string") and (var.length or 0) > TEXT_MAX:
            add(
                "error",
                "text-length",
                f"{where}: length: {var.length} is more than {TEXT_MAX} "
                f"({'ADaMIG §3.1.1' if adam else 'SDTMIG §4.2.1, §4.5.3.2'})",
            )


def check_adam(add: Add, ds, items: Items, adsl: dict[str, object] | None) -> None:
    """ADaM variables: required ones, companions, date/time names, match with ADSL."""
    names = {name for name, _ in items}
    for name, var in items:
        where = f"{ds.name}.{name}"
        _check_suffix(add, where, name, var)
        parent = (adsl or {}).get(name)
        if parent is not None and parent is not var:
            for key in ("label", "type"):
                mine, theirs = getattr(var, key), getattr(parent, key)
                if mine != theirs:
                    add(
                        "error",
                        "adsl-mismatch",
                        f"{where}: {key}: {mine!r} differs from ADSL's {theirs!r} "
                        "(ADaMIG §3.3)",
                    )
    if ds.is_non_standard:
        return
    for required in _required(ds):
        if not names & set(required):
            add(
                "error",
                "adam-required",
                f"dataset {ds.name}: has no {' or '.join(required)} variable, required "
                f"for class {ds.cls} (ADaMIG §3.2, §3.3, §4)",
            )
    for name in names:
        for rule in COMPANIONS:
            if ds.cls not in rule.classes:
                continue
            match = rule.present.fullmatch(name)
            needs = rule.needs.format(**match.groupdict()) if match else None
            if needs is not None and needs not in names:
                add(
                    "error",
                    "adam-companion",
                    f"{ds.name}.{name}: needs {needs} in the same dataset "
                    "(ADaM Conformance Rules v4.0)",
                )


def _required(ds) -> Iterable[tuple[str, ...]]:
    """[88 89 194 195 198 373 374]"""
    if ds.cls in (_ADSL, _BDS, _OCCDS):
        yield ("STUDYID",)
        yield ("USUBJID",)
    if ds.cls == _BDS:
        yield ("PARAM",)
        yield ("PARAMCD",)
        if any(s.name == "TIME-TO-EVENT" for s in ds.subclasses):
            yield ("AVAL",)
            yield ("CNSR",)
        else:
            yield ("AVAL", "AVALC")


def _check_suffix(add: Add, where: str, name: str, var) -> None:
    """[58-60, 503-517] A name that is only the suffix, or an SDTM --ELTM, is not one."""
    for suffix, words in _DATE_SUFFIXES:
        if not name.endswith(suffix) or name == suffix or name.endswith("ELTM"):
            continue
        missing = [w for w in words if w.lower() not in var.label.lower()]
        if var.label and missing:
            add(
                "warning",
                "adam-date-label",
                f"{where}: the label of a variable ending in {suffix} should mention "
                f"{' and '.join(missing)} (ADaMIG §3.1.6)",
            )
        if var.type in ("text", "string"):
            add(
                "warning",
                "adam-date-type",
                f"{where}: a variable ending in {suffix} should be numeric (ADaMIG §3.1.2)",
            )
        return


def check_test_codes(add: Add, family: str | None, name: str, codelist, codes) -> None:
    """Coded values that become variable names or labels when a dataset is transposed."""
    upper = name.upper()
    if (family == "ADAM" and upper == "PARAMCD") or (
        family in ("SDTM", "SEND") and (upper.endswith("TESTCD") or upper == "QNAM")
    ):
        pattern = _V5_NAME if family == "ADAM" else _TEST_CODE
        bad = [c for c in codes if not pattern.fullmatch(c)]
        what = "1-8 letters, digits or underscores, not starting with a digit"
        source = "ADaMIG §3.3.4.1" if family == "ADAM" else "SDTMIG §4.2.1"
    elif (
        family in ("SDTM", "SEND")
        and re.fullmatch(r"\w\wTEST", upper)
        and upper not in ("IETEST", "TITEST")
    ):
        bad = [c for c in codes if len(c) > LABEL_MAX]
        what, source = f"at most {LABEL_MAX} characters", "SDTMIG §4.5.3.1"
    else:
        return
    if bad:
        more = " …" if len(bad) > 5 else ""
        add(
            "error",
            "test-code",
            f"codelist {codelist}: used by {upper}, whose values must be {what}: "
            f"{', '.join(map(repr, bad[:5]))}{more} ({source})",
        )
