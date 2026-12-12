"""Parser and renderer for user-configurable naming templates."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

FIELD_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*)(?::(0[1-9][0-9]*))?$")
FIELD_SETS = {
    "movie": frozenset({"Title", "Year"}),
    "episode": frozenset(
        {"Series", "FirstAirYear", "SeasonYear", "SS", "EE", "EE2", "EpisodeTitle", "AirDate"}
    ),
    "season": frozenset({"SS", "SeasonYear"}),
    "series": frozenset({"Series", "FirstAirYear"}),
    "book": frozenset({"Author", "Series", "NN", "Title", "Subtitle", "Year"}),
    "part": frozenset({"NN", "Total"}),
}


class TemplateError(ValueError):
    """A template is malformed or uses a field not allowed for its type."""


@dataclass(frozen=True, slots=True)
class Literal:
    value: str


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    width: int | None = None


@dataclass(frozen=True, slots=True)
class Group:
    children: tuple[Node, ...]


type Node = Literal | Field | Group


@dataclass(frozen=True, slots=True)
class Template:
    source: str
    nodes: tuple[Node, ...]

    def render(self, values: dict[str, object]) -> str:
        return _render_nodes(self.nodes, values)

    def fields(self) -> set[str]:
        return _node_fields(self.nodes)


def _parse_nodes(source: str, index: int = 0, nested: bool = False) -> tuple[tuple[Node, ...], int]:
    nodes: list[Node] = []
    literal: list[str] = []

    def flush() -> None:
        if literal:
            nodes.append(Literal("".join(literal)))
            literal.clear()

    while index < len(source):
        char = source[index]
        if char == "]":
            raise TemplateError("Unexpected closing bracket ']' in template.")
        if char == ">":
            if not nested:
                raise TemplateError("Unexpected closing optional-group marker '>'.")
            flush()
            return tuple(nodes), index + 1
        if char == "<":
            flush()
            children, index = _parse_nodes(source, index + 1, True)
            nodes.append(Group(children))
            continue
        if char == "{":
            flush()
            end = source.find("}", index + 1)
            if end < 0:
                raise TemplateError("A field is missing its closing '}'.")
            token = source[index + 1 : end]
            match = FIELD_RE.fullmatch(token)
            if not match:
                raise TemplateError(f"Invalid template field '{{{token}}}'.")
            width = int(match.group(2)) if match.group(2) else None
            if width is not None and width > 12:
                raise TemplateError("A numeric field width cannot exceed 12.")
            nodes.append(Field(match.group(1), width))
            index = end + 1
            continue
        if char == "}":
            raise TemplateError("Unexpected closing '}' in template.")
        literal.append(char)
        index += 1

    if nested:
        raise TemplateError("An optional group is missing its closing '>'.")
    flush()
    return tuple(nodes), index


def parse_template(source: str, template_type: str | None = None) -> Template:
    """Parse once; optionally validate fields for a template category."""
    nodes, _ = _parse_nodes(source)
    result = Template(source, nodes)
    if template_type is not None:
        if template_type not in FIELD_SETS:
            raise TemplateError(f"Unknown template type '{template_type}'.")
        unknown = sorted(result.fields() - FIELD_SETS[template_type])
        if unknown:
            raise TemplateError(
                f"Field(s) {', '.join(unknown)} are not valid for {template_type} templates."
            )
    return result


def _field_value(field: Field, values: dict[str, object]) -> str:
    value = values.get(field.name)
    if value is None or value == "":
        return ""
    if field.width is not None:
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            raise TemplateError(
                f"Field '{field.name}' must be numeric for :{field.width} formatting."
            ) from None
        if not number.is_finite() or number < 0:
            raise TemplateError(f"Field '{field.name}' must be a non-negative finite number.")
        if number == number.to_integral_value():
            return f"{int(number):0{field.width}d}"
        whole, fraction = format(number, "f").split(".", 1)
        return f"{int(whole):0{field.width}d}.{fraction.rstrip('0')}"
    return str(value)


def _render_nodes(nodes: tuple[Node, ...], values: dict[str, object]) -> str:
    output: list[str] = []
    for node in nodes:
        if isinstance(node, Literal):
            output.append(node.value)
        elif isinstance(node, Field):
            output.append(_field_value(node, values))
        else:
            fields = _node_fields(node.children)
            if all(values.get(name) not in (None, "") for name in fields):
                output.append(_render_nodes(node.children, values))
    return "".join(output)


def _node_fields(nodes: tuple[Node, ...]) -> set[str]:
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, Field):
            found.add(node.name)
        elif isinstance(node, Group):
            found.update(_node_fields(node.children))
    return found


def render_template(
    source: str, values: dict[str, object], template_type: str | None = None
) -> str:
    """Convenience wrapper for callers that do not need to retain the parsed tree."""
    return parse_template(source, template_type).render(values)
