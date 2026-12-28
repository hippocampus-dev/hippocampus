# loganomaly

<!-- TOC -->
* [loganomaly](#loganomaly)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

loganomaly is a log anomaly detector that consumes Kafka log streams, flagging fatal patterns immediately and error-count spikes by z-score, and emits the results to a Kafka topic.

## Usage

Annotate a pod or its namespace to exclude a container's records from both detections.

```yaml
loganomaly.kaidotio.github.io/my-container.exclude: "true"
loganomaly.kaidotio.github.io/my-container.exclude-regex: "Failed to adjust OOM score"
```

| Key | Effect |
|-----|--------|
| `exclude` | Drops every record of the container when the value is `true` |
| `exclude-regex` | Drops the records of the container the pattern matches |

Journald records cannot be excluded by annotation.
See `examples/`.

## Development

```sh
$ make dev
```
