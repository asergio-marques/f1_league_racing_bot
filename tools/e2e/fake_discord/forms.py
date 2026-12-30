"""Forms, which Discord calls modals: what a bot may ask in one, and what Discord refuses."""
from __future__ import annotations

from typing import Any

from .refusals import Errors, Unknown, only

ROW, SELECT, TEXT, ROLE_SELECT, LABEL = 1, 3, 4, 6, 18

MOST_FIELDS = 5
MOST_TEXT = 4000
MOST_OPTIONS = 25

_TEXT_FIELDS = {
    "type", "id", "custom_id", "style", "label", "min_length", "max_length", "required", "value", "placeholder",
}
_ROLE_FIELDS = {
    "type", "id", "custom_id", "placeholder", "min_values", "max_values", "required", "default_values", "disabled",
}
_SELECT_FIELDS = (_ROLE_FIELDS - {"default_values"}) | {"options"}


def checked(form: dict[str, Any]) -> list[dict[str, Any]]:
    """The fields of *form*, each with the label and the description it is shown under, or Discord's refusal."""
    only(form, {"custom_id", "title", "components"}, "the form")
    errors = Errors()
    errors.length(("title",), form.get("title"), 1, 45)
    errors.length(("custom_id",), form.get("custom_id"), 1, 100)
    if not 1 <= len(form["components"]) <= MOST_FIELDS:
        errors.add(("components",), "BASE_TYPE_BAD_LENGTH", f"Must be between 1 and {MOST_FIELDS} in length.")
    fields = []
    taken: set[str] = set()
    for at, holder in enumerate(form["components"]):
        where: tuple[str | int, ...] = ("components", at)
        if holder.get("type") == LABEL:
            only(holder, {"type", "id", "label", "description", "component"}, "a labelled field")
            field, where = dict(holder["component"]), (*where, "component")
            label, description = holder.get("label"), holder.get("description")
            if description is not None:
                errors.length(("components", at, "description"), description, 1, 100)
        elif holder.get("type") == ROW and len(holder["components"]) == 1 and holder["components"][0]["type"] == TEXT:
            only(holder, {"type", "id", "components"}, "a row of the form")
            field, where = dict(holder["components"][0]), (*where, "components", 0)
            label, description = field.get("label"), None
        else:
            raise Unknown(f"the form has a part this server does not know: {holder}")
        errors.length((*where, "label"), label, 1, 45)
        _check(field, where, errors)
        if field.get("custom_id") in taken:
            errors.add((*where, "custom_id"), "COMPONENT_CUSTOM_ID_DUPLICATED",
                       "Component custom id cannot be duplicated")
        taken.add(field.get("custom_id"))
        fields.append({**field, "label": label, "description": description, "in_a_label": holder["type"] == LABEL})
    errors.raise_any()
    return fields


def _check(field: dict[str, Any], where: tuple[str | int, ...], errors: Errors) -> None:
    errors.length((*where, "custom_id"), field.get("custom_id"), 1, 100)
    if field["type"] == TEXT:
        only(field, _TEXT_FIELDS, "a text field")
        most = field.get("max_length") or MOST_TEXT
        for name, length, least in (("min_length", field.get("min_length") or 0, 0), ("max_length", most, 1)):
            if not least <= length <= MOST_TEXT:
                errors.add((*where, name), "NUMBER_TYPE_MAX", f"Must be between {least} and {MOST_TEXT}.")
        if field.get("value"):
            errors.length((*where, "value"), field["value"], field.get("min_length") or 0, most)
        if field.get("placeholder"):
            errors.length((*where, "placeholder"), field["placeholder"], 1, 100)
    elif field["type"] in (ROLE_SELECT, SELECT):
        only(field, _ROLE_FIELDS if field["type"] == ROLE_SELECT else _SELECT_FIELDS, "a field to choose in")
        if field.get("disabled"):
            errors.add((*where, "disabled"), "COMPONENT_DISABLED_IN_MODAL", "A field of a form cannot be disabled")
        if field.get("placeholder"):
            errors.length((*where, "placeholder"), field["placeholder"], 1, 150)
        least, most = field.get("min_values", 1), field.get("max_values", 1)
        if not (1 if field.get("required", True) else 0) <= least <= MOST_OPTIONS:
            errors.add((*where, "min_values"), "NUMBER_TYPE_MIN", "A field that is needed takes at least one value")
        if not max(least, 1) <= most <= MOST_OPTIONS:
            errors.add((*where, "max_values"), "NUMBER_TYPE_MAX", f"Must be between {max(least, 1)} and {MOST_OPTIONS}.")
        if field["type"] == SELECT:
            _check_options(field.get("options") or [], (*where, "options"), errors)
    else:
        raise Unknown(f"the form has a field of the kind {field['type']}, which this server does not know")


def _check_options(options: list[dict[str, Any]], where: tuple[str | int, ...], errors: Errors) -> None:
    if not 1 <= len(options) <= MOST_OPTIONS:
        errors.add(where, "BASE_TYPE_BAD_LENGTH", f"Must be between 1 and {MOST_OPTIONS} in length.")
    for at, option in enumerate(options):
        only(option, {"label", "value", "description", "default"}, "a choice of the field")
        for name in ("label", "value"):
            errors.length((*where, at, name), option.get(name), 1, 100)
        if option.get("description") is not None:
            errors.length((*where, at, "description"), option["description"], 1, 100)
    if len({option.get("value") for option in options}) != len(options):
        errors.add(where, "SELECT_COMPONENT_OPTION_VALUE_DUPLICATED", "The specified option value is already used")
