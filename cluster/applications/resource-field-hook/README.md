# resource-field-hook

<!-- TOC -->
* [resource-field-hook](#resource-field-hook)
  * [Usage](#usage)
    * [Functions](#functions)
  * [Development](#development)
<!-- TOC -->

resource-field-hook is a webhook that scales a Downward API resource value before the container sees it.

## Usage

Annotate a pod with one key per container and environment variable.
The value is a Go `text/template` rendering to a byte count, where `.Value` is the resolved `resourceFieldRef` in bytes.

```yaml
resource-field-hook.kaidotio.github.io/my-container.GOMEMLIMIT: '{{ scale .Value 0.9 }}'
resource-field-hook.kaidotio.github.io/my-sidecar.GOMEMLIMIT: '{{ sub .Value (quantity "4Mi") }}'
```

Only a memory `resourceFieldRef` that the referenced container states, with a `divisor` of `1` or none, is rewritten, and an expression that fails or renders no positive byte count leaves the environment variable alone.
Do not annotate a workload whose resources a VPA rewrites at admission (`updateMode: Auto`).
See `examples/`.

### Functions

| Function | Meaning |
|----------|---------|
| `scale v f` | `floor(v * f)`, for `f` above 0 and at most 1 |
| `quantity "64Mi"` | A written size as bytes |
| `sub a b` / `add a b` | Arithmetic on byte counts |
| `min a b` / `max a b` | The smaller / larger of two byte counts |

## Development

```sh
$ make dev
```
