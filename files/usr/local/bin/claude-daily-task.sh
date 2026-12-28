#!/usr/bin/env -S bash -l

set -Eeo pipefail
trap 'echo "exit $?: $BASH_COMMAND(line $LINENO)" >&2' ERR

# TimeoutStartSec of minikube.service plus that of minikube-reset.service
readonly BOOT_SECONDS=5400
readonly POLL_SECONDS=5

cd /opt/hippocampus

today=$(date +%Y-%m-%d)
yesterday=$(date -d yesterday +%Y-%m-%d)
yesterday_epoch=$(date -d "${yesterday} 00:00:00" +%s)
today_epoch=$(date -d "${today} 00:00:00" +%s)

log_format=$(cat <<EOS
After completing the work (regardless of whether any files were modified), always write a log in English to the Log path shown below. The Log path is an absolute path under your home directory; never write under the repository mirror files/home/kai/brain, always use the literal absolute path shown. Create parent directories as needed. Use this format:

## Investigated
<!-- What was checked and how -->

## Decided
<!-- Findings, root causes, and reasoning for each action or non-action -->

## Changed
<!-- Files modified with absolute paths and why. Write "No changes" if nothing was modified. -->

## Skipped
<!-- Issues intentionally not addressed and the reason (e.g., criteria not met, out of scope) -->
EOS
)

issue_format=$(cat <<EOS
For each item you left for a human whose resolution is a change to this repository, rather than to the host, the cluster's live state or this task's own scope, and that you left for a reason other than these instructions telling you to leave it alone, draft a GitHub issue so the human can decide on it, and write the drafts as a JSON array of objects with title and body to the Log path with .md replaced by .issues.json; this script opens them in hippocampus-dev/hippocampus after the run, so never open, comment on or edit an issue yourself. Title each "[daily-task] <namespace>/<workload> <container>: <field path in the Pod spec>" (for example "[daily-task] loki/loki-memcached memcached: livenessProbe.timeoutSeconds"), or "[daily-task] <kind>/<name>: <field path>" for anything that is not a container, since the script skips a draft whose title matches an issue that is open or was closed as not planned, and another task may draft the same item. In the body name the task, the file to change, the change you would make and the evidence for it, naming any token, key or password without reproducing its value. Never write @claude in the title or body: .github/workflows/claude.yaml starts on an issue opened with it and would apply the change before the human has decided. Record each draft's title in the log.
EOS
)

# Persistent=true catches up a missed run at boot, before minikube-reset.service has finished
deadline=$(($(date +%s) + BOOT_SECONDS))
until [ "$(date +%s)" -ge "$deadline" ] || systemctl is-active --quiet minikube-reset.service; do
  sleep "$POLL_SECONDS"
done

# Concurrent refreshes revoke each other's token; only a real prompt refreshes
claudex --print --model=claude-haiku-4-5 -p "Reply with OK." > /dev/null || true

pids=()

claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Investigate all pods on minikube across all namespaces. If any are in a non-running state, have high restart counts, or have containers not ready, fix the root cause. Do not change any setting that sizes a container's memory, including resources.requests.memory, resources.limits.memory, GOMEMLIMIT, GOGC, JVM heap options and the istio proxy resource annotations. Record the need in your log instead: separate tasks own part of the plain memory requests and limits, and everything they do not reach is deliberately left to a human. CPU is yours to fix as usual, except on a container that derives a thread or proxy count from limits.cpu, whether through a divisor-less resourceFieldRef as GOMAXPROCS and mcrouter's --num-proxies do or by reading the cgroup quota directly as a JVM or a tokio runtime does. There leave limits.cpu alone whatever value you would give it, and record what you would have set, since those runtimes round the quota in different directions and a change that leaves one count where it was moves another — 1500m to 2000m holds a rounded-up count at 2 while moving a rounded-down one from 1 to 2 — and that shifts the workload's parallelism and with it memory behavior a separate task owns. Settle which containers those are from the workload's language the way .claude/rules/cluster/manifests.md says to, and where that cannot be settled leave the value alone and record it rather than taking the absence of an answer for a no. Never start, stop, restart or delete minikube, its VM, kubelet or containerd; if the cluster is still unreachable after repairing ~/.kube/config as .claude/skills/kubernetes-operations/SKILL.md describes, record that in the log and stop. Make minimal changes, do not refactor unrelated code.

${log_format}

${issue_format}

Log path: ${HOME}/brain/report/${today}/tasks/pods.md
EOS
)" &
pids+=($!)

claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Investigate all ArgoCD applications. If any are in a failed or degraded state, fix the root cause. Do not change any setting that sizes a container's memory, including resources.requests.memory, resources.limits.memory, GOMEMLIMIT, GOGC, JVM heap options and the istio proxy resource annotations. Record the need in your log instead: separate tasks own part of the plain memory requests and limits, and everything they do not reach is deliberately left to a human. CPU is yours to fix as usual, except on a container that derives a thread or proxy count from limits.cpu, whether through a divisor-less resourceFieldRef as GOMAXPROCS and mcrouter's --num-proxies do or by reading the cgroup quota directly as a JVM or a tokio runtime does. There leave limits.cpu alone whatever value you would give it, and record what you would have set, since those runtimes round the quota in different directions and a change that leaves one count where it was moves another — 1500m to 2000m holds a rounded-up count at 2 while moving a rounded-down one from 1 to 2 — and that shifts the workload's parallelism and with it memory behavior a separate task owns. Settle which containers those are from the workload's language the way .claude/rules/cluster/manifests.md says to, and where that cannot be settled leave the value alone and record it rather than taking the absence of an answer for a no. Never start, stop, restart or delete minikube, its VM, kubelet or containerd; if the cluster is still unreachable after repairing ~/.kube/config as .claude/skills/kubernetes-operations/SKILL.md describes, record that in the log and stop. Make minimal changes, do not refactor unrelated code.

${log_format}

${issue_format}

Log path: ${HOME}/brain/report/${today}/tasks/argocd.md
EOS
)" &
pids+=($!)

claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Investigate recent GitHub Actions workflow runs. If any have failed, fix the root cause. Never start, stop, restart or delete minikube, its VM, kubelet or containerd; if a failure traces back to the cluster being unreachable even after repairing ~/.kube/config as .claude/skills/kubernetes-operations/SKILL.md describes, record that in the log and leave it. Make minimal changes, do not refactor unrelated code.

${log_format}

${issue_format}

Log path: ${HOME}/brain/report/${today}/tasks/gha.md
EOS
)" &
pids+=($!)

# All three edit the same overlay files, so they run in sequence
# An earlier one must not gate a later one under set -e
(
sizing_code=0
claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Reclaim over-provisioned memory requests on minikube. Enumerate Deployment, StatefulSet and DaemonSet containers across all namespaces that already have resources.requests.memory set, drop any workload managed by VPA and any injected sidecar such as istio-proxy, and record every drop in the log. Record likewise, without changing anything, every container whose Pod does not trace back to one of those three kinds, counting a Deployment's Pod as tracing back through its ReplicaSet, and including Pods with no owner at all, and say in each case why it is out of reach: an operator-managed CR such as a StrimziPodSet, a VitessShard or an EtcdLockserver, a static Pod defined on the node, or a Job.
Read usage from Mimir through Grafana's datasource proxy as .claude/skills/kubernetes-operations/reference/queries.md describes. Call M that container's max_over_time(container_memory_working_set_bytes{container!=""}[2d]) across the pods of its workload. Record and skip any container the query returns no series for.
Lower resources.requests.memory only when the manifest value is at least 256Mi, at least 2 times M, and the reduction is at least 128Mi. Set it to M multiplied by 1.2, rounded up to a whole Mi even where the manifest writes Gi, because rounding up in Gi can land back on the value already there and the cut silently never happens.
Never lower a container whose own cache or heap ceiling is derived from requests.memory, and record it instead: there the request is the ceiling, so M was measured under the very value you would cut. Decide that from the running Pod spec or from kustomize build, since the overlay usually carries only the number while the args consuming it live in a base.
Record and skip any container that was OOMKilled inside the same 2d window M covers, read from container.lastState.terminated.reason on that container with container.lastState.terminated.finishedAt for the time, because a kill anywhere in that window means M understates a peak the kill proves passed the limit. Say in the log which of three cases it is: a kill inside the past 24h on a container with its own resources.limits.memory, which a separate task considers unless that container sits outside its reach, a Knative Service among them, and whose own guards may still decline; a kill older than that, which no task acts on because that task only looks back 24h; or a kill on a container with no limit of its own, which came from node pressure and which nothing here can address. The last two are a human's to pick up, as is the first wherever that task cannot reach it.
Leave resources.limits, every CPU value, and every other memory-sizing setting alone: GOMEMLIMIT, GOGC, JVM heap options and the istio proxy resource annotations are a human's to change, not yours.
Confine edits to cluster/manifests/*/overlays/dev/ and follow .claude/rules/cluster/manifests.md, which loads for those files and governs circular ceilings, which value to compare against, and when to record a hypothesis instead of applying it. Record and leave alone anything whose value sits in a base manifest or in an operator-managed CR, and record and leave a Knative Service alone as well: its resources sit inline in the ksvc rather than in a Deployment patch, and this task does not size those. Never edit a live object, this script, or any rule.
Never start, stop, restart or delete minikube, its VM, kubelet or containerd; if the cluster is still unreachable after repairing ~/.kube/config as .claude/skills/kubernetes-operations/SKILL.md describes, record that in the log and stop.
Decide each container from these rules alone, on this run only.
Make minimal changes, do not refactor unrelated code.

${log_format}

${issue_format}

Log path: ${HOME}/brain/report/${today}/tasks/memory-requests.md
EOS
)" || sizing_code=$?

claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Relieve memory limits on minikube containers that were OOMKilled. Enumerate Deployment, StatefulSet and DaemonSet containers across all namespaces that have resources.limits.memory set and whose container.lastState.terminated.reason is OOMKilled with container.lastState.terminated.finishedAt inside the past 24h, read on that container rather than anywhere else in the Pod. Drop any workload managed by VPA and any injected sidecar such as istio-proxy, and record every drop in the log. Record likewise, without changing anything, every container whose Pod does not trace back to one of those three kinds, counting a Deployment's Pod as tracing back through its ReplicaSet, and including Pods with no owner at all, and say in each case why it is out of reach: an operator-managed CR such as a StrimziPodSet, a VitessShard or an EtcdLockserver, a static Pod defined on the node, or a Job.
Raise resources.limits.memory to twice that container's own limit on the Pod that was killed, taking the largest when several of its pods were killed with different limits, rounded up to a whole Mi even where the manifest writes Gi, and never below the limit the manifest already carries. Derive it from that limit rather than from observed usage: the kill proves the true peak passed the limit while a working set scraped once a minute missed it.
Change nothing and record it when the result would pass 2Gi, when the result equals what the manifest already carries, or when a comment on that container's entry in the overlay file you are about to edit, or inside that entry's resources block, says the limit deliberately caps a workload that grows without bound — an "Override upstream defaults" comment recording what upstream shipped is not that — since raising it there only widens the leak's runway. Read that comment from the overlay file itself; it does not survive kustomize build and never appears on a live object.
When the container takes its own heap or cache ceiling from limits.memory, raising the limit moves that ceiling too, so raise only while its usage stays below 80 percent of the very limit you anchored on. Decide that from the running Pod spec or from kustomize build, since the overlay usually carries only the number while the env consuming it lives in a base. Read that usage from Mimir through Grafana's datasource proxy as .claude/skills/kubernetes-operations/reference/queries.md describes, as max_over_time(container_memory_working_set_bytes{container!=""}[2d]) across the pods of its workload. At or above that share the application is filling the ceiling it was handed, so doubling only moves the same kill to a larger number: change nothing and record it. Do the same when the query returns no series for it.
Leave resources.requests.memory, every CPU value, and every other memory-sizing setting alone: GOMEMLIMIT, GOGC, JVM heap options and the istio proxy resource annotations are a human's to change, not yours, even when raising the limit moves what they resolve to.
Confine edits to cluster/manifests/*/overlays/dev/ and follow .claude/rules/cluster/manifests.md, which loads for those files and governs circular ceilings, which value to compare against, and when to record a hypothesis instead of applying it. Record and leave alone anything whose value sits in a base manifest or in an operator-managed CR, and record and leave a Knative Service alone as well: its resources sit inline in the ksvc rather than in a Deployment patch, and this task does not size those. Never edit a live object, this script, or any rule.
Never start, stop, restart or delete minikube, its VM, kubelet or containerd; if the cluster is still unreachable after repairing ~/.kube/config as .claude/skills/kubernetes-operations/SKILL.md describes, record that in the log and stop.
Decide each container from these rules alone, on this run only.
Make minimal changes, do not refactor unrelated code.

${log_format}

${issue_format}

Log path: ${HOME}/brain/report/${today}/tasks/memory-limits.md
EOS
)" || sizing_code=$?

claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Relieve CPU throttling on minikube containers. Enumerate Deployment, StatefulSet and DaemonSet containers across all namespaces that have resources.limits.cpu set, reading them from the running Pods rather than from the workload spec, since an injected sidecar is added at admission and appears only there. Drop any workload managed by VPA and any injected sidecar such as istio-proxy, and record every drop in the log — a sidecar takes its limit from the sidecar.istio.io/proxyCPULimit annotation rather than from a resources block, so where one crosses the threshold below, say so in the log and leave it for a human. Record likewise, without changing anything, every container whose Pod does not trace back to one of those three kinds, counting a Deployment's Pod as tracing back through its ReplicaSet, and including Pods with no owner at all, and say in each case why it is out of reach: an operator-managed CR such as a StrimziPodSet, a VitessShard or an EtcdLockserver, a static Pod defined on the node, or a Job.
Read throttling from Mimir through Grafana's datasource proxy as .claude/skills/kubernetes-operations/reference/queries.md describes. Call T that container's increase(container_cpu_cfs_throttled_periods_total{container!=""}[2d]) divided by its increase(container_cpu_cfs_periods_total{container!=""}[2d]), forming that ratio per pod and taking the largest across the pods of its workload. Record and skip any container either query returns no series for, and any whose period count over the window is zero, since the share is then undefined rather than low.
Raise resources.limits.cpu only when T is at least 5 percent, to twice that container's own limit on the Pod that was throttled, taking the largest when several of its pods run with different limits, and never below the value the manifest already carries. Derive it from that limit rather than from observed CPU usage: the quota caps what a throttled container can consume, so its usage peak is a lower bound rather than the peak.
Change nothing and record it when the result would pass 2000m, when the result equals what the manifest already carries, or when the container derives a thread or proxy count from limits.cpu, whether through a divisor-less resourceFieldRef or without one as a runtime reading the cgroup directly does, and ceil() of the value in whole cores would differ before and after — this task only ever doubles, and doubling leaves ceil() where it was only at or below half a core, where every runtime's count is one either way — since that shifts the workload's parallelism and with it memory behavior a separate task owns. Establish that from the running Pod spec or from kustomize build, since the overlay usually carries only the number while the env or args consuming it live in a base, and where a runtime reads the cgroup directly it leaves nothing in either, so settle it from the workload's language the way .claude/rules/cluster/manifests.md says to, and where that cannot be settled change nothing and record it rather than taking the absence of an answer for a no.
Never lower resources.limits.cpu and never touch resources.requests.cpu: only the request is scheduled against, so a limit above what a container uses costs nothing while the node has CPU to spare, and lowering one creates the throttling this task exists to relieve.
Leave every memory value alone: resources.requests.memory, resources.limits.memory, GOMEMLIMIT, GOGC, JVM heap options and the istio proxy resource annotations are other tasks' or a human's to change, not yours.
Confine edits to cluster/manifests/*/overlays/dev/ and follow .claude/rules/cluster/manifests.md, which loads for those files and governs circular ceilings, which value to compare against, and when to record a hypothesis instead of applying it. Record and leave alone anything whose value sits in a base manifest or in an operator-managed CR, and record and leave a Knative Service alone as well: its resources sit inline in the ksvc rather than in a Deployment patch, and this task does not size those. Never edit a live object, this script, or any rule.
Never start, stop, restart or delete minikube, its VM, kubelet or containerd; if the cluster is still unreachable after repairing ~/.kube/config as .claude/skills/kubernetes-operations/SKILL.md describes, record that in the log and stop.
Decide each container from these rules alone, on this run only.
Make minimal changes, do not refactor unrelated code.

${log_format}

${issue_format}

Log path: ${HOME}/brain/report/${today}/tasks/cpu-limits.md
EOS
)" || sizing_code=$?
exit "$sizing_code"
) &
pids+=($!)

claudex --print --dangerously-skip-permissions --remote-control \
  -p "$(cat <<EOS
Generate a daily report for ${yesterday}. Gather information from:
1. That day's session logs under ~/.config/claudex/config/projects/ for the current project
2. That day's git log (git log --since="${yesterday}" --until="${today}" --all --oneline --numstat)
3. That day's Google Calendar events (gcal_list_events)
4. That day's task logs under ${HOME}/brain/report/${yesterday}/tasks/, written by the tasks of that day's own run - a day the timer skipped leaves no such directory, so record that it is missing and move on
5. That day's shell commands, which fish stamps with an epoch in its history (awk -v s=${yesterday_epoch} -v e=${today_epoch} '/^- cmd: /{c=substr(\$0,8)} /^  when: /{t=\$2+0; if (t>=s && t<e && c!="") {print c; c=""}}' ${HOME}/.local/share/fish/fish_history) - that file carries years of history, so never read it whole, and where a command carries a token, key or password as a literal, name the command without reproducing that value

Write the report in Japanese to the absolute path ${HOME}/brain/report/${yesterday}.md (never write under the repository mirror files/home/kai/brain) using this format:

# Daily Report - ${yesterday}

## Accomplished
<!-- From session logs, git commits, calendar events, task logs, and shell commands -->

## Decisions
<!-- Key decisions and their reasoning -->

## In Progress
<!-- Unfinished work, context for tomorrow -->
EOS
)" &
pids+=($!)

claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
  -p "$(cat <<EOS
Find which open issues in hippocampus-dev/hippocampus titled "[daily-task] ..." (gh issue list --repo hippocampus-dev/hippocampus --state open --search '"[daily-task]" in:title' --limit 1000) are already resolved. Count an issue as resolved only when the change it asks for has landed on main, read through gh api repos/hippocampus-dev/hippocampus/contents/<path>?ref=main or gh api repos/hippocampus-dev/hippocampus/commits?sha=main rather than from the working tree, which other sessions share with uncommitted edits, and, where the issue describes a symptom on the cluster or in GitHub Actions, that symptom no longer shows in live state. Leave open any issue you cannot settle either way. Never close, comment on or edit an issue yourself: write the resolved ones as a JSON array of objects with number and comment to the Log path with .md replaced by .closes.json, and this script closes them after the run. In each comment name the commit or the observation that settles it, naming any token, key or password without reproducing its value, and never write @claude. Never change a file other than those two, and never start, stop, restart or delete minikube, its VM, kubelet or containerd.

${log_format}

Log path: ${HOME}/brain/report/${today}/tasks/issues.md
EOS
)" &
pids+=($!)

code=0
for pid in "${pids[@]}"; do
  wait "$pid" || code=$?
done

# claude.yaml matches @claude case-insensitively
drafts=$(find "${HOME}/brain/report/${today}/tasks" -name '*.issues.json' -exec cat {} + | jq -cs 'add // [] | map(.title |= gsub("@+(?<name>claude)"; .name; "i")) | unique_by(.title)')

if [ "$drafts" != "[]" ]; then
  claudex --print --dangerously-skip-permissions --remote-control --model=sonnet \
    -p "$(cat <<EOS
Consolidate the GitHub issue drafts this run's tasks wrote to ${HOME}/brain/report/${today}/tasks/*.issues.json, each a JSON array of objects with title and body, against the "[daily-task] ..." issues in hippocampus-dev/hippocampus that are open or were closed as not planned (gh issue list --repo hippocampus-dev/hippocampus --state all --search '"[daily-task]" in:title' --limit 1000 --json number,title,body,state,stateReason --jq 'map(select(.state == "OPEN" or .stateReason == "NOT_PLANNED"))'). Count two items as the same when a single edit resolves both, such as one base manifest shared by several workloads or one digest bump that one task calls image and another image digest, not merely when they name the same workload or field. Merge drafts that are the same into one, keeping one of their titles verbatim and naming every affected workload and all their evidence in its body. Drop every draft that is the same as one of those issues and record that issue's number. Never open, close, comment on or edit an issue yourself, and never change a file other than the two below: write one JSON object to the Log path with .md replaced by .json, holding under openings the drafts left to open as an array of objects with title and body, and under refound the numbers of the open issues a draft was the same as; this script opens the former and keeps the latter from being closed after the run. Never write @claude in a title or body. Record in the log what became of each draft.

${log_format}

Log path: ${HOME}/brain/report/${today}/tasks/openings.md
EOS
  )" || code=$?
fi

# PreToolUse.sh blocks gh issue create inside claudex
issues=$(gh issue list --repo hippocampus-dev/hippocampus --state all --search '"[daily-task]" in:title' --limit 1000 --json number,title,state,stateReason)
consolidation=$(find "${HOME}/brain/report/${today}/tasks" -name 'openings.json' -exec cat {} + | jq -cs --argjson drafts "$drafts" 'add // {openings: $drafts}')
openings=$(jq -c --argjson issues "$issues" '.openings // [] | map((.title, .body) |= gsub("@+(?<name>claude)"; .name; "i")) | unique_by(.title) | map(select(.title as $title | $issues | any(.title == $title and (.state == "OPEN" or .stateReason == "NOT_PLANNED")) | not)) | .[]' <<< "$consolidation")
while IFS= read -r draft; do
  if [ -z "$draft" ]; then
    continue
  fi
  jq -re '.body' <<< "$draft" | gh issue create --repo hippocampus-dev/hippocampus --title "$(jq -re '.title' <<< "$draft")" --body-file -
done <<< "$openings"

closes=$(find "${HOME}/brain/report/${today}/tasks" -name '*.closes.json' -exec cat {} + | jq -cs --argjson issues "$issues" --argjson drafts "$drafts" --argjson consolidation "$consolidation" 'add // [] | map(.comment |= gsub("@+(?<name>claude)"; .name; "i")) | unique_by(.number) | map(select(.number as $number | ($consolidation.refound // [] | any(. == $number) | not) and ($issues | any(.number == $number and .state == "OPEN" and (.title | startswith("[daily-task] ")) and (.title as $title | $drafts | any(.title == $title) | not))))) | .[]')
while IFS= read -r close; do
  if [ -z "$close" ]; then
    continue
  fi
  gh issue close "$(jq -re '.number' <<< "$close")" --repo hippocampus-dev/hippocampus --reason completed --comment "$(jq -re '.comment' <<< "$close")"
done <<< "$closes"

exit "$code"
