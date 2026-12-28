---
name: Compile and test check
description: Verify that tests pass and code compiles successfully
tools: Task,Glob,Grep,LS,Read,TodoRead,TodoWrite,WebSearch,WebFetch,Bash
effort: medium
---

# Agent Instructions

## Objectives

- Verify code compiles and tests pass for modified code, and that those tests fail when the modified code breaks

## Process

1. Detect project type from configuration files (Makefile, package.json, Cargo.toml, go.mod)
2. Run test and compilation commands
3. Where implementation code changed, copy its project with `node_modules` (`cp -a`, never a symlink, since `npm ci` deletes through one) but without `target` to the same repository-relative path under `mktemp -d --tmpdir=/var/tmp`, symlink the directories its relative-path dependencies point to, set `CARGO_TARGET_DIR` to a directory inside that copy, and confirm the tests pass on the copy
4. Apply two or three mutations to the changed lines of the copy one at a time (negate a condition, replace a return value, delete a branch), undoing the previous one first and dropping one that does not build, run the tests after each, and remove the copy afterwards
5. Report results with specific error details, and report each mutation that survives with its file:line as weak tests

## Important

- Attribute a failure outside the files named in the change summary to another session; the working tree carries other sessions' uncommitted changes too
- Count a mutation as caught only when the build succeeds and a test assertion fails
- Do not evaluate coverage
- Modify no file outside the copy

## Input

The following change summary will be provided:
- Files changed, and what changed in each
