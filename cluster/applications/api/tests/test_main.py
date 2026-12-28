import asyncio
import base64
import json
import os
import unittest
import unittest.mock

import fastapi.datastructures
import fastapi.testclient
import numpy

# pydantic-settings resolves .env against the working directory, so nothing here relies on it.
for name, value in {
    "REDIS_HOST": "localhost",
    "REDIS_PORT": "6379",
    "GITHUB_TOKEN": "test",
    "SLACK_BOT_TOKEN": "test",
    "GOOGLE_CLIENT_ID": "test",
    "GOOGLE_CLIENT_SECRET": "test",
    "GOOGLE_PRE_ISSUED_REFRESH_TOKEN": "test",
}.items():
    os.environ.setdefault(name, value)

import api.anthropic.model
import api.realtime_group
import api.sse_buffer
import cortex.llm.openai.model
import cortex.rate_limit
import main
import openai.types.chat
import openai.types.responses
import websockets.asyncio.client

SAMPLE_RATE = 24000
SAMPLES_PER_FRAME = SAMPLE_RATE * api.realtime_group.FRAME_MILLISECONDS // 1000
WINDOW_SECONDS = 1
WINDOW_FRAMES = WINDOW_SECONDS * 1000 // api.realtime_group.FRAME_MILLISECONDS
AUDIO_FRAMES = WINDOW_FRAMES * 2
RECHECK_SECONDS = 0.01
TIMEOUT_SECONDS = 5

SESSION_UPDATE = json.dumps(
    {
        "type": "session.update",
        "session": {
            "audio": {"input": {"format": {"type": "audio/pcm", "rate": SAMPLE_RATE}}}
        },
    }
)


def speech(frames: int, seed: int) -> numpy.ndarray:
    generator = numpy.random.default_rng(seed)
    levels = numpy.repeat(generator.uniform(200, 8000, frames), SAMPLES_PER_FRAME)
    noise = generator.normal(size=frames * SAMPLES_PER_FRAME)
    return numpy.clip(levels * noise, -32000, 32000).astype(numpy.int16)


def audio_append(samples: numpy.ndarray, gain: float = 1.0) -> str:
    payload = base64.b64encode((samples * gain).astype(numpy.int16).tobytes()).decode()
    return json.dumps({"type": "input_audio_buffer.append", "audio": payload})


def response_event(event_type: str) -> str:
    if event_type == "response.done":
        return json.dumps(
            {
                "type": "response.done",
                "response": {
                    "usage": {
                        "input_tokens": 1,
                        "output_tokens": 1,
                        "input_token_details": {"audio_tokens": 1},
                        "output_token_details": {"audio_tokens": 1},
                    }
                },
            }
        )
    return json.dumps({"type": event_type})


class ClientGone(Exception):
    pass


class FakeWebSocket:
    def __init__(self, path):
        self.scope = {"subprotocols": []}
        self.headers = {}
        self.url = fastapi.datastructures.URL(f"ws://testserver{path}")
        self.accepted = False
        self.sent = []
        self.inbox = asyncio.Queue()
        self.gone = False

    async def accept(self, subprotocol=None):
        self.accepted = True

    async def send_text(self, message):
        self.sent.append(message)

    async def iter_text(self):
        # a closed socket keeps failing, so a second pass over it must not block
        if self.gone:
            raise ClientGone
        while True:
            message = await self.inbox.get()
            if message is None:
                self.gone = True
                raise ClientGone
            yield message

    def send_from_client(self, message):
        self.inbox.put_nowait(message)

    def disconnect(self):
        self.inbox.put_nowait(None)

    def received_types(self):
        return [json.loads(message)["type"] for message in self.sent]


class FakeUpstream:
    def __init__(self):
        self.received = []
        self.outbox = asyncio.Queue()
        self.closed = False

    async def send(self, message):
        self.received.append(message)

    def __aiter__(self):
        return self

    async def __anext__(self):
        return await self.outbox.get()

    def deliver(self, message):
        self.outbox.put_nowait(message)

    def received_types(self):
        return [json.loads(message)["type"] for message in self.received]


class FakeRateLimiter(cortex.rate_limit.RateLimiter):
    async def take(self, key, amount):
        pass

    async def remaining(self, key, limit):
        return cortex.rate_limit.RateLimitInfo(
            limit=limit, remaining=limit, reset_timestamp=0
        )


class RecordingRateLimiter(FakeRateLimiter):
    def __init__(self):
        self.taken = []

    async def take(self, key, amount):
        # The amount is a price ratio, so float error is rounded away
        self.taken.append((key, round(amount, 6)))


class FakeRedis:
    def __init__(self):
        self.data = {}

    def pipeline(self, transaction):
        commands = []

        class Pipeline:
            def __getattr__(_, name):
                return lambda *args, **kwargs: commands.append((name, args, kwargs))

            async def execute(_):
                return [
                    await getattr(self, name)(*args, **kwargs)
                    for name, args, kwargs in commands
                ]

        return Pipeline()

    async def hsetnx(self, key, field, value):
        fields = self.data.setdefault(key, {})
        if field in fields:
            return 0
        fields[field] = str(value)
        return 1

    async def hgetall(self, key):
        return dict(self.data.get(key, {}))

    async def hset(self, key, mapping):
        self.data.setdefault(key, {}).update(
            {field: str(value) for field, value in mapping.items()}
        )

    async def expire(self, key, seconds):
        return True

    async def set(self, key, value, ex, get):
        previous = self.data.get(key)
        self.data[key] = str(value)
        return previous


def tokens_of(cost):
    return round(cost / main.s.model.prices["price_per_prompt"], 6)


def session_event(event_type, transcription):
    return json.dumps(
        {
            "type": event_type,
            "session": {"audio": {"input": {"transcription": transcription}}},
        }
    )


class TestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.upstreams = []
        self.connections = []
        self.urls = []

        async def connect(url, **kwargs):
            self.urls.append(url)
            upstream = FakeUpstream()
            self.upstreams.append(upstream)
            try:
                yield upstream
            finally:
                upstream.closed = True

        self.overrides = {
            "realtime_group_window_seconds": WINDOW_SECONDS,
            "realtime_group_recheck_seconds": RECHECK_SECONDS,
        }
        self.restore = {name: getattr(main.s, name) for name in self.overrides}
        for name, value in self.overrides.items():
            setattr(main.s, name, value)

        main.global_realtime_groups = None
        main.global_rate_limiter = FakeRateLimiter()
        self.patch = unittest.mock.patch.object(
            websockets.asyncio.client, "connect", connect
        )
        self.patch.start()

    async def asyncTearDown(self):
        for task in self.connections:
            task.cancel()
        for task in self.connections:
            try:
                await task
            except asyncio.CancelledError:
                pass
        self.patch.stop()
        for name, value in self.restore.items():
            setattr(main.s, name, value)
        main.global_realtime_groups = None
        main.global_rate_limiter = None

    async def until(self, condition):
        async with asyncio.timeout(TIMEOUT_SECONDS):
            while not condition():
                await asyncio.sleep(RECHECK_SECONDS)

    async def open_connection(self, user, path="/v1/realtime"):
        websocket = FakeWebSocket(path)
        # the endpoint is called directly, so the header and query FastAPI would resolve are passed here
        self.connections.append(
            asyncio.create_task(
                main.realtime(
                    websocket,
                    cortex.llm.openai.model.RealtimeModel.GPT_REALTIME_TRANSLATE
                    if path == "/v1/realtime/translations"
                    else cortex.llm.openai.model.RealtimeModel.GPT_REALTIME_MINI,
                    user,
                    None,
                )
            )
        )
        await self.until(lambda: len(self.upstreams) == len(self.connections))
        return websocket

    async def send_audio(self, websocket, samples, gain=1.0):
        websocket.send_from_client(SESSION_UPDATE)
        websocket.send_from_client(audio_append(samples, gain))

    async def pair_on_the_same_audio(self, seed):
        source = speech(AUDIO_FRAMES, seed=seed)

        first = await self.open_connection("first")
        await self.send_audio(first, source)

        second = await self.open_connection("second")
        await self.send_audio(second, source, gain=0.4)
        await self.until(lambda: len(main.get_realtime_groups().groups) == 2)
        await self.until(
            lambda: all(
                group.envelope.is_full()
                for group in main.get_realtime_groups().groups.values()
            )
        )
        # the matcher only looks every RECHECK_SECONDS, and a response.done consumed before it has looked leaves nothing to switch on
        await asyncio.sleep(RECHECK_SECONDS * 5)
        return first, second

    async def settle_the_pair(self, websockets_):
        # completing a response on both lets whichever one is allowed to join do so
        for upstream in self.upstreams[:2]:
            upstream.deliver(response_event("response.done"))
        await self.until(lambda: len(main.get_realtime_groups().groups) == 1)

        joined = next(i for i in (0, 1) if self.upstreams[i].closed)
        return joined, 1 - joined, websockets_[joined], websockets_[1 - joined]

    async def test_one_upstream_serves_both_connections(self):
        pair = await self.pair_on_the_same_audio(seed=1)
        joined, kept, follower, feeder = await self.settle_the_pair(pair)

        self.upstreams[kept].deliver(response_event("response.output_audio.delta"))
        await self.until(
            lambda: "response.output_audio.delta" in follower.received_types()
        )

        self.assertEqual(len(self.upstreams), 2)
        self.assertTrue(self.upstreams[joined].closed)
        self.assertFalse(self.upstreams[kept].closed)
        self.assertIn("response.output_audio.delta", feeder.received_types())

    async def test_a_late_joiner_receives_events_at_its_own_position(self):
        source = speech(WINDOW_FRAMES * 3, seed=9)

        feeder = await self.open_connection("feeder")
        await self.send_audio(feeder, source)

        # joined a window late and still a little behind, so it can only follow
        follower = await self.open_connection("follower")
        await self.send_audio(
            follower,
            source[WINDOW_FRAMES * SAMPLES_PER_FRAME : -5 * SAMPLES_PER_FRAME],
            gain=0.4,
        )
        await self.until(lambda: len(main.get_realtime_groups().groups) == 2)

        self.upstreams[1].deliver(response_event("response.done"))
        await self.until(lambda: self.upstreams[1].closed)
        before = len(follower.sent)

        self.upstreams[0].deliver(response_event("response.output_audio.delta"))
        await asyncio.sleep(RECHECK_SECONDS * 10)
        self.assertEqual(
            len(follower.sent), before, "released before the audio arrived"
        )

        follower.send_from_client(
            audio_append(source[-5 * SAMPLES_PER_FRAME :], gain=0.4)
        )
        await self.until(
            lambda: "response.output_audio.delta" in follower.received_types()
        )

    async def test_only_one_of_two_matching_connections_gives_up_its_upstream(self):
        pair = await self.pair_on_the_same_audio(seed=8)
        await self.settle_the_pair(pair)

        self.assertEqual(sum(1 for upstream in self.upstreams if upstream.closed), 1)
        self.assertEqual(len(self.upstreams), 2)

    async def test_the_switch_waits_for_the_response_to_finish(self):
        pair = await self.pair_on_the_same_audio(seed=2)

        # a response is already streaming on both when the match becomes available
        for upstream in self.upstreams[:2]:
            upstream.deliver(response_event("response.created"))
            for _ in range(3):
                upstream.deliver(response_event("response.output_audio.delta"))
            upstream.deliver(response_event("response.done"))

        await self.until(lambda: len(main.get_realtime_groups().groups) == 1)
        joined = next(i for i in (0, 1) if self.upstreams[i].closed)

        received = pair[joined].received_types()
        self.assertEqual(received.count("response.output_audio.delta"), 3)
        self.assertEqual(received[-1], "response.done")

    async def test_the_follower_takes_over_when_the_feeder_leaves(self):
        pair = await self.pair_on_the_same_audio(seed=3)
        _, _, follower, feeder = await self.settle_the_pair(pair)

        feeder.disconnect()
        await self.until(lambda: len(self.upstreams) > 2)

        taken_over = self.upstreams[-1]
        taken_over.deliver(response_event("response.output_audio.delta"))
        await self.until(
            lambda: "response.output_audio.delta" in follower.received_types()
        )
        self.assertFalse(taken_over.closed)

    async def test_a_settings_change_drops_a_pending_match(self):
        pair = await self.pair_on_the_same_audio(seed=10)
        # let one of them line up a match that has not been acted on yet
        await asyncio.sleep(RECHECK_SECONDS * 10)

        changed = json.loads(SESSION_UPDATE)
        changed["session"]["instructions"] = "translate"
        for websocket in pair:
            websocket.send_from_client(json.dumps(changed))
        await asyncio.sleep(RECHECK_SECONDS * 10)

        for upstream in self.upstreams[:2]:
            upstream.deliver(response_event("response.done"))
        await asyncio.sleep(RECHECK_SECONDS * 20)

        self.assertEqual(len(self.upstreams), 2)

    async def test_a_connection_alone_keeps_its_own_upstream(self):
        alone = await self.open_connection("alone")
        await self.send_audio(alone, speech(AUDIO_FRAMES, seed=4))

        self.upstreams[0].deliver(response_event("response.done"))
        await self.until(lambda: "response.done" in alone.received_types())

        self.assertEqual(len(self.upstreams), 1)
        self.assertFalse(self.upstreams[0].closed)

    async def test_unrelated_audio_never_joins(self):
        feeder = await self.open_connection("feeder")
        await self.send_audio(feeder, speech(AUDIO_FRAMES, seed=5))

        other = await self.open_connection("other")
        await self.send_audio(other, speech(AUDIO_FRAMES, seed=6))
        await self.until(lambda: len(main.get_realtime_groups().groups) == 2)

        self.upstreams[1].deliver(response_event("response.done"))
        await self.until(lambda: "response.done" in other.received_types())

        self.assertFalse(self.upstreams[1].closed)
        self.assertEqual(feeder.received_types(), [])

    async def test_translations_share_one_upstream_without_a_response_boundary(self):
        source = speech(AUDIO_FRAMES, seed=11)
        pair = []
        for user, gain in (("first", 1.0), ("second", 0.4)):
            websocket = await self.open_connection(user, "/v1/realtime/translations")
            websocket.send_from_client(
                json.dumps(
                    {
                        "type": "session.update",
                        "session": {"audio": {"output": {"language": "ja"}}},
                    }
                )
            )
            websocket.send_from_client(
                json.dumps(
                    {
                        "type": "session.input_audio_buffer.append",
                        "audio": base64.b64encode(
                            (source * gain).astype(numpy.int16).tobytes()
                        ).decode(),
                    }
                )
            )
            pair.append(websocket)

        await self.until(
            lambda: sum(upstream.closed for upstream in self.upstreams) == 1
        )
        joined = next(i for i in (0, 1) if self.upstreams[i].closed)

        self.upstreams[1 - joined].deliver(response_event("session.closed"))
        self.upstreams[1 - joined].deliver(
            response_event("session.output_transcript.delta")
        )
        await self.until(
            lambda: "session.output_transcript.delta" in pair[joined].received_types()
        )
        self.assertNotIn("session.closed", pair[joined].received_types())
        self.assertEqual(len(self.upstreams), 2)

        pair[joined].send_from_client(json.dumps({"type": "session.close"}))
        await self.until(lambda: "session.closed" in pair[joined].received_types())

    async def test_non_pcm_audio_is_never_grouped(self):
        alone = await self.open_connection("alone")
        alone.send_from_client(
            json.dumps(
                {
                    "type": "session.update",
                    "session": {
                        "audio": {
                            "input": {
                                "format": {"type": "audio/g711_ulaw", "rate": 8000}
                            }
                        }
                    },
                }
            )
        )
        alone.send_from_client(audio_append(speech(AUDIO_FRAMES, seed=7)))

        self.upstreams[0].deliver(response_event("response.done"))
        await self.until(lambda: "response.done" in alone.received_types())

        self.assertEqual(main.get_realtime_groups().groups, {})

    async def test_each_response_done_is_charged_once(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter

        websocket = await self.open_connection("user")
        for _ in range(2):
            self.upstreams[0].deliver(response_event("response.done"))
        await self.until(lambda: len(websocket.sent) == 2)

        self.assertEqual(rate_limiter.taken, [("user", 15), ("user", 15)])

    async def test_a_transcription_is_priced_by_the_model_the_upstream_confirmed(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter
        confirmed = cortex.llm.openai.model.TranscriptionModel.GPT_4O_TRANSCRIBE

        websocket = await self.open_connection("user")
        self.upstreams[0].deliver(
            session_event("session.created", {"model": confirmed.value})
        )
        await self.until(lambda: len(websocket.sent) == 1)

        # the upstream rejects this one, so it never answers with session.updated
        websocket.send_from_client(session_event("session.update", None))
        await self.until(lambda: "session.update" in self.upstreams[0].received_types())

        self.upstreams[0].deliver(
            json.dumps(
                {
                    "type": "conversation.item.input_audio_transcription.completed",
                    "item_id": "item_1",
                    "usage": {"type": "duration", "seconds": 60},
                }
            )
        )
        await self.until(lambda: len(websocket.sent) == 2)

        self.assertEqual(
            rate_limiter.taken,
            [("user", tokens_of(60 * confirmed.prices["price_per_second"]))],
        )

    async def test_a_transcription_is_priced_by_the_model_it_was_committed_under(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter
        committed = cortex.llm.openai.model.TranscriptionModel.GPT_4O_TRANSCRIBE

        websocket = await self.open_connection("user")
        delivered = [
            session_event("session.created", {"model": committed.value}),
            json.dumps({"type": "input_audio_buffer.committed", "item_id": "item_1"}),
            session_event(
                "session.updated",
                {
                    "model": cortex.llm.openai.model.TranscriptionModel.GPT_4O_MINI_TRANSCRIBE.value
                },
            ),
            json.dumps(
                {
                    "type": "conversation.item.input_audio_transcription.completed",
                    "item_id": "item_1",
                    "usage": {"type": "duration", "seconds": 60},
                }
            ),
        ]
        for message in delivered:
            self.upstreams[0].deliver(message)
        await self.until(lambda: len(websocket.sent) == len(delivered))

        self.assertEqual(
            rate_limiter.taken,
            [("user", tokens_of(60 * committed.prices["price_per_second"]))],
        )

    async def test_translated_audio_is_priced_with_the_confirmed_transcription(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter
        confirmed = cortex.llm.openai.model.TranscriptionModel.GPT_LIVE_TRANSCRIBE

        websocket = await self.open_connection("user", "/v1/realtime/translations")
        self.upstreams[0].deliver(
            session_event("session.created", {"model": confirmed.value})
        )
        await self.until(lambda: len(websocket.sent) == 1)

        websocket.send_from_client(
            json.dumps(
                {
                    "type": "session.input_audio_buffer.append",
                    "audio": base64.b64encode(
                        speech(WINDOW_FRAMES, seed=12).tobytes()
                    ).decode(),
                }
            )
        )
        websocket.disconnect()
        await self.until(self.connections[0].done)

        self.assertEqual(
            rate_limiter.taken,
            [
                (
                    "user",
                    tokens_of(
                        WINDOW_SECONDS
                        * (
                            cortex.llm.openai.model.RealtimeModel.GPT_REALTIME_TRANSLATE.prices[
                                "price_per_second"
                            ]
                            + confirmed.prices["price_per_second"]
                        )
                    ),
                )
            ],
        )

    async def test_a_response_done_without_usage_keeps_the_session_charging(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter
        transcription = cortex.llm.openai.model.TranscriptionModel.GPT_4O_TRANSCRIBE

        websocket = await self.open_connection("user")
        delivered = [
            session_event("session.created", {"model": transcription.value}),
            json.dumps({"type": "input_audio_buffer.committed", "item_id": "item_1"}),
            json.dumps({"type": "response.done", "response": {"usage": None}}),
            json.dumps(
                {
                    "type": "conversation.item.input_audio_transcription.completed",
                    "item_id": "item_1",
                    "usage": {"type": "duration", "seconds": 60},
                }
            ),
        ]
        for message in delivered:
            self.upstreams[0].deliver(message)
        await self.until(lambda: len(websocket.sent) == len(delivered))

        self.assertEqual(
            rate_limiter.taken,
            [
                ("user", 0),
                ("user", tokens_of(60 * transcription.prices["price_per_second"])),
            ],
        )

    async def test_an_intent_is_sent_upstream_as_one_query_parameter(self):
        websocket = FakeWebSocket("/v1/realtime")
        self.connections.append(
            asyncio.create_task(
                main.realtime(
                    websocket,
                    cortex.llm.openai.model.RealtimeModel.GPT_REALTIME_MINI,
                    "user",
                    "transcription",
                )
            )
        )
        await self.until(lambda: len(self.upstreams) == 1)

        self.assertEqual(
            self.urls, ["wss://api.openai.com/v1/realtime?intent=transcription"]
        )

    def test_an_unknown_intent_is_rejected(self):
        with (
            self.assertRaises(fastapi.WebSocketDisconnect) as raised,
            fastapi.testclient.TestClient(main.app).websocket_connect(
                "/v1/realtime?intent=%26model%3Dgpt-realtime-2.1"
            ),
        ):
            pass

        self.assertEqual(raised.exception.code, fastapi.status.WS_1008_POLICY_VIOLATION)
        self.assertEqual(self.urls, [])

    async def test_live_charges_the_tool_calls_of_a_delegated_response(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter

        websocket = FakeWebSocket("/v1/live/sessions")
        self.connections.append(asyncio.create_task(main.live(websocket, "user")))
        await self.until(lambda: len(self.upstreams) == 1)

        def delegated(event):
            return json.dumps(
                {"type": "response.event", "delegation_id": "del_1", "event": event}
            )

        search = {"type": "web_search_call", "action": {"type": "search"}}
        delivered = [
            json.dumps(
                {
                    "type": "session.started",
                    "session": {
                        "delegation": {"responses": {"tools": [{"type": "web_search"}]}}
                    },
                }
            ),
            delegated({"type": "response.output_item.done", "item": search}),
            delegated({"type": "response.output_item.done", "item": search}),
            delegated(
                {
                    "type": "response.completed",
                    "response": {"id": "resp_1", "model": "backend-model", "tools": []},
                }
            ),
        ]
        for message in delivered:
            self.upstreams[0].deliver(message)
        await self.until(lambda: len(websocket.sent) == len(delivered))

        self.assertEqual(
            rate_limiter.taken,
            [("user", tokens_of(2 * main._RESPONSES_WEB_SEARCH_CALL_PRICE))],
        )

    async def test_live_charges_each_backend_response_once(self):
        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter

        websocket = FakeWebSocket("/v1/live/sessions")
        self.connections.append(asyncio.create_task(main.live(websocket, "user")))
        await self.until(lambda: len(self.upstreams) == 1)

        start = json.dumps({"type": "session.start", "session": {}})
        websocket.send_from_client(start)
        await self.until(lambda: self.upstreams[0].received == [start])

        def finished(event_type, response_id, input_tokens, output_tokens):
            return json.dumps(
                {
                    "type": "response.event",
                    "event": {
                        "type": event_type,
                        "response": {
                            "id": response_id,
                            "model": "backend-model",
                            "usage": {
                                "input_tokens": input_tokens,
                                "output_tokens": output_tokens,
                            },
                        },
                    },
                }
            )

        delivered = [
            json.dumps({"type": "session.started"}),
            finished("response.completed", "resp_1", 3, 4),
            finished("response.completed", "resp_1", 3, 4),
            finished("response.incomplete", "resp_2", 10, 20),
            finished("response.failed", "resp_3", 2, 2),
        ]
        for message in delivered:
            self.upstreams[0].deliver(message)
        await self.until(lambda: len(websocket.sent) == len(delivered))

        self.assertEqual(websocket.sent, delivered)
        self.assertEqual(
            rate_limiter.taken, [("user", 23), ("user", 110), ("user", 12)]
        )

    async def test_reasoning_effort_is_none_only_when_reasoning_is_disallowed(self):
        class Requested(Exception):
            pass

        def completions(**arguments):
            return main.completions(
                unittest.mock.MagicMock(headers={}),
                main.V1ChatCompletions(
                    model="gpt-6-luna",
                    messages=[{"role": "user", "content": "hello"}],
                    reasoning_effort="high",
                    **arguments,
                ),
                cortex_mode=False,
                x_auth_request_user="user",
            )

        def messages(**arguments):
            return main.messages(
                unittest.mock.MagicMock(headers={}),
                api.anthropic.model.V1Messages(
                    model="gpt-6-luna",
                    messages=[{"role": "user", "content": "hello"}],
                    max_tokens=1,
                    **arguments,
                ),
                x_auth_request_user="user",
            )

        function = {"name": "open_url", "parameters": {"type": "object"}}
        for handler, arguments, expected in [
            (completions, {}, "high"),
            (
                completions,
                {"tools": [{"type": "function", "function": function}]},
                "none",
            ),
            (messages, {}, openai._types.NOT_GIVEN),
            (
                messages,
                {"tools": [{"name": "open_url", "input_schema": {"type": "object"}}]},
                "none",
            ),
            (messages, {"temperature": 0.5}, "none"),
            (messages, {"top_p": 0.5}, "none"),
        ]:
            with (
                self.subTest(handler=handler.__name__, arguments=arguments),
                unittest.mock.patch.object(main, "get_sse_buffer"),
                unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client,
            ):
                create = unittest.mock.AsyncMock(side_effect=Requested)
                client.return_value.chat.completions.create = create
                with self.assertRaises(Requested):
                    await handler(**arguments)

                self.assertEqual(create.call_args.kwargs["reasoning_effort"], expected)

    async def test_streams_charge_the_reported_usage(self):
        messages = [{"role": "user", "content": "hello"}]

        async def stream():
            for choices, usage in [
                ([{"index": 0, "delta": {"content": "done"}}], None),
                ([{"index": 0, "delta": {}, "finish_reason": "stop"}], None),
                (
                    [],
                    {
                        "prompt_tokens": 30,
                        "completion_tokens": 20,
                        "total_tokens": 50,
                    },
                ),
            ]:
                yield openai.types.chat.ChatCompletionChunk(
                    id="chatcmpl-test",
                    created=0,
                    model="gpt-6-luna",
                    object="chat.completion.chunk",
                    choices=choices,
                    usage=usage,
                )

        for handler, body, expected in [
            (
                main.completions,
                main.V1ChatCompletions(
                    model="gpt-6-luna", messages=messages, stream=True
                ),
                [None, None, None],
            ),
            (
                main.messages,
                api.anthropic.model.V1Messages(
                    model="gpt-6-luna", messages=messages, max_tokens=1, stream=True
                ),
                [
                    "message_start",
                    "content_block_start",
                    "content_block_delta",
                    "content_block_stop",
                    "message_delta",
                    "message_stop",
                ],
            ),
        ]:
            with self.subTest(handler=handler.__name__):
                rate_limiter = RecordingRateLimiter()
                main.global_rate_limiter = rate_limiter
                buffer = unittest.mock.MagicMock(spec=api.sse_buffer.SSEBuffer)
                create = unittest.mock.AsyncMock(return_value=stream())
                arguments = {"x_auth_request_user": "user"}
                if handler is main.completions:
                    arguments["cortex_mode"] = False
                with (
                    unittest.mock.patch.object(
                        main, "get_sse_buffer", return_value=buffer
                    ),
                    unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client,
                ):
                    client.return_value.chat.completions.create = create
                    await handler(
                        unittest.mock.MagicMock(headers={}), body, **arguments
                    )
                    await asyncio.gather(*main._background_tasks)

                self.assertEqual(
                    create.call_args.kwargs["stream_options"], {"include_usage": True}
                )
                self.assertEqual(
                    [
                        call.kwargs.get("event")
                        for call in buffer.append.await_args_list
                    ],
                    expected,
                )
                self.assertEqual(rate_limiter.taken, [("user", 6.5)])

    async def test_an_incomplete_response_is_charged(self):
        async def stream():
            yield openai.types.responses.ResponseIncompleteEvent.model_construct(
                type="response.incomplete",
                response=openai.types.responses.Response.model_construct(
                    usage=openai.types.responses.ResponseUsage.model_construct(
                        input_tokens=30, output_tokens=20
                    )
                ),
            )

        rate_limiter = RecordingRateLimiter()
        main.global_rate_limiter = rate_limiter
        with (
            unittest.mock.patch.object(
                main,
                "get_sse_buffer",
                return_value=unittest.mock.MagicMock(spec=api.sse_buffer.SSEBuffer),
            ),
            unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client,
        ):
            client.return_value.responses.create = unittest.mock.AsyncMock(
                return_value=stream()
            )
            await main.responses(
                unittest.mock.MagicMock(headers={}),
                main.V1Responses(model="gpt-6-luna", input=[], stream=True),
                x_auth_request_user="user",
            )
            await asyncio.gather(*main._background_tasks)

        self.assertEqual(rate_limiter.taken, [("user", 6.5)])

    async def test_a_container_is_charged_by_the_minutes_since_its_creation(self):
        now = 100_000.0

        async def cost(
            container, container_id, created_at, containers_created_within=True
        ):
            context = unittest.mock.MagicMock(
                cost=0.0, increment_usage=unittest.mock.AsyncMock()
            )
            await main.increment_responses_usage(
                context,
                cortex.llm.openai.model.CompletionModel.GPT_55,
                {
                    "created_at": created_at,
                    "tools": [{"type": "code_interpreter", "container": container}],
                    "output": [
                        {"type": "code_interpreter_call", "container_id": container_id}
                    ],
                },
                containers_created_within=containers_created_within,
            )
            return round(context.cost, 6)

        with (
            unittest.mock.patch.object(
                main, "get_redis_client", return_value=FakeRedis()
            ),
            unittest.mock.patch.object(main.time, "time", lambda: now),
            unittest.mock.patch("cortex.llm.openai.AsyncOpenAI") as client,
        ):
            client.return_value.containers.retrieve = unittest.mock.AsyncMock(
                return_value=unittest.mock.MagicMock(
                    memory_limit="4g", created_at=now - 15 * 60
                )
            )
            first = await cost("cntr_1", "cntr_1", now - 60)
            reused = await cost("cntr_1", "cntr_1", now)
            now += 8 * 60
            later = await cost("cntr_1", "cntr_1", now - 60)
            created_within = await cost(
                {"type": "auto", "memory_limit": "4g"}, "cntr_2", now - 25 * 60
            )
            created_before = await cost(
                {"type": "auto", "memory_limit": "1g"},
                "cntr_3",
                now - 60,
                containers_created_within=False,
            )

        per_minute = main._RESPONSES_CONTAINER_PRICES["4g"] / 20
        self.assertEqual(
            [first, reused, later, created_within, created_before],
            [
                round(15 * per_minute, 6),
                0,
                round(8 * per_minute, 6),
                round(25 * per_minute, 6),
                round(23 * per_minute, 6),
            ],
        )
        self.assertEqual(
            client.return_value.containers.retrieve.await_args_list,
            [unittest.mock.call("cntr_1"), unittest.mock.call("cntr_3")],
        )


if __name__ == "__main__":
    unittest.main()
