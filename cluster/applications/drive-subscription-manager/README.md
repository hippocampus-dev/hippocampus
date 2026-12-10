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

drive-subscription-manager is a web application that lets each signed-in user subscribe their Google Drive folders to a shared Pub/Sub topic through the Google Workspace Events API and append the events to Google Sheets spreadsheets.

## Features

- [x] Google sign-in through oauth-bridge (authorization code with PKCE), limited to verified addresses that belong to an organization domain listed in `ALLOWED_DOMAINS` or are listed in `ALLOWED_EMAILS`
- [x] Users and subscriptions stored as JSON objects in the S3 bucket `S3_BUCKET`, or in an S3-compatible store such as MinIO when `S3_ENDPOINT_URL` is set, with credentials taken from the AWS default credential chain and one refresh token per user encrypted with AES-256-GCM under a key derived from `ENCRYPTION_KEY`
- [x] Sign-in state and sessions kept in cookies encrypted under the same key, so the server keeps no state of its own
- [x] Subscribing a folder given by its Google Drive URL and everything below it to the event types checked on the top page among `EVENT_TYPES`, and deleting the subscription
- [x] Integrations per subscription, of a type chosen on the top page, where the only type is Google Sheets, taking the URL of a spreadsheet the signed-in user can edit
- [x] `renew` subcommand extending every subscription to its maximum lifetime, reactivating suspended ones and recreating expired ones, except that subscriptions whose folder stays deleted or whose user lost access to the folder, and expired ones that cannot be recreated, are left with their state shown on the top page and have to be deleted and subscribed again
- [x] One Knative Trigger per integration in `NAMESPACE`, subscribing to the Broker `BROKER` and delivering to the Service `DISPATCH_SERVICE`, labeled `app.kubernetes.io/managed-by: drive-subscription-manager`, applied from the stored subscriptions every `SYNC_INTERVAL` and right after an integration or subscription is changed, while Triggers whose integration is no longer stored are deleted; setting `NAMESPACE` requires running inside the cluster, and leaving it empty manages no Triggers, so `dispatch` receives nothing
- [x] `dispatch` subcommand receiving CloudEvents from those Triggers and appending each one to the single integration its Trigger names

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

A user whose refresh token is rejected is asked to sign in again on the top page.
A subscription that `renew` recreates keeps the Pub/Sub topic it was first created with rather than taking the current `PUBSUB_TOPIC` of `serve`, and gets a new name, so its events reach its integrations only once the web server next syncs Triggers.

### dispatch

`dispatch` listens on `PORT` for CloudEvents on `/integrations/{hash}`, where each Trigger puts the hash of its integration, and appends each event as a row of its time, `id`, `type`, the ID of the changed file and the whole event in the CloudEvents structured JSON format to the sheet named `events` of the integration's spreadsheet, adding that sheet with the header row `time`, `id`, `type`, `file_id`, `event` when the spreadsheet lacks it, as the service account of the Application Default Credentials, so the spreadsheet has to be shared with that service account as an editor.
An installable change trigger of Google Apps Script bound to the spreadsheet runs on those appends, but runs fewer times than the rows appended when they come in bursts, so it has to handle every row it has not handled yet rather than only the last one.

| Event | Outcome |
|-------|---------|
| The spreadsheet answers 5xx, 408 or 429 or is not reachable | Its own Trigger redelivers it up to 6 times with exponential backoff starting at 10 seconds, after which it goes to the dead letter sink of the Broker, and a redelivered event can be appended more than once, so the rows have to be handled ignoring an `id` already handled |
| The spreadsheet answers any other 4xx, such as when it is not shared with the service account | Logged and skipped |

```sh
$ export S3_BUCKET=<bucket>
$ export GOOGLE_APPLICATION_CREDENTIALS=<path to the service account key>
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
