# relocatable-volume-controller

<!-- TOC -->
* [relocatable-volume-controller](#relocatable-volume-controller)
  * [Usage](#usage)
    * [Relocation](#relocation)
    * [Discard](#discard)
  * [Development](#development)
<!-- TOC -->

relocatable-volume-controller is a Kubernetes Custom Controller and admission webhook that moves the node-local PersistentVolumes of a pod to another node on request, and discards them when no schedulable node can reach them, so the pod's owner recreates both there.

## Usage

Annotate a pod template with the comma-separated names of the volumes that follow the pod, and set `method` to `transfer` to copy them on a relocation instead of discarding them.

```yaml
relocatable-volume-controller.kaidotio.github.io/volumes: data
relocatable-volume-controller.kaidotio.github.io/method: transfer
```

See `examples/`.

### Relocation

Annotate the node holding the volumes with the name of the node to move them to, and wait until the controller removes the annotation.

```sh
$ kubectl annotate node source relocatable-volume-controller.kaidotio.github.io/relocate-to=target
```

The controller evicts one pod per owner at a time, and under `method: transfer` copies only the regular files, directories and symlinks of each volume into a new PersistentVolume of the default StorageClass.
Removing the annotation gives up on every volume not yet switched.

### Discard

The controller deletes an unschedulable pod whose named PersistentVolumeClaim is missing, or whose PersistentVolume no `Ready` node can reach, together with that claim.

## Development

```sh
$ make dev
```
