# OSBRONT / Project Aegis — Master Roadmap to Deployment

> **Purpose:** The forward-looking plan for taking OSBRONT from the current implementation through integration, hardening, production deployment, and launch. Codex must read this file at the start of each work session and use it to identify the next unfinished gate.
>
> **Product:** OSBRONT — *Every Life Within Reach.*
>
> **Mission:** Make Africa the world's most connected healthcare ecosystem, ensuring no African is denied healthcare because of where they live.
>
> **Companion document:** Read this repository's `BUILD.md` for implementation details and local architecture. This roadmap tracks cross-repository sequencing and deployment gates. The live code, tests, migrations/schema, and API contracts are evidence; never treat a document or commit message alone as proof that a capability works.

## 1. Non-negotiable Working Rules

1. Inspect the actual repository, active branch, latest commit, relevant implementation, tests, migrations, and API contracts before changes.
2. Preserve the existing architecture. Do not redesign or restart completed work without a concrete reason and an explicit decision.
3. Work incrementally: one bounded capability at a time.
4. Backend work belongs on `Bront888/project-aegis-backend:main`; mobile work belongs on `Bront888/project-aegis-mobile:ci/firebase-field-testing`.
5. Do not trigger Firebase builds unless the user explicitly requests one.
6. Never claim tests, analysis, deployment, or a release succeeded unless actual evidence is available. Distinguish tests run by Codex from results reported by the user.
7. Do not weaken/delete tests to hide failures. Add regression tests for fixed defects.
8. Backend domain logic, authentication, authorization, order state, prescription safety, and financial values remain authoritative; mobile UI is not a security boundary.
9. Protect health and personal data. Collect only data required for a defined purpose, do not add keystroke logging or unnecessary tracking, and do not expose secrets or sensitive data in logs.
10. Keep environment secrets out of Git, screenshots, test fixtures, and client bundles. Use environment-specific configuration and least-privilege credentials.
11. Update `BUILD.md` and this roadmap after meaningful milestones; record current branch/head, exact test evidence, open risks, and the next step.
12. Do not perform production migrations, release, payout, or other irreversible operations without explicit authorization.

## 2. Current Priority — M5.10 Courier Earnings Verification

**Status: Implemented; final verification must be confirmed against current repository heads.**

Before starting another feature:
- Inspect actual latest commit and branch head in both repositories.
- Review earning policy, earning creation on successful delivery completion, ledger credit, summary/history endpoints, mobile repository/page, router injection, tests, and migration.
- Confirm pending couriers may authenticate for onboarding/profile, while every protected delivery/finance operation still enforces its required role and verification status.
- Run backend `pytest` and mobile `flutter analyze` plus `flutter test` in the appropriate local environments; inspect and fix real failures.
- Verify integer kobo amounts, NGN currency, one earning per order, corresponding ledger credit, courier scoping, verified-courier authorization, idempotency, and backend-authoritative summaries.
- Report warnings and any environment-dependent tests explicitly.
- Do not implement withdrawals in M5.10; they belong to S9.
- Do not trigger Firebase builds.

**Exit gate:** backend tests pass; mobile analysis and tests pass; financial invariants are covered; documentation reflects verified facts.

## 3. Delivery Plan — From Current State to Production

### Phase A — Finish M5.10 and Stabilize the Existing Core
**Status: CURRENT**

- [ ] Verify latest backend and mobile commits/branch heads.
- [ ] Run backend test suite; fix any regressions without weakening tests.
- [ ] Run mobile analyzer and complete Flutter test suite; fix failures.
- [ ] Review courier login, profile access, and verification boundaries.
- [ ] Review courier earning migration and idempotent delivery-completion transaction.
- [ ] Confirm no accidental Firebase build was triggered.
- [ ] Update both `BUILD.md` files and this roadmap with actual verification results.

### Phase B — Cross-role Integration 1
**Goal:** Prove that the existing patient, pharmacist, and courier journeys compose correctly before expanding the product.

- [ ] Trace and test a patient order from creation through pharmacy review, prescription gate when applicable, preparation, ready-for-delivery, courier acceptance, start, and completion.
- [ ] Verify invalid order transitions are rejected and terminal states cannot be repeated.
- [ ] Verify ownership boundaries for patient, pharmacist/pharmacy, and courier, including cross-user and cross-role attempts.
- [ ] Confirm courier earnings are created only after successful delivery completion and exactly once.
- [ ] Verify refresh/re-entry behavior and stale data handling in mobile pages.
- [ ] Validate API response contracts and error/status mapping between FastAPI and Flutter.
- [ ] Add integration/regression tests for cross-role workflows and known edge cases.
- [ ] Document any remaining manual test setup and test accounts without committing real credentials.

**Exit gate:** core workflow works end-to-end in a controlled test environment; authorization and state invariants remain intact.

### Phase C — S9 / M6 Payments & Finance
**Goal:** Complete safe, reconcilable patient payments and courier withdrawal capability using the existing provider-independent finance design.

- [ ] Audit existing payment models, state machine, provider adapter, idempotency, reconciliation, admin controls, and ledger implementation before changing them.
- [ ] Define payment lifecycle and failure/retry semantics; preserve provider-independent domain logic.
- [ ] Verify payment amount/currency/order/patient ownership and server-side amount calculation.
- [ ] Verify Paystack initialization, callback/verification, webhook authenticity, duplicate events, reconciliation, timeouts, and retry behavior against current implementation.
- [ ] Ensure secrets and provider credentials remain server-side and environment-specific.
- [ ] Complete ledger consistency and reconciliation reporting.
- [ ] Design courier withdrawals separately: request model/state machine, limits, eligibility, payout destination verification, idempotency, review/approval policy, failure/reversal handling, audit trail, and ledger debit semantics.
- [ ] Ensure available balance is derived correctly from ledger credits and debits, including concurrent withdrawal attempts and insufficient-funds protection.
- [ ] Add tests for concurrency, duplicate requests/events, authorization, partial failures, reconciliation, and reversal.
- [ ] Connect mobile payment/earnings/withdrawal UI only to established backend contracts; never calculate authoritative money in Flutter.
- [ ] Add admin-facing review/reconciliation workflows where required by the existing product architecture.

**Exit gate:** payment and withdrawal state transitions are tested, reconciliable, idempotent, access-controlled, and never rely on client-trusted totals. Use provider test mode until explicit production approval.

### Phase D — S10 / M7 Medicine Catalog & Inventory
- [ ] Inspect current medicine/pharmacy models and APIs before extending them.
- [ ] Define canonical medicine identity, brand/generic naming, strength, form, package, and safe display fields.
- [ ] Define pharmacy-specific inventory/availability and price semantics, including stale stock and out-of-stock handling.
- [ ] Add authorized catalog/inventory management and patient search/browse flows.
- [ ] Ensure order creation uses server-validated medicine, pharmacy, price, quantity, and availability.
- [ ] Preserve prescription-required flags and medication safety gates.
- [ ] Add migration, validation, ownership/authorization, search, and regression tests.
- [ ] Avoid implying a medicine is available or clinically appropriate when data does not support that claim.

**Exit gate:** catalog and inventory data are consistent and order creation cannot bypass price, availability, or prescription rules.

### Phase E — S11 / M8 Tracking & Notifications
- [ ] Define supported delivery milestones and source-of-truth timestamps.
- [ ] Implement tracking using authenticated, ownership-scoped backend reads.
- [ ] Define notification events, delivery channels, retry/failure behavior, and duplicate suppression.
- [ ] Avoid exposing precise courier location or patient/order details to unauthorized users.
- [ ] Add push notification registration/permission handling only with clear purpose and consent; do not block core workflows when notifications are unavailable.
- [ ] Test event ordering, duplicate events, stale clients, notification privacy, and delivery failures.

**Exit gate:** users see accurate order state and authorized tracking information; notification failures do not corrupt order state.

### Phase F — S12 / M9 Dispatch & Advanced Courier Logistics
- [ ] Define dispatch eligibility, assignment conflict handling, reassignment, cancellation, and operational overrides.
- [ ] Decide whether/when live location is necessary, with minimization, consent, retention limits, and role-scoped access.
- [ ] Define delivery zones, distance/ETA assumptions, offline behavior, and assignment fairness before implementing optimization.
- [ ] Keep dispatch decisions auditable and preserve order state-machine rules.
- [ ] Test race conditions, duplicate assignment, courier unavailability, failed delivery, and reassignment.

**Exit gate:** dispatch remains explainable, auditable, and safe under concurrent updates and real-world failures.

### Phase G — S13 / M10 Patient Care
- [ ] Review current care updates and patient-facing data models.
- [ ] Define scope for care reminders, follow-up, and care records without expanding collection beyond the product purpose.
- [ ] Ensure patient consent, role/ownership restrictions, retention, and deletion/correction requirements are defined.
- [ ] Clearly distinguish operational information from clinical advice.
- [ ] Test patient access boundaries, caregiver/other-user access if supported, and sensitive notification content.

**Exit gate:** patient-care features have clear purpose, data controls, and no unauthorized health-data exposure.

### Phase H — S14 / M11 Production Infrastructure
- [ ] Confirm deployment topology and responsibilities for FastAPI hosting, Supabase/PostgreSQL, mobile configuration, domains, TLS, storage, and backups.
- [ ] Keep development, staging, and production environments separate.
- [ ] Configure production secrets through the hosting secret manager; rotate any credentials found exposed.
- [ ] Configure production database, connection/security settings, migrations, backup schedule, restore procedure, and data retention.
- [ ] Add health/readiness checks, structured redacted logs, monitoring, error reporting, and actionable alerts.
- [ ] Ensure CORS, trusted hosts/proxies, TLS, secure headers, rate limits, upload validation/storage, and request size limits are appropriate for the deployed topology.
- [ ] Define CI checks for formatting/static analysis, backend tests, mobile analysis/tests, migration checks, and dependency/security scanning.
- [ ] Establish staging deployment and rollback procedure before production.
- [ ] Document configuration and incident-response runbooks without recording secrets.

**Exit gate:** reproducible staging deployment, tested migrations and rollback, secure configuration, monitoring, backup/restore plan, and clear operational ownership.

### Phase I — S15 / M12 Security, Privacy, Clinical Safety & Compliance
**Goal:** Resolve evidence-backed risks before production; the prior warning videos are leads to investigate, not proof of vulnerabilities.

- [ ] Complete read-only evidence-based security/privacy audits for backend and mobile, then prioritize findings by impact and likelihood.
- [ ] Review authentication, account recovery, email verification, role changes, authorization, object ownership, session/token handling, brute-force defenses, rate limiting, bot abuse, and suspicious-login response.
- [ ] Review collection and retention of personal data, IP logging, analytics, profile/photo/document uploads, logs, crash reports, and third-party SDKs.
- [ ] Explicitly prohibit covert keystroke logging and unnecessary sensitive-data collection.
- [ ] Review encryption in transit/at rest where applicable, access control, secrets, dependency vulnerabilities, database policies, file storage permissions, and backup access.
- [ ] Review data export/deletion/correction flows, consent notices, privacy policy, terms, and incident/breach response.
- [ ] Identify applicable Nigerian data-protection, healthcare, pharmacy, consumer, and payment obligations with qualified legal/compliance advice; do not claim compliance without evidence.
- [ ] Define clinical safety responsibilities, escalation, limitations, and audit trails before any clinical intelligence is exposed to patients.
- [ ] Remediate approved findings with regression tests; do not silently change scope or production data during an audit.
- [ ] Perform dependency and secret scans and review all high/critical findings before release.

**Exit gate:** no unresolved critical/high security issues without formally documented risk acceptance; privacy and clinical safety controls are reviewed and evidenced.

### Phase J — S16 / M13 Reliability, Performance & API Hardening
- [ ] Establish baseline performance and reliability targets before optimizing.
- [ ] Review timeouts, retries, cancellation, idempotency, pagination, query efficiency, connection pooling, and resource limits.
- [ ] Ensure retries cannot duplicate orders, payments, earnings, withdrawals, or notifications.
- [ ] Test degraded network, backend outage, slow responses, expired tokens, malformed responses, and partial failures.
- [ ] Add observability without logging tokens, passwords, full payment credentials, or unnecessary health data.
- [ ] Conduct load and stress tests against staging with synthetic data.
- [ ] Define SLOs, alert thresholds, incident triage, rollback, and recovery procedures.

**Exit gate:** important user journeys degrade safely, financial/order operations remain consistent, and operators can detect and respond to incidents.

### Phase K — S17 / M14 OSBRONT AI / Clinical Intelligence
**Architecture-first; do not begin clinical implementation until the design gates are complete.**

- [ ] Finalize clinical scope and intended use, populations, conditions, settings, and exclusions.
- [ ] Define safety boundaries: no unsupported diagnosis/prescription claims, contraindication checks, emergency escalation, clinician referral, uncertainty handling, and human oversight.
- [ ] Define trusted, licensed, versioned knowledge sources for illnesses, symptoms, medicines, contraindications, dosing, interactions, and local guidance.
- [ ] Design data model, provenance, update/versioning, clinical review, and audit trail.
- [ ] Design reasoning pipeline, evidence retrieval, structured inputs, missing-data handling, risk triage, escalation, and safe failure behavior.
- [ ] Define privacy boundaries and prevent unnecessary reuse of identifiable patient data for training or analytics.
- [ ] Create clinician-reviewed evaluation sets, red-team scenarios, bias/coverage analysis, calibration, and release thresholds.
- [ ] Conduct clinical, privacy, security, and regulatory review before any patient-facing pilot.
- [ ] Implement only after scope, knowledge architecture, reasoning, escalation, evaluation, and governance are approved.
- [ ] Begin with a constrained, monitored pilot and clear fallback to qualified healthcare professionals.

**Exit gate:** documented clinical governance, tested safety cases, approved intended use, monitored performance, and a safe escalation path.

### Phase L — S18 / M15 Analytics
- [ ] Define operational/product metrics and permitted purposes before collecting events.
- [ ] Prefer aggregation and pseudonymization; restrict access to identifiable or health-related data.
- [ ] Define retention, access control, export, and deletion for analytics data.
- [ ] Validate event accuracy, metric definitions, and role-based dashboards.
- [ ] Ensure analytics cannot mutate clinical, order, or financial source-of-truth records.

**Exit gate:** metrics are trustworthy, privacy-aware, access-controlled, and operationally useful.

### Phase M — S19 / M16 Localization & Multi-country Readiness
- [ ] Define supported countries and launch order based on legal, pharmacy, payment, logistics, and operational readiness.
- [ ] Separate locale, currency, timezone, phone/address formats, languages, and country-specific policy/configuration.
- [ ] Review translation quality and accessibility for critical healthcare and payment text.
- [ ] Verify money formatting does not change stored minor-unit semantics.
- [ ] Do not launch in a country until local clinical, legal, payment, pharmacy, and support requirements are reviewed.

**Exit gate:** first launch market is explicitly chosen and all market-specific workflows have been tested.

### Phase N — S20 / M17 Advanced Delivery & Logistics
- [ ] Reassess logistics requirements after tracking and dispatch are proven.
- [ ] Add route/ETA optimization only where data quality and operational need justify it.
- [ ] Define offline and low-connectivity behavior, delivery evidence, exception handling, and support escalation.
- [ ] Review location-data minimization, access, retention, and safety risks.
- [ ] Test edge cases with real-world operational scenarios and synthetic/pilot data.

**Exit gate:** logistics improvements are measurable and do not weaken privacy, delivery correctness, or accountability.

### Phase O — S21 / M18 Launch Readiness & Deployment
- [ ] Choose and document the initial market, supported roles, launch platform(s), release channel(s), and launch scope.
- [ ] Complete end-to-end acceptance tests across patient, pharmacist, courier, admin, orders, prescriptions, payments, earnings, tracking, and notifications that are included in launch scope.
- [ ] Complete security/privacy/clinical-safety reviews and resolve release-blocking findings.
- [ ] Verify production environment variables and secrets, TLS/domain, database migration state, storage policies, backups, monitoring, alerts, rate limits, and rollback.
- [ ] Verify store/release requirements for the chosen platforms: signing keys, application identifiers, privacy disclosures, permissions, support/contact details, screenshots/listings, versioning, and review submissions as applicable.
- [ ] Verify account lifecycle: registration, email verification, login/logout, recovery, role-specific onboarding, verification pending/approved/rejected, and account support.
- [ ] Verify production payment flows only after explicit approval; test with small controlled transactions and reconciliation procedure.
- [ ] Prepare privacy policy, terms, consent notices, customer support process, incident-response contacts, operational SOPs, and escalation runbooks.
- [ ] Conduct a staging release rehearsal, smoke tests, rollback rehearsal, and backup restore test.
- [ ] Plan phased rollout/beta, feedback capture, support coverage, and go/no-go meeting.
- [ ] Obtain explicit user approval before production deployment, production payment activation, or store submission.
- [ ] After deployment, run smoke tests, monitor errors/performance/security alerts, and maintain a rollback path.
- [ ] Update documentation with actual production endpoints, release versions, migration identifiers, and operational ownership; never commit secret values.

**Deployment gate:** no go-live until the release checklist has evidence, critical risks are resolved or explicitly accepted by the owner, rollback and recovery are workable, and production launch is authorized.

## 4. Cross-cutting Release Requirements

These apply to every phase and must not be deferred to the final week:

### Product and UX
- [ ] Consistent OSBRONT design system and role-specific navigation.
- [ ] Accessible typography, contrast, touch targets, validation, and meaningful empty/loading/error states.
- [ ] Clear explanations for permissions, verification states, payment status, and clinical limitations.
- [ ] Support/help and failure recovery for core user journeys.

### Data and migrations
- [ ] Every schema change has a migration and migration tests where applicable.
- [ ] Test clean database creation and upgrade from the currently supported schema.
- [ ] Define rollback/forward-fix strategy and backup before production migrations.
- [ ] No real patient, identity-document, payment, or secret data in fixtures or logs.

### Testing and quality
- [ ] Unit/domain tests for invariants.
- [ ] API/HTTP tests for authentication, authorization, ownership, and error semantics.
- [ ] Flutter unit/widget tests and static analysis.
- [ ] Integration tests for cross-role flows.
- [ ] Staging smoke, regression, and failure-path tests.
- [ ] Dependency, secret, and security scans.
- [ ] Test results and known limitations recorded accurately.

### Operations
- [ ] Monitoring, alert ownership, support escalation, incident response, and rollback.
- [ ] Backup and restore tested, not merely configured.
- [ ] Defined data retention and access review.
- [ ] Documented staging/production config with secrets held outside Git.

## 5. Financial Invariants — M5.10 and S9

- Do not add authoritative `balance`, `total_earnings`, or `withdrawn_amount` fields to `CourierProfile`.
- Keep patient `Payment` separate from courier earnings.
- Successful delivery completion is the source event for one earning; acceptance/start must not create an earning.
- Use integer `amount_kobo` and `currency="NGN"`.
- Keep earning policy data-backed; initial policy is ₦500 per completed delivery.
- Enforce one earning per originating order and one corresponding ledger credit.
- Backend computes all authoritative financial totals; mobile only displays them.
- Withdrawals are a separate S9 capability with idempotency, concurrency control, eligibility, audit trail, payout failure/reversal handling, and ledger debit semantics.
- Ensure ledger-derived available balance correctly accounts for both credits and debits when withdrawals are introduced.

## 6. Definition of Done for Each Capability

- [ ] Current code, branch, latest commit, and relevant contracts inspected.
- [ ] Scope and acceptance criteria are explicit.
- [ ] Implementation is incremental and preserves architecture.
- [ ] Authorization, ownership, validation, privacy, and error behavior are covered.
- [ ] Tests added/updated and actually run; failures resolved.
- [ ] Migrations, configuration, and rollback implications reviewed.
- [ ] Security/clinical/financial risks assessed where applicable.
- [ ] `BUILD.md` and this roadmap updated with verified status and next action.
- [ ] No Firebase build or production action without explicit authorization.

## 7. Codex Session Protocol

At the start of every session:
1. Read this `ROADMAP.md` and the repository's `BUILD.md`.
2. Confirm repository, branch, and actual latest commit in GitHub/local checkout.
3. Identify the first unfinished gate above and inspect relevant code/tests.
4. State the bounded task and acceptance criteria before a substantial change.
5. Implement the smallest coherent change; do not mix unrelated phases.
6. Run relevant tests/analysis and inspect the output.
7. Update the status in both documents and leave a precise next step.
8. Never infer completion from a commit, old chat, or unverified CI result.
