# AM HH — UX-LIVE: журнал реализации и доказательств

Дата открытия: 12.12.2026.
Базовая версия 622433a1dd77a6448b948ba594e13b37ddafba7e. Ветка ux/live-v1.
[План](ux-live-plan.md) · [QA](ux-live-qa.md) · [Задача #7](https://github.com/Dannymor94/amhh/issues/7).
Статус: владелец утвердил план (комментарий #7 от 12.12.2026), A0 начат. Новые измерения пока не подтверждены.

| Этап | Статус | Доказательства / следующий gate |
|---|---|---|
| План/ревью | PREPARED | #7, REV-L01–08, документация |
| A0 baseline | PASS (lab) | 8debf2a, 49007544742 + 49007544713; физический UAT/load не выполнены |
| A1 motion | PASS (lab) | e2ee5e2 dual CI; LIVE_MOTION_PASS |
| A2a feedback | PASS (lab) | fd61122 exact dual CI; LIVE_NATIVE_FEEDBACK_PASS |
| A2b receipts | PASS (lab) | 27c34d0 dual CI; LIVE_SEARCH_RECEIPT_PASS |
| A3a progress/vote | PASS (lab) | 6716d58 exact dual CI; LIVE_PROGRESS_PASS |
| A3b chat/draft | PASS (lab) | 29a1f2a exact dual CI; LIVE_CHAT_COMPOSER_PASS |
| D1 paired server comparison | IMPLEMENTED / CI pending | same-run ABBA, 100 warm samples/route/version |
| D1 owner UAT A | NOT RUN | performance interpretation + Mac/actual phone |
| B0 API design | NOT STARTED | Scoped contract and review |
| B1 badge | NOT STARTED | B-Q01–05/09/11–13 |
| B2 chat | NOT STARTED | B-Q01–13 |
| D2 load/security | NOT RUN | stage evidence and approval before enable |
| C1 home | NOT STARTED | C-Q01–04/07–10 |
| C2 community | NOT STARTED | C-Q05–10 |
| D3/D4 final | NOT RUN | owner acceptance, exact CI, #4 gates |

## Историческая база (не новый прогон)
Architecture 48957295491 / UX 48957295595, exact base SHA: PASS; 237 Django tests, 19 audit tests, 60 measurements, 30 click paths, 256 screen checks. Источники: ссылки в плане. Нет измерений motion latency, INP или новой нагрузки. Не использовать эти CI как подтверждение будущего SHA.

## A0 — baseline: заполнить при исполнении
| Метрика | Профиль / sample count | Baseline | Candidate | Статус |
|---|---|---|---|---|
| Input-to-feedback, ms | TBD | — | — | NOT RUN |
| Interaction latency, ms | TBD | — | — | NOT RUN |
| Page/server latency, ms | TBD | — | — | NOT RUN |
| Click paths | TBD | — | — | NOT RUN |
| SQL queries / transaction time | TBD | — | — | NOT RUN |
| Refresh load / worker lag | TBD | — | — | NOT RUN |

## Решения и ограничения
- Новая ветка для работ; установленная версия и main сохранены.
- Предложенные пороги и polling интервалы подлежат проверке, не достигнутые показатели.
- A без polling и миграций; B включать после дизайна, load и security gates; C может развиваться без активного B.
- Реальные данные/merge/deploy запрещены до отдельной авторизации и #4 admission.
- Формат записи checkpoint: task, date, exact SHA, expected/actual, test IDs, PASS/FAIL/BLOCKED/NOT RUN, metrics/artifact links, limitations, rollback, next gate.

## A0 — запуск измерительного контура

Подтверждение владельца: [#7](https://github.com/Dannymor94/amhh/issues/7#issuecomment-7657006066). Код приложения не изменён. Новый тест spike/ux_live_probe.py на существующей синтетической seed (7 экранов: home/market/listing/interests/inbox/early chat/later chat), 1440×900 desktop mouse и 390×844 mobile emulation touch, 5 переходов на экран/профиль (70), 5 серверных запросов на экран (35) с CaptureQueriesContext, 100 trusted checkbox clicks/taps на профиль (200) с second-rAF proxy. Сохраняются JSON и 14 скриншотов в ux-audit-evidence/live-baseline/. Первый замер отдельно от повторов; это не cold-cache guarantee и малые серверные выборки только smoke. В JSON нет SQL, паролей, реальных данных. Замер local HTTP lab включает BodyLimit, RoleBarrier, RequestBudget поверх spike.settings; не полный RC2 HTTPS/ProxyGate/target shared host. Не измеряет field INP или физический телефон; число resource timing entries не равно числу HTTP requests. Load/worker lag, остальные сценарии, click paths и physical UAT отдельно; существующие UX probe измерения сохраняются. Новые результаты пока NOT RUN/не подтверждены. Целевой следующий gate: точный CI и запись чисел/ограничений перед изменением стилей.

## A0 — подтверждённая лабораторная база

Exact 8debf2ab0b926c3de8c73569fb0dd87a5028dadf: [architecture PASS](https://github.com/Dannymor94/amhh/actions/runs/49007544742), [UX PASS](https://github.com/Dannymor94/amhh/actions/runs/49007544713), LIVE_BASELINE_PASS screens=7 profiles=2 nav_samples=70 server_samples=35 interaction_samples=200, 237 server tests, 60 UX measurements, 30 click paths.

| Screen | In-process repeat p50 ms (n=4) | SQL queries p50 (n=5) | Desktop repeat load p75 ms (n=4) | Mobile emulation repeat load p75 ms (n=4) |
|---|---:|---:|---:|---:|
| Home | 43.74 | 49 | 70.3 | 69.3 |
| Market | 22.58 | 27 | 53.0 | 55.0 |
| Listing | 25.16 | 31 | 53.4 | 51.9 |
| Interests | 11.70 | 20 | 37.8 | 38.7 |
| Inbox | 10.31 | 21 | 35.4 | 35.1 |
| Early chat | 16.60 | 26 | 41.6 | 43.0 |
| Later chat | 18.04 | 31 | 51.0 | 50.4 |

Checkbox trusted click-handler to second-rAF (n=100/profile): desktop p50/p75/p95 31.3/31.4/31.5 ms; mobile touch emulation 32.5/32.6/32.7 ms. Not field INP; small navigation/server samples are smoke, not capacity estimates. No verified physical UAT or stage load. A0 lab gate passed, A1 approved scope may begin. A1: CSS-only motion tokens 120/180/220ms, hover/press/focus/current/checked, details/menu feedback, reduced motion; selected counter and scoped theme change; no new request, no business semantics changes. Reuse base probe for comparison and add targeted browser test. No production authorization.

## A1 — exact checkpoint PASS

[e2ee5e2 architecture](https://github.com/Dannymor94/amhh/actions/runs/49008897446) and [UX](https://github.com/Dannymor94/amhh/actions/runs/49008897620) PASS; LIVE_MOTION_PASS profiles=4 palette_modes=8 native_selection=PASS reduced_motion=PASS. 237 server tests and baseline probe pass. Checkbox p75 29.5ms desktop / 31.2ms touch emulation (A0 31.4/32.6), no claim of improved field INP; query counts identical on seven screens. Server smoke medians increased on separate runner (e.g. home 43.74→54.63ms, market 22.58→32.21ms); no query changes, runner variance not controlled; cannot conclude 10% performance gate or production speed passed. Recheck under comparable profile at D1. A1 UI functionality passes; physical UAT pending.

## A2a — implementation contract

Opt-in native forms only: interests, GET market search, saved search, favorite, apply/reconfirm, vacancy/listing editor, resume. Pending immediate, delayed status at 250ms; at 12s explicitly uncertain outcome; no auto-retry or success simulation. Preserve named submitter/formnovalidate, prevent repeated submit from same form only, no disabling native controls, no fetch replacement. Reset on canceled submit, pageshow/BFCache; browser native network failure remains browser-handled, do not claim client recovery of every error. Show actual persisted listing/apply/favorite and search state, no new flash storage or URL-based success. A2b review authoritative success feedback, errors and regression after initial pilot. No schema/dependency changes.

## A2a — first CI result and corrective checkpoint

4790e1c architecture 49011326758: all three jobs PASS. UX 49011326696: FAIL in new test_native_operation_feedback; 19 existing UX tests, LIVE_BASELINE_PASS and LIVE_MOTION_PASS completed before failure. The timeout occurred waiting for delayed pending text during held native navigation. Root cause not yet proven; possible animation-frame polling suspension or pending state reset. Test-only correction ea43fb5 verifies immediate pending/submitter state within submit turn, uses numeric 50ms polling instead of rAF, limits failure wait to 5s and prints diagnostic state. No assertion removed; still checks delayed status, exact POST count, action/CSRF, persisted favorite, history, validation, cancellation and search. A2a gate remains FAIL/pending retest. Server lab medians on 4790e1c close to A0; query counts unchanged. Checkbox p75 30.8/31.9ms. No full performance or physical acceptance claim.

A2b review: interests success currently derived from untrusted query string; saved_market views and resume save redirect without explicit authoritative confirmation. Recommend bounded one-shot server session receipt keyed by fixed destination and actor, issued only after successful operation, no personal payload, no schema, consume on matching authorized GET; test forged status, reload, cross-destination and cross-account. Need review concurrent tabs/session behavior and transaction rollback before implementation; do not broaden receipt into audit log. A2b code not begun until A2a passes.

## A2a — второй прогон и исправление тестового контура

Exact d8947a5: architecture 49012437787 PASS; UX 49012437764 CANCELLED at 10-minute job limit. Earlier UX stages, baseline and motion passed; new native operation feedback test did not finish, no diagnostic line emitted. No application defect ruled out; held Playwright navigation approach is not a reliable evidence path. Replaced with test-only Django middleware HoldFavoriteResponse which delays real POST response *after* normal service/transaction, records fixed action, CSRF presence and response code, releases in finally with 8s bound. Browser schedules two clicks in one turn, asserts immediate pending state, visible delayed status, exactly one recorded server POST through full flow, persisted DB record and history/validation/cancellation/search. No route interception or product code change. Commits a87b045, d9de175. Workflow 5b341d2 isolates focused feedback step (2-minute timeout), baseline/motion step (3-minute timeout), raises job limit to 15 minutes only for ux/live-v1; other branch budget unchanged. This is a bounded test-harness correction, not a relaxation of assertions. A2a remains unconfirmed until exact rerun. No A2b implementation or deploy.

## A2a — исправление гонки контекста браузера (четвёртый контроль)

Exact cdd27da: architecture 49015674623 PASS; UX 49015674606 FAIL: 19 existing UX tests passed, focused native feedback test failed at reading window.liveSubmitState in a separate page.evaluate after wait_for_function; Chromium destroyed old context on navigation. Review identified likely harness defect: method-level override_settings does not guarantee LiveServer's already-created WSGI middleware stack includes HoldFavoriteResponse. Changed to class-level middleware setup (inert when path=None), test-only header assertion proves gate actually installed. Test records immediate state and delayed visible text in original DOM via MutationObserver and Playwright console event, not post-navigation evaluation. Retains actual POST action/CSRF/status, server request count and DB persistence, history/invalid/canceled/search checks. Bounded gate/release remains; no assertion removed. Commit c11529f; workflow 35fdcdd moves focused feedback check before full UX regressions to fail fast while preserving all subsequent checks on successful run. Application code unchanged. Exact retest required; neither root product behavior nor A2a acceptance confirmed. A2b remains gated. No merge/deploy or real data.

## A2a — fourth retest, pending indicator verified within failed flow

Exact df921e4: architecture 49019634923 all jobs PASS; UX 49019635431 FAIL at line 310 of focused test because .advanced-filters summary matched both the outer filter and nested compensation summaries. Earlier assertions in this same test (middleware installed, immediate pending, visible delayed status, duplicate POST prevention, action/CSRF/302, persisted favorite displayed, history reset, invalid native submission and canceled submission) reached without failure. The final DB count and search checks did not execute; no full A2a PASS claimed. Correction a6a6ffa narrows both filter selectors to the direct child summary; no application changes. Exact dual CI required before A2b. No merge/deploy or real data.

## A2a — exact PASS, A2b implementation checkpoint

fd611225561735dbce5e84b9b4d45fbce3768f21: architecture 49023183956 PASS, UX 49023183950 PASS. LIVE_NATIVE_FEEDBACK_PASS pending/duplicate/submitter/native_validation/canceled/history/search/persisted all PASS. 237 Django, 19 UX, 4 browser regression tests. LIVE_BASELINE_PASS 7 screens/2 profiles/70 navigations/35 server/200 interaction samples; LIVE_MOTION_PASS 4 profiles/8 palette modes. Checkbox p75 30.6/31.8ms (desktop/mobile emulation; lab proxy, not field INP). Physical UAT and target host acceptance still pending.

A2b implementation: spike/ui_receipts.py uses existing DB-backed session, fixed allowlisted messages, actor and destination scope, 120s logical expiry, max 3 destination slots, sequential consume once on authorized destination GET; no user-supplied content or object identifiers. Three routes (interests, saved_market, profile_home), eight result codes; existing redirects and forms preserved. Only issue after successful domain operation. Query-string status alone no longer renders interest success. Draft save explicitly private, profile update does not imply publication to others. Existing inline data and visibility remain authoritative. No new cookies/models/migrations/dependencies or polling. Session persistence occurs outside RoleBarrier (SessionMiddleware precedes barrier in RC2); receipt is best effort, not atomic domain+session audit, concurrent tabs can replace or consume, session failure can lose receipt after mutation; logical TTL not physical deletion guarantee. No new retry behavior. Existing session privacy cleanup unchanged. Four new TransactionTestCase methods with RC2 application middleware ordering exercise forged GET, actual mutation, one-shot reload, destination, cross-account/logout, expired/malformed receipt, CSRF, atomic watch limit, favorites/searches, private draft/profile and stale revision. CI not yet confirmed. A2b app/test commits 0c0cad3..94596d8; no merge/deploy. A3 follows exact dual PASS.

## A2b — первый CI: исправление формата тестовых запросов

Exact ed5db4b: architecture 49026287366 and UX 49026287355 failed in the four newly added UIReceiptTests; 241 tests run, four failures, each first form POST returned 415 instead of intended 200/302. Shared DB and dependency audit PASS; UX reached final server regression. Django Client defaults to multipart/form-data, intentionally rejected by RC2 BodyLimit; browser native form submits URL-encoded. Correction ae81d97 adds FormClient which uses urlencode(doseq=True), preserving repeated checkbox values and all assertions, including CSRF. ec2a463 explicitly verifies multipart remains rejected (415) with no receipt. Production code, middleware, security policy unchanged. Exact retest required; receipt behavior on all new cases not yet verified. No A3 before dual PASS.

## A2b — второй прогон: HTTP 411, анализ и исправление

Exact e895bd3: architecture 49027258872 and UX 49027259157 FAIL, 240/241 Django tests passed; all three other UIReceiptTests PASS, saved-market test reached remove_search and failed with 411. Actual BodyLimit requires CONTENT_LENGTH for unsafe methods; Django test client omits the header when body is empty. Actual saved_market.html remove form includes {% csrf_token %}; native browser sends nonempty URL-encoded body. Test-only fix 98ebd1b frames empty POST with explicit CONTENT_LENGTH='0' and content type, preserves deliberately missing-header negative test (411, no DB mutation or receipt); strengthens previously unchecked logout POST by checking redirect and cleared receipt/auth. Native browser coverage 2df9f0a extends focused UX flow with save-search, actual CSRF-only removal POST/302 and content type, actual deletion and one-shot receipt after reload. Server protections, product code, data schema unchanged. These new assertions require exact CI confirmation; 411 is a test framing mismatch, no actual browser defect established. A3 remains gated. No merge/deploy or real data.

## A2b — третий прогон: серверная проверка PASS, исправление браузерной проверки

Exact b4953ae: architecture 49061543039 all jobs PASS; UX 49061543045 FAIL in focused browser regression after the saved-search confirmation became visible. Django raised SynchronousOnlyOperation on the test-only ORM read inside Playwright's active event loop. Commit 47aa1cd uses a separate synchronous worker thread for both ORM assertions, returns scalar values and closes thread-local connections; Django async safety remains enabled. All actual browser POST/CSRF/302, deletion, reload and DB assertions retained. No product code or security-policy change. Full exact UX retest pending; A3 gated. No merge/deploy or real data.

## A2b — exact PASS, A3a implementation checkpoint

Exact 27c34d0a64ec00e9d0f0940f01ee340bc44ca79a: architecture 49062105345 PASS, UX 49062105301 PASS; 241 Django, 19 UX, 4 browser regression tests. LIVE_SEARCH_RECEIPT_PASS native_csrf_remove/persisted/reload PASS, LIVE_NATIVE_FEEDBACK_PASS, LIVE_MOTION_PASS. Receipt limitations remain as documented; no physical UAT or production acceptance.

A3 split into A3a progress/vote and A3b chat/draft to isolate failures and preserve security. A3a commits dc60e70..73bb4bd: learning.detail uses one aggregate for occupied/all seat-bearing states, active enrolled, active waitlist, and existing active participation count. Start UI matches service: organizer active, own, forming, actual date range, active enrolled >= stored group.minimum (not global current rules); service remains authoritative under concurrency. Show real occupied/capacity via native progress across detail/catalog/community for active groups; inactive seats remain reserved until release, waitlist separate, closed groups text only. Owner-only minimum bar capped at threshold; no personal roster expansion. Community managed-group occupied count uses same STATES, legacy behavior preserved. Resume 5 segments highlight current step only; no completion claim or inferred completeness. Initiative displays actual own voted status and actual count; native vote/unvote with opt-in pending guard, no automatic task publication or invented target. No new routes, schemas, dependencies, polling, or write policy changes. Added three Django cases and extended browser motion test across desktop, mobile, reduced motion and no JS, including native vote/withdraw and progress. Exact CI pending; A3b after PASS. A2b draft dirty-guard cancellation refinement still outstanding in A3b. No merge/deploy or real data.

## A3a — первый CI: архитектура PASS, актуализация браузерной регрессии

Exact fc647b5: architecture 49066562586 all jobs PASS; UX 49066562603 FAIL in Learning flow line 767: previous wording "Для начала обучения необходимо набрать" was replaced by numeric deficit. Native feedback/search receipt and earlier UX steps passed. Existing learning regression now checks exact numeric deficit, native progress value/max, occupied seats and absence of start button both at zero and after one actual enrollment (4becdc1). No application changes, no weakened domain or privacy assertions. New motion/progress browser checks had not yet run in failed workflow. Exact dual CI required; A3b remains gated. No merge/deploy or real data.

## A3a — exact PASS, A3b implementation checkpoint

Exact 6716d58a2082ed6a91d6c3b17be4de00fefba68e: architecture 49067692409 PASS, UX 49067692399 PASS; 244 Django tests; LIVE_PROGRESS_PASS profiles=4 capacity/resume_position/vote_native_nojs PASS, LIVE_MOTION_PASS. Physical device UAT pending.

A3b 88a0c98..02b3e82: both existing chat stages retain native POST, CSRF, nonce and scoped write services. Opt-in pending feedback, local length counter, explicit latest-message link; only successful send redirects with #chat-end (no automatic scroll on history visit or refresh without fragment). Invalid/rejected later send rechecks history authorization before showing bound text with HTTP 400/409; unauthorized remains 404. Read-only participants see their own unsent text only in the response to their rejected submission, not persisted; message POST marked sensitive. No browser storage, new data collection or polling. Shared unsaved-input guard for chat and resume does not permanently clear dirty state on canceled native submit; bounded submission allowance and reset on input/pageshow. Browser navigation warnings depend on browser support and user activation; not a durable draft or a guarantee against transport failure/tab closure. Read observer and permissions unchanged. Two new Django regression cases and focused browser extension covering both chat stages, canceled submit, leave-warning event, latest anchor, count, actual record exactly once. Exact CI pending; A3b not yet accepted. D1 controlled comparison and physical UAT next after PASS, B polling not enabled. No merge/deploy or real data.

## A3b — exact PASS, D1 controlled comparison

Exact 29a1f2a8adcd984fc67539a264c668e1967e8007: architecture 49074090326 PASS, UX 49074090330 PASS; 246 Django tests, 19 UX, 4 browser regression tests. LIVE_CHAT_COMPOSER_PASS both_stages/canceled/guard/anchor/persisted PASS; LIVE_SEARCH_RECEIPT_PASS, LIVE_NATIVE_FEEDBACK_PASS, LIVE_PROGRESS_PASS, LIVE_MOTION_PASS. Checkbox p75 30.3/31.6 ms desktop/mobile emulation (100 samples each; trusted handler-to-second-rAF proxy, not field INP). Seven routes/35 server/70 navigation/200 interactions in repeated smoke. SQL p50 home/market/listing/interests/inbox/early/later 49/27/31/20/21/26/31, same as A0. Separate CI runners show higher server time than A0, insufficient repeat sample sizes and uncontrolled hardware; cannot certify 10% p95 gate from those runs.

D1 paired benchmark added in spike/ux_live_compare.py (da3f58e), scripts/ux_live_compare_report.py (b52fd03), .github/workflows/ux-live-d1.yml (9e65b86). Baseline exact original product 622433a, candidate exact workflow SHA (A3b product unchanged). Same runner, PostgreSQL image, Python and frozen wheels (lockfile cmp), common benchmark copied to both, same application middleware ordering incl SessionMiddleware before RoleBarrier, fresh isolated Django test DB/seed each block. ABBA sequential four blocks, 5 warmups then 50 timed samples per route/block, 100 warm samples per route/version, 1,400 measured GETs plus 140 warmups, 28 separate query-count/payload samples. Budget counters cleared between synthetic batches only, actual requests traverse guard; not load/concurrency test, no production traffic, no worker, browser, TLS or field INP measurement. Verify environment/fixture count equality; p50/p75/p95 and SQL counts/bytes, 10% p95 target and no sampled query-count increase, report REVIEW if exceeded (workflow success means measurement executed, not performance PASS). Need interpret result and document variability before physical owner UAT. Remaining D1 gaps include full paired navigation percentile, zoom/physical touch, slow/offline and broad error matrix, independent visual review; prior CI covers representative scenarios, not every QA row. No deploy/merge, B polling remains disabled.
