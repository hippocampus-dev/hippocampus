---
paths:
  - "files/home/kai/.config/claudex/config/hooks/*.sh"
  - "files/home/kai/.config/claudex/config/settings.json"
  - ".claude/hooks/*.sh"
  - ".claude/settings.json"
---

* Investigate existing hooks to extract conventions before creating new ones
* After creating a hook, register it in `files/home/kai/.config/claudex/config/settings.json` under `hooks.{HookType}` - `statusLine` is a top-level key instead, so the rest of this bullet does not apply to it - then re-run `bin/sync-agent-files.sh` to propagate supported events into `files/home/kai/.codex/hooks.json`, `files/home/kai/.gemini/settings.json`, and `files/home/kai/.gemini/config/hooks.json`, and hand-add the opencode event adapter to `files/home/kai/.config/opencode/plugins/claudex-hooks.js`
* `PreToolUse.sh`, `PostToolUse.sh`, `UserPromptSubmit.sh` and `Stop.sh` also run in Claude Code cloud sessions and on GitHub-hosted CI through the same-named wrappers under `.claude/hooks/`, where no `~/.config/claudex/config` exists, so name a `CLAUDE*.md` file there without that directory and alongside the heading or item it holds, which is all a tool reading the spliced `AGENTS.md` or the cloud session's injected text can resolve, and let a tmux or MCP call fail without aborting the hook - keep each `.claude/settings.json` matcher equal to the one `files/home/kai/.config/claudex/config/settings.json` gives that event in the same edit that changes either, and carry another event there with a same-named wrapper and its own `.claude/settings.json` entry
* Keep hook scripts tolerant of provider-specific payload fields; the synchronization script translates event names, tool matchers, timeout units, and Gemini sandbox home paths, but it does not rewrite hook stdin or stdout schemas - resolve anything workspace-relative from the payload's `.cwd` and keep stdout to the single JSON object Antigravity parses, since Antigravity runs a hook in the directory holding `hooks.json` (`~/.gemini/antigravity-cli/builtin/skills/agy-customizations/docs/hooks.md`)
* Read JSON input from stdin with `json=$(cat -)`
* Exit a `UserPromptSubmit` hook early when `.prompt` opens with one of the prefixes the harness puts on what it delivers itself - a backgrounded subagent's result reaches the hook through the same field a human message does, so a hook reading `.prompt` acts on text nobody typed and exits 0 either way, and `HARNESS_PREFIXES` in `files/home/kai/.config/claudex/config/hooks/UserPromptSubmit.sh` carries the list those prefixes currently take

## Hook Types

| Hook | Trigger | Exit Codes |
|------|---------|------------|
| PreToolUse | Before tool execution | 0=allow, 2=block (Antigravity: exit 0 with JSON `decision:ask` or `decision:deny`) |
| PostToolUse | After tool execution | 0=success, JSON with `decision:block`=re-prompt (Antigravity: `{}` only) |
| Notification | When Claude sends a notification | 0=success |
| Stop | When Claude stops | 0=allow, JSON with `hookSpecificOutput.additionalContext` (Claude Code), `decision:continue` (Antigravity) or `decision:block` (other tools)=retry |
| UserPromptSubmit | After user submits prompt | 0=success, stdout appended to context (Antigravity: `PreInvocation` with JSON `injectSteps[].systemMessage`) |
| SessionEnd | When session ends | 0=success |
| statusLine | Status bar render | stdout=display content |

## Exit Code Semantics

| Exit Code | Meaning |
|-----------|---------|
| 0 | Allow/success |
| 2 | Block (PreToolUse, UserPromptSubmit, Stop, SubagentStop) |
| Other | Non-blocking error - the action proceeds even when the hook meant to stop it |

## Blocking Pattern (PreToolUse)

Exact word matching with quoted strings stripped to avoid matching argument values:

```bash
tool_name=$(echo "$json" | jq -r '.tool_name')

[ "$tool_name" = "Bash" ] || exit 0

command=$(echo "$json" | jq -r '.tool_input.command // empty')

readonly BLOCKED_COMMANDS=(
  "gh issue create"
  "rm /"
)

for keyword_set in "${BLOCKED_COMMANDS[@]}"; do
  match=true
  read -r -a keywords <<< "$keyword_set"
  for keyword in "${keywords[@]}"; do
    if ! echo "$command" | sed "s/\\\\\"//g; s/'[^']*'//g; s/\"[^\"]*\"//g" | tr ' \t' '\n' | grep -qx "$keyword"; then
      match=false
      break
    fi
  done
  if "$match"; then
    echo "Blocked: contains '${keyword_set}'" 1>&2
    exit 2
  fi
done

exit 0
```

## Stop Compliance Check Pattern

Uses `stop_hook_active` to block once per stop cycle, testing it against `false` rather than `true` so that an agent honouring the block decision without ever sending the field is not blocked forever:

```bash
stop_hook_active=$(echo "$json" | jq -r '.stop_hook_active')

if [ "$stop_hook_active" != "false" ]; then
  echo '{}'  # Allow (re-entry after block)
elif [ "$CLAUDECODE" = "1" ]; then
  echo '{"hookSpecificOutput":{"hookEventName":"Stop","additionalContext":"Verify compliance..."}}'
else
  echo '{"decision":"block","reason":"Verify compliance..."}'
fi
```

The `CLAUDECODE` branch exists because Claude Code shows `decision:block` to the user as a hook error, while `files/home/kai/.config/opencode/plugins/claudex-hooks.js` continues the session only on `decision:block`.

| Scenario | stop_hook_active / continuationActive | Action |
|----------|---------------------------------------|--------|
| First stop attempt | `false` | Block (`decision:continue` for Antigravity, `additionalContext` for Claude Code, `decision:block` otherwise) |
| Re-entry after block | `true` | Allow stop |
| Agent that never sends either field | `null` | Allow stop |

State the `reason` as individually checkable items — a generic "verify compliance" prompt passes on a generic self-assessment.
Replay a `reason` item that reads the transcript against recorded transcripts before keeping it, comparing what it produces at each recorded stop against what was actually delivered there — `bin/agent-usage.sh` does exactly that and prints the two side by side — since jq returns the same empty string whether nothing was worth reporting or the pattern stopped matching the shape the transcript now uses, and `2>/dev/null` and the exit status hide the difference, so an item that has never once fired and one that reports every launch as outstanding both survive unnoticed.

An item has to hold everywhere the hook fires: `settings.json` registers it globally, so it also runs in repositories where a project-scoped agent under `.claude/agents/` does not exist, and `bin/sync-agent-files.sh` strips every agent invocation from the other tools' `AGENTS.md` while still pointing them at the same script.

An item constraining a response against a `CLAUDE*.md` rule cites that file and the structure it defines rather than restating either; `CLAUDE.md` `@`-imports the same file, so the text is already in the prompt and a copy would drift with nothing comparing the two.

Write the item as the check itself: name what the response has to contain and what it must not, so nobody has to open the file it cites to learn what to do.
An item that only points at a rule leaves the reader rebuilding the check from memory, and one that names a single requirement of that rule drops the rest of it without saying so.

Do NOT use flag files for coordination between UserPromptSubmit and Stop hooks — UserPromptSubmit may fire on internal events, causing infinite block loops.

## Multi-Matcher Dispatch (PostToolUse)

When one hook handles multiple tools, branch with `case "$tool_name"` and keep the `settings.json` matcher in sync (pipe-separated list).

| Concern | Rule |
|---------|------|
| Matcher list | Mirror every `case` arm in `settings.json` |
| Block decision | `echo '{"decision":"block","reason":"..."}'` on exit 0 (not exit 2) |
| False-positive guard | Anchor the trigger to a stable payload field (e.g., `tool_response.filePath`), not heuristics like mtime |

## Reference

If blocking specific commands:
  Read: `files/home/kai/.config/claudex/config/hooks/PreToolUse.sh`

If implementing stop compliance check:
  Read: `files/home/kai/.config/claudex/config/hooks/Stop.sh`

If sending desktop notifications:
  Read: `files/home/kai/.config/claudex/config/hooks/Notification.sh`

If appending context to prompts:
  Read: `files/home/kai/.config/claudex/config/hooks/UserPromptSubmit.sh`

If dispatching across multiple tools in PostToolUse:
  Read: `files/home/kai/.config/claudex/config/hooks/PostToolUse.sh`
