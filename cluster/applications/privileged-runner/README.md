# privileged-runner

<!-- TOC -->
* [privileged-runner](#privileged-runner)
  * [Development](#development)
<!-- TOC -->

privileged-runner is a runner image carrying a container runtime, for a `ScaleSet` whose `runnerContainerSpec.isolation` is `privileged`.
`start-dockerd.sh` starts that runtime from the job started hook (`ACTIONS_RUNNER_HOOK_JOB_STARTED`), before a job's `container:` and `services:` are created.

## Development

```sh
$ make all
```
