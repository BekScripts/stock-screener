---
type: reference
title: P1-T12 — Pin the risk policy at composition
---

# P1-T12 — Pin the risk policy at composition

| | |
| --- | --- |
| **Phase** | 1 — Unblock the first cycle |
| **Executor** | agent |
| **Depends on** | P1-T4 |
| **Branch** | `fix/p1-t12-pin-risk-policy` |
| **Size** | Small |

## Why

Found in review of P1-T4 (#42) on 2026-12-03.

Every binding since V2 records `risk_policy_fingerprint`, the digest of the
paper risk policy the owner approved. Composition never checks it.
`compose_operations` (`paper_runtime/composition.py`, about line 312) calls
`read_risk_policy(root)` with no expected fingerprint. In the lines around it,
the symbol mapping, deployment universe and deployment capability are each read
with the binding's fingerprint and refused on a mismatch.

The risk policy is the only sizing authority. A `runtime/risk_policy.json`
edited after the deployment was installed (by hand, by a stray script or by a
partial install) would size every order, and no check would notice: the digest
the runtime records in its transformations is computed from whatever file it
read.

## What to change

1. Give `read_risk_policy` an `expected_fingerprint` argument, as
   `read_symbol_mapping` has, and refuse a policy whose fingerprint does not
   match. Use an existing code or add one named for the mismatch; do not reuse
   `RUNTIME_RISK_POLICY_NOT_AUTHORED`, which means "absent".
2. In `compose_operations`, pass the binding's `risk_policy_fingerprint` where
   the binding names one. A V1 binding names none, so it stays unpinned, which
   is how V1 treats every artefact.
3. **Use one digest throughout.** The binding is written with
   `risk_policy.fingerprint()` (`rebind.py`), while composition computes
   `fingerprint_of(risk_policy.body())` for the submission authority. Find out
   whether they are equal for the same policy. If they are not, the pin must
   compare like with like: say which you used and why. Changing what a
   historical binding recorded is out of scope (see Stop and report).
4. `composition_readiness` and `operator_input_status` report a mismatched
   policy the same way they report a mismatched mapping.
5. P1-T4's install (`deployment_install.py`) refuses a V4 root holding a risk
   policy different from the staged one, because nothing pinned it. Leave that
   rule as it is. Update its docstring and the `known-limitations.md` line, if
   there is one, to say the policy is now pinned at composition too.

## Where to look

- `src/stock_screener/paper_runtime/operator_inputs.py`: `read_risk_policy`,
  `read_symbol_mapping` (the pattern to follow), `operator_input_status`,
  `OPERATOR_INPUT_FILES`.
- `src/stock_screener/paper_runtime/composition.py`: `compose_operations`, the
  reads around line 300.
- `src/stock_screener/paper_runtime/rebind.py`: where `risk_policy_fingerprint`
  is written for V2, V3 and V4.
- `src/stock_screener/portfolio_risk/`: how a `RiskPolicy` computes its
  fingerprint. Read it; do not change it.

## Acceptance criteria

1. A V4 runtime whose `risk_policy.json` differs from the bound policy by one
   limit is refused at composition with the mismatch code, and the message names
   both digests.
2. A V4 runtime with the bound policy composes exactly as before.
3. A V1 runtime composes as before. It is unpinned by design.
4. `composition_readiness` and `operator_input_status` report the mismatch.
5. The P1-T4 install and P1-T8 cycle tests pass unchanged.
6. A test shows the pin fails without the change: on `main`, the edited-policy
   runtime composes.
7. `make check` passes.

## Out of scope

- Any change to `portfolio_risk/`, the risk policy's contents, or a binding
  version.
- Rewriting a recorded binding.

## Stop and report

- `ARCHITECTURE_BLOCKED` if the digest the bindings recorded cannot be
  reproduced from the policy file, so the pin would need a new binding version
  or a rewritten history.

## Done when

The PR is merged. The runtime then composes only with the risk policy its
binding names.
