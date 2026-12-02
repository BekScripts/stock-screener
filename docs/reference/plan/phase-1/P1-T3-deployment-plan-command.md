---
type: reference
title: P1-T3 — A read-only command that stages a deployment for review
---

# P1-T3 — A read-only command that stages a deployment for review

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | — |
| **Branch** | `feat/p1-t3-deployment-plan` |
| **Size** | Medium |

## Why

Before the paper runtime can trade, its operations root needs six reviewed
operator artefacts:

- the risk policy;
- the symbol mapping (the instrument mapping);
- the deployment universe;
- the deployment capability;
- the strategy authorisation;
- the account identity.

The code that builds them exists and is tested, but **nothing an operator can
run calls it**:

- `mapping_from_evidence` and `fractionable_universe` are called only from
  `tests/integration/test_p2_3_1e_deployment_authority.py` and
  `test_p2_3_1g_risk_contract_and_universe.py`;
- `deployment_capability` is likewise called only from tests;
- the last attempt (P2.3.1H2) was driven from a Python session.

It stopped because the reviewed mapping no longer reproduces: Alpaca stopped
returning `CCO`.

This task adds the first half of the operator path: a command that reads
everything it needs, builds the full artefact set, and writes it to a **staging
directory** for the owner and orchestrator to review. It writes nothing to the
runtime root and makes no mutating broker request. P1-T4 installs a reviewed
staging directory.

## What to change

Add `stock-screener paper-ops deployment-plan --out <staging-dir>`:

1. **Read, never write, the runtime.** Read the current runtime binding from the
   operations root (read-only) for the account, strategy and lineage it is
   bound to. Refuse with a clear message if the runtime is not bootstrapped.
2. **Read the venue, read-only.** Use the certified Alpaca paper read path
   (`AlpacaPaperPreflightRun` / adapter `asset_evidence` and account reads).
   Record the evidence fingerprint and the time of the read. The command must
   make zero mutating requests; prove it in tests through the request audit or
   a transport that refuses mutation.
3. **Build the artefacts with the existing builders.**
   - `mapping_from_evidence` for the instrument mapping, with identities from
     the database as P2.3.1G/H did.
   - `fractionable_universe` for the deployment universe.
   - `deployment_capability` for the capability.
   - The account identity as P2.3.1J defines it.
   - The reviewed risk policy and strategy authorisation, copied from
     `docs/reference/deployment/` after checking their fingerprints against
     what the code expects. They are never regenerated.
4. **Write a staging directory**, containing:
   - each artefact, in the exact file format the `read_*` functions in
     `operator_inputs.py` accept;
   - a `MANIFEST.json` listing every file, its fingerprint, the binding it
     targets, the code commit and the evidence read times;
   - a human-readable `REVIEW.md` with:
     - counts by routability (ROUTABLE, UNMAPPED and so on);
     - deployment-universe size and exclusions by reason;
     - **a diff against the last reviewed artefacts in
       `docs/reference/deployment/`**: symbols added, removed and changed, and
       count changes.
5. **Refuse an existing non-empty `--out`** unless `--overwrite` is given.

## Where to look

- `src/stock_screener/paper_runtime/deployment.py`: `mapping_from_evidence`
  (about line 820), `InstrumentMapping`, `InstrumentRecord`, `Routability`,
  `risk_policy_candidate`.
- `src/stock_screener/paper_runtime/universe.py`: `fractionable_universe`,
  `DeploymentUniverse`.
- `src/stock_screener/paper_runtime/deployment_capability.py`:
  `deployment_capability`.
- `src/stock_screener/paper_runtime/operator_inputs.py`: the `read_*` and
  `write_*` functions and their file names; `operator_input_status`.
- `src/stock_screener/execution/external/alpaca.py`: `asset_evidence` (about
  line 267) and the read-only paths.
- `docs/reference/deployment/`: the reviewed artefacts and
  `runtime-rebind-plan.json`.
- `docs/reference/state/phase-log.md`: the P2.3.1G, H, H2 and J entries
  describe how the real artefacts were built and why the retry stopped.
- `scripts/verify_operator_runtime.py`: how the operator inspects a runtime.
- Existing tests: `test_p2_3_1e_deployment_authority.py`,
  `test_p2_3_1g_risk_contract_and_universe.py`, `test_p2_runtime_isolation.py`.

## Acceptance criteria

1. With a fake venue and a temporary bootstrapped runtime, the command writes
   every artefact plus `MANIFEST.json` and `REVIEW.md` to `--out`, and each
   artefact is accepted by its `read_*` function.
2. The runtime root is byte-identical before and after (test with a digest of
   the tree).
3. Zero mutating requests reach the transport.
4. A venue that stops returning a previously reviewed symbol shows it as
   removed in `REVIEW.md`, and the universe and mapping fingerprints differ from
   the reviewed ones (the `CCO` case).
5. A risk policy or strategy authorisation in `docs/reference/deployment/`
   whose fingerprint does not match is refused, not copied.
6. A non-empty `--out` without `--overwrite` is refused, and an un-bootstrapped
   runtime is refused with a readable message.
7. `make check` passes.

## Out of scope

- Writing anything into the runtime root, rebinding, or arming (that is P1-T4).
- Changing any builder's logic, or any versioned artefact format.
- Approving anything. The command prepares evidence; approval is P2-T3.

## Stop and report

- `ARCHITECTURE_BLOCKED` if building an artefact needs a builder change that
  alters a fingerprinted body.
- `HUMAN_REQUIRED` if any artefact needs a value no reviewed file supplies.

## Done when

The PR is merged. The owner can run the command against the real paper account
in P2-T3.
