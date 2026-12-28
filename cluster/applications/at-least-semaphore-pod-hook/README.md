# at-least-semaphore-pod-hook

<!-- TOC -->
* [at-least-semaphore-pod-hook](#at-least-semaphore-pod-hook)
  * [Usage](#usage)
  * [Development](#development)
<!-- TOC -->

at-least-semaphore-pod-hook is a Kubernetes admission webhook that ensures that at most N pods of a given type run concurrently.

## Usage

See `examples/`.

## Development

```sh
$ make dev
```
