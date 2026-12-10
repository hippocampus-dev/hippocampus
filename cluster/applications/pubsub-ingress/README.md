# pubsub-ingress

<!-- TOC -->
* [pubsub-ingress](#pubsub-ingress)
  * [Features](#features)
  * [Development](#development)
<!-- TOC -->

pubsub-ingress is an ingress gateway that pulls messages from a Google Cloud Pub/Sub subscription, converts their `ce-*` attributes into CloudEvents and sends them to a sink.

## Features

- [x] Messages whose `ce-*` attributes do not form a valid CloudEvent are acknowledged and dropped
- [x] Messages the sink rejects with a 4xx are acknowledged and dropped, and messages it fails with a 5xx or cannot be reached for are left unacknowledged for Pub/Sub to redeliver

## Development

```sh
$ export SUBSCRIPTION=projects/<project>/subscriptions/<subscription>
$ export GOOGLE_APPLICATION_CREDENTIALS=<path to service account key>
$ make dev
```
