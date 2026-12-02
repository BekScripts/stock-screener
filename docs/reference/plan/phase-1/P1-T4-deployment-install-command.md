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
`write_account_identity` and `revise_deployment` all exist and are tested, but
no command or script calls them.

**Revised 2026-12-02.** The first version of this file said to rebind with
`rebind_runtime` as `runtime-rebind-plan.json` describes. That was wrong:
`rebind_runtime` only produces a V2 binding, and the plan file is historical (it
says V2 superseded it). The implementing agent stopped with `TASK_UNCLEAR`, as
this file told it to. The transition is now specified below.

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
   - the staged strategy grant covers the staged universe (the same
     `require_authorization` check `revise_deployment` makes). A staging
     directory still carrying the reviewed grant will fail this, because a
     re-read universe always has a new fingerprint; P1-T11 drafts the grant;
   - the manifest targets this runtime's binding.

   Anything else refuses.
3. **Refuse unless the runtime is safe to change:** not armed, no run in
   progress, no unresolved submission. Report which condition failed.
4. **With `--confirm`, the transition is one `revise_deployment` call, V1 → V4
   directly** (`paper_runtime/rebind.py`, about line 1163), exactly as
   `test_p2_3_1j_account_identity_separation.py` performs it:
   - `account_binding_fingerprint` is the predecessor's **recorded** digest,
     passed unchanged. It is never recomputed and never widened to carry the
     deployment's capability (P2.3.1J);
   - `account_identity` is the staged identity, which makes the result V4;
   - the strategy is `ALPHATRADER_COMPOUNDER_MONTHLY_V2` over the staged
     universe, with the staged grant. The runtime's strategy moving from V1 to
     V2 is intended: V2 is the strategy the paper account runs;
   - `decisions` and `executions` are the runtime's real stores, so in-flight
     authority refuses the transition;
   - no V2 or V3 binding is written on the way. `rebind_runtime` and
     `runtime-rebind-plan.json` are not used.

   Then print the post-install state the way `scripts/verify_operator_runtime.py`
   reports it.

   **Write order** (`revise_deployment` pins the symbol mapping by reading it
   from disk, so the mapping must be written first, and a V1 binding pins
   neither the risk policy nor the mapping):
   1. the symbol mapping, deployment universe, deployment capability, strategy
      authorisation and account identity;
   2. `revise_deployment`;
   3. the risk policy, last.

   A failure after step 1 leaves a V1 runtime with no new risk policy, which
   composition refuses for a missing policy. A failure after step 2 leaves a V4
   runtime with no risk policy, which it also refuses. Neither is a mix it
   accepts.

   This argument holds only while the V1 root has **no** `risk_policy.json`.
   A V1 binding pins nothing, so a V1 root that already holds one (even one
   byte-identical to the staged policy) would compose after step 1 with the old
   binding and the new mapping: exactly the mix AC6 forbids. So **under a V1
   predecessor, a root that holds any `risk_policy.json` is refused before any
   write**, with a named code that says why and that the owner decides what to
   do with the file. Do not move, rename or delete it. Under a V4 predecessor
   every artefact is pinned, so each intermediate state refuses on a pin and an
   existing policy is simply replaced in step 3.

   If any step fails, explain in the report which state the runtime is in and
   why composition refuses it.
5. **Idempotent.** Running it again with the same staging directory after
   success reports "already installed" and changes nothing.
6. **Never arms.** Arming stays a separate owner command.

## Where to look

- `src/stock_screener/paper_runtime/operator_inputs.py`: the `write_*`
  functions, `operator_input_status`, `REQUIRED_OPERATOR_INPUTS`.
- `src/stock_screener/paper_runtime/rebind.py`: `revise_deployment` (about line
  1163) and its docstring, `PaperOperationsRuntimeBindingV4`,
  `RuntimeBindingHistory`, `_authored_symbol_mapping_fingerprint`.
- `src/stock_screener/paper_runtime/binding.py`: `RuntimeBindingStore`.
- `src/stock_screener/paper_operations/arming.py`: how armed state is read.
- `docs/reference/state/phase-log.md`: P2.3.1F, H and J describe the V1→V4
  path and what must never change in a rebind.
- Tests: `test_p2_3_1j_account_identity_separation.py` (the V1 → V4 call this
  command makes), `test_p2_3_1f_risk_authority_and_rebind.py`,
  `test_p2_3_1g_risk_contract_and_universe.py`.
- `paper_runtime/deployment_plan.py` (P1-T3): the staging directory's layout
  and `MANIFEST.json`.

## Acceptance criteria

1. Without `--confirm`, nothing on disk changes (tree digest before and after)
   and the plan names every file and the binding transition.
2. With `--confirm` on a temporary V1 runtime and a valid staging directory:
   - all six artefacts are installed;
   - the binding is V4, its predecessor is the V1 binding, and no V2 or V3
     binding is in the history;
   - the V4 binding's `account_binding_fingerprint` equals the V1 binding's;
   - `operator_input_status` reports complete;
   - the binding history chain verifies.
3. A tampered file, a manifest for another binding, inconsistent artefacts, and
   a grant that does not cover the staged universe are each refused before any
   write.
4. An armed runtime, an in-progress run, and an unresolved submission are each
   refused.
5. A second run after success is a no-op that says so.
6. A failure injected after each step of the write order leaves a runtime that
   `composition_readiness` either accepts fully or refuses clearly; never a mix
   it accepts. A V1 root that already holds a `risk_policy.json` is refused
   before any write, and the file is left untouched.
7. The command cannot arm, and nothing in it constructs a live host.
8. `make check` passes.

## Out of scope

- Building artefacts (that is P1-T3).
- Arming, scheduling, or running anything.
- Any new binding version: V4 already exists.

## Stop and report

- `ARCHITECTURE_BLOCKED` if the install needs a change to how the binding
  store or history is written, or to `revise_deployment`.
- `TASK_UNCLEAR` if the write order above cannot meet AC6 for a reason this
  file does not cover.

## Done when

The PR is merged. The owner can install and rebind in P2-T4 with one command.
