"""Compact JSON tool output that always stays valid when it is shortened."""
from __future__ import annotations

import json
from typing import Any

DEFAULT_MAX_CHARS = 20_000


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _result_lists(node: Any, path: str, minimum: int, *, nested: bool) -> list[tuple[str, list[Any]]]:
    """Lists with more than `minimum` items; `nested` also looks inside list items."""
    found: list[tuple[str, list[Any]]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            found += _result_lists(value, f"{path}.{key}" if path else str(key), minimum, nested=nested)
    elif isinstance(node, list):
        if len(node) > minimum:
            found.append((path, node))
        if nested:
            for index, value in enumerate(node):
                found += _result_lists(value, f"{path}[{index}]", minimum, nested=True)
    return found


def fit(value: dict[str, Any], max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Serialize `value`, dropping whole list items from the end until it fits.

    Items are never cut in half. The largest result list shrinks first and keeps
    at least one item; only then do lists inside the results shrink.
    """
    text = dumps(value)
    if len(text) <= max_chars:
        return text
    value = json.loads(text)
    budget = max(200, max_chars - 250)
    size = len(text)
    omitted: dict[str, int] = {}
    for minimum, nested in ((1, False), (1, True), (0, True)):
        while size > budget:
            lists = _result_lists(value, "", minimum, nested=nested)
            if not lists:
                break
            path, items = max(lists, key=lambda item: len(dumps(item[1])))
            size -= len(dumps(items.pop())) + 1
            omitted[path] = omitted.get(path, 0) + 1
    if len(omitted) > 5:
        omitted = {"items": sum(omitted.values())}
    value["_truncated"] = {
        "omitted": omitted,
        "hint": f"Shortened to about {max_chars} characters. Pass a larger max_chars for more, or narrow the query.",
    }
    return dumps(value)
