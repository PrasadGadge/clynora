"""
ClinBridge — Local Privacy Sanitization Service (Phase D.1)

Conservative, deterministic, dependency-free local privacy sanitizer.
Minimizes unnecessary direct identifiers before clinical referral text
crosses the external LLM boundary, while strictly preserving:
- Clinical measurements (BP, HR, SpO2, Temp, RR)
- Medication names, dosages, and frequencies (e.g. Metformin 500mg BD)
- Allergy information
- Diagnostic, historical, and laterality terms
- Clinical safety invariant: MISSING != NEGATIVE
"""

import re
from typing import List, Dict, NamedTuple

# Version identifier for the sanitization ruleset. Recorded on Evidence V2
# spans so offsets/excerpts can be traced to the exact masking behavior
# that produced the source representation. Bump when rules change.
SANITIZER_VERSION = "privacy-sanitizer-v1"


class SanitizationResult(NamedTuple):
    sanitized_text: str
    detected_identifiers: List[str]
    replacements: Dict[str, str]
    warnings: List[str]


# 1. Emails
# Standard conservative email pattern
EMAIL_REGEX = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

# 2. Phone Numbers
# Matches Indian and international 10-12 digit phone numbers
# Excludes vitals (BP: 120/80) and fractions via lookarounds
PHONE_REGEX = re.compile(
    r"(?<![\d/])(?:(?:\+?91[ \t.-]?|0)?[6-9]\d{4}[ \t.-]?\d{5}|(?:\+?1[ \t.-]?)?\(?\d{3}\)?[ \t.-]\d{3}[ \t.-]\d{4})(?![\d/])"
)

# Labeled Phone
LABELED_PHONE_REGEX = re.compile(
    r"(?i)\b(Phone|Mobile|Cell|Tel(?:ephone)?|Contact(?:\s*No\.?)?)[ \t]*([:#=-])[ \t]*([+\d\(\)\s.-]{7,20})(?=[,\r\n]|$)"
)

# 3. Explicit Patient Identifier Labels
# MRN: 1234567, Patient ID: PAT-10293, UHID: PUN-998877, MRN-847291
MRN_REGEX = re.compile(
    r"(?i)\b(MRN|Medical\s*Record\s*(?:Number|No\.?)|UHID|Patient\s*ID|Reg(?:istration)?\.?\s*(?:No\.?|Number)|Aadhaar(?:\s*Card)?)[ \t]*([:#=-]?)[ \t]*([A-Za-z0-9_-]{3,36}|\d{4}[ \t]\d{4}[ \t]\d{4})"
)

# 4. Explicitly Labeled Patient Names
# "Patient Name: Rahul Patil", "Patient: Rahul Patil", "Name: Rahul Patil"
# Strictly inline: non-newline horizontal whitespace [ \t]+
# Guarded against doctor/physician names
PATIENT_NAME_REGEX = re.compile(
    r"(?i)(?<!\bDoctor\s)(?<!\bDr\s)(?<!\bDr\.\s)(?<!\bPhysician\s)(?<!\bClinician\s)\b(Patient\s*Name|Patient|Pt\.?|Name)[ \t]*([:#=-])[ \t]*([A-Za-z][a-zA-Z\.]*(?:[ \t]+[A-Za-z][a-zA-Z\.]+){0,4})(?=[,\r\n]|$)"
)

# 5. Explicitly Labeled Residential / Contact Addresses
# "Address: Flat 402, Paud Road, Pune"
ADDRESS_REGEX = re.compile(
    r"(?i)\b(Address|Residing\s*at|Residential\s*Address)[ \t]*([:#=-])[ \t]*([^\r\n;,]+)"
)


def sanitize_referral_text(raw_text: str) -> SanitizationResult:
    """
    Sanitizes raw referral text locally before transmitting to an external LLM.
    Returns SanitizationResult with sanitized text and detection metadata.
    Does not redact clinical vitals, dosages, medications, or symptom descriptions.
    """
    if not raw_text:
        return SanitizationResult(
            sanitized_text="",
            detected_identifiers=[],
            replacements={},
            warnings=[]
        )

    text = raw_text
    detected: List[str] = []
    replacements: Dict[str, str] = {}
    warnings: List[str] = []

    # 1. Sanitize Email addresses
    for email in EMAIL_REGEX.findall(text):
        detected.append("email")
        replacements[email] = "[EMAIL]"
    text = EMAIL_REGEX.sub("[EMAIL]", text)

    # 2. Sanitize Explicit Patient Identifiers (MRN, UHID, Reg No)
    def _replace_mrn(match):
        label = match.group(1).strip()
        sep = match.group(2) or ":"
        id_val = match.group(3).strip()
        detected.append("patient_id")
        replacements[match.group(0)] = f"{label}{sep} [MRN]"
        return f"{label}{sep} [MRN]"

    text = MRN_REGEX.sub(_replace_mrn, text)

    # 3. Sanitize Explicitly Labeled Patient Names
    def _replace_name(match):
        label = match.group(1).strip()
        sep = match.group(2)
        name_val = match.group(3).strip()
        # Guard against empty, single char or clinical/status terms
        if not name_val or name_val.lower() in {"not documented", "unknown", "unspecified", "male", "female", "none", "n/a"}:
            return match.group(0)
        detected.append("patient_name")
        replacements[name_val] = "[PATIENT_NAME]"
        return f"{label}{sep} [PATIENT_NAME]"

    text = PATIENT_NAME_REGEX.sub(_replace_name, text)

    # 4. Sanitize Labeled Phone Numbers first
    def _replace_labeled_phone(match):
        label = match.group(1).strip()
        sep = match.group(2)
        phone_val = match.group(3).strip()
        detected.append("phone")
        replacements[phone_val] = "[PHONE]"
        return f"{label}{sep} [PHONE]"

    text = LABELED_PHONE_REGEX.sub(_replace_labeled_phone, text)

    # 5. Sanitize Unlabeled Phone Numbers (excluding common vitals/measurements)
    for phone in PHONE_REGEX.findall(text):
        if "/" in phone or "%" in phone:
            continue
        detected.append("phone")
        replacements[phone] = "[PHONE]"

    text = PHONE_REGEX.sub("[PHONE]", text)

    # 6. Sanitize Explicitly Labeled Addresses
    def _replace_address(match):
        label = match.group(1).strip()
        sep = match.group(2)
        addr_val = match.group(3).strip()
        detected.append("address")
        replacements[addr_val] = "[ADDRESS]"
        return f"{label}{sep} [ADDRESS]"

    text = ADDRESS_REGEX.sub(_replace_address, text)

    if detected:
        warnings.append("Direct identifiers detected and masked prior to external transmission.")

    return SanitizationResult(
        sanitized_text=text,
        detected_identifiers=list(dict.fromkeys(detected)),
        replacements=replacements,
        warnings=warnings
    )
