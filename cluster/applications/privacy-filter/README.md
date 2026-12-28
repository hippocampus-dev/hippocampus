# privacy-filter

<!-- TOC -->
* [privacy-filter](#privacy-filter)
  * [Usage](#usage)
  * [Development](#development)
  * [Deployment](#deployment)
<!-- TOC -->

privacy-filter is a FastAPI server that redacts personal data and secrets in text with OpenAI Privacy Filter.

## Usage

`/docs` describes the fields `/v1/redact` takes and returns.

```sh
$ curl -sSf -H 'Content-Type: application/json' -d '{"text": "本番DBのパスワードは Tr0ub4dor&3 です。", "categories": ["secret"]}' http://127.0.0.1:8080/v1/redact
```

```json
{"text": "本番DBのパスワードは [REDACTED:SECRET] です。"}
```

The model misses some spans and also marks harmless identifiers such as UUIDs, so do not take its output for anonymized text.

## Development

`make download` fetches the model into `MODEL_DIRECTORY` (by default `~/.cache/privacy-filter`).

```sh
$ make download
$ make dev
```

## Deployment

`cluster/manifests/privacy-filter` runs the server as a Knative Service scaling to zero, and reads the model from `/srv/nfs/.cache/privacy-filter` on the minikube host.

```sh
$ make download MODEL_DIRECTORY=/srv/nfs/.cache/privacy-filter
```
