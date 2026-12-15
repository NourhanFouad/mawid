"""Page numbers for lists that can grow."""

PER_PAGE = 25
MAX_PER_PAGE = 200


def paginate(rows, page=1, per_page=PER_PAGE):
    """One page of `rows`, with the numbers a pager needs."""
    try:
        per_page = max(1, min(int(per_page), MAX_PER_PAGE))
    except (TypeError, ValueError):
        per_page = PER_PAGE
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1
    total = len(rows)
    pages = max(1, -(-total // per_page))
    page = min(page, pages)
    start = (page - 1) * per_page
    return {
        "rows": rows[start : start + per_page],
        "page": page,
        "pages": pages,
        "per_page": per_page,
        "total": total,
        "has_prev": page > 1,
        "has_next": page < pages,
    }
