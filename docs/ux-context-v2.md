# UX-CONTEXT v2 — first implementation slice
Base: 4e8fe0e1ac62b4d27d57a1b0326f84a17302c8cc (UX v1 CI 47889609746 complete). RC2 stays frozen at e715a02.
- Publication editor: core fields visible, optional place/time/payment details disclosed on request and on bound error response; original field names, validation, nonce, CSRF, publish/draft actions intact. Generic profile/edit template rendering unchanged. Existing intent/format filtering retained.
- Agreement thread: terms disclosure (open for pending proposal/cancellation/inactive counterparty), messages ahead of milestones, compact composer and timestamps; all mandatory confirmation, dispute, cancellation, milestone and review actions retained. No changes to conversation service or access.
- Operations: exception-oriented entry links, collapsed healthy automation metrics and secondary reports; all eight existing destinations preserved. This is grouping, not a new exception queue or change to automatic rules.
- Same synthetic CI plus targeted browser test for disclosure, keyboard, bound error preservation, publishing, sending message, admin reachability. No new dependencies, migrations, merge/deploy or real data. CI pending until exact commit is green.
Remaining: full click-to-completion matrix, active collaboration scenarios, reply optimization, membership, physical mobile/keyboard and all themes, local demo-switch overlay review and human acceptance. No claim of full UXC-11..18 acceptance.

## Second implementation slice
- Reply: optional message in native disclosure, same submit button and revision/CSRF contract. Explicit one-click reply on listing detail remains; message entry requires disclosure, no automatic submission.
- Membership: pending scoped requests first, direct approval, explicit reject disclosure with consequence, invite form closed when pending requests exist unless bound/issued, visible when queue empty. Original token issuance, limits, authorization, managed-member link and decisions unchanged. No new roles, no server mutation changes.
- Targeted synthetic browser scenarios for quick and annotated reply, approval, rejection, cross-unit visibility and access after approval; existing browser scenario updated to actually open optional note. CI pending. No claim of completed mobile/theme/human acceptance.
