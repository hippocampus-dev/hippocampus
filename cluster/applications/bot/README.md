# bot

<!-- TOC -->
* [bot](#bot)
  * [Requirements](#requirements)
  * [Development](#development)
    * [Bulk send messages](#bulk-send-messages)
    * [Emulate Slack event](#emulate-slack-event)
    * [Raise Rate Limit](#raise-rate-limit)
<!-- TOC -->

bot is an enterprise-grade Slack bot powered by OpenAI with multi-modal AI capabilities.

## Requirements

- Google consent: the Slack app must hold the `users:read.email` scope, since a consent is accepted only when the consenting Google account's email matches the requester's Slack profile email and every requested Google scope is left granted

## Development

```sh
$ export SLACK_BOT_TOKEN=<YOUR SLACK BOT TOKEN>
$ export SLACK_SIGNING_SECRET=<YOUR SLACK SIGNING SECRET>
$ export OPENAI_API_KEY=<YOUR OPENAI API KEY>
$ make dev
```

### Bulk send messages

```sh
$ uv run -- python slack_message_event.py --channel <Slack Channel ID> --messages "<@U02CMRJA1GQ> hi" "<@U02CMRJA1GQ> hi"
```

### Emulate Slack event

```sh
$ uv run -- python slack_message_event.py --url <Slack "Copy link">
```

### Raise Rate Limit

```sh
$ uv run -- python slack_raise_rate_limit.py --url <Slack "Copy link">
```
