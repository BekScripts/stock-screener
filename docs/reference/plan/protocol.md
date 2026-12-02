---
type: reference
title: Task protocol
---

# Task protocol

How a task in this plan goes from a file to merged code. Three roles:

| Role | Who | Does |
| --- | --- | --- |
| **Owner** | Aziz | Makes the decisions only an owner can: money, credentials, approvals, arming, anything on a real account. Can revoke any delegation below. |
| **Orchestrator** | The Claude session the owner handed the project to | Picks the next task, starts an implementing agent, reviews its PR, merges or sends it back, keeps the plan's status current. |
| **Implementing agent** | A Claude agent started for one task | Implements exactly one task and opens one PR with a report. |

Tasks are listed with their status in the [plan index](index.md). Each task's
**Executor** line says who does it: `agent`, `owner` or `orchestrator`.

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
| `APPROVE` | Merge with a merge commit. Set the task to `merged` in the index, and update `PROJECT_STATE.md` if the task cleared a blocker. |
| `CHANGES_REQUESTED` | List each finding with file and line. Send the agent back to the same branch. Re-review from step 1. |
| `HUMAN_REQUIRED` | Stop. Set the task to `owner` and ask the owner the specific question, with options. |
| `ARCHITECTURE_BLOCKED` | Stop. Write the decision as two or three options with their trade-offs, and ask the owner. |

### Merge authority

The owner delegated merging to the orchestrator on 2026-12-01, for PRs that
implement a task in this plan whose executor is `agent`, after an `APPROVE`
verdict and green CI. The orchestrator does **not** merge:

- anything that changes the live-trading boundary, credentials handling,
  `.github/workflows/`, or a frozen decision;
- anything whose review raised `HUMAN_REQUIRED` or `ARCHITECTURE_BLOCKED`;
- its own changes to this protocol or to the review contract.

Those wait for the owner. The owner can revoke or narrow this delegation at any
time by editing this section.
