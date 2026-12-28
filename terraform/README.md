# terraform

<!-- TOC -->
* [terraform](#terraform)
  * [Requirements](#requirements)
  * [Development](#development)
<!-- TOC -->

terraform is an Infrastructure as Code configuration for managing Google Cloud, Cloudflare, and GitHub resources.

## Requirements

- `gcloud` authenticated for the Google Cloud project
- A running minikube with the DaemonSets a GCE worker runs
- `~/.docker/config.json` with an inline `auths."ghcr.io".auth` entry

## Development

```sh
$ make plan
```
