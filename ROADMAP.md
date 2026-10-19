# OSBRONT / Project Aegis — Canonical Roadmap

> **Purpose:** This is the forward-looking source of truth for what to do next. Read it at the start of a Codex work session and whenever the current task is unclear.
>
> **Product:** OSBRONT — *Every Life Within Reach.*
>
> **Companion context:** Read `BUILD.md` for repository architecture, implementation details, contracts, and historical checkpoints. If a status in `BUILD.md` conflicts with verified current code/tests or this roadmap, inspect the repository and update the documents; never assume a feature is complete just because it was committed.

## Working Rules

1. Inspect the current branch, latest commit, relevant code, and tests before making changes.
2. Preserve the existing architecture and API contracts. Do not redesign or restart completed work without evidence and an explicit reason.
3. Work incrementally: one capability at a time, smallest coherent change.
4. Backend changes belong on `main`; mobile changes belong on `ci/firebase-field-testing`.
5. Do not trigger Firebase builds unless explicitly requested.
6. Never claim tests pass unless the results were actually run and observed. Distinguish user-reported test results from tests run by Codex.
7. Do not weaken or delete tests to hide failures. Fix the underlying issue and retain regression coverage.
8. Backend authorization and domain logic remain authoritative; mobile UI is not a security boundary.
9. Preserve healthcare safety, privacy, ownership checks, financial correctness, and auditability.
10. Update `BUILD.md` and this roadmap when a capability's status or next step changes.

## Current Priority — M5.10 Courier Earnings Verification

**Status: IMPLEMENTED; verification must be confirmed from the latest repository state.**

Before adding features:
- Inspect the actual latest commit and branch head in both repositories.
- Review the courier earning policy, earning creation on successful delivery completion, ledger credit, summary/history endpoints, mobile repository/page, router injection, and tests.
- Confirm the pending-courier login regression fix does not weaken verification on protected courier operations.
- Run the backend test suite and mobile analyzer/tests in the appropriate local environments; inspect and fix any failures.
- Check financial invariants: integer kobo amounts, NGN currency, one earning per order, one corresponding ledger credit, courier scoping, verified-courier access, and backend-authoritative totals.
- Do not implement withdrawals in this slice; withdrawal execution remains in S9 Payments & Finance.
- Do not trigger a Firebase build.

**Definition of done:** relevant backend tests pass; mobile analysis and tests pass; failures/warnings are reported accurately; `BUILD.md` and this file reflect the verified state.

## Roadmap

| Sequence | Backend | Mobile | Capability | Status / next action |
|---|---|---|---|---|
| 1 | S1–S8 | M1–M4 | Foundation, core API, ownership/RBAC, order state machine, pharmacy/pharmacist, courier backend, prescription safety | Complete; preserve and regression-test |
| 2 | Courier finance slice of S9 | M5.10 | Courier earnings summary/history | Implemented; verify both repositories and update status from evidence |
| 3 | S7 courier APIs | M5.1–M5.9 | Courier workspace, queue, details, accept/start/complete delivery, history, profile/support | Reported complete; preserve and regression-test |
| 4 | Integration 1 | Integration 1 | Cross-role end-to-end integration: patient → pharmacist → courier; order-state and ownership consistency | Next after M5.10 verification |
| 5 | S9 | M6 | Payments & Finance: payment lifecycle, reconciliation, ledger correctness, courier withdrawals, idempotency, authorization | In progress; continue from existing domain, no provider-driven redesign |
| 6 | S10 | M7 | Medicine catalog, pharmacy inventory, availability, ordering integration | Planned |
| 7 | S11 | M8 | Order tracking, delivery state visibility, notifications | Planned |
| 8 | S12 | M9 | Dispatch and advanced courier logistics | Planned |
| 9 | S13 | M10 | Patient care workflows | Planned |
| 10 | S14 | M11 | Production infrastructure, configuration, deployment and operational readiness | Planned |
| 11 | S15 | M12 | Security, privacy, healthcare safety and compliance hardening | Planned |
| 12 | S16 | M13 | Reliability, resilience, error handling, performance and API stability | Planned |
| 13 | S17 | M14 | OSBRONT AI / Clinical Intelligence | Architecture-first; clinical scope, safety boundaries, knowledge architecture, reasoning, escalation and evaluation before implementation |
| 14 | S18 | M15 | Operational and product analytics | Planned |
| 15 | S19 | M16 | Localization and multi-country African readiness | Planned |
| 16 | S20 | M17 | Advanced delivery and logistics | Planned |
| 17 | S21 | M18 | Launch readiness and final integration | Planned |

## M5.10 Financial Invariants

- Do not add authoritative `balance`, `total_earnings`, or `withdrawn_amount` fields to `CourierProfile`.
- Keep patient payments separate from courier earnings.
- A successful delivery completion is the source event for one earning; accepting or starting a delivery must not create an earning.
- Use integer minor units: `amount_kobo`; currency is `NGN`.
- Earning policy must be data-backed, not hardcoded into delivery-transition logic. Initial seeded policy: ₦500 per completed delivery.
- Enforce idempotency/uniqueness by originating order and corresponding ledger credit.
- The backend computes and returns financial summaries; the mobile client must not calculate authoritative balances.
- Withdrawal requests, processing, payout provider integration, and withdrawal ledger debits belong to S9 and require separate design/tests.
- Ensure ledger-derived available balance accounts for future debit entries correctly when withdrawals are implemented.

## Definition of Done for Every Capability

- [ ] Existing implementation and branch inspected.
- [ ] Scope and API contracts understood.
- [ ] Implementation is incremental and architecture-preserving.
- [ ] Authorization, ownership, validation and error semantics are covered.
- [ ] Tests are added or updated and actually run.
- [ ] Failures are resolved; warnings and unverified areas are disclosed.
- [ ] Relevant `BUILD.md` sections and this roadmap are updated.
- [ ] No Firebase build was triggered without explicit authorization.

## Instructions for Codex

At the beginning of each session:
1. Read this `ROADMAP.md` and the repository's `BUILD.md`.
2. Confirm repository, branch, and latest commit; do not rely on old chat summaries.
3. Resume the highest-priority incomplete item above.
4. Inspect the actual code/tests before editing.
5. After verification, update status and the immediate next action in both documents.
