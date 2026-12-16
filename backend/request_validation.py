"""Strict JSON decoding for mutating API routes, before any side effects."""

import json
from functools import cache
from typing import Annotated, TypeVar, TypedDict

from fastapi import HTTPException, Request
from pydantic import Field, TypeAdapter, ValidationError

Body = TypeVar("Body")
# IDs used as SQLite parameters must fit a signed 64-bit integer.
RecordId = Annotated[int, Field(gt=0, le=2**63 - 1)]
NonBlank = Annotated[str, Field(pattern=r"\S")]


class Purpose(TypedDict):
    purpose: NonBlank


class InvalidRequest(Exception):
    """A public correction that never includes submitted data."""


def _reject_constant(value: str):
    # Python's decoder otherwise accepts NaN and Infinity as JSON numbers.
    raise InvalidRequest("Use valid JSON without NaN or Infinity")


@cache
def _adapter(schema):
    return TypeAdapter(schema)


async def read_body(request: Request, schema: type[Body], *, allow_bodyless: bool = False) -> Body:
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if allow_bodyless and not media_type and not await request.body():
        return _adapter(schema).validate_python({}, strict=True)
    if media_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")

    raw = await request.body()
    try:
        body = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        raise InvalidRequest("Invalid JSON body. Send a JSON object") from None
    if not isinstance(body, dict):
        raise InvalidRequest("Body must be a JSON object")

    try:
        return _adapter(schema).validate_python(body, strict=True, extra="forbid")
    except ValidationError as exc:
        # Never return input values, arbitrary dictionary keys or parser details.
        error = exc.errors(include_input=False, include_url=False, include_context=False)[0]
        location = error["loc"]
        if not location or location[0] not in schema.__required_keys__ | schema.__optional_keys__:
            raise InvalidRequest("Unexpected field in JSON object") from None
        field = location[0]
        if field == "accepted_ids":
            raise InvalidRequest("Provide 'accepted_ids' as a list of instructor IDs or objects with "
                                 "'instructor_id' and optional 'fields' lists") from None
        if error["type"] == "extra_forbidden":
            raise InvalidRequest(f"Remove the unexpected field in '{field}'") from None
        if error["type"] == "string_pattern_mismatch":
            raise InvalidRequest(f"Provide non-blank text in '{field}'") from None
        raise InvalidRequest(f"Check '{field}'. {error['msg']}") from None
