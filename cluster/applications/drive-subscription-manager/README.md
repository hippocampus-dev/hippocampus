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

- [x] Google sign-in through oauth-bridge (authorization code with PKCE), limited to verified addresses that belong to an organization domain listed in `ALLOWED_DOMAINS` or are listed in `ALLOWED_EMAILS` and that grant access to both Google Drive metadata and Google Sheets
- [x] Users and subscriptions stored as JSON objects in the S3 bucket `S3_BUCKET`, or in an S3-compatible store such as MinIO when `S3_ENDPOINT_URL` is set, with credentials taken from the AWS default credential chain and one refresh token per user and one signing secret per webhook encrypted with AES-256-GCM under a key derived from `ENCRYPTION_KEY`, so `serve`, `renew` and `dispatch` have to share the same `ENCRYPTION_KEY`
- [x] Sign-in state and sessions kept in cookies encrypted under the same key, so the server keeps no state of its own
- [x] Subscribing a folder given by its Google Drive URL and everything below it to the event types checked on the top page among `EVENT_TYPES`, and deleting the subscription
- [x] Integrations per subscription, of a type chosen on the top page, either Google Sheets, taking the URL of a spreadsheet the signed-in user can edit, adding to it the sheet named `events` with the header row `time`, `id`, `type`, `file_id`, `event` when it lacks one, or Webhook, taking an `https` URL and showing its signing secret on the top page
- [x] `renew` subcommand extending every subscription to its maximum lifetime, reactivating suspended ones and recreating expired ones, except that subscriptions whose folder stays deleted or whose user lost access to the folder, and expired ones that cannot be recreated, are left with their state shown on the top page and have to be deleted and subscribed again, and subscriptions of a user who has not signed in again within `REAUTHORIZATION_GRACE_PERIOD` of their refresh token first being rejected are deleted
- [x] One Knative Trigger per integration in `NAMESPACE`, subscribing to the Broker `BROKER` and delivering to the Service `DISPATCH_SERVICE`, labeled `app.kubernetes.io/managed-by: drive-subscription-manager`, applied from the stored subscriptions every `SYNC_INTERVAL` and right after an integration or subscription is changed, while Triggers whose integration is no longer stored are deleted; setting `NAMESPACE` requires running inside the cluster, and leaving it empty manages no Triggers, so `dispatch` receives nothing
- [x] `dispatch` subcommand receiving CloudEvents from those Triggers and delivering each one to the single integration its Trigger names

## Usage

### serve

`serve` runs the web server on `PORT`:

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

A user whose refresh token is rejected is asked to sign in again on the top page, and until they do `renew` handles their subscriptions by the time since the first rejection:

| Time since the first rejection | Outcome |
|--------------------------------|---------|
| Less than `REAUTHORIZATION_GRACE_PERIOD` (default `720h`) | Logged without failing `renew` |
| `REAUTHORIZATION_GRACE_PERIOD` or longer | Deleted from `S3_BUCKET`, so their Triggers are deleted once the web server next syncs Triggers, while the subscriptions on Google's side are left to expire |

A subscription that `renew` recreates keeps the Pub/Sub topic it was first created with rather than taking the current `PUBSUB_TOPIC` of `serve`, and gets a new name, so its events reach its integrations only once the web server next syncs Triggers.

### dispatch

`dispatch` listens on `PORT` for CloudEvents on `/integrations/{hash}`, where each Trigger puts the hash of its integration, and appends each event as a row of its time, `id`, `type`, the ID of the changed file and the whole event in the CloudEvents structured JSON format to the sheet named `events` of the integration's spreadsheet as the user who owns the subscription.
Appends go out at most `SHEETS_WRITES_PER_MINUTE` times per minute across every user, 100 by default, taking in turn the users that have rows waiting and at most one per second for each user, and each append carries every row its user has waiting for that spreadsheet.
An installable change trigger of Google Apps Script bound to the spreadsheet runs on those appends, but runs fewer times than the rows appended when they come in bursts, so it has to handle every row it has not handled yet rather than only the last one.
It also has to delete the rows it has handled, since a spreadsheet holds at most 20 million cells, as [examples/events.gs](examples/events.gs) does once its `install` is run from the script editor, leaving ignoring an `id` already handled to its `handleEvent`.
For a webhook, `dispatch` instead posts the whole event in the CloudEvents structured JSON format to its URL, signed as [Standard Webhooks](https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md) with the secret shown on the top page and the event `id` as `webhook-id`, and refuses to connect to an address that is not public, such as a private, loopback or link-local one.

| Event | Outcome |
|-------|---------|
| The spreadsheet or webhook answers 5xx, 408 or 429 or is not reachable, or the webhook does not answer within 30 seconds or resolves to an address that is not public, or the access token of the owner of the spreadsheet cannot be refreshed or is rejected, where a spreadsheet answering 429 is first retried up to 3 times after a jittered exponential backoff or the delay its `Retry-After` gives | Its own Trigger redelivers it up to 6 times with exponential backoff starting at 20 seconds, after which it goes to the dead letter sink of the Broker, and a redelivered event can be delivered more than once, so it has to be handled ignoring an `id` already handled |
| The spreadsheet or webhook answers 3xx or any other 4xx, such as when its owner can no longer edit the spreadsheet or it lacks the sheet named `events`, which adding the integration again on the top page adds back | Logged and skipped |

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
