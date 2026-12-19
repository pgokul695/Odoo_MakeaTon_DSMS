import re
import secrets
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import require
from app.db.models import ReferralCode

# Unambiguous URL-friendly alphabet (omits 0, O, 1, I, L)
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
_WORD_RE = re.compile(r"[^a-z0-9]+")


def generate_random_key(length: int = 6) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def normalize_custom_word(word: str | None) -> str:
    if not word:
        return ""
    cleaned = _WORD_RE.sub("-", word.strip().lower()).strip("-")
    return cleaned[:24].strip("-")


def normalize_optional_number(number: str | None) -> str:
    if not number:
        return ""
    digits = re.sub(r"\D", "", number.strip())
    return digits[:8]


def format_referral_code(mode: str, word: str | None, random_key: str, number: str | None = None) -> str:
    if mode == "custom":
        w = normalize_custom_word(word)
        require(len(w) >= 2, 400, "Custom word must contain at least 2 letters or numbers")
        parts = [w, random_key]
        num = normalize_optional_number(number)
        if num:
            parts.append(num)
        return "-".join(parts)
    return random_key


def create_unique_referral_code(
    db: Session,
    school_id: UUID,
    *,
    mode: str = "auto",
    word: str | None = None,
    number: str | None = None,
    random_key: str | None = None,
) -> str:
    """Construct and verify a unique referral code with a mandatory backend random key."""
    key_len = 6 if mode == "custom" else 8
    # Validate provided preview key only if it strictly matches our alphabet and length
    candidate_key = (
        random_key.strip().lower()
        if random_key and len(random_key.strip()) == key_len and all(c in ALPHABET for c in random_key.strip().lower())
        else generate_random_key(key_len)
    )

    for _ in range(10):
        code = format_referral_code(mode, word, candidate_key, number)
        exists = db.scalar(
            select(ReferralCode.id).filter(
                ReferralCode.school_id == school_id,
                func.lower(ReferralCode.code) == code.lower(),
            )
        )
        if exists is None:
            return code
        candidate_key = generate_random_key(key_len)

    raise RuntimeError("Failed to generate a unique referral code after retries")
