"""Shared SQL-level pagination and allowlisted sorting utilities."""
import math
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100


def clamp_page_size(page_size: int) -> int:
    if page_size < 1:
        return DEFAULT_PAGE_SIZE
    return min(page_size, MAX_PAGE_SIZE)


def resolve_sort(
    sort_by: str | None,
    sort_dir: str | None,
    allowed: dict[str, Any],
    default_key: str,
    tiebreaker: Any,
) -> tuple[Any, Any]:
    col = allowed.get(sort_by or default_key, allowed[default_key])
    direction = (sort_dir or "asc").lower()
    primary = col.desc() if direction == "desc" else col.asc()
    secondary = tiebreaker.desc() if direction == "desc" else tiebreaker.asc()
    return primary, secondary


def pagination_meta(total: int, page: int, page_size: int) -> dict[str, Any]:
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
        "has_next": page < total_pages,
        "has_previous": page > 1,
    }


def paginate_scalars(
    db: Session,
    stmt: Any,
    *,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> tuple[list[Any], dict[str, Any]]:
    ps = clamp_page_size(page_size)
    p = max(1, page)
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.scalar(count_stmt) or 0)
    rows = db.scalars(stmt.offset((p - 1) * ps).limit(ps)).all()
    return rows, pagination_meta(total, p, ps)


def paginate_rows(
    db: Session,
    stmt: Any,
    *,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
) -> tuple[list[Any], dict[str, Any]]:
    ps = clamp_page_size(page_size)
    p = max(1, page)
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.scalar(count_stmt) or 0)
    rows = db.execute(stmt.offset((p - 1) * ps).limit(ps)).all()
    return rows, pagination_meta(total, p, ps)
