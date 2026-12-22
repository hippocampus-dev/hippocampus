import collections.abc
import typing

import pydantic

type Category = typing.Literal[
    "account_number",
    "private_address",
    "private_date",
    "private_email",
    "private_person",
    "private_phone",
    "private_url",
    "secret",
]


class RedactRequest(pydantic.BaseModel):
    text: str
    categories: collections.abc.Sequence[Category] = pydantic.Field(
        description="Categories to redact, leaving what is found of any other as it is"
    )


class RedactResponse(pydantic.BaseModel):
    text: str = pydantic.Field(
        description="`text` of the request with each span found replaced by its category, such as `[REDACTED:SECRET]`"
    )
