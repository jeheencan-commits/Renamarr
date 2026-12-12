"""Cross-platform path-component sanitization."""

from __future__ import annotations

import re
import unicodedata

from renamerr.naming.style import NamingStyle

WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
ILLEGAL = set('<>:"/\\|?*')


def _truncate_utf8(value: str, byte_limit: int) -> str:
    result: list[str] = []
    used = 0
    for char in value:
        size = len(char.encode("utf-8"))
        if used + size > byte_limit:
            break
        result.append(char)
        used += size
    return "".join(result)


def _normalize(value: str, style: NamingStyle) -> str:
    for source, replacement in style.replacements.items():
        value = value.replace(source, replacement)
    value = unicodedata.normalize("NFC", value)
    value = (
        value.replace("‘", "\\u0027").replace("’", "\\u0027")
        .replace("“", '"').replace("”", '"')
        .replace("–", "-").replace("—", "-")
        .replace("…", "...")
    )
    value = re.sub(r"\\s+", " ", value).strip(" .")
    return "".join(char for char in value if char not in ILLEGAL)


def sanitize_component(
    value: str,
    *,
    style: NamingStyle | None = None,
    max_bytes: int = 255,
    free_text: str | None = None,
    extension: str = "",
) -> str:
    """Sanitize one path component, shortening only its designated free-text field."""
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive.")
    style = style or NamingStyle.default()
    style.validate()
    value = str(value)
    for source, replacement in style.replacements.items():
        value = value.replace(source, replacement)
    value = unicodedata.normalize("NFC", value)
    value = (
        value.replace("‘", "'").replace("’", "'")
        .replace("“", '"').replace("”", '"')
        .replace("–", "-").replace("—", "-")
        .replace("…", "...")
    )
    value = re.sub(r"\s+", " ", value).strip(" .")
    # A user-editable table must not leave Windows-illegal characters behind.
    value = "".join(char for char in value if char not in ILLEGAL)
    if not value:
        raise ValueError("The sanitized filename would be empty.")
    if max_bytes > 255:
        max_bytes = 255

    suffix = extension
    if suffix and not suffix.startswith("."):
        suffix = "." + suffix
    if suffix and value.endswith(suffix):
        stem = value[: -len(suffix)]
    else:
        stem = value
    if len(value.encode("utf-8")) > max_bytes:
        if free_text is None:
            raise ValueError("The filename exceeds 255 UTF-8 bytes and has no designated free-text field.")
        safe_free = sanitize_component(free_text, style=style, max_bytes=max_bytes)
        # Replace the last occurrence of the free-text field, then trim it to fit.
        marker = safe_free
        position = stem.rfind(marker)
        if position < 0:
            raise ValueError("The designated free-text field is not present in the filename.")
        fixed = stem[:position] + stem[position + len(marker):]
        budget = max_bytes - len((fixed + suffix).encode("utf-8"))
        if budget < 0:
            raise ValueError("The fixed parts of the filename exceed 255 UTF-8 bytes.")
        shortened = _truncate_utf8(marker, budget).rstrip(" .")
        stem = fixed[:position] + shortened + fixed[position:]
        stem = stem.rstrip(" .")
        value = stem + suffix
        if not shortened:
            raise ValueError("The filename cannot fit without removing its free-text field.")
    if not value:
        raise ValueError("The sanitized filename would be empty.")
    base = value.split(".", 1)[0].upper()
    if base in WINDOWS_RESERVED:
        value += "_"
    if len(value.encode("utf-8")) > max_bytes:
        raise ValueError("The sanitized filename exceeds the component byte limit.")
    return value    value = _normalize(str(value), style)\n
