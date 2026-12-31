"""The upper limits of node settings, checked when a workflow is saved.

A draft must save while its settings are missing, empty or not finished, so save does not validate a config with its
model; a run does. Save refuses only a value that is over a limit of the model: text too long, too many items, or a
number too large.

The model cannot give this answer for a draft, because it often stops before it measures. A missing setting skips the
size rules of the whole model. `1e400`, `12.5`, `"999"` in a strict setting or a broken character skip the limit of
their own setting. So this module reads the limits from the model and measures the raw value itself.

A message never holds the value of a setting. It names the block, settings and list positions only, because the keys of a
free object (a metadata filter, a schema) are values too. The ID of the block is not hidden: the editor uses it to find
the block.
"""

import json
import math
from collections.abc import Callable, Iterator
from decimal import Decimal, InvalidOperation
from types import UnionType
from typing import Annotated, Any, Union, get_args, get_origin

from annotated_types import Le, MaxLen
from pydantic import BaseModel
from pydantic.fields import FieldInfo

from .conditions import ConditionConfig
from .kb.options import RetrievalOptions
from .models import Node
from .registry import REGISTRY, AgentConfig, LLMConfig
from .request_contracts import ExtractionCheckConfig, FieldRule
from .request_reader import RequestReaderConfig
from .switch import SwitchCase

# Some limits are in a validator or in a pattern of the model, where this module cannot read them. They are repeated
# here, and test_workflow_save_limits.py compares each one with its model, at the limit and one over it.
TEXTS = {
    (ConditionConfig, "options"): list[Annotated[str, MaxLen(1000)]],
    (RetrievalOptions, "filter"): dict[str, Annotated[str, MaxLen(240)]],
    (SwitchCase, "id"): Annotated[str, MaxLen(64)],
}
OUTPUT_SCHEMA_CHARACTERS = 20_000
CLAUDE_TEMPERATURE = 1  # The model declares 2, which is for the other providers.
# Limits on the JSON text of several settings together, in bytes. The inner model names the settings that count.
TOGETHER = {
    FieldRule: ((FieldRule, 20_000),),
    ExtractionCheckConfig: ((ExtractionCheckConfig, 20_000),),
    RequestReaderConfig: ((ExtractionCheckConfig, 20_000), (RequestReaderConfig, 100_000)),
}


def limit_errors(node: Node) -> Iterator[str]:
    """A message for each setting of the node that is over its limit. The node type must be in the registry."""
    for message in _over_model(REGISTRY[node.type].config_model, node.config, ""):
        yield f"{node.id}: {message}."


def _over_model(model: type[BaseModel], config: dict, path: str) -> Iterator[str]:
    for name, field in model.model_fields.items():
        if name in config:
            annotation = next((TEXTS[c, name] for c in model.__mro__ if (c, name) in TEXTS), field.annotation)
            limits = field.metadata
            if issubclass(model, LLMConfig) and name == "temperature" and config.get("provider") == "claude":
                limits = [Le(CLAUDE_TEMPERATURE)]
            yield from _over(annotation, limits, config[name], path + name)
    if model is AgentConfig and _size(_finished(dict, config.get("output_schema")), len) > OUTPUT_SCHEMA_CHARACTERS:
        yield f"{path}output_schema is over its limit of {OUTPUT_SCHEMA_CHARACTERS:,} characters"
    for part, limit in TOGETHER.get(model, ()):
        settings = _with_defaults(part, config)
        if _bytes(settings) > limit:
            largest = max(settings, key=lambda name: _bytes(settings[name]))
            yield (
                f"{path}{largest}, together with the settings that are counted with it, "
                f"is over the limit of {limit:,} bytes"
            )


def _over(annotation: Any, limits: list, value: Any, path: str) -> Iterator[str]:
    """The messages for one value and everything in it. `limits` are the constraints that belong to this value."""
    kind, inner = get_origin(annotation) or annotation, get_args(annotation)
    if kind is Annotated:
        for extra in inner[1:]:
            limits = [*limits, *(extra.metadata if isinstance(extra, FieldInfo) else [extra])]
        yield from _over(inner[0], limits, value, path)
        return
    if kind in (Union, UnionType):
        for choice in inner:
            if choice is not type(None):
                yield from _over(choice, limits, value, path)
        return
    longest = next((limit.max_length for limit in limits if isinstance(limit, MaxLen)), None)
    largest = next((limit.le for limit in limits if isinstance(limit, Le)), None)
    if kind is str and longest is not None:
        size = len(value) if isinstance(value, str) else _size(value, len, ensure_ascii=False)
        if size > longest:
            yield f"{path} is over its limit of {longest:,} characters"
    elif kind in (int, float) and largest is not None and _number(kind, value) > largest:
        yield f"{path} is over its limit of {largest:,}"
    elif longest is not None and isinstance(value, (list, dict)) and len(value) > longest:
        yield f"{path} is over its limit of {longest:,} items"
    elif kind is list and isinstance(value, list):
        for index, item in enumerate(value):
            yield from _over(inner[0], [], item, f"{path}.{index}")
    elif kind is dict and inner and isinstance(value, dict):
        for item in value.values():
            yield from _over(inner[1], [], item, path)
    elif isinstance(kind, type) and issubclass(kind, BaseModel) and isinstance(value, dict):
        yield from _over_model(kind, value, path + ".")


def _number(kind: type, value: Any) -> float | Decimal:
    """The number that is in the value, also when it is text. NaN, which is over no limit, when there is none.

    A run reads the text of a decimal setting as a float, so "2.0000000000000001" is 2. The text of a whole number is
    compared exactly, because a float loses a small excess."""
    if not isinstance(value, str):
        return value if isinstance(value, (int, float)) else math.nan
    try:
        number = float(value)
    except ValueError:
        return math.nan
    if kind is int and not math.isnan(number):
        try:
            return Decimal(value)
        except InvalidOperation:  # An exponent of 19 digits or more. The float is infinity or 0, which is sufficient.
            pass
    return number


def _size(value: Any, measure: Callable[[str], int], **form: Any) -> int:
    """The size of the JSON text of a value: as it arrives or as it is stored, whichever is larger.

    Storage writes null for NaN and for infinity. NaN becomes longer, so a setting at its limit could not be saved again.
    Infinity becomes shorter, but it arrives over the limit."""
    text = json.dumps(value, **form)
    if "NaN" not in text:
        return measure(text)
    stored = json.dumps(json.loads(text, parse_constant=lambda _: None), **form)
    return max(measure(text), measure(stored))


def _bytes(value: Any) -> int:
    """The size of a value as request_contracts.bounded_json counts it. A broken character has a size too."""
    return _size(
        value, lambda text: len(text.encode("utf-8", "surrogatepass")), ensure_ascii=False, separators=(",", ":")
    )


def _with_defaults(model: type[BaseModel], config: dict) -> dict:
    """The settings of the model as it counts them: with the default of each one that is not in the config."""
    settings = {}
    for name, field in model.model_fields.items():
        if name in config:
            settings[name] = _finished(field.annotation, config[name])
        elif not field.is_required():
            settings[name] = field.get_default(call_default_factory=True)
    return settings


def _finished(annotation: Any, value: Any) -> Any:
    """The value for a size count. The editor saves a list or an object as text while its JSON is not finished, with
    all its line breaks and indents. Such a text counts without white space, because its finished JSON has none."""
    kind, inner = get_origin(annotation) or annotation, get_args(annotation)
    if kind in (list, dict) and isinstance(value, str):
        size = len("".join(value.split()).encode("utf-8", "surrogatepass"))
        return "x" * (size - 2)  # Its JSON text, with two quotation marks, has that size.
    if kind is list and isinstance(value, list) and isinstance(inner[0], type) and issubclass(inner[0], BaseModel):
        return [_with_defaults(inner[0], item) if isinstance(item, dict) else item for item in value]
    return value
