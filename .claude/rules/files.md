---
paths:
  - "files/**"
---

* Symlink source files managed by `setup.sh` - changes here require `setup.sh` updates
* `setup.sh` creates symlinks from `files/{target}` to `{target}` (e.g., `files/home/kai/.gitconfig` → `/home/kai/.gitconfig`)
* Adding, renaming, or deleting files MUST update `_USER_TARGETS` or `_SYSTEM_TARGETS` array in `setup.sh` - `_USER_TARGETS` for a target under `files/home/kai/`, whose entry is written relative to it and symlinked into every user in `_USERS`, `_SYSTEM_TARGETS` for anything else under `files/`, whose entry is the absolute destination; the bullets below carve out the exemptions
* Files under `files/` are symlinked into every user in `_USERS` and must stay world-readable; the claudex sandbox runs with `UMask=0077` and `setup.sh` only `chown`s, never `chmod`s, so set `umask 022` in any script that generates into `files/`
* Commit a new script under `files/usr/local/bin/` or `files/home/kai/bin/` with mode 755 - the symlink `setup.sh` creates delivers the repository file's own mode, so a 644 script fails only when a keybind or unit invokes it, never during setup
* A `bin/sync-agent-files.sh` output a tool reads as its own home configuration belongs under `files/` and in `_USER_TARGETS`, or `_SYSTEM_TARGETS` when the target sits outside `files/home/kai/`, so it stays version-controlled; write straight into `~` only when the tool owns sibling content in the same directory (codex owns `~/.codex/skills/.system/`) and treat those destinations as not reproducible from the repository
* The directory-scoped `AGENTS.md` the same script derives from a rule's `paths` never gets its own entry in either array - its body cites repository-relative paths that no longer resolve from a symlink destination, and `files/AGENTS.md` would land at `/AGENTS.md`, which FHS does not allow; omitting the entry is not what keeps it out of `~` either, since a mirror inside an already-registered directory (`files/home/kai/.config/claudex/config/{agents,commands,hooks}/`) still arrives there through that directory's own symlink
* A `files/home/kai/` file no local consumer resolves from `~` gets no entry either - `files/home/kai/.config/claudex/config/CLAUDE.ci.md` is such a file, so a symlink into every user's home would deliver something nothing there reads
* Register the deepest path the repository fully owns, never a directory the tool also writes its own state into - `~/.codex/` holds auth, session and sqlite state beside the generated `agents/` and `hooks.json`, so each of those children takes its own entry and the `## Workflow` table's `rm -rf` then reaches only what the repository can reproduce
* Compare a destination that already exists on the host against its `files/` source before adding its entry - `setup.sh` deletes a real file standing where a symlink must go and the `## Workflow` table's `rm -rf` does the same for a directory, so anything present only at the destination is gone with nothing to restore it from; port it into `files/` first or say that it is being dropped
* Re-base a `files/` copy of a package-owned file on the package's own file and re-apply the repository's lines on top, carrying the mode the package's mtree records, rather than editing the copy in place - the destination is a symlink into this repository, so a package update leaves a `.pacnew` beside it and never reaches the copy, which then freezes at the version it was taken from (`files/etc/xrdp/sesman.ini`); the diff between the copy and the package's file is the only record of what the repository added, so read it before overwriting
* `tmux` subcommands acting on a pane or window resolve to the focused pane when `-t` is omitted or empty, so with several sessions sharing one tmux server they silently hit another session's pane - pass an explicit target unless the script builds a layout without capturing any pane id
* A script needing a git write the sandbox forbids - staging, committing, resolving a merge - must ask `claudex ... --print` for text only and run git itself on the host, never delegate the git command; a worktree created inside the repository keeps its real gitdir under the parent's `.git/worktrees/`, so it stays read-only there even though the worktree files are writable, and `commit.gpgsign` additionally needs the `~/.gnupg` that `files/home/kai/bin/claudex` marks inaccessible
* Merge into a branch by running the merge inside the worktree that already holds it, resolving that path from `git worktree list --porcelain` rather than checking the branch out - git refuses a second checkout of the same branch and exits 128, and inside an `EXIT` trap that failure skips every step after it, so `files/home/kai/bin/claudex-with-worktree` would leave the session worktree and its branch behind without ever asking, while `files/home/kai/bin/claudex-control-plane` reaches the same place by merging in the parent worktree it created; the `MERGE_HEAD` check that warns about an unfinished merge has to name that same directory, since git keeps that state per worktree
* Count hunks with `git diff --no-textconv` wherever the count has to line up with what git itself walks - `.gitattributes` assigns a `diff=` driver to the `.enc` files, and a driver that changes the line count makes plain `git diff` report fewer hunks than `git add -p` prompts for, silently shifting every answer fed to it
* Read the user's command history from `~/.local/share/fish/fish_history`, never `~/.bash_history` - fish is the shell `files/home/kai/.tmux.conf` starts and bash's history carries no timestamp record at all, so no date window can be cut from it; anchor the timestamp match as `/^  when: /`, since an entry's optional `added_when:` line matches an unanchored `when:` and is then read as an execution time, and select the window with `awk` rather than reading the file, which reaches back years
* `files/usr/local/bin/backup.sh` snapshots `/` daily, and a btrfs snapshot leaves a nested subvolume as an empty stub while forcing CoW on everything else it captures - `chattr +C` included - so a host path a script fills with a large, continuously rewritten file has to be a subvolume of its own rather than merely NoCow, or each day's rewrites pin the previous day's blocks until the LVM thin pool runs out of data space (`files/usr/local/bin/minikube-start.sh`)
* Delete only what nothing still references wherever a reclaim step on this host, which keeps its state across boots, can name what still references its store - `docker system prune --all` in `files/usr/local/bin/shutdown.sh` took every tagged image the stack starts from and the next boot re-pulled them all before anything served, with the script still exiting 0; derive the referenced set first and remove the remainder, aborting when that set comes back empty (`no referenced digest found` in `files/usr/local/bin/mirror-registry-garbage-collect.sh`)

## Script Placement

| Script type | Location |
|-------------|----------|
| Project-dependent operations (repository management, CI/CD tasks) | `bin/` |
| Project-independent tools (system utilities, service integrations) | `files/usr/local/bin/` |

## Script Naming in `files/usr/local/bin/`

| Type | Naming | Example |
|------|--------|---------|
| Keybind-callable scripts | No extension, hyphen-separated | `screenshot`, `up-volume`, `toggle-effect` |
| Utility scripts | `.sh` extension, hyphen-separated | `backup.sh`, `startup.sh`, `sync.sh` |

## Script Interface in `files/usr/local/bin/`

| Value | Form |
|-------|------|
| A tunable the script itself decides (retention count, poll interval, scan window) | UPPERCASE constant at the top |
| The machines a script started by a unit acts on (`INSTANCE_GROUP` in `files/usr/local/bin/minikube-gce-worker.sh`, `WORKERS` in `files/usr/local/bin/minikube-worker.sh`) | UPPERCASE constant at the top |
| Data only the caller can supply (a Spotify URI) | Positional argument, parsed with the template in `.claude/reference/bash/argument-parsing.md` |
| A path the host layout fixes (`/opt/hippocampus`) | Written inline where it is used - `ENTRYPOINT` names the script's own directory (`$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)`) in every other definition of it, so reusing the name for a hardcoded path drops the only meaning it carries |

An openbox keybind (`files/home/kai/.config/openbox/rc.xml`) and a systemd unit (`files/etc/systemd/system/backup.service`) both invoke these with no arguments, so a flag added for a tunable has no caller left that could set it.

## Notification Urgency

Take the first row that matches when sending a desktop notification.

| The notification | Form |
|------------------|------|
| Reports damage that keeps growing until the user acts, such as a thin pool filling toward the point where writes fail | `notify-send --urgency=critical --hint=string:x-dunst-stack-tag:<key>` (`files/home/kai/.xinitrc`) - the `[critical]` rule in `files/home/kai/.config/dunst/dunstrc` keeps it on screen in dunst's red until clicked, and the tag folds repeats of one key into a single notification |
| Reports a failure that stays put until the user gets to it | `notify-send --app-name=sticky-note --hint=string:x-dunst-stack-tag:<key>` (`files/etc/systemd/system/notify-failure@.service`) - `files/home/kai/.config/dunst/dunstrc` matches that app name to keep it on screen in its own color until clicked, and the tag folds repeats of one key into a single note |
| Reports an agent's progress from a claudex hook | The notify MCP server with `urgency:"low"` and `"expire-time":10` (`files/home/kai/.config/claudex/config/hooks/Notification.sh`) |
| Answers something the user just did (volume, playback, recording, a tmux keybind) | `notify-send` with no `--urgency`, which leaves `normal` |

## Remote Storage

Pick the row by where the file is read and the column by whether it must stay unreadable to whoever can read the bucket or the Drive.

| The file | Readable as stored | Unreadable without a key |
|----------|--------------------|--------------------------|
| Stays on the host: read across in bulk, which a mount answers by downloading again every file not read within the last hour, the `--vfs-cache-max-age` default (`~/brain/report`, which `.claude/commands/explain-diff.md` greps), read at login before any mount is up (`~/.secrets`, which `files/etc/profile.d/secrets.sh` exports), or a single file rather than a directory, which a mount reaches only by mounting over its parent directory (`~/.local/share/fish/fish_history`) | Its path added to `files/usr/local/bin/sync.sh` (`gcloud storage cp` for a file, a `gcloud storage rsync` pair for a directory), which syncs only the paths it names to `gs://kaidotio-sync` - the bucket's noncurrent-version retention is declared in `terraform/google/main.tf` (`versioning` and its `lifecycle_rule`), and Cloud Storage charges data transfer only on download, so a daily upload costs storage alone | The same `files/usr/local/bin/sync.sh` entry, encrypted before upload with a key kept outside every path the script uploads yet recoverable without the host - a key uploaded beside its ciphertext opens it for anyone who reads the bucket, and one kept only on the host leaves the upload undecryptable once the host is lost |
| Any other file, which nothing needs on the host | `/mnt/gdrive` - `files/etc/systemd/user/rclone-gdrive.service` keeps it mounted from login, so a script reads and writes it as a plain path | `vault put` (`files/home/kai/bin/vault`) - `files/etc/systemd/user/rclone-gdrive.service` mounts `gdrive:` without a crypt remote, so a file under `/mnt/gdrive` is stored in plaintext |

## Workflow

| Operation | `setup.sh` array | Suggest to user |
|-----------|------------------|-----------------|
| Add file | Add target path to `_USER_TARGETS` or `_SYSTEM_TARGETS` | `ln -s <source> <destination>` (per user in `_USERS` for `_USER_TARGETS`) |
| Add directory | Add target path to `_USER_TARGETS` or `_SYSTEM_TARGETS` | `rm -rf <destination>` + `ln -s <source> <destination>` (`setup.sh` only `rmdir`s, so a non-empty destination aborts it) |
| Rename file | Update entry | `rm <old_destination>` + `ln -s <new_source> <new_destination>` |
| Delete file | Remove entry | `rm <destination>` |

Source/destination follow `Directory Structure`.

## Directory Structure

| Path Pattern | Symlink Target |
|--------------|----------------|
| `files/home/kai/*` | `/home/kai/*` |
| `files/etc/*` | `/etc/*` |
| `files/usr/local/bin/*` | `/usr/local/bin/*` |
| `files/usr/local/lib/*` | `/usr/local/lib/*` |
| `files/usr/share/*` | `/usr/share/*` |

## Reference

If calling `tmux` from a script:
  Read: `.claude/reference/files/tmux.md`
