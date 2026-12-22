import http

import httpx

import memory_bank.exceptions


class Redactor:
    base_url: str

    def __init__(self, base_url: str):
        self.base_url = base_url

    async def redact(self, text: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=300) as client:
                response = await client.post(
                    f"{self.base_url}/v1/redact",
                    json={"text": text, "categories": ["account_number", "secret"]},
                )
                response.raise_for_status()
        except httpx.TransportError as e:
            raise memory_bank.exceptions.RetryableError(e) from e
        except httpx.HTTPStatusError as e:
            match e.response.status_code:
                case (
                    http.HTTPStatus.BAD_GATEWAY
                    | http.HTTPStatus.SERVICE_UNAVAILABLE
                    | http.HTTPStatus.GATEWAY_TIMEOUT
                ):
                    raise memory_bank.exceptions.RetryableError(e) from e
            raise e
        return response.json()["text"]
