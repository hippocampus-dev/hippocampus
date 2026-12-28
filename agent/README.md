# agent

<!-- TOC -->

- [agent](#agent)
  - [Features](#features)
  - [Requirements](#requirements)
  - [Usage](#usage)
  - [Development](#development)
  - [Deployment](#deployment)

<!-- TOC -->

agent is a human-in-the-loop email reply worker built on Cloudflare Agents SDK.

## Features

- Receives email via Cloudflare Email Routing at `agent@kaidotio.dev`
- Generates a reply draft with Workers AI
- Posts the draft to Slack `#email` with Approve / Edit / Deny buttons
- Sends the reply via the `send_email` Workers binding
- Rejects email that fails DMARC
- Verifies Slack request signatures

## Requirements

- Sender domain `kaidotio.dev` registered in Cloudflare Email Service
- Email Routing rule for `agent@kaidotio.dev` → `email-agent` (more specific than existing `*@kaidotio.dev` rule)
- Custom domain route `agent.kaidotio.dev` pointing to the worker
- Slack App with:
  - Bot token scope `chat:write`
  - Interactivity enabled, Request URL `https://agent.kaidotio.dev/slack/interactive`
  - Channel `#email` with the bot invited
- Wrangler secrets, set via Cloudflare Dashboard:
  - `SLACK_BOT_TOKEN` — Slack bot token
  - `SLACK_SIGNING_SECRET` — Slack signing secret
  - `SLACK_CHANNEL_ID` — channel ID for `#email`
  - `SENDER_ALLOWLIST` — comma-separated lowercased email addresses permitted to trigger drafts, each on a domain that publishes a DMARC record

## Usage

Send an email from an allowlisted sender to `agent@kaidotio.dev`.
A draft appears in Slack `#email` within seconds.
Click **Approve** to send the reply to the sender, **Edit** to revise the draft in a modal, or **Deny** to dismiss.
Unresolved drafts auto-expire after 24 hours.

## Development

```sh
$ export CLOUDFLARE_API_TOKEN=<token>
$ make dev
```

## Deployment

Deployment is automated via `.github/workflows/20_agent.yaml` on pushes to `main` that touch `agent/**`.
