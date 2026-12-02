---
type: reference
title: P1-T4 — A command that installs a reviewed deployment and rebinds
---

# P1-T4 — A command that installs a reviewed deployment and rebinds

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T3 |
| **Branch** | `feat/p1-t4-deployment-install` |
| **Size** | Medium |

## Why

P1-T3 produces a staging directory the owner reviews and approves. This task
adds the second half: a command that installs an approved staging directory
into the runtime root and moves the runtime binding from V1 to V4.

`write_risk_policy`, `write_symbol_mapping`, `write_deployment_universe`,
`write_deployment_capability`, `write_strategy_authorization`,
`write_account_identity` and `rebind_runtime` all exist and are tested, but no
command or script calls them.

## What to change

Add `stock-screener paper-ops deployment-install --from <staging-dir>`:

1. **Plan by default.** Without `--confirm` it validates everything and prints
   exactly what it would write and how the binding would change, then exits
   with no change.
2. **Validate the staging directory completely before any write:**
   - every file in `MANIFEST.json` exists and matches its fingerprint;
   - each artefact passes its `read_*` validator;
   - the artefacts agree with each other (universe from that mapping,
     capability for that universe, identity for the bound account);
   - the manifest targets this runtime's binding.

   Anything else refuses.
3. **Refuse unless the runtime is safe to change:** not armed, no run in
   progress, no unresolved submission. Report which condition failed.
4. **With `--confirm`:**
   - write the six artefacts with the existing `write_*` functions;
   - rebind with `rebind_runtime` as `runtime-rebind-plan.json` describes;
   - print the post-install state the way `scripts/verify_operator_runtime.py`
     reports it.

   If any step fails, leave the runtime exactly as a reader would find it
   consistent: either the old binding with no new artefacts referenced, or the
   new binding with all of them. Explain in the report how you guaranteed it.
5. **Idempotent.** Running it again with the same staging directory after
   success reports "already installed" and changes nothing.
6. **Never arms.** Arming stays a separate owner command.

## Where to look

- `src/stock_screener/paper_runtime/operator_inputs.py`: the `write_*`
  functions, `operator_input_status`, `REQUIRED_OPERATOR_INPUTS`.
- `src/stock_screener/paper_runtime/rebind.py`: `rebind_runtime` (about line
  838), `PaperOperationsRuntimeBindingV4`, `RuntimeBindingHistory`.
- `src/stock_screener/paper_runtime/binding.py`: `RuntimeBindingStore`.
- `src/stock_screener/paper_operations/arming.py`: how armed state is read.
- `docs/reference/deployment/runtime-rebind-plan.json`.
- `docs/reference/state/phase-log.md`: P2.3.1F, H and J describe the V1→V4
  path and what must never change in a rebind.
- Tests: `test_p2_3_1f_risk_authority_and_rebind.py`,
  `test_p2_3_1g_risk_contract_and_universe.py`.

## Acceptance criteria

1. Without `--confirm`, nothing on disk changes (tree digest before and after)
   and the plan names every file and the binding transition.
2. With `--confirm` on a temporary V1 runtime and a valid staging directory:
   - all six artefacts are installed;
   - the binding is V4;
   - `operator_input_status` reports complete;
   - the binding history chain verifies.
3. A tampered file, a manifest for another binding, or inconsistent artefacts
   are each refused before any write.
4. An armed runtime, an in-progress run, and an unresolved submission are each
   refused.
5. A second run after success is a no-op that says so.
6. A failure injected between the writes and the rebind leaves a runtime that
   `composition_readiness` either accepts fully or refuses clearly; never a mix
   it accepts.
7. The command cannot arm, and nothing in it constructs a live host.
8. `make check` passes.

## Out of scope

- Building artefacts (that is P1-T3).
- Arming, scheduling, or running anything.
- Any new binding version: V4 already exists.

## Stop and report

- `ARCHITECTURE_BLOCKED` if atomic install needs a change to how the binding
  store or history is written.
- `TASK_UNCLEAR` if `runtime-rebind-plan.json` and the code disagree about the
  target binding.

## Done when

The PR is merged. The owner can install and rebind in P2-T4 with one command.
