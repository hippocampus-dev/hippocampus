# api

<!-- TOC -->
* [api](#api)
  * [Usage](#usage)
    * [Chat Completions API (`/v1/chat/completions`)](#chat-completions-api-v1chatcompletions)
    * [Anthropic Messages API (`/v1/messages`)](#anthropic-messages-api-v1messages)
    * [Realtime API (`/v1/realtime`)](#realtime-api-v1realtime)
  * [Development](#development)
<!-- TOC -->

api is an AI-powered API service providing OpenAI-compatible endpoints with advanced agent capabilities.

## Usage

| Endpoint | Description |
|----------|-------------|
| `/v1/chat/completions` | OpenAI-compatible chat completions with optional Cortex mode for agent capabilities |
| `/v1/messages` | Anthropic Messages API compatible interface using OpenAI models |
| `/v1/responses` | OpenAI Responses API endpoint (proxy mode) |
| `/v1/decisions` | OpenAI Decisions API endpoint (proxy mode) |
| `/v1/realtime` | WebSocket endpoint for real-time chat and transcription |
| `/v1/realtime/translations` | WebSocket endpoint for real-time translation |
| `/v1/images/generations` | Image generation endpoint |
| `/healthz` | Health check endpoint |
| `/metrics` | Prometheus metrics endpoint |

### Chat Completions API (`/v1/chat/completions`)

With the `cortex-mode: true` header, the server-side agent answers using its own tools, and `tools` in the request adds the client's tools beside them, dropping any whose name matches one of the agent's.
Once any of the request's `tools` remains after that, every response in which the model calls a tool ends with `finish_reason: "tool_calls"` and lists all of its tool calls, the agent's included, without running any of them.

| Step | Client | Server |
|------|--------|--------|
| 1 | Sends `messages` and `tools` | Returns the tool calls |
| 2 | Runs the calls naming its own tools, ignores the rest, and resends `messages` with the assistant message and a `tool` message for each call it ran, together with `tools` | Answers every call in `messages` that names none of the client's tools and that no `tool` message answers, running each of the agent's tools once and reusing its result for 7 days, then calls the model again |

### Anthropic Messages API (`/v1/messages`)

The `/v1/messages` endpoint provides an Anthropic Messages API compatible interface that uses OpenAI models as the backend.
This allows clients using Anthropic SDK to interact with OpenAI models.

Features:
- Uses OpenAI model names (e.g., `gpt-5-mini`, `gpt-5.4`) instead of Claude model names
- Supports streaming and non-streaming responses
- Supports tool use/function calling with Anthropic format
- Request/response format follows Anthropic Messages API specification

### Realtime API (`/v1/realtime`)

The `/v1/realtime` endpoint proxies the OpenAI Realtime API over WebSocket without altering the protocol, passing `?intent=transcription` through in place of `model`, and `/v1/realtime/translations` proxies its translation sessions the same way.
A handshake carrying an `Origin` outside the comma-separated `ALLOWED_ORIGINS` is answered with 403.

Connections carrying the same audio under the same model and session settings share one upstream session: the first one sends audio to OpenAI and the others replay its events at their own playback position.
Clients need no changes and cannot tell the two roles apart.

Sharing:
- Begins only once a connection has sent `realtime_group_window_seconds` of audio, so every connection runs its own upstream session until then
- Switches a connection between the two roles only after the response in flight has finished, so neither joining nor leaving cuts a response short, except on `/v1/realtime/translations`, which has no response boundary and switches as soon as the audio starts or stops matching, so the translated transcript and audio may repeat or skip a fragment at that moment
- Applies only to `audio/pcm` input, which `/v1/realtime/translations` always is, and never to a connection ahead of the one sending audio to OpenAI
- Declines periodic audio such as music, and two positions further apart than roughly a third of `realtime_group_window_seconds`
- Never applies to `?intent=transcription` connections, each of which runs its own upstream session

While a connection is sharing, only `session.update` and `input_audio_buffer.append` (`session.input_audio_buffer.append` on `/v1/realtime/translations`) are acted on, apart from `session.close` on `/v1/realtime/translations`, which is answered with `session.closed` at once instead of after the remaining output.
Every other client event, `response.create`, `response.cancel`, `conversation.item.create` and `conversation.item.truncate` among them, is dropped, so a client that relies on barge-in or on injecting non-audio input loses that for the duration.

## Development

```sh
$ export OPENAI_API_KEY=<YOUR OPENAI API KEY>
$ make dev
```
