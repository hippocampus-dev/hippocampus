---
paths:
  - "**/README.md"
---

* The repository root `README.md` additionally follows `root-readme.md`, which overrides conflicting items here
* Use kebab-case directory name as title: `# {directory-name}`
* Add `<!-- TOC -->` as a pair of markers after the title
* Write one-line description starting with the kebab-case directory name: `{directory-name} is a {brief description}.`
* Update the matching Project Structure entry in the repository root `README.md` whenever a subdirectory `README.md`'s one-line description changes — that entry carries a condensed copy of it, and editing that `README.md` alone never triggers `root-readme.md`
* Optional sections are limited to these, in this fixed order: `## Features` → `## Requirements` → `## Usage` → `## Development` → `## Deployment` - material fitting none of them becomes a `###` subsection of the closest one, or takes the name of the section it belongs to, rather than a new `##`
* Leave a checked-out submodule (`.gitmodules`) to the structure its upstream chose - the `paths` above glob them in, so a sweep that forgets to subtract them reports a different denominator than one that does
* `## Features` may use `- [x]`/`- [ ]` checklist for implementation status
* `## Development` is required when a Makefile exists; show the Makefile's actual primary target — `$ make dev` when a `dev` target exists, otherwise the `.DEFAULT_GOAL` target
* Only include environment variables in Development that are required to run
* Write what a reader needs to use or run what the directory holds - what it does, how to call or configure it, and the behavior and limits that change how they use it - and leave out how it got there, such as experiment results, one-off observations, internal processing steps and the reasons behind a chosen value
* For a FastAPI service whose fields are explained in the code per `python.md`, leave what they mean to `/docs`, pointing to it from `## Usage` where the README shows how to call the service, and keep in the README only what field descriptions cannot carry - configuration (`config.yaml`, environment variables) and the conditions and status codes no single field causes - a README table repeating the fields goes stale unnoticed when a field changes
* Use appropriate language identifiers in code blocks (`sh`, `bash`, `go`, `rust`, `python`, `yaml`); use `bash` when code contains bash-specific syntax

## Common Format

```markdown
# {directory-name}

<!-- TOC -->
<!-- TOC -->

{directory-name} is a {brief description}.

## Features

- Feature 1

## Usage

\`\`\`sh
$ command example
\`\`\`

## Development

\`\`\`sh
$ export REQUIRED_ENV=<value>
$ make dev
\`\`\`
```
