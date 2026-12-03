---
type: reference
title: P1-T11 — Draft the strategy grant for a staged universe
---

# P1-T11 — Draft the strategy grant for a staged universe

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T3 |
| **Branch** | `feat/p1-t11-deployment-grant` |
| **Size** | Small |

## Why

A strategy grant (`StrategyDeploymentAuthorizationV2`) names one exact
deployment universe fingerprint, by design: "a new universe needs a new
reviewed authorization" (its docstring). The universe fingerprint includes when
the venue was read, so every staging by `paper-ops deployment-plan` (P1-T3)
produces a universe the reviewed grant
(`docs/reference/deployment/compounder-monthly-v2-paper-authorization-v2.json`)
does not cover. `REVIEW.md` says so every time, and `revise_deployment` refuses
a grant that does not cover the universe it binds.

So the owner needs a new grant for each staged universe they approve, and
nothing builds one. This task adds the command that drafts it into the staging
directory. The owner's approval is the act of running it with their name; the
command never approves anything on its own.

## What to change

Add `stock-screener paper-ops deployment-grant --staging <dir> --approved-by "<name>"`:

1. **Read the staging directory** P1-T3 wrote, and verify `MANIFEST.json`
   against every file it lists (SHA-256 and fingerprint) before anything else.
   Refuse anything that does not verify. (Nothing marks a staging directory as
   installed: P1-T4 writes nothing into it, so there is no such check.)
2. **Build the grant** with the existing `StrategyDeploymentAuthorizationV2`:
   - the strategy the build produces for the staged universe (id, version,
     fingerprint);
   - the staged universe's version and fingerprint;
   - `environment` `EXTERNAL_PAPER`, `authorization_state` `IN_FORCE`;
   - `approved_by` from the flag (required, non-empty);
   - `supersedes` the staged grant's fingerprint (the reviewed one P1-T3
     copied);
   - `code_commit` and `created_at` from the running build and clock;
   - `notes` naming the staging directory's manifest digest.
3. **Write it** with `write_strategy_authorization` into the staging
   directory's `runtime/`, replacing the copied grant, and update
   `MANIFEST.json` (the file's digest, fingerprint and binding field) and
   `REVIEW.md` (the grant now covers the staged universe, and which grant it
   supersedes). Keep the superseded grant in `evidence/` rather than deleting
   it.
4. **Plan by default.** Without `--confirm` it prints the grant it would write
   and changes nothing.
5. **Never writes outside the staging directory.** Refuse a staging directory
   inside the operations root, as P1-T3 does.

## Where to look

- `src/stock_screener/strategies/authorization.py`:
  `StrategyDeploymentAuthorizationV2`, `require_authorization`.
- `src/stock_screener/paper_runtime/deployment_plan.py` (P1-T3): the staging
  layout, `MANIFEST.json`, `REVIEW.md`, and how the reviewed grant is checked.
- `src/stock_screener/paper_runtime/operator_inputs.py`:
  `write_strategy_authorization`, `read_strategy_authorization`.
- The reviewed grant 002 in `docs/reference/deployment/`, for the shape and the
  prose a grant carries.

## Acceptance criteria

1. On a staging directory built by P1-T3's own test fixtures, `--confirm`
   writes a grant that `require_authorization` accepts for the staged strategy
   and universe, and that `read_strategy_authorization` reads.
2. `MANIFEST.json` verifies afterwards, and `REVIEW.md` says the grant covers
   the staged universe.
3. The superseded grant is kept under `evidence/` and named in `supersedes`.
4. Without `--confirm`, the staging directory is byte-identical before and
   after.
5. A tampered staging file, a missing or empty `--approved-by`, and a staging
   directory inside the operations root are each refused before any write.
6. Nothing in the command reads the venue, the score store or the runtime's
   books, and nothing writes outside the staging directory.
7. `make check` passes.

## Out of scope

- Installing (P1-T4) or staging (P1-T3).
- Any change to the grant contract. `STRATEGY_DEPLOYMENT_AUTHORIZATION_V2`
  exists and is used as it is.

## Stop and report

- `HUMAN_REQUIRED` if producing a grant needs anything the owner has not
  supplied through `--approved-by`.
- `ARCHITECTURE_BLOCKED` if the grant contract would have to change.

## Done when

The PR is merged. In P2-T3 the owner approves a staged deployment by running
this command with their name.
