"""Shared international phone (phonenumbers) and RFC email (email-validator) validation."""

import phonenumbers
from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from phonenumbers import NumberParseException, PhoneNumberFormat, PhoneNumberType

_MOBILE_TYPES = {
    PhoneNumberType.MOBILE,
    PhoneNumberType.FIXED_LINE_OR_MOBILE,
}


def raise_field_error(
    field: str,
    error_code: str,
    message: str,
    *,
    status_code: int = 422,
    extra: dict | None = None,
) -> None:
    detail: dict = {
        "message": message,
        "field": field,
        "error_code": error_code,
    }
    if extra:
        detail.update(extra)
    raise HTTPException(status_code=status_code, detail=detail)


def validate_and_normalize_phone(
    raw: str | None,
    *,
    default_region: str = "IN",
    mobile_only: bool = False,
    field: str = "phone",
) -> str | None:
    """
    Parse, validate, and normalize a phone number into E.164 string format.
    Returns None when input is None or whitespace-only.
    Raises HTTP 422 with structured field error when invalid.
    """
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None

    # Reject repeated '+' signs or alphabetic characters (except valid extension markers)
    if s.count("+") > 1 or ("+" in s and not s.startswith("+")):
        raise_field_error(
            field,
            "INVALID_PHONE",
            "Enter a valid phone number without duplicate country codes.",
        )
    if any(ch.isalpha() for ch in s):
        raise_field_error(
            field,
            "INVALID_PHONE",
            "Enter a valid phone number containing digits only.",
        )

    region = (default_region or "IN").strip().upper()
    try:
        parsed = phonenumbers.parse(s, region)
    except NumberParseException:
        raise_field_error(
            field,
            "INVALID_PHONE",
            "Enter a valid phone number for the selected country.",
        )

    if not phonenumbers.is_possible_number(parsed) or not phonenumbers.is_valid_number(parsed):
        raise_field_error(
            field,
            "INVALID_PHONE",
            "Enter a valid phone number for the selected country.",
        )

    if mobile_only:
        num_type = phonenumbers.number_type(parsed)
        if num_type not in _MOBILE_TYPES:
            raise_field_error(
                field,
                "INVALID_MOBILE_PHONE",
                "Enter a valid mobile number for the selected country.",
            )

    return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)


def normalize_phone_lookup(raw: str | None, default_region: str = "IN") -> str | None:
    """Best-effort E.164 normalization for duplicate checks and search filters."""
    if not raw or not raw.strip():
        return None
    try:
        return validate_and_normalize_phone(raw, default_region=default_region)
    except HTTPException:
        digits = "".join(ch for ch in raw if ch.isdigit())
        return digits or None


def validate_and_normalize_email(
    raw: str | None,
    *,
    field: str = "email",
) -> str | None:
    """
    Validate email syntax using email-validator (no synchronous DNS lookup)
    and normalize domain casing + whitespace while preserving local-part '+' addressing.
    """
    if raw is None:
        return None
    s = raw.strip()
    if not s:
        return None
    try:
        info = validate_email(s, check_deliverability=False)
    except EmailNotValidError:
        raise_field_error(
            field,
            "INVALID_EMAIL",
            "Enter a valid email address.",
        )
    return info.normalized.lower()
