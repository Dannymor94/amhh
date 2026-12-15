# OPS-03 — privacy minimum for MVP: working drafts and decision record
Status: DRAFT / NOT APPROVED / NOT FOR PUBLICATION OR REAL ADMISSION.
Application baseline: 04fab9166371e042afdb5f7c6ca9a39ddb360b51.
This file is documentation only. Bracketed fields are blockers, never substitute invented names, addresses, retention periods or legal grounds. The actual operator must approve applicable requirements and texts. Do not copy this draft into admission.json. Do not disclose private operator identities, participant records, keys or infrastructure secrets in public issue comments.

## 1. Owner/operator decisions before activation
- Operator legal identity, address and independent privacy contact: [REQUIRED]. Designated responsible person and alternate: [REQUIRED, private].
- Eligibility: proposed first release for adults (18+) only, not previously approved by owner. Current admission_policy.py accepts adult-only exclusively and uses self-declaration, not age verification. Approve or change scope before real activation; no collection of children's data under adult-only launch.
- Membership context: does membership or participation reveal religious/philosophical beliefs or other special-category information? [REQUIRED legal determination]. Do not assume merely removing a field eliminates this issue. If Article 10 applies, identify actual exception or valid written consent (electronic signature where legally applicable); a generic web checkbox is insufficient where written form is mandatory. A corresponding association/organization may qualify only if actual statutory conditions hold.
- Legal basis by purpose: evaluate necessity of contract performance/requested conclusion under Art. 6(1)(5) for core functions; identify appropriate ground for security, administration and optional features. Contract basis is not automatically established by this draft. Where consent is relied upon, separate document and evidence; no blanket compulsory consent for unrelated purposes.
- Data locations: [primary DB, backups, logs, any processors and access jurisdictions]. Confirm Russian localization for collection of Russian citizens' data; prefer Russian backup destination, no real data in GitHub/foreign CI/monitoring. Existing synthetic vault is not automatically approved for real data. Evaluate Art. 12 separately for any cross-border transfer.
- Notification: establish Art. 22 obligation/exemption and submit required notice before processing; retain confirmation privately. Portal: https://pd.rkn.gov.ru/operators-registry/notification/form/
- Approve purpose-specific retention, processor agreements/permissions, security measures and actual deletion capability. No unapproved storage of real backups or unnecessary identity documents.

## 2. Draft service rules (public text, subject to approval)
AM HH — закрытая площадка для поиска работы, исполнителей, заказов и обучения, общения и организации сотрудничества.
Оператор: [наименование/ФИО, адрес, контакт]. Версия правил: [версия и дата].
Пользователь самостоятельно создаёт аккаунт, указывает достоверные сведения и хранит пароль в тайне. После регистрации доступны обычные функции сервиса; административная проверка не является предварительным условием доступа. Дополнительные административные полномочия предоставляются только по установленному регламенту.
Участник самостоятельно определяет содержание своего профиля и объявлений. Не публикуйте незаконные материалы, чужие персональные данные без оснований, обманные предложения, спам или сведения, не необходимые для сотрудничества. Не запрашивайте паспортные данные и иные избыточные сведения через площадку.
Условия конкретной работы, обучения и услуг согласуют сами стороны. Площадка не гарантирует трудоустройство, оплату, квалификацию контрагента или заключение сделки. Это не отменяет обязательных обязанностей оператора по закону.
Жалобы направляются через существующий интерфейс обратной связи. Нарушения могут повлечь ограничение видимости контента или доступа по действующим правилам; предусмотрено обращение для пересмотра решения.
Данные и права пользователя описаны в отдельной политике обработки персональных данных. Прекращение участия и запросы по данным принимаются через соответствующий раздел аккаунта или [независимый контакт].
Возрастное условие: [вставить только утверждённое решение; текущий кандидат технически поддерживает 18+].
Не утверждать как окончательный текст до сверки с фактической моделью отношений и законодательством.

## 3. Draft privacy policy (public text, subject to approval)
Оператор: [идентификация, адрес, контакт для запросов]. Версия и дата: [REQUIRED].
Цели обработки: создание и обслуживание аккаунта, размещение и поиск предложений работы/услуг/обучения, взаимодействие участников, обеспечение безопасности, рассмотрение обращений, исполнение обязанностей по законодательству. Для каждой цели оператор устанавливает соответствующее правовое основание [REQUIRED: матрица ниже].
При регистрации запрашиваются имя, логин и пароль; пароль хранится в виде защищённого хеша. По желанию пользователь добавляет сведения о профессии, навыках, городе, опыте, образовании, портфолио, фотографии, информацию о работодателе и материалы объявлений. Сервис обрабатывает сообщения, отклики, сведения о сотрудничестве, жалобы, настройки, подтверждения правил и технические данные безопасности в пределах необходимых целей. Перечень и категории должны быть сверены с фактическими моделями и журналами. Не предоставляйте сведения третьих лиц без основания и не размещайте избыточные/специальные категории данных.
Видимость профиля и объявлений определяется настройками и правилами доступа; переписка доступна уполномоченным участникам в пределах реализованных прав. Уполномоченные сотрудники/лица могут обрабатывать данные для необходимых целей в пределах предоставленных полномочий. Категории получателей и обработчики по поручению: [REQUIRED]. Не обещать абсолютную конфиденциальность или отсутствие любых передач без проверки.
Место обработки и хранения: [REQUIRED]. Трансграничная передача: [подтверждённое отсутствие либо основания, страны, получатели и условия]. Резервные копии, сроки хранения и порядок прекращения обработки: [утверждённая таблица сроков по целям/категориям]. Не утверждать, что удаление аккаунта мгновенно уничтожает все копии или общие записи.
Меры защиты: разграничение ролей, проверка доступа, защищённое соединение, хеширование паролей, ограничения попыток входа, резервирование и восстановление, контроль инцидентов; публиковать только фактически подтверждённые меры, без деталей секретной конфигурации.
Пользователь вправе обратиться за сведениями о своих данных, исправлением, блокированием, прекращением обработки, уничтожением при наличии основания и отзывом согласия, если обработка на нём основана. Запрос через раздел персональных данных или [контакт], в том числе при утрате доступа к аккаунту. Оператор проверяет полномочия заявителя и отвечает в применимые законные сроки; при наличии законного основания для продолжения обработки предоставляет мотивированное объяснение. Право обжалования сохраняется.
Изменения политики публикуются с версией и датой; необходимые новые основания и подтверждения оформляются отдельно.

## 4. Separate consent draft — only if consent is actual basis and written form not required
Do NOT treat current notice checkbox as consent. Current candidate records acknowledgement of rules/notice and adult declaration, not a separate consent instrument.
Согласие на обработку персональных данных (отдельный документ)
Оператор: [наименование/ФИО, адрес].
Я свободно даю согласие на обработку [конкретные категории] для [конкретная цель, не смешивать независимые цели]. Действия: [перечень необходимых операций и способы обработки]. Обработчики по поручению: [перечень и данные, если применимо]. Срок действия: [срок/условие]. Порядок отзыва: [действующий контакт и способ]. Последствия отказа и отзыва: [фактические, с учётом иных законных оснований].
Версия: [REQUIRED]. Подтверждение: отдельное недвусмысленное действие без предустановленной отметки; серверное доказательство версии, времени, субъекта и действия. Для специальной категории и случаев обязательной письменной формы требуется отдельный надлежащий процесс по Art. 9(4), не этот шаблон.
If consent is chosen as basis for MVP, a focused P0 admission fix and exact CI are required; do not extend policy bundle or activate without approved scope. No additional clicks if an independently verified lawful non-consent ground applies.

## 5. Private processing matrix (operator fills and approves)
| Purpose | Current data groups | Ground to establish | Retention and disposal |
| --- | --- | --- | --- |
| Account/auth/admission | account, member, confirmation evidence, credentials, sessions | Art. 6 basis; Art. 10 review | approved duration and separate evidence retention |
| Market/collaboration | profile, avatar, draft, listings, replies, shared content | Art. 6 necessity or other actual basis | owned vs shared data, lawful retention decisions |
| Optional discovery | saved searches, favorites, subscriptions, recommendations | purpose-specific basis and opt-in where required | withdraw/disable, dispose of unnecessary data |
| Support/governance | reports, appeals, admin actions, tickets | actual legal/contract basis | retain only justified evidence and restrict access |
| Security/continuity | hashed credentials, attempt buckets, logs, backups | actual necessity/legal obligations | short bounded logs, encrypted recovery, expiry and reconciliation |
No production personal data in public issue, CI fixtures, test artifacts or unapproved hosted runner logs. Engineering model inventory covers persisted schema but not all external copies. Include hosting, proxy, vault, receiver, support channels and exports.

## 6. Minimal request and incident register (private, no new UI)
Case ID; request type and time; verified applicant/representative reference; applicable statutory deadline; responsible and alternate; scope; decision and lawful basis; restriction applied if required; operations and evidence; response date; backup reconciliation/expiry; closure. No unnecessary identity documents or sensitive narrative. Acknowledge and process existing in-app deletion request queue daily; independent contact for other rights, loss of login and urgent incidents.
Deadlines (152-FZ current text checked 2026-12-16):
- Access/info or reasoned refusal: normally within 10 working days; motivated extension up to 5 working days under Art. 20.
- Proven inaccurate/incomplete data: correction within 7 working days; proven unlawfully obtained or unnecessary data under Art. 20(3): destruction within 7 working days.
- Art. 21: block relevant unlawful/inaccurate data during verification under statutory conditions; stop identified unlawful processing within 3 working days; if legality cannot be ensured destroy within 10 working days.
- Request to cease processing: normally 10 working days, applicable statutory grounds/exceptions and extension to be checked. Purpose achieved or consent withdrawn and retention no longer necessary: normally destruction within 30 days, subject to applicable exceptions. No uniform 30-day rule.
- Qualifying disclosure/access incident violating subject rights: notify authority within 24 hours and investigation results within 72 hours (Art. 21(3.1)).
- Destruction evidence: Roskomnadzor Order 179 requires act and event-log extract for automated processing; retain both for 3 years. Actual act requirements and evidence to be verified before closing.
Use actual Russian working-day calendar; deadlines not postponed by internal queue or founder absence. Do not claim a request completed just because access revoked.

## 7. Engineering acceptance and exact evidence
Architecture run 49569785351 job 152631882667, frozen candidate: 3 admission, 4 own-data privacy, 2 inventory, 5 minimization tests individually PASS (14/14 subset of 285). No new CI execution. Existing privacy_stage tool rejects all non-synthetic modes; privacy_minimize explicitly rejects real identities and shared records. It cannot be used for real deletion by removing safety guards.
Target synthetic acceptance: two users with distinct private and shared records; cross-account export refused; own-data correction and scoped restriction; authorized case-specific production-capable deletion design rehearsed on separate disposable clone, preserve other participants and legally retained evidence, remove derived visibility and reconcile restored backups; evidence act/event log, deadlines, lost-login contact, incident escalation and alternate operator. Shared records need a policy for justified retention/anonymization, not blanket cascade. No direct improvised SQL. If required actions cannot be performed safely using approved procedure, implement minimal reviewed offline P0 operation; no new user-facing module. Do not enable actual real-data operations until all grounds and controls approved.
Activation gate remains HOLD: operator/age/special category/notification/location/retention decisions unresolved, production erasure procedure not tested, target report missing.

## Sources
- 152-FZ Art. 6: https://www.consultant.ru/document/Cons_doc_LAW_61801/315f051396c88f1e4f827ba3f2ae313d999a1873/
- Art. 9: https://www.consultant.ru/document/Cons_doc_LAW_61801/6c94959bc017ac80140621762d2ac59f6006b08c/
- Art. 10: https://www.consultant.ru/document/Cons_doc_LAW_61801/26edb2934b899bf9c74c3a8f7e574651c6565e6d/
- Art. 12: https://www.consultant.ru/document/Cons_doc_LAW_61801/e4ebbe1780de623c7cf32a59ca82a7bb523a25dd/
- Art. 18: https://www.consultant.ru/document/Cons_doc_LAW_61801/cbf4e15b7c330f9372e876cdf2bc928bad7950ef/
- Art. 18.1: https://www.consultant.ru/document/Cons_doc_LAW_61801/eeeebe22bf738fd65bb66b95cc278911ae2525ee/
- Art. 20: https://www.consultant.ru/document/Cons_doc_LAW_61801/7aeb0acd5aa76dbc888a07e52ca06a92568c6e96/
- Art. 21: https://www.consultant.ru/document/Cons_doc_LAW_61801/d3fe43a7c415353b17faab255bc0de92bea127da/
- Art. 22: https://www.consultant.ru/document/Cons_doc_LAW_61801/d996966e22e1320c9de1ab82d9f6be12c3d9d765/
- Order 179: https://www.consultant.ru/document/cons_doc_LAW_432556/3657b3fd3f89dca114998f234f7386732da06548/
- CI evidence: https://github.com/Dannymor94/amhh/actions/runs/49569785351/job/152631882667
