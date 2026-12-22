---
description: Output the git commands that stage the files modified in current session, or every change in the working tree that belongs to one topic when the argument names one, or the hunk selections behind those commands when the argument is hunks
argument-hint: [hunks|<topic>]
allowed-tools: Bash(git:*), Bash(echo:*), Write
disable-model-invocation: true
---

Analyze the conversation history and report which hunks of the working tree were created, modified, or deleted during this session, or, when the argument names a topic, which hunks of the working tree belong to that topic whichever session made them.

## Working Tree Status

!`git status --porcelain`

## Session Pane

!`echo $TMUX_PANE`

## Instructions

1. **Read the working tree**: Use `git status --porcelain` to list untracked files and `git diff --no-textconv` to read the hunks of every tracked file.
   Hunks are numbered from 1 per file, in the order they appear in that file's diff.
   `--no-textconv` is required: a `.gitattributes` diff driver otherwise renumbers the hunks away from the ones staging walks.

2. **Identify changed files**: Review the conversation to find all files that were:
   - Created (using Write tool)
   - Modified (using Edit tool)
   - Deleted (using Bash rm or mentioned as deleted)

   When the argument names a topic, take every file `git status --porcelain` lists as a candidate as well, since the sessions sharing the working tree cannot commit, so a change for the topic is often left by one that has already ended.

3. **Output format**: The whole argument after this prompt is either `hunks`, which picks the form, or the topic, no code fence may appear in it, and never run what the command form prints:

   | Argument | Emit |
   |----------|------|
   | the topic, or nothing | one summary line per file the script stages, then `sh /absolute/path/to/.stage-%14` naming the script this command wrote, and nothing else |
   | `hunks` | `hunks: 1,3 file: /absolute/path/to/file1` and `hunks: all file: /absolute/path/to/file2`, one line per file, and nothing else |

   - `hunks` takes no topic beside it, since `~/bin/claudex-with-worktree` is the only caller of that form and deletes the session branch once it has merged it, so a hunk left out of the plan is discarded with the branch
   - `all` selects every hunk of that file
   - A comma-separated list of 1-based indexes selects individual hunks, written without spaces
   - A file left without a single selected hunk carries no line in either form and no guard in the script, since an answer stream of nothing but `n` walks `git add -p` and stages nothing
   - A topic that leaves no file at all emits one line saying nothing in the working tree relates to it and writes no script, since a script naming no file is left holding its own `rm` and reports success without staging anything
   - The path comes last in a `hunks:` line so that a path containing spaces stays parsable
   - The script is `.stage-$TMUX_PANE` in the working directory, since parallel sessions share that directory and a fixed name lets one overwrite the staging run of another
   - A `.stage-$TMUX_PANE` this session wrote and nobody has run yet is rewritten with every file it stages beside whatever this run selects, its hunk selections and guard hashes read again from the working tree as it now stands under the scope the request that wrote it gave, step 6 narrowing only what this run adds, and its files carry summary lines like any other, since a run reporting nothing left to stage leaves that script guarding a tree that has since moved, so it fails its guard once it is finally run; where neither keeps a hunk, the one line saying so also names that script as stale, since this command has no tool that deletes it
   - Write no script and say so when `$TMUX_PANE` is empty, since every session running without one would otherwise share a single `.stage-` file
   - The script carries no `.sh` extension, since a repository's shell-script rules and sweeps glob `**/*.sh` and would take a generated one-liner as an input
   - The script holds a guard for every file it stages, then `git add -- '/absolute/path/to/file1' '/absolute/path/to/file2'` carrying every file selected as `all`, dropped when no file is, then `printf 'y\nn\n' | git add -p -- '/absolute/path/to/file3'` for each remaining file, then `rm -- '/absolute/path/to/.stage-%14'`, all joined into one line with ` && `
   - The `rm` sits last in the ` && ` chain, since a script that survived a successful run would stage against a working tree that has moved on when it is run again
   - Every guard sits ahead of the first `git add`, since the answer streams were all written against one reading of the working tree, so a chain that checked as it staged would leave the index holding the arbitrary first half of a plan the rest of the tree has already outgrown
   - The guards are wrapped as `{ [ ... ] && [ ... ] || { echo 'the working tree moved since this script was written - run /git:stage again' >&2; exit 1; }; }`, since a guard that stops the chain without a word leaves nothing that tells a failed run apart from a broken one
   - The script wraps every path in single quotes and writes an embedded `'` as `'\''`, since a path carrying a space, a quote or a `$(...)` otherwise splits or runs once the script does
   - A diff guard is `[ "$(git diff --no-textconv -- '/absolute/path/to/file3' | git hash-object --stdin)" = 24e64cfe51b3f20f4e66fe25972be3d242e3f835 ]` holding what that pipeline returns while this command reads the file, since the working tree can change before the script runs and `git add -p` then walks hunks the answer stream was not written for
   - An untracked file takes `[ "$(git hash-object -- '/absolute/path/to/file2')" = 24e64cfe51b3f20f4e66fe25972be3d242e3f835 ]` in place of the diff guard, since `git diff` reports nothing for a path it does not track
   - An answer stream is one `printf` argument carrying one `y` or `n` per hunk in diff order separated by `\n`, `y` for a selected one, and takes a leading `y` for a file whose mode changed, since `git add -p` reads one line per prompt and asks about the mode before it walks any hunk
   - A summary line is `- /absolute/path/to/file1: hunks 1,3 of 5 - 変更内容` or `- /absolute/path/to/file2: all - 変更内容`, is written in Japanese, names a mode change beside the hunks where the file carries one, and carries no reason for a hunk being in or out and none for the change itself, since every hunk is in because this session changed it, or because it belongs to the topic where the argument names one, and the commit message written from the staged index carries the rest
   - A summary line reports the selection the script encodes, since one written beside the script rather than from it can name a file or a hunk the script does not carry

4. **Report `all` where hunks do not apply**: Untracked files, deleted files, binary files, and mode-only changes carry no hunk the caller can address individually

5. **Include deleted files**: Deleted files should be included (staging them stages the deletion)

6. **Exclude**: Do not include files that were only read, not modified.
   Without a topic, do not include hunks that were already present before this session started, even when they sit in a file this session also changed; with one, do not include the files and hunks that belong to something other than the topic, whichever session changed them.
   Judge that relation from what the conversation was doing when the edit was made, and from the hunk's own content where one exchange changed things for several topics or no edit in this conversation made the hunk.
   Exclude such a hunk through the answer stream alone, never by rebuilding the file from HEAD and reapplying this session's edits, since the working directory is shared with parallel sessions that cannot commit and a rebuild discards uncommitted work no commit holds.
   Keep a hunk that carries any change for the topic even where it carries changes for something else too, since the answer stream holds one `y` or `n` per hunk and can take no part of one.
