import asyncio
import collections.abc
import secrets
import time
import typing

import aiohttp
import aiohttp.client_exceptions
import google.oauth2.credentials
import redis.asyncio
import slack_bolt.async_app
import slack_bolt.context.ack.async_ack

import bot.slack
import bot.slack.i18n
import bot.telemetry
import cortex.exceptions

# https://www.rfc-editor.org/rfc/rfc8628#section-3.4
_DEVICE_CODE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:device_code"

_ALLOW_ACTION_ID = "google-authorization-allow"
_CONFIRM_ACTION_ID = "google-authorization-confirm"
_DENY_ACTION_ID = "google-authorization-deny"

_redis_client: redis.asyncio.Redis | None = None


def _confirmed_key(authorization_id: str) -> str:
    return f"google-authorization-confirmed:{authorization_id}"


def _denied_key(authorization_id: str) -> str:
    return f"google-authorization-denied:{authorization_id}"


async def register(
    bolt: slack_bolt.async_app.AsyncApp,
    redis_client: redis.asyncio.Redis,
    timeout_seconds: int,
):
    global _redis_client
    _redis_client = redis_client

    @bolt.action(_ALLOW_ACTION_ID)
    async def handle_allow(ack: slack_bolt.context.ack.async_ack.AsyncAck):
        # The button carries a url, so Slack opens the consent page without the app doing anything
        await ack()

    @bolt.action(_CONFIRM_ACTION_ID)
    async def handle_confirm(
        ack: slack_bolt.context.ack.async_ack.AsyncAck,
        body: collections.abc.Mapping[str, typing.Any],
    ):
        await ack()

        await redis_client.set(
            _confirmed_key(body["actions"][0]["value"]), 1, ex=timeout_seconds
        )

    @bolt.action(_DENY_ACTION_ID)
    async def handle_deny(
        ack: slack_bolt.context.ack.async_ack.AsyncAck,
        body: collections.abc.Mapping[str, typing.Any],
    ):
        await ack()

        # The request that is waiting may be in another process, so the answer goes through Redis
        await redis_client.set(
            _denied_key(body["actions"][0]["value"]), 1, ex=timeout_seconds
        )


class UserGoogleCredentialsProvider:
    oauth_bridge_url: str
    timeout_seconds: int
    lock: asyncio.Lock
    credentials: dict[frozenset[str], google.oauth2.credentials.Credentials | None]
    confirmations: dict[
        tuple[frozenset[str], str], google.oauth2.credentials.Credentials | None
    ]

    def __init__(
        self,
        oauth_bridge_url: str,
        timeout_seconds: int,
    ):
        self.oauth_bridge_url = oauth_bridge_url
        self.timeout_seconds = timeout_seconds
        self.lock = asyncio.Lock()
        self.credentials = {}
        self.confirmations = {}

    async def __call__(
        self,
        context: bot.slack.SlackContext,
        scopes: collections.abc.Sequence[str],
        target: str,
    ) -> google.oauth2.credentials.Credentials | None:
        async with self.lock:
            if (frozenset(scopes), target) in self.confirmations:
                return self.confirmations[(frozenset(scopes), target)]

            # One authorization covers everything the same request reads with the same scopes
            if frozenset(scopes) in self.credentials:
                authorized = self.credentials[frozenset(scopes)]
                if authorized is None:
                    return None
                authorization_id = secrets.token_urlsafe(32)
                posted = await bot.slack.RetryableAsyncWebClient(
                    context.original_client
                ).chat_postEphemeral(  # Tier 4 (100+ per minute)
                    channel=context.event["channel"],
                    thread_ts=context.event.get("thread_ts") or context.event["ts"],
                    user=context.user["id"],
                    text=bot.slack.i18n.translate(
                        "Read {target} with your own permission?",
                        locale=context.locale,
                    ).format(
                        target=target,
                    ),
                    blocks=[
                        {
                            "type": "section",
                            "text": {
                                "type": "mrkdwn",
                                "text": bot.slack.i18n.translate(
                                    "Read {target} with your own permission?\nThe answer posted to this thread may include information that only you can see.",
                                    locale=context.locale,
                                ).format(
                                    target=target,
                                ),
                            },
                        },
                        {
                            "type": "actions",
                            "elements": [
                                {
                                    "type": "button",
                                    "style": "primary",
                                    "text": {
                                        "type": "plain_text",
                                        "text": bot.slack.i18n.translate(
                                            "Allow",
                                            locale=context.locale,
                                        ),
                                    },
                                    "action_id": _CONFIRM_ACTION_ID,
                                    "value": authorization_id,
                                },
                                {
                                    "type": "button",
                                    "text": {
                                        "type": "plain_text",
                                        "text": bot.slack.i18n.translate(
                                            "Skip",
                                            locale=context.locale,
                                        ),
                                    },
                                    "action_id": _DENY_ACTION_ID,
                                    "value": authorization_id,
                                },
                            ],
                        },
                    ],
                )

                confirmed = False
                answered = False
                deadline = (
                    time.monotonic() + self.timeout_seconds
                    if posted is not None
                    else time.monotonic()
                )
                while time.monotonic() < deadline:
                    await asyncio.sleep(1)

                    if await _redis_client.exists(_confirmed_key(authorization_id)):
                        confirmed = True
                        answered = True
                        break
                    if await _redis_client.exists(_denied_key(authorization_id)):
                        answered = True
                        break

                await _redis_client.delete(
                    _confirmed_key(authorization_id), _denied_key(authorization_id)
                )

                if not answered:
                    self.credentials[frozenset(scopes)] = None
                self.confirmations[(frozenset(scopes), target)] = (
                    authorized if confirmed else None
                )
                return self.confirmations[(frozenset(scopes), target)]

            authorized: google.oauth2.credentials.Credentials | None = None
            skipped = False
            # The device code must not reach the browser, so the button carries this instead
            authorization_id = secrets.token_urlsafe(32)
            timeout = aiohttp.ClientTimeout(total=30)
            async with aiohttp.ClientSession(
                timeout=timeout, trust_env=True
            ) as session:
                try:
                    async with session.post(
                        f"{self.oauth_bridge_url}/device/code",
                        # https://developers.google.com/identity/openid-connect/openid-connect says the email scope adds the email claim that identifies who consented
                        data={"scope": " ".join([*scopes, "openid", "email"])},
                    ) as response:
                        if response.status != 200:
                            e = ValueError(
                                f"invalid response status: {response.status}"
                            )
                            match response.status:
                                case 409 | 429 | 502 | 503 | 504:
                                    raise cortex.exceptions.RetryableError(e) from e
                            raise e
                        device_code_response = await response.json()

                    device_code = device_code_response["device_code"]
                    interval = device_code_response["interval"]

                    # Slack delivers the button actions to the app that posted the message, and client may belong to another app
                    posted = await bot.slack.RetryableAsyncWebClient(
                        context.original_client
                    ).chat_postEphemeral(  # Tier 4 (100+ per minute)
                        channel=context.event["channel"],
                        thread_ts=context.event.get("thread_ts") or context.event["ts"],
                        user=context.user["id"],
                        text=bot.slack.i18n.translate(
                            "The shared account cannot read {target}.",
                            locale=context.locale,
                        ).format(
                            target=target,
                        ),
                        blocks=[
                            {
                                "type": "section",
                                "text": {
                                    "type": "mrkdwn",
                                    "text": bot.slack.i18n.translate(
                                        "The shared account cannot read {target}.\nConfirm that the page shows the code `{user_code}`.\nThe answer posted to this thread may include information that only you can see.",
                                        locale=context.locale,
                                    ).format(
                                        target=target,
                                        user_code=device_code_response["user_code"],
                                    ),
                                },
                            },
                            {
                                "type": "actions",
                                "elements": [
                                    {
                                        "type": "button",
                                        "style": "primary",
                                        "text": {
                                            "type": "plain_text",
                                            "text": bot.slack.i18n.translate(
                                                "Allow with my own permission",
                                                locale=context.locale,
                                            ),
                                        },
                                        "url": device_code_response[
                                            "verification_uri_complete"
                                        ],
                                        "action_id": _ALLOW_ACTION_ID,
                                    },
                                    {
                                        "type": "button",
                                        "text": {
                                            "type": "plain_text",
                                            "text": bot.slack.i18n.translate(
                                                "Skip",
                                                locale=context.locale,
                                            ),
                                        },
                                        "action_id": _DENY_ACTION_ID,
                                        "value": authorization_id,
                                    },
                                ],
                            },
                        ],
                    )

                    # RetryableAsyncWebClient returns None for user_not_in_channel and the other errors it ignores
                    deadline = (
                        time.monotonic() + self.timeout_seconds
                        if posted is not None
                        else time.monotonic()
                    )
                    while time.monotonic() < deadline:
                        await asyncio.sleep(interval)

                        if await _redis_client.exists(_denied_key(authorization_id)):
                            skipped = True
                            break

                        try:
                            async with session.post(
                                f"{self.oauth_bridge_url}/token",
                                data={
                                    "grant_type": _DEVICE_CODE_GRANT_TYPE,
                                    "device_code": device_code,
                                },
                            ) as response:
                                if response.status == 200:
                                    token_response = await response.json()
                                    # https://developers.google.com/identity/protocols/oauth2/resources/granular-permissions says the user can grant only some of the requested scopes
                                    if missing := set(scopes) - set(
                                        token_response["scope"].split()
                                    ):
                                        raise ValueError(
                                            f"required scopes not granted: {missing}"
                                        )
                                    authorized = google.oauth2.credentials.Credentials(
                                        token=token_response["access_token"],
                                    )
                                    break

                                # Every outcome the flow defines is reported as 400 with a JSON body
                                if response.status != 400:
                                    bot.telemetry.logger.error(
                                        ValueError(
                                            f"invalid response status: {response.status}"
                                        )
                                    )
                                    break

                                token_response = await response.json()
                                match token_response.get("error"):
                                    case "authorization_pending":
                                        continue
                                    case "slow_down":
                                        interval = token_response["interval"]
                                        continue
                                    case "access_denied":
                                        skipped = True
                                        break
                                    case "expired_token":
                                        break
                                bot.telemetry.logger.error(
                                    ValueError(
                                        f"authorization failed: {token_response.get('error')}"
                                    )
                                )
                                break
                        except (
                            aiohttp.ClientConnectionError,  # ECONNREFUSED, EPIPE, ECONNRESET
                            aiohttp.client_exceptions.ServerDisconnectedError,
                            asyncio.TimeoutError,
                        ) as e:
                            # Retrying the whole event here would issue a second link while the user is on the first
                            bot.telemetry.logger.warning(e)

                    # The link can be forwarded, so whoever consents may not be the requester
                    if authorized is not None:
                        async with session.get(
                            "https://openidconnect.googleapis.com/v1/userinfo",
                            headers={"Authorization": f"Bearer {authorized.token}"},
                        ) as response:
                            if response.status != 200:
                                raise ValueError(
                                    f"invalid response status: {response.status}"
                                )
                            if (await response.json())[
                                "email"
                            ].casefold() != context.user["profile"].get(
                                "email", ""
                            ).casefold():
                                raise ValueError(
                                    "authorized account does not match the requester"
                                )
                except (
                    aiohttp.ClientConnectionError,  # ECONNREFUSED, EPIPE, ECONNRESET
                    aiohttp.client_exceptions.ServerDisconnectedError,
                    asyncio.TimeoutError,
                ) as e:
                    raise cortex.exceptions.RetryableError(e) from e
                except ValueError as e:
                    authorized = None
                    bot.telemetry.logger.error(e)

            await _redis_client.delete(_denied_key(authorization_id))

            if not skipped:
                self.credentials[frozenset(scopes)] = authorized
            self.confirmations[(frozenset(scopes), target)] = authorized
            return authorized
