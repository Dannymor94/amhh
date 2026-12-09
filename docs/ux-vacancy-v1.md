# Vacancy UX v1 — employer workflow
Base: 03b65a0d6f45334f7107e076000a93b5d5083e0a (UX-FINAL-FIX exact CI PASS). Existing hire intent, no permanent role or schema change.
- Work market and guide use “Создать вакансию”, work market links to “Мои вакансии”.
- Explicit hire creation uses the same validated ListingForm contract with hidden kind/intent (mismatch rejected); specialized labels, salary, format and description. Editing retains the immutable intent and optimistic revision rules.
- Read-only preview validates and normalizes publication payload; no Listing or draft written until publish/draft POST. Back preserves raw input and nonce; publish still uses original transaction, idempotency, rate and capacity rules.
- Applicant detail uses vacancy heading, upfront compensation, clear description. Owner links to scoped replies and edit.
- Workspace lists independently paginated own hire publications, counts replies from active members, pending decisions and ongoing agreements. Per-vacancy reply filter is owner/active-member scoped, rejects foreign IDs and preserves pagination. Existing generic publication management and history retained. Existing application accept/decision redirects still lead to general workspace, not a new mutation API.
- No new dependencies, migrations, production access, merge or deployment. Focused server and Playwright E2E tests; exact CI pending. Physical Mac/phone acceptance not performed.
