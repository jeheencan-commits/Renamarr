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


def _normalize(value: str, style: NamingStyle) -> str:
    for source, replacement in style.replacements.items():
        value = value.replace(source, replacement)
    value = unicodedata.normalize("NFC", value)
    value = (
        value.replace("‘", "'").replace("’", "'")
        .replace("“", '"').replace("”", '"')
        .replace("–", "-").replace("—", "-")
        .replace("…", "...")
    )
    value = re.sub(r"\s+", " ", value)
    value = "".join(
        char for char in value
        if char not in ILLEGAL and unicodedata.category(char) != "Cc"
    )
    return value.strip(" .")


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
    if max_bytes > 255:
        max_bytes = 255
    style = style or NamingStyle.default()
    style.validate()
    value = _normalize(str(value), style)
    if not value:
        raise ValueError("The sanitized filename would be empty.")

    suffix = extension
    if suffix and not suffix.startswith("."):
        suffix = "." + suffix
    stem = value[: -len(suffix)] if suffix and value.endswith(suffix) else value

    if len(value.encode("utf-8")) > max_bytes:
        if free_text is None:
            raise ValueError(
                "The filename exceeds 255 UTF-8 bytes and has no designated free-text field."
            )
        marker = _normalize(str(free_text), style)
        if not marker:
            raise ValueError("The designated free-text field is empty after sanitization.")
        position = stem.rfind(marker)
        if position < 0:
            raise ValueError("The designated free-text field is not present in the filename.")
        fixed = stem[:position] + stem[position + len(marker):]
        budget = max_bytes - len((fixed + suffix).encode("utf-8"))
        if budget < 0:
            raise ValueError("The fixed parts of the filename exceed 255 UTF-8 bytes.")
        shortened = _truncate_utf8(marker, budget).rstrip(" .")
        if not shortened:
            raise ValueError("The filename cannot fit without removing its free-text field.")
        stem = fixed[:position] + shortened + fixed[position:]
        value = stem.rstrip(" .") + suffix

    if not value:
        raise ValueError("The sanitized filename would be empty.")
    base, separator, extension_part = value.partition(".")
    if base.upper() in WINDOWS_RESERVED:
        value = base + "_" + (separator + extension_part if separator else "")
    if len(value.encode("utf-8")) > max_bytes:
        raise ValueError("The sanitized filename exceeds the component byte limit.")
    return value
