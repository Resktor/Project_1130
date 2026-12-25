"""Bounded redaction shared by the classroom and the standalone runtime."""

import re


def clean(text, *, limit=500):
    return re.sub(r"(?i)sk-[\w-]{8,}|\S+@\S+|https?://\S+|\d{7,}", "…", text[:limit])
