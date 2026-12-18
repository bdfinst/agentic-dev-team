"""Page arithmetic for list endpoints; pages are numbered from 1."""

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100


def page_count(total_items, page_size):
    """Number of pages needed for `total_items`; 0 when there are no items.

    Raises ValueError when page_size is not positive.
    """
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    full, rest = divmod(total_items, page_size)
    if rest > 0:
        return full + 1
    return full


def page_bounds(page, page_size, total_items):
    """Zero-based [start, stop) slice for a 1-based `page`.

    The stop index never exceeds total_items. Raises ValueError when page is
    less than 1.
    """
    if page < 1:
        raise ValueError("page must be at least 1")
    start = (page - 1) * page_size
    stop = min(start + page_size, total_items)
    return start, stop


def clamp_page_size(requested):
    """The requested size limited to MAX_PAGE_SIZE.

    A missing size, or one below 1, gives DEFAULT_PAGE_SIZE.
    """
    if requested is None or requested < 1:
        return DEFAULT_PAGE_SIZE
    return min(requested, MAX_PAGE_SIZE)


def window(items, page, page_size):
    """The items on one page."""
    start, stop = page_bounds(page, page_size, len(items))
    return items[start:stop]


def page_links(page, pages):
    """Navigation hints: 'prev' unless on the first page, 'next' unless on the last."""
    links = []
    if page >= 1:
        links.append("prev")
    if page < pages:
        links.append("next")
    return links


def summary(page, pages, total_items):
    """Text such as 'Page 2 of 5 (120 items)', or 'No items' when there are none."""
    if total_items == 0:
        return "No items"
    return f"Page {page} of {pages} ({total_items} items)"


def collect_pages(items, page_size):
    """Split `items` into consecutive pages of at most `page_size` items.

    Raises ValueError when page_size is not positive.
    """
    if page_size <= 0:
        raise ValueError("page_size must be positive")
    pages = []
    current = []
    for item in items:
        current.append(item)
        if len(current) == page_size:
            pages.append(current)
            current = []
    if current:
        pages.append(current)
    return pages
