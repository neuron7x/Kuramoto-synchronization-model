# Remediation Ledger (generated)

SSOT. Items 142, closed 5. Generated 2026-07-19.

## Gate G1 — 22 items (5 closed)
| ID | Sev | Stream | Status | Title |
|---|---|---|---|---|
| GOV-001 | crit | GOV | closed | Заморозити feature-розробку та зафіксувати remediation b |
| GOV-002 | crit | GOV | open | Призначити єдиного технічного власника remediation та не |
| GOV-003 | crit | GOV | closed | Створити єдиний machine-readable risk/debt register |
| GOV-004 | crit | GOV | open | Встановити fail-closed waiver/exception protocol |
| GOV-005 | crit | GOV | open | Визначити формальну онтологію станів проєкту та claims |
| GOV-006 | high | GOV | open | Впровадити change-control через ADR та quality-attribute |
| GOV-007 | crit | GOV | open | Встановити stop-the-line правила |
| GOV-008 | high | GOV | open | Забезпечити повну traceability task→commit→test→artifact |
| REL-001 | crit | REL | closed | Перегенерувати кореневий MANIFEST.sha256 і закрити 192 m |
| REL-002 | crit | REL | closed | Розвести семантику root MANIFEST і JSON artifact manifes |
| REL-003 | crit | REL | closed | Синхронізувати INVENTORY.json і додати два відсутні CI-ф |
| REL-004 | crit | REL | open | Перегенерувати physics law-witness index |
| REL-005 | crit | REL | open | Створити canonical immutable release ref |
| REL-006 | crit | REL | open | Нормалізувати Git bundle refs і clean-clone поведінку |
| REL-007 | high | REL | open | Усунути Unicode filename portability defect |
| REL-008 | crit | REL | open | Встановити єдиний version SSOT |
| REL-009 | crit | REL | open | Виправити release narrative та CFF overclaims |
| REL-010 | high | REL | open | Створити deterministic source-release archive |
| REL-011 | crit | REL | open | Створити єдиний release evidence bundle |
| REL-012 | high | REL | open | Підписати release artifacts та attestations |
| REL-013 | high | REL | open | Заборонити stale generated artifacts |
| REL-014 | crit | REL | open | Випустити formal release verdict |

## Gate G2 — 46 items (0 closed)
| ID | Sev | Stream | Status | Title |
|---|---|---|---|---|
| ENV-001 | crit | ENV | open | Побудувати canonical Python 3.12 environment |
| ENV-002 | crit | ENV | open | Перевірити canonical Python 3.11 matrix |
| ENV-003 | crit | ENV | open | Усунути dependency drift та згенерувати hash-locked mani |
| ENV-004 | high | ENV | open | Розділити dependency profiles |
| ENV-005 | crit | ENV | open | Створити hermetic CPU container |
| ENV-006 | medi | ENV | open | Створити окремий GPU profile без змішування з CPU eviden |
| ENV-007 | high | ENV | open | Забезпечити offline/air-gapped installation test |
| ENV-008 | high | ENV | open | Забезпечити reproducible wheel and sdist builds |
| ENV-009 | crit | ENV | open | Створити fail-closed environment preflight |
| ENV-010 | high | ENV | open | Прибрати implicit developer-environment behavior |
| ENV-011 | high | ENV | open | Зробити Makefile/CLI golden paths фактичними |
| ENV-012 | high | ENV | open | Зафіксувати deterministic execution policy |
| SEC-001 | crit | SEC | open | Pin mutable GitHub Actions to full commit SHA |
| SEC-002 | crit | SEC | open | Pin pip-audit installation and toolchain |
| SEC-003 | crit | SEC | open | Виконати fresh independent vulnerability scan |
| SEC-004 | high | SEC | open | Побудувати OSPS Baseline 2026.02.19 conformance matrix |
| SEC-005 | high | SEC | open | Map NIST SSDF 1.1 + SP 800-218A controls |
| SEC-006 | crit | SEC | open | Провести secret and sensitive-data boundary audit |
| SEC-007 | high | SEC | open | Валідувати SBOM completeness and freshness |
| SEC-008 | high | SEC | open | Впровадити SLSA 1.2 provenance |
| SEC-009 | crit | SEC | open | Створити repository threat model |
| SEC-010 | high | SEC | open | Провести attack-surface review API/CLI/filesystem |
| SEC-011 | crit | SEC | open | Захистити CI permissions and untrusted PR boundaries |
| SEC-012 | high | SEC | open | Впровадити dependency vulnerability SLA and VEX |
| SEC-013 | high | SEC | open | Захарднити container/runtime |
| SEC-014 | high | SEC | open | Впровадити coordinated vulnerability disclosure та incid |
| SEC-015 | high | SEC | open | Провести license/IP compliance audit |
| SEC-016 | medi | SEC | open | Створити security regression corpus |
| TST-001 | crit | TST | open | Виконати повний canonical test suite без shim |
| TST-002 | crit | TST | open | Повторити full suite на Python 3.11 |
| TST-003 | crit | TST | open | Створити fresh authoritative coverage receipt |
| TST-004 | crit | TST | open | Узгодити 98% aspirational threshold із 90% release floor |
| TST-005 | crit | TST | open | Закрити release coverage gap 85.03%→мінімум 90% |
| TST-006 | medi | TST | open | Створити поетапний план до 98% без metric gaming |
| TST-007 | crit | TST | open | Класифікувати 211 skip/xfail markers у 113 files |
| TST-008 | high | TST | open | Усунути dependency-induced skips |
| TST-009 | high | TST | open | Аудит 494 тестів без локально видимого oracle |
| TST-010 | crit | TST | open | Запустити mutation testing на critical surfaces |
| TST-011 | high | TST | open | Впровадити flaky-test detection без приховування reruns |
| TST-012 | high | TST | open | Розширити property-based і metamorphic tests |
| TST-013 | crit | TST | open | Впровадити time-series leakage and split audit |
| TST-014 | high | TST | open | Забезпечити deterministic replay across processes |
| TST-015 | high | TST | open | Створити fault-injection/negative-path suite |
| TST-016 | medi | TST | open | Встановити performance regression budgets |
| TST-017 | crit | TST | open | Побудувати end-to-end release rehearsal |
| TST-018 | high | TST | open | Відокремити benchmark contamination та test-selection ri |

## Gate G3 — 36 items (0 closed)
| ID | Sev | Stream | Status | Title |
|---|---|---|---|---|
| ARC-001 | crit | ARC | open | Виправити два поточні code-hygiene FAIL |
| ARC-002 | high | ARC | open | Розділити application/api/service.py::create_app |
| ARC-003 | high | ARC | open | Погасити god-function debt 159→0 |
| ARC-004 | high | ARC | open | Погасити god-class debt 30→0 |
| ARC-005 | high | ARC | open | Погасити complexity debt 125 baseline та 524 functions ≥ |
| ARC-006 | high | ARC | open | Погасити god-file debt 26 та 42 functions ≥200 LOC |
| ARC-007 | high | ARC | open | Усунути broad-except debt 129 files |
| ARC-008 | high | ARC | open | Усунути ambient nondeterminism debt 174 files |
| ARC-009 | medi | ARC | open | Усунути runtime print debt 11 files |
| ARC-010 | high | ARC | open | Визначити canonical bounded-context architecture |
| ARC-011 | high | ARC | open | Видалити 19 first-party src.* imports |
| ARC-012 | high | ARC | open | Видалити 55 sys.path/path hacks |
| ARC-013 | high | ARC | open | Консолідувати parallel namespaces і generic top-level pa |
| ARC-014 | high | ARC | open | Впровадити typed contracts і strict typing на critical b |
| ARC-015 | crit | ARC | open | Формалізувати temporal semantics |
| ARC-016 | crit | ARC | open | Довести idempotency та conservation OMS |
| ARC-017 | crit | ARC | open | Посилити numerical stability Lyapunov та інших estimator |
| ARC-018 | medi | ARC | open | Створити deprecation/removal lifecycle |
| DAT-001 | crit | DAT | open | Створити immutable dataset manifests |
| DAT-002 | crit | DAT | open | Розділити raw/validated/derived data і lineage |
| DAT-003 | crit | DAT | open | Формалізувати schemas, units and time semantics |
| DAT-004 | high | DAT | open | Побудувати data quality scorecards без masking |
| DAT-005 | crit | DAT | open | Перевірити survivorship, look-ahead and revision bias |
| DAT-006 | crit | DAT | open | Валідувати split/embargo manifests |
| DAT-007 | high | DAT | open | Виконати independent vendor/data replication |
| DAT-008 | medi | DAT | open | Встановити data retention and archival policy |
| DAT-009 | crit | DAT | open | Заборонити synthetic→empirical label leakage |
| DAT-010 | medi | DAT | open | Забезпечити privacy/sensitive-data review |
| PKG-001 | crit | PKG | open | Зробити wheel self-contained і усунути 70 unpackaged imp |
| PKG-002 | high | PKG | open | Звести distribution до canonical namespace |
| PKG-003 | crit | PKG | open | Перевірити всі console entry points |
| PKG-004 | high | PKG | open | Перевірити package data/schema/templates |
| PKG-005 | high | PKG | open | Забезпечити sdist↔wheel parity |
| PKG-006 | high | PKG | open | Визначити public API і semantic compatibility |
| PKG-007 | medi | PKG | open | Мінімізувати installation footprint |
| PKG-008 | high | PKG | open | Публікаційний dry-run без фактичного release |

## Gate G4 — 38 items (0 closed)
| ID | Sev | Stream | Status | Title |
|---|---|---|---|---|
| DOC-001 | crit | DOC | open | Виправити 163 unresolved/outside-root Markdown links |
| DOC-002 | high | DOC | open | Створити generated documentation index |
| DOC-003 | crit | DOC | open | Маркувати current/historical/aspirational state |
| DOC-004 | high | DOC | open | Створити один canonical system architecture document |
| DOC-005 | crit | DOC | open | Переписати installation/reproduction guide як tested pro |
| DOC-006 | high | DOC | open | Консолідувати release/process/runbook truth |
| DOC-007 | high | DOC | open | Створити data dictionary and provenance documentation |
| DOC-008 | crit | DOC | open | Створити research methods report separate from product n |
| DOC-009 | high | DOC | open | Створити external reviewer packet |
| DOC-010 | high | DOC | open | Встановити documentation ownership/freshness gates |
| OPS-001 | crit | OPS | open | Зберегти production/live-capital freeze |
| OPS-002 | high | OPS | open | Визначити SLO/SLI та observability contract |
| OPS-003 | crit | OPS | open | Валідувати rollback/kill-switch/recovery |
| OPS-004 | high | OPS | open | Створити incident taxonomy and postmortem gate |
| OPS-005 | medi | OPS | open | Провести capacity/resource-bounded validation |
| OPS-006 | high | OPS | open | Перевірити observability and audit-log integrity |
| OPS-007 | high | OPS | open | Виконати deployment rehearsal у sandbox |
| OPS-008 | high | OPS | open | Створити final operational readiness review |
| RES-001 | crit | RES | open | Обрати один flagship research question |
| RES-002 | crit | RES | open | Пререгистрация protocol and analysis plan |
| RES-003 | crit | RES | open | Формалізувати operational definitions фізичних термінів |
| RES-004 | high | RES | open | Виконати dimensional/units audit |
| RES-005 | crit | RES | open | Обґрунтувати або прибрати physics score target 88–92 |
| RES-006 | crit | RES | open | Зафіксувати canonical data population and sampling frame |
| RES-007 | crit | RES | open | Контролювати multiple testing, researcher degrees of fre |
| RES-008 | crit | RES | open | Побудувати strong baseline hierarchy |
| RES-009 | high | RES | open | Виконати ablation and mechanism isolation |
| RES-010 | crit | RES | open | Виконати power, effect-size and uncertainty analysis |
| RES-011 | crit | RES | open | Валідувати transaction cost/slippage/market impact model |
| RES-012 | high | RES | open | Провести regime/robustness/stress validation |
| RES-013 | high | RES | open | Перевірити calibration and abstention/refusal behavior |
| RES-014 | crit | RES | open | Зберегти negative evidence і tombstones |
| RES-015 | crit | RES | open | Виконати independent code reproduction |
| RES-016 | high | RES | open | Виконати другу незалежну reproduction environment |
| RES-017 | medi | RES | open | Виконати independent reimplementation/replication |
| RES-018 | high | RES | open | Провести blinded external methodological review |
| RES-019 | medi | RES | open | Створити publication-grade artifact and DOI |
| RES-020 | crit | RES | open | Встановити promotion criteria для scientific claims |
