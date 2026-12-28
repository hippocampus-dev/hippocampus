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
| `/v1/live/sessions` | WebSocket endpoint for GPT-Live sessions |
| `/v1/images/generations` | Image generation endpoint |
| `/healthz` | Health check endpoint |
| `/metrics` | Prometheus metrics endpoint |

Every endpoint counts its cost at OpenAI's prices toward a per-user rate limit and answers 429 once it is used up.
Any other path is forwarded to OpenAI as is.

### Chat Completions API (`/v1/chat/completions`)

With the `cortex-mode: true` header, the server-side agent answers using its own tools.
When the request also carries `tools`, every tool call is returned with `finish_reason: "tool_calls"`; run those naming your tools and resend the conversation, and the server runs the rest.

### Anthropic Messages API (`/v1/messages`)

The Anthropic SDK can call it with OpenAI model names (e.g., `gpt-5-mini`, `gpt-5.4`).

### Realtime API (`/v1/realtime`)

`/v1/realtime`, `/v1/realtime/translations` and `/v1/live/sessions` proxy OpenAI's WebSocket APIs unchanged.
A handshake from an `Origin` outside the comma-separated `ALLOWED_ORIGINS`, or with a `model` other than `gpt-realtime-mini` (`/v1/realtime`) or `gpt-realtime-translate` (`/v1/realtime/translations`), is answered with 403.
Connections sending the same audio may share one upstream session, during which only audio and `session.update` events are acted on and others such as `response.create` are dropped.

## Development

```sh
$ export OPENAI_API_KEY=<YOUR OPENAI API KEY>
$ make dev
```
