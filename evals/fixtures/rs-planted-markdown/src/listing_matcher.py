"""Select the listings that match a saved search."""


def matching_listings(search, listings):
    """Return the listings whose title holds every term of the search."""
    terms = search.lower().split()
    return [
        listing
        for listing in listings
        if all(term in listing["title"].lower() for term in terms)
    ]
