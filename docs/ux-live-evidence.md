# AM HH — UX-LIVE: журнал реализации и доказательств

Дата открытия: 12.12.2026.
Базовая версия 622433a1dd77a6448b948ba594e13b37ddafba7e. Ветка ux/live-v1.
[План](ux-live-plan.md) · [QA](ux-live-qa.md) · [Задача #7](https://github.com/Dannymor94/amhh/issues/7).
Статус: владелец утвердил план (комментарий #7 от 12.12.2026), A0 начат. Новые измерения пока не подтверждены.

| Этап | Статус | Доказательства / следующий gate |
|---|---|---|
| План/ревью | PREPARED | #7, REV-L01–08, документация |
| A0 baseline | IN PROGRESS | Подготовлен ux_live_probe.py, ожидается точный CI |
| A1 motion | NOT STARTED | A-Q01–04/16/17 |
| A2 feedback | NOT STARTED | A-Q05–12/17 |
| A3 progress/chat | NOT STARTED | A-Q12–17 |
| D1 UAT A | NOT RUN | exact dual CI + physical UAT |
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
