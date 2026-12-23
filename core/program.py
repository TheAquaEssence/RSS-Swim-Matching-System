"""Recognize whole program labels. Part of a label never establishes RSS."""

RSS_NAMES = frozenset({"rss", "readysetswim"})


def normalize_label(label):
    """Ignore capitalization, punctuation and spacing."""
    return "".join(c for c in str(label or "").casefold() if c.isalnum())


def is_rss(label, confirmed=()):
    key = normalize_label(label)
    return bool(key) and (key in RSS_NAMES or key in {normalize_label(c) for c in confirmed})
