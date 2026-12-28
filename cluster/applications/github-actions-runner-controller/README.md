# github-actions-runner-controller

<!-- TOC -->
* [github-actions-runner-controller](#github-actions-runner-controller)
  * [Usage](#usage)
    * [Organization Runner](#organization-runner)
    * [Scale Set](#scale-set)
    * [Privileged Runner](#privileged-runner)
    * [Rootless Runner](#rootless-runner)
    * [GitHub Apps](#github-apps)
      * [Required Permissions](#required-permissions)
  * [Development](#development)
<!-- TOC -->

github-actions-runner-controller is a Kubernetes Custom Controller that runs a self-hosted runner of GitHub Actions.

## Usage

```sh
$ echo -n "<YOUR GITHUB TOKEN>" > examples/GITHUB_TOKEN
$ kubectl apply -k examples
```

A `Runner` keeps one long-lived self-hosted runner, and a `ScaleSet` creates one ephemeral runner per assigned job.
The runner image is built from the image `spec.image` names, so leave room for the build pod `builderContainerSpec` sizes.

You can pass additional information to runner pod via `builderContainerSpec`, `runnerContainerSpec`, and `template`.

```yaml
spec:
  builderContainerSpec:
    resource:
      requests:
        cpu: 1000m
  runnerContainerSpec:
    env:
      - name: FOO
        valueFrom:
          fieldRef:
            fieldPath: metadata.name
      - name: BAR
        value: bar
  template:
    metadata:
      labels:
        sidecar.istio.io/inject: "false"
```

### Organization Runner

Omit `repo` for an organization-level runner, as `examples/runner-organization.yaml` does, and set `runnerGroup` to choose its runner group, which otherwise is the organization's default group.

### Scale Set

A `ScaleSet` takes the same fields as a `Runner` and adds `minRunners` and `maxRunners`, as `examples/scale_set.yaml` does, keeping `min(maxRunners, minRunners + assigned jobs)` runners.
Its build and runner pods are separate, so `template.spec.volumes` reaches the runner pod only where `runnerContainerSpec.volumeMounts` names it.

### Privileged Runner

`runnerContainerSpec.isolation: privileged` lets a workflow start a container runtime daemon, which the image `spec.image` names has to carry, started by the script `runnerContainerSpec.env` points `ACTIONS_RUNNER_HOOK_JOB_STARTED` at.

```yaml
spec:
  image: <an image carrying the container runtime>
  runnerContainerSpec:
    isolation: privileged
  template:
    spec:
      runtimeClassName: kata-qemu
```

It needs the namespace Pod Security Standard `privileged`, and a virtual machine runtime class to keep the capabilities off the node kernel.

### Rootless Runner

`runnerContainerSpec.isolation: userns` serves a `docker build` through rootless podman, without a daemon.

```yaml
spec:
  image: <any image>
  runnerContainerSpec:
    isolation: userns
```

| Setting | Requirement |
|---------|-------------|
| Kubernetes version | 1.33 or above, or `UserNamespacesSupport` (for `hostUsers`) and `ProcMountType` (for `procMount`) enabled |
| Runtime class | One reporting user namespace support in the node's `status.runtimeHandlers` |
| Pod Security Standard | `privileged` |

Size `runnerContainerSpec.resources.requests.ephemeral-storage` for one copy of each layer podman stores.

### GitHub Apps

You can use GitHub Apps to authenticate the runner.

```sh
$ kubectl create secret generic credentials --from-literal=github_app_id="<YOUR GITHUB APP ID>" --from-literal=github_app_installation_id="<YOUR GITHUB APP INSTALLATION ID>" --from-file=github_app_private_key="<PATH TO YOUR GITHUB APP PRIVATE KEY>"
```

```yaml
spec:
  appSecretRef:
    name: credentials
```

#### Required Permissions

- Actions (read / write)
- Administration (read / write)
- Metadata (read)

## Development

```sh
$ make dev
```
