def normalize_text(value: str | None) -> str:
    return (value or "").strip().casefold()


def name_key(value: str | None) -> str:
    """Compare names and roster labels ignoring case and repeated whitespace."""
    return " ".join((value or "").casefold().split())
