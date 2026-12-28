# exactly-one-pod-hook

<!-- TOC -->
* [exactly-one-pod-hook](#exactly-one-pod-hook)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

exactly-one-pod-hook is a Kubernetes admission webhook that ensures that only one pod of a given type runs at a time, using a distributed lock.

## Usage

See `examples/`.

## Development

```sh
$ make dev
```
