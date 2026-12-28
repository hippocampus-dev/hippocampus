# pubsub-ingress

<!-- TOC -->
* [pubsub-ingress](#pubsub-ingress)
  * [Features](#features)
  * [Development](#development)
<!-- TOC -->

pubsub-ingress is an ingress gateway that pulls messages from a Google Cloud Pub/Sub subscription, converts their `ce-*` attributes into CloudEvents and sends them to a sink.

## Features

- [x] Dropping messages that are not valid CloudEvents
- [x] Redelivery when the sink fails with a 5xx or is unreachable

## Development

```sh
$ export SUBSCRIPTION=projects/<project>/subscriptions/<subscription>
$ export GOOGLE_APPLICATION_CREDENTIALS=<path to service account key>
$ make dev
```
