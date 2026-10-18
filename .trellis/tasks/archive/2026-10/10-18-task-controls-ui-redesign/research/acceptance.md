# Acceptance record

| Criterion | Evidence | State |
| --- | --- | --- |
| AC1: in-task mode switching and retained approval | Settings/store/API/runtime tests; independent real HTTP and browser flow | Passed |
| AC2: multiple auto review stages and repeat/restore semantics | Settings regressions, exact-result workflow suite, two-gate real HTTP/browser flow | Passed |
| AC3: all budgets editable and durable | Real UI creation/save/reload; model/CPU allocation regression; real HTTP snapshot checks | Passed |
| AC4: constraints and no implicit continuation | Strict DTO/API tests; live decrease/conflict/reservation tests; HTTP rejection checks | Passed |
| AC5: substantial UI restructure and copy removal | New task list/dialog/seven tabs, inspected screenshots and browser string assertions | Passed |
| AC6: stable desktop/mobile layout | 21 tab/viewport combinations, zero horizontal overflow, desktop document/footer exactly at viewport height | Passed |
| AC7: existing controls/results compatibility | Both-origin browser approval retry/late snapshot/PDF/history/download tests; actual legacy page read | Passed |
| AC8: full checks and real integration | Full suite 418 passed / 20 opt-in Docker skipped; Ruff, typecheck/build and browser suites passed; independent HTTP/UI integration passed | Passed |

The controlled engine tests establish application behavior, not scientific result
quality. No new model-backed study or Docker scientific experiment is required by
this task. The existing failed study and historical records remain preserved.

Final check additionally fixed and covered delayed-save cleanup after navigation,
including preserving newer input under the same stored draft key. Safe rollout
completed with backup, zero active tasks, all five task states preserved, and
successful public-domain desktop/mobile browser checks. Task is ready for commit
and archive.
