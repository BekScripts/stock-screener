---
type: reference
title: Task protocol
---

# Task protocol

How a task in this plan goes from a file to merged code. Three roles:

| Role | Who | Does |
| --- | --- | --- |
| **Owner** | Aziz | **Merges every PR.** Makes the decisions only an owner can: money, credentials, approvals, arming, anything on a real account. |
| **Orchestrator** | The Claude session the owner handed the project to | Picks the next task, starts an implementing agent, reviews its PR, sends it back or recommends it to the owner for merge, keeps the plan's status current. Never merges. |
| **Implementing agent** | A Claude Code agent the owner starts in VS Code, on the owner's machine, for one task | Implements exactly one task and opens one PR with a report. |

Tasks are listed with their status in the [plan index](index.md). Each task's
**Executor** line says who does it: `agent`, `owner` or `orchestrator`.

## Starting a task (owner)

The orchestrator tells the owner which task is next. The owner opens the
repository in VS Code, starts a new Claude Code conversation, and pastes this,
with the task ID filled in:

```text
Implement plan task <TASK-ID> in this repository.

1. Read docs/reference/plan/protocol.md and follow it exactly. Your task file
   is in docs/reference/plan/ (the plan index links it).
2. Before anything else, run `git status`. If there are uncommitted changes,
   stop and tell me. Then `git fetch origin main` and create the branch named
   in the task file from origin/main.
3. This is my own machine. Never read, print or use values from .env or any
   broker key. Never run paper-ops, prospective, deployment, execution or any
   other command against the real runtime, the paper account, .operations/,
   .evidence/ or the research databases. Tests only; they isolate themselves.
4. Never merge, never force-push, never push to main.
5. When you are done, or if you hit a stop condition, reply with the report
   from the protocol's template, and the PR link if you opened one.
```

When the agent finishes, the owner pastes its report, or just the PR link, to
the orchestrator, which reviews it.

## For the implementing agent

You were given one task ID, for example `P1-T1`. Do this, in order.

### 1. Read before you write

1. `AGENTS.md`, then the skills it requires for what you will touch.
2. [Project state](../PROJECT_STATE.md) and this protocol.
3. Your task file, all of it, and every file it names under **Where to look**.
4. [Things explicitly not to change](../state/do-not-change.md) if your task
   touches portfolio, execution, paper-operations, broker or soak code.

The task file is your contract. If it conflicts with `AGENTS.md` or with the
do-not-change list, those win, and you report the conflict.

### 2. Work on one branch from the latest `main`

```bash
git fetch origin main
git switch -c <branch named in the task file> origin/main
```

### 3. Implement only the scope

- Do what **What to change** says, and nothing in **Out of scope**.
- Every acceptance criterion needs evidence: a test, or for docs a page that
  builds. Where the task fixes a defect, at least one test must fail without
  your change. Check that it does.
- Follow the testing skill: one marker per test, outcomes not internals, no
  skips, no weakened assertions.
- Update the documentation the `AGENTS.md` checkpoint table requires, in the
  same commits. Do **not** edit the status column of the plan index; the
  orchestrator owns it.

### 4. Stop instead of guessing

Stop, open no PR, and report back if any of these happen. Put the literal
token in your report so the orchestrator can route it.

| Token | When |
| --- | --- |
| `HUMAN_REQUIRED` | The next step needs an owner decision: a number nobody approved (a limit, a window, a threshold), credentials, a real account, arming, deployment, or anything financial. |
| `ARCHITECTURE_BLOCKED` | Doing the task correctly means changing or choosing a versioned contract, an authority boundary or a frozen decision the task file did not authorise. |
| `TASK_UNCLEAR` | The task file is wrong about the code, or two of its requirements contradict each other. Say exactly where. |

Also stop on anything listed in the task's own **Stop and report** section.

### 5. Verify

```bash
make check          # must pass: lint, format, strict types, all tests, coverage
```

Also run `make check-web` if you touched `frontend/`. Never report a check you
did not run. If `make check` fails for a reason unrelated to your task, say so
and show the failure; do not fix unrelated code in the same PR.

### 6. Open one PR against `main`

- Conventional commits (git-workflow skill), ending with the attribution lines
  your session gives you.
- PR title: `<type>(<scope>): <summary> [<task ID>]`.
- PR body: exactly the report template below.
- Push with a plain `git push`. Never force-push. Never merge.
- Every commit passes `make check` on its own, not only the head. The owner's
  history is bisected, and a commit that cannot type-check alone breaks that.
- Never stop, kill or signal a process you did not start. To stop your own
  run, use its process id, not a pattern such as `pkill -f`: a pattern matches
  the owner's processes too.
- A CLI test that matches text in a usage error strips terminal styling first.
  Typer styles errors when it detects CI, so a substring check that passes
  locally fails on GitHub.

### Report template (the PR body)

```markdown
## Task
<task ID> — <task title> (docs/reference/plan/...)

## What changed
<One short paragraph per logical change. Claims must be visible in the diff.>

## Acceptance criteria
- [x] AC1 <restated> — evidence: `<test name>` / `<file>:<line>`
- [ ] AC2 <restated> — not met: <why>

## Fails without the change
<The test(s) that fail on origin/main and pass on this branch, and how you checked.>

## Checks run
<Exact commands and their result lines. Nothing you did not run.>

## Deviations from the task file
<None, or each deviation and why.>

## Risks and open questions
<None, or each one.>

## Stop tokens
None
```

### Never

- Merge a PR, force-push, rewrite history, or push to `main`.
- Change anything under `.github/workflows/`.
- Read, write or print credentials, or put any in code, tests or docs.
- Touch an operator's runtime root (`.operations/`), the research databases, or
  `.evidence/`. Tests use temporary directories.
- Make a request to a real broker, or enable, add or imply live trading.
- Arm, disarm, rebind or deploy anything real.

## For the orchestrator

### Picking the next task

Take the first task in the index whose status is `ready` and whose
dependencies are `merged`. Run tasks one at a time unless two touch disjoint
files and neither edits `PROJECT_STATE.md`. Mark it `in progress` in the index
when the agent starts.

### Reviewing a PR

Follow [the review contract](https://github.com/BekScripts/stock-screener/blob/main/.ai/REVIEW_CONTRACT.md).
In short, treat the report as claims and verify each one.

1. Read the report, then the whole diff.
2. For every acceptance criterion, find the code and the test that prove it.
   For a production claim, find the production caller.
3. Check the safety boundaries: fail closed on missing evidence, versioned
   contracts unchanged or added beside, no live path, no default number nobody
   approved, the do-not-change list respected.
4. Run `make check` on the PR head in a clean checkout. Where it is cheap,
   confirm a "fails without the change" test really fails on `main`.
5. Wait for CI to be green.

### Verdict

Post the verdict as a PR comment, with findings.

| Verdict | Then |
| --- | --- |
| `APPROVE` | Post the verdict with "recommended for merge", set the task to `approved` in the index, and tell the owner. After the owner merges, set it to `merged` and update `PROJECT_STATE.md` if the task cleared a blocker. |
| `CHANGES_REQUESTED` | List each finding with file and line. Send the agent back to the same branch. Re-review from step 1. |
| `HUMAN_REQUIRED` | Stop. Set the task to `owner` and ask the owner the specific question, with options. |
| `ARCHITECTURE_BLOCKED` | Stop. Write the decision as two or three options with their trade-offs, and ask the owner. |

### Merge authority

**Only the owner merges.** The owner decided this on 2026-12-01, replacing a
delegation to the orchestrator recorded earlier the same day. The orchestrator
reviews, posts its verdict on the PR, and recommends; the owner reads the
verdict and merges, or doesn't. No agent and no orchestrator merges a PR,
including the orchestrator's own documentation PRs.
