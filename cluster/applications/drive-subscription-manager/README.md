# drive-subscription-manager

<!-- TOC -->
* [drive-subscription-manager](#drive-subscription-manager)
  * [Features](#features)
  * [Usage](#usage)
    * [serve](#serve)
    * [renew](#renew)
    * [dispatch](#dispatch)
  * [Development](#development)
<!-- TOC -->

drive-subscription-manager is a web application that lets each signed-in user subscribe their Google Drive folders to a shared Pub/Sub topic through the Google Workspace Events API and append the events to Google Sheets spreadsheets or post them to webhooks.

## Features

- [x] Google sign-in through oauth-bridge, limited to `ALLOWED_DOMAINS` and `ALLOWED_EMAILS`
- [x] Users and subscriptions stored in S3 or an S3-compatible store
- [x] Subscribing Google Drive folders to the event types in `EVENT_TYPES`
- [x] Google Sheets and webhook integrations per subscription
- [x] `renew` subcommand keeping subscriptions alive
- [x] One Knative Trigger per integration
- [x] `dispatch` subcommand delivering events to integrations

## Usage

`serve`, `renew` and `dispatch` have to share the same `ENCRYPTION_KEY`, and take `S3_ENDPOINT_URL` to use an S3-compatible store such as MinIO.

### serve

`serve` runs the web server on `PORT`, and manages Triggers in `NAMESPACE` only when it is set, which requires running inside the cluster:

```sh
$ export S3_BUCKET=<bucket>
$ export BASE_URL=<https://drive-subscription-manager.example.com>
$ export OAUTH_BRIDGE_URL=<https://oauth-bridge.example.com>
$ export OAUTH_BRIDGE_PUBLIC_URL=<https://oauth-bridge.example.com>
$ export ENCRYPTION_KEY=<random string>
$ export ALLOWED_EMAILS=<user@example.com>
$ export PUBSUB_TOPIC=<projects/{project}/topics/{topic}>
$ drive-subscription-manager serve
```

### renew

Subscriptions without resource data expire after at most 7 days, so run `renew` more often than that:

```sh
$ export S3_BUCKET=<bucket>
$ export OAUTH_BRIDGE_URL=<https://oauth-bridge.example.com>
$ export ENCRYPTION_KEY=<random string>
$ drive-subscription-manager renew
```

Subscriptions that `renew` cannot restore are shown on the top page and have to be deleted and subscribed again, and those of a user who does not sign in again within `REAUTHORIZATION_GRACE_PERIOD` (default `720h`) are deleted.

### dispatch

`dispatch` listens on `PORT` for CloudEvents from the Triggers and appends each event to the sheet named `events` of the integration's spreadsheet or posts it to the webhook, signed as [Standard Webhooks](https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md) with the secret shown on the top page.
An event can be delivered more than once, so handle it ignoring an `id` already handled.
`dispatch` deletes the oldest rows of the sheet named `events` down to 6,000 rows whenever an append leaves it with more than 8,000 rows.
A Google Apps Script reading the spreadsheet has to remember the `id` of the last row it handled instead of deleting handled rows, as [examples/events.gs](examples/events.gs) does.

```sh
$ export S3_BUCKET=<bucket>
$ export OAUTH_BRIDGE_URL=<https://oauth-bridge.example.com>
$ export ENCRYPTION_KEY=<random string>
$ drive-subscription-manager dispatch
```

## Development

```sh
$ export S3_BUCKET=<bucket>
$ export BASE_URL=<http://127.0.0.1:8080>
$ export OAUTH_BRIDGE_URL=<https://oauth-bridge.example.com>
$ export OAUTH_BRIDGE_PUBLIC_URL=<https://oauth-bridge.example.com>
$ export ENCRYPTION_KEY=<random string>
$ export ALLOWED_EMAILS=<user@example.com>
$ export PUBSUB_TOPIC=<projects/{project}/topics/{topic}>
$ make dev
```
