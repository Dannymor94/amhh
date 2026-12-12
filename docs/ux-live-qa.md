# AM HH — UX-LIVE: матрица проверок и протокол доказательств v1.0

Связь: [план](ux-live-plan.md), [#7](https://github.com/Dannymor94/amhh/issues/7), [#4](https://github.com/Dannymor94/amhh/issues/4).
База 622433a1dd77a6448b948ba594e13b37ddafba7e. Все новые проверки ниже — NOT RUN на момент планирования. Существующий CI PASS на базе не подтверждает будущие изменения.

## 1. Методика сравнения

Один и тот же commit baseline/candidate, seed, конфигурация RC2, браузер и viewport, hardware/network profile. Фиксировать версию браузера, OS, CPU/RAM, количество объектов, активные feature flags, время, источник логов. Никаких реальных данных.
Снять минимум 5 прогонов каждого короткого сценария как smoke; для percentile сгенерировать достаточное число повторов (предлагаемый минимум 100 измерений на профиль), не смешивать cold и warm, не скрывать ошибки/тайм-ауты. CI — lab proxy, не реальная field INP. Event Timing API где доступен, иначе отметить N/A и измерить input-to-next-paint/DOM feedback с браузерными событиями; не выдавать server round-trip за INP. 
Цели для согласования: immediate local feedback <=100ms на reference profile (измерить), p75 interaction latency <=200ms как ориентир, motion 100–250ms, zero introduced overflow/layout shifts attributable to effects, не увеличивать обязательные клики. Не задерживать commit/redirect для анимации. Серверный p95 не хуже baseline более чем на предложенные 10% при сопоставимой нагрузке; порог уточнить на A0 с учётом вариации и отдельно для новых endpoints. Для каждого показателя указать единицы, sample count, p50/p75/p95, ошибки, профили, baseline, candidate. Недостаточная выборка — не PASS.

## 2. Сценарии A / D1

| ID | Проверка | Ожидаемый результат |
|---|---|---|
| A-Q01 | Кнопки/ссылки/вкладки: pointer, touch, Tab, Enter/Space | Видимая реакция и focus; точная семантика, только одно действие |
| A-Q02 | Checkbox интересов (6 типов), 0/1/6, mixed formats, default format | Видимый выбор и счётчик, точный preview; existing atomic validation |
| A-Q03 | Меню, details, theme change, Escape | Стабильные позиции, focus возврат; нет лишних кликов |
| A-Q04 | Reduced motion, JS off | Необязательные движения отключены; функции не заблокированы |
| A-Q05 | Валидная форма с задержанным ответом | Pending видим, по завершении авторитетное подтверждение, без искусственной задержки |
| A-Q06 | Невалидная форма, hidden field validation | Не отправлена; field errors видимы, focus/section доступны |
| A-Q07 | Rapid double click, Enter, named multi-submit | Нужный action/value/revision/nonce; проверена DB запись, не только кнопка |
| A-Q08 | 400/403/409/429/503, offline/timeout, cancel | Нет ложного успеха/auto retry; доступное следующее действие, draft сохранён где разрешено |
| A-Q09 | Back/forward/BFCache, reload, modifier/new tab | Нет застрявшего pending, правильные URL/история, черновик не утрачен из-за нового скрипта |
| A-Q10 | Search: q/side/format/city/pay, 0 results, invalid, pagination | Выбрано только реально применённое; no additional criteria; no request per keystroke |
| A-Q11 | Favorite/save search, apply, interest create/remove | Реальный итог после server response; scope/CSRF/idempotency; rollback при ошибке |
| A-Q12 | Publish/resume draft/save/preview/conflict | Steps accurate; stale revision и dirty guard; no false publication |
| A-Q13 | Learning seats, min readiness, waitlist, inactive, legacy | Разные корректные числители; права roster не расширены |
| A-Q14 | Initiative vote/unvote/decision/acceptance | Реальный count/status; task done != release |
| A-Q15 | Chat early/later send, invalid/rejected, newest/older | Pending, сохранение разрешённого draft, scroll/focus; nonce; read visible only |
| A-Q16 | All palettes and dark/light; 320/390/1440, 200% zoom | Контраст, no overflow, control targets >= existing 44px standard except existing native checkbox, no new visual clipping |
| A-Q17 | Existing full architecture and UX regression | No lost capabilities; exact SHA, existing click paths and menu limits |

Тесты в существующих spike/ux_audit_probe.py, HTTP/domain tests по соответствующим сервисам или отдельных тематических test modules. Для delayed network использовать контролируемую задержку ответа/route и assertions состояния, а не произвольный sleep; отдельный тест самого RC2 с middleware, не только JS mocks. Для доказательства отсутствия повторной мутации считать actual persisted rows/nonce/revision, не только число fetch. Не удалять старые тесты.

## 3. Сценарии B / D2

| ID | Проверка | Ожидаемый результат |
|---|---|---|
| B-Q01 | Actor A/B/outsider/admin/inactive, ID tampering | Только собственный count и разрешённые сообщения; no elevated admin access |
| B-Q02 | Logout/revoke/role handover, stale tab response | Нет выдачи/применения чужих данных; stop/backoff, сохраняется barrier |
| B-Q03 | Hidden/visible, 2 tabs, repeated resume | Paused hidden; bounded single in-flight per client, no burst; count/chat coordinated |
| B-Q04 | 429 Retry-After, 503, offline, timeout, auth failure | Backoff + jitter, no unsafe retries, no endless spinner |
| B-Q05 | Count 0/1/99/100+, ack/read-all race | 99+ cap; no stale overwrite; no silent read |
| B-Q06 | Early/later same PK, same timestamp, late commit, pagination gap | No lost/duplicate message; safe bounded reconciliation or explicit reload |
| B-Q07 | Accept/close/blocked/history/revoke during refresh | Stage/permission state correct; no broadened send rights |
| B-Q08 | Composer typed during refresh, older history, scroll near/not near end | Text, nonce, focus, scroll preserved; no uncontrolled jumps |
| B-Q09 | XSS text in message/listing/interest | Escaped HTML/textContent, no injected script or unsafe URL |
| B-Q10 | New visible/offscreen messages, ack failure/retry | Only actually visible incoming acknowledgements; existing permission/CSRF |
| B-Q11 | Oversized/invalid parameters, excessive requests | RC2 BodyLimit/RequestBudget remain in force; bounded response and query |
| B-Q12 | Feature flag off, JS off | Original native UX, no background fetch; safe rollback |
| B-Q13 | Shared DB mixed workload | Capacity measured, no unresolved material regression or cross-service impact |

### Нагрузочный протокол B

Reference profiles: baseline (manual native usage + existing worker); B1 count-only; B2 active chat; mixed foreground navigation, posting, notifications, worker tick and refresh. Test 10/50/100 synthetic concurrent sessions initially; target real capacity depends on host/DBA approval, these are not user-count commitments. Include worst-case realistic data volume (20 watches/20 listings, populated notice/chat history), multiple visible tabs. Warm-up, then proposed 10 minutes steady at each level, collect repeated samples; isolated synthetic DB and production-shaped stage only with authorization. No load tests against shared production.
Budget illustration (one visible tab each): 100 × 1/30s = 3.33 req/s count; 100 × 1/10s = 10 req/s active chat. Real total includes ordinary actions, session queries, request-budget write/lock, worker activity and multiple tabs. Start conservatively 30–60s count, 10–15s active chat only after results.
Record throughput, p50/p95/timeout/error/429/503 rates, SQL queries/request and plans, lock wait/transaction time, DB connections/CPU/memory, worker backlog/lag, response bytes, browser CPU/long tasks. Compare with baseline. Abort on unresolved deadlock, unexpected authorization failures/data leak, uncontrolled request multiplication or sustained resource pressure; define numerical abort thresholds with measured stage limits before load. No widening request budgets or bypassing RoleBarrier for performance. No SSE/streaming.
B enable gate: successful scoped tests and independent review, approved target load/capacity, no material regression under chosen admission profile, feature flag defaults off until approval. If stage unavailable: BLOCKED, keep polling disabled. Reversible toggle verified. Schema/index change requires separate DBA approval and backup/rollback.

## 4. Сценарии C / D3

| ID | Проверка | Ожидаемый результат |
|---|---|---|
| C-Q01 | New member, no profile/interests | Simple useful empty state, no forced profile creation |
| C-Q02 | Personal feed: max watches/listings, duplicate reasons, opt-in off | Bounded results, dedup, truthful labels, no privacy change |
| C-Q03 | Hidden/expired/full/inactive/self listings | Match existing availability/visibility contract, no forbidden projection |
| C-Q04 | Unread notices vs recent listings | Correct semantic counts, no «new since last visit» without defined cursor |
| C-Q05 | Group min/capacity and statuses | Correct active-ready vs occupied; no roster |
| C-Q06 | Initiatives and actual decisions | Visible permitted aggregates only, no false release claim |
| C-Q07 | Member vs admin vs rep | Same existing rights; no extra role data or menu overload |
| C-Q08 | Click paths and visual hierarchy | Main tasks easy, three markets preserved, no mandatory extra action |
| C-Q09 | Worst-case query count and payload | Bounded projections, no N+1 per card, no entire-feed poll |
| C-Q10 | No JS, mobile, reduced motion | Same useful content and native navigation |

## 5. Physical UAT / D4
Mac + actual phone (device/browser recorded), keyboard and touch, slow network, 200% zoom, all relevant roles. Main actions: find opportunity → apply → chat; publish → incoming reply; search/save; bell → interests → confirmed subscription; group enrollment; vote; resume save; recovery/administration regression only authorized synthetic users. Compare actual number of mandatory clicks and perceived feedback. UAT evidence: screenshot/video only synthetic, short result and defect severity, no credentials. Owner acceptance separate from CI. 
Release control: exact candidate SHA, both CI, no critical/high unresolved findings, scoped code diff, backup and rollback, local installer pinned exact source/target with verified CI evidence, independent privacy/security review and existing #4 prerequisites. No merge/deploy/real-data authorization inferred.

## 6. Evidence template (append per checkpoint)
- Task ID / date / commit SHA / baseline SHA / environment / feature flags
- Changes and reviewed files
- Test ID / method / expected / actual / PASS|FAIL|BLOCKED|NOT RUN / artifact URL
- Metrics table: metric | sample count/profile | baseline | candidate | delta | target | verdict
- CI run IDs + exact SHA + status (no stale runs)
- Known limitations/decisions / rollback / next gate / owner approval
