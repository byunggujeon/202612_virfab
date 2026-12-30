# Virtual Fab 명령 사전

<a id="rms"></a>
## 2026-12-30 · 공통 자산 7개와 Run 명령 1개 추가

개발자 전용이다. 기존 64개를 포함해 72개 op다. `CREATE_RUN`의 ADMIN은 `args={"mode":"DYNAMIC","master_rev":"현재 Master 해시","seed":101,"response":"PARAMETRIC@1","scope":"SHARED"}`로 생성한다. scope 기본값은 SHARED다. settings는 함께 줄 수 없다. 기존 Run에 모델을 갈아 끼우는 명령은 없다.

`POST /api/recipe-commands`의 필수 키는 id, op, target, expected_rev, reason, args다. epoch는 보내지 않는다. id 및 target은 문자·숫자·밑줄로 시작하는 1~96자이며 이후 점, @, 하이픈도 허용한다. 신규 초안은 72자 이내이며 @와 P-, S-, X- 접두어를 제외한다. name은 80자 이내다. scope를 생략하면 계정의 고정 영역 또는 SHARED가 적용된다.

| op | 역할 | target / expected_rev | args |
|---|---|---|---|
| CREATE_RECIPE_DRAFT | ENGR | 새 초안 ID / 0 | base, overrides, run?, step?, name?, revise?, scope?, 호환성 필드 |
| UPDATE_RECIPE_DRAFT | 작성 ENGR | 초안 / rev | overrides?, name?, scope? |
| VALIDATE_RECIPE_DRAFT | 작성 ENGR | 초안 / rev | scope? |
| SUBMIT_RECIPE_REVIEW | 작성 ENGR | VALIDATED 초안 / rev | content_hash, scope? |
| RELEASE_RECIPE | 자동 정책은 작성 ENGR, 검토 정책은 다른 EQ | VALIDATED 또는 IN_REVIEW 초안 / rev | content_hash, scope? |
| RETIRE_RECIPE | 작성 ENGR 또는 EQ | 등록 개정 ID / rev | scope? |
| DELETE_RECIPE | 초안은 작성 ENGR, 등록·중지 개정은 작성 ENGR 또는 EQ | 대상 초안 또는 개정 ID / rev | scope? |
| ENABLE_RECIPE | ENGR | Run ID / catalog_rev | recipe |

마지막 ENABLE_RECIPE만 `POST /api/runs/{run}/commands`로 보낸다. 성공 시 일반 명령의 new_rev는 활성화 목록의 개정이다. 공통 명령의 응답은 `recipe`에 변경 후 문서, `new_rev`에 그 rev, `library_rev`에 등록·중지·등록본 삭제 순번을 준다. 등록에 쓰는 hash는 검증된 초안의 것이며, 발급된 개정의 content_hash, 실험 승인 hash, condition_hash와 다르다.

`DELETE_RECIPE`는 DRAFT, VALIDATED, IN_REVIEW, RELEASED, RETIRED 중 사용자 작성 항목만 DELETED로 전환한다. `rev`를 1 올리고 `deleted_by`와 `deleted_at`, 사건의 사유를 기록한다. DELETED는 기본 조회에서 제외하며 기존 binding의 snapshot과 EPS는 변경하지 않는다. 기존 개정의 ID를 재사용하지 않는다.

동일 영역·actor·요청 ID의 같은 본문은 저장된 응답을 반환한다. 다른 본문은 409 KEY_CONFLICT다. 경합 시 409 STALE, DRAFT_CHANGED, SCHEMA_CHANGED, DUPLICATE_CONDITION, EXISTS, RECIPE_NOT_RELEASED, RECIPE_NOT_ENABLED, RECIPE_RETIRED를 구분한다. 중복이면 existing을 다시 조회하고 새 요청으로 활성화한다. 호환성이나 설정 검증 실패는 일반적으로 422이며 파라미터별 오류에는 parameter가 들어간다. 잘못된 JSON이나 형식은 400, 권한은 403, 없는 대상은 404다.

[등록부터 재사용까지의 JSON과 상태 전이](RESEARCH_API.md) · [실행 예제](../tools/research_client.py) · [실제 명령 기록](../results/tests/rms_requests.json)

## 종전 공통 명령과 Run 업무

[HTTP API 명세](API.md) · [4장 실험 예제](API.md#demo) · [개정 규칙](API.md#write) · [오류 대응](API.md#errors)

기준 빌드 `6806ff0a9564ec5f`의 64개 op를 업무별로 정리했다. CREATE_RUN은 `POST /api/runs`, 다른 명령은 `POST /api/runs/{run}/commands`로 보낸다. `target`은 각각의 업무 ID, `id`는 재전송용 요청 ID다. `args`가 비어도 본문에서 키를 생략할 수 없다.

각 JSON은 분리된 테스트 Run에서 **실제로 성공한 단일 명령**이다. 별도의 연속 실행 스크립트는 [본문 2절](API.md#demo)에 있다. 현재 Run 기준으로 ID, UID, Slot, rev, epoch, 시각, 해시와 승인 근거를 갱신한다. 예제의 해시·개정 번호를 기본값으로 저장하지 않는다. `reason`은 실제 작업 사유로 바꾼다. 특히 CLOSE, SCRAP과 전체 장비 설정은 목적과 대상이 맞는지 먼저 확인한다.

각 역할의 `/`는 해당 역할 중 하나를 뜻한다. SYSTEM은 서버 내부 역할이다. `?`는 선택 필드, `{}`는 빈 객체다. 인자 키 목록은 형식 검증 수준의 합집합이며, 예를 들어 일반 승인에는 개정안 전용 valid_until을 추가할 수 없다. 중첩된 선택값과 상태 제약은 항목별 설명을 우선한다.

<a id="directory"></a>

## 명령 바로 찾기

**운전·시계·복구**

| op | 작업 | 역할 | target |
| --- | --- | --- | --- |
| [CREATE_RUN](#op-create-run) | Run 생성 | ADMIN | 신규 Run ID |
| [PLAY](#op-play) | 자동 진행 | OP | Run ID |
| [PAUSE](#op-pause) | 일시 정지 | OP | Run ID |
| [RATE](#op-rate) | 배속 변경 | OP | Run ID |
| [STEP](#op-step) | 다음 사건 진행 | OP | Run ID |
| [ADVANCE](#op-advance) | 지정 시각까지 진행 | OP | Run ID |
| [CLOSE](#op-close) | Run 종료 | OP | Run ID |
| [CHECKPOINT](#op-checkpoint) | 복구 지점 저장 | ADMIN | Run ID |
| [FORK](#op-fork) | 분기 생성 | ADMIN | Run ID |

**Lot·입고·자동 투입**

| op | 작업 | 역할 | target |
| --- | --- | --- | --- |
| [CREATE_LOT](#op-create-lot) | Lot 입고 | ENGR/OP | Lot ID |
| [IMPORT_STATE](#op-import-state) | 선행 물성 주입 | ENGR | Lot ID |
| [RELEASE_LOT](#op-release-lot) | 투입 지시 | OP | Lot ID |
| [PRIORITY](#op-priority) | 긴급도와 납기 | OP | Lot ID |
| [SET_INTAKE](#op-set-intake) | 재공 상한과 정기 생성 | OP | Run ID |
| [BOOK_INTAKE](#op-book-intake) | 기존 Lot 예약 | OP | Run ID |
| [CONTROL_INTAKE](#op-control-intake) | 예약 제어 | OP | Run ID |
| [HOLD](#op-hold) | 보류 요청 | OP/QA | Lot ID |
| [RELEASE](#op-release) | 보류 해제 | QA | Hold ID |
| [FAB_OUT](#op-fab-out) | 수동 출고 승인 | OP/SYSTEM | Lot ID |
| [RECEIVE](#op-receive) | 수동 인수 스캔 | OP/SYSTEM | Lot ID |

**Lot 실험·공통 Plan·발행**

| op | 작업 | 역할 | target |
| --- | --- | --- | --- |
| [APPLY_LOT](#op-apply-lot) | Lot 실험 신청 | ENGR | 실험 ID |
| [CREATE_EXP](#op-create-exp) | 공통 Plan 초안 생성 | ENGR | 실험 ID |
| [EDIT_PLAN](#op-edit-plan) | 공통 조건 편집 | ENGR | 실험 ID |
| [EDIT_SPLIT](#op-edit-split) | 대상과 그룹 편집 | ENGR | 실험 ID |
| [SUBMIT](#op-submit) | 공통 Plan 제출 | ENGR | 실험 ID |
| [RESERVE](#op-reserve) | 수동 예약 | ENGR | 실험 ID |
| [ALLOCATE](#op-allocate) | 수동 배정 | ENGR | 실험 ID |
| [AUTO_ALLOCATE](#op-auto-allocate) | 자동 배정 재개 | ENGR | 실험 ID |
| [RETURN](#op-return) | 반려 | ENGR | 실험 ID |
| [REOPEN](#op-reopen) | 공통 초안 재개 | ENGR | 실험 ID |
| [APPROVE](#op-approve) | 내용 승인 | ENGR | 실험 ID |
| [CO_APPROVE](#op-co-approve) | 공동 소유자 서명 | ENGR | 실험 ID |
| [ISSUE](#op-issue) | EPS 발행 | ECO | 실험 ID |
| [REVISE](#op-revise) | 발행 조건 개정 | ENGR | 실험 ID |
| [CANCEL](#op-cancel) | 신청 또는 변경안 취소 | ENGR | 실험 ID |
| [REQUEST_CANCEL](#op-request-cancel) | 부분 철회 요청 | ENGR | 실험 ID |
| [CONFIRM_CANCEL](#op-confirm-cancel) | 철회 확정 | ECO | 실험 ID |

**반송·재편·처분**

| op | 작업 | 역할 | target |
| --- | --- | --- | --- |
| [MOVE](#op-move) | FOUP 보관 | OP | FOUP ID |
| [CANCEL_MOVE](#op-cancel-move) | 반송 취소 | OP | Move ID |
| [SPLIT](#op-split) | Lot 분할 | OP | 원본 Lot ID |
| [MERGE](#op-merge) | Lot 병합 | OP | 첫 원본 Lot ID |
| [SCAN_SORT](#op-scan-sort) | 재편 확인 | OP | 재편 ID |
| [CANCEL_SORT](#op-cancel-sort) | 재편 취소 | OP | 재편 ID |
| [RESUME_LOT](#op-resume-lot) | 재개 | OP | Lot ID |
| [REQUEST_DISPOSITION](#op-request-disposition) | 처분안 생성 | ENGR/OP | Wafer UID |
| [APPROVE_DISPOSITION](#op-approve-disposition) | 처분 검토 | QA | 처분안 ID |
| [REWORK](#op-rework) | PR 재작업 | OP | Wafer UID |
| [SCRAP](#op-scrap) | Wafer 폐기 | OP | Wafer UID |

**장비·정비·이상**

| op | 작업 | 역할 | target |
| --- | --- | --- | --- |
| [SET_PM](#op-set-pm) | 정비 예약 | EQ | 장비 ID |
| [SET_AUTO_PM](#op-set-auto-pm) | 자동 정비 기준 | EQ | 장비 ID |
| [SET_TOOL_MODEL](#op-set-tool-model) | 장비 모델 교체 | EQ | 장비 ID |
| [SET_DUMMY](#op-set-dummy) | 더미 Wafer 관리 | EQ | 장비 ID |
| [FAIL](#op-fail) | 고장 등록 | EQ/SYSTEM | 장비 또는 차량 ID |
| [REPAIR](#op-repair) | 수리 기록 | EQ | 장비 또는 차량 ID |
| [QUALIFY](#op-qualify) | 자격 확인 | EQ | 장비 또는 차량 ID |
| [REVIEW_REWASH](#op-review-rewash) | 재세정 하한 검토 | QA | Lot ID |
| [APPROVE_REWASH](#op-approve-rewash) | 재세정 승인 | QA | Lot ID |

**측정·분석·마스터**

| op | 작업 | 역할 | target |
| --- | --- | --- | --- |
| [RETRY_INLINE](#op-retry-inline) | Inline 재판독 | ENGR/QA | Lot ID |
| [ACCEPT_INLINE](#op-accept-inline) | Inline 검토 완료 | QA | Lot ID |
| [REQUEST_REMEASURE](#op-request-remeasure) | M15 P2 재측정 | ENGR/QA | P2 obs_id |
| [CORRECT](#op-correct) | P2 정정 | QA | P2 obs_id |
| [SAVE_ANALYSIS](#op-save-analysis) | 분석 버전 저장 | ENGR/QA | 분석 ID |
| [EDIT_MASTER](#op-edit-master) | 기준 개정 작성 | ADMIN/EQ | 신규 개정 ID |
| [PUBLISH_MASTER](#op-publish-master) | 기준 개정 발행 | ADMIN | 개정 ID |

ZIP 원형의 ACCOUNT, BACKUP, RESTORE, EXPORT, START, FINISH는 일반 명령 진입점의 지원 목록에 없다. 계정과 백업·복원은 CLI, 내보내기는 [별도 경로](API.md#files), 공정 시작·종료는 시뮬레이터가 담당한다.

<a id="group1"></a>

## 1. 운전·시계·복구

[시계와 개정](API.md#write) · 허용 rate는 정수 0, 1, 10, 60, 100, 600, 1000, 3600, 7200, 10000이다. RATE는 0을 포함한 허용 목록만 받는다. 여섯 시계 명령은 epoch를 포함하고 다른 명령은 제외한다.

CREATE_RUN에서 기본 공정은 response와 settings를 모두 생략한다. 연계 모델은 response를 `LINKED@1` 또는 `LINKED@2`로 지정하고 settings 객체에 아래 중 필요한 값만 준다. 각 행 첫 값이 기본값이다. 다른 키나 미등록 값은 INVALID_MASTER다.

| settings 키 | 허용값 |
| --- | --- |
| focus_um | 0, -1, -0.5, 0.5, 1 |
| energy_pct | 100, 95, 98, 102, 105 |
| oxidation_C | 900, 890, 895, 905, 910 |
| oxidation_s | 1800, 1740, 1770, 1830, 1860 |
| pressure_pct | 100, 96, 98, 102, 104 |

<a id="op-create-run"></a>

### CREATE_RUN · Run 생성

**ADMIN** · target은 신규 Run ID · [목록](#directory)

master_rev는 발행 버전, mode는 DYNAMIC, seed는 0 이상 정수다. policy는 CONSTRAINT(기본), FIFO, EDD, SPT다. response와 settings의 조합은 위 모델 표를 따른다.

**args 필수** `master_rev, mode, seed` · **선택** `response, settings, policy`

입력 타입 · `master_rev` string · `mode` string · `seed` integer · `response` string · `settings` object · `policy` string

```json
{
  "id": "650d0fd6-6293-4bff-95eb-851ac632ae2d",
  "op": "CREATE_RUN",
  "target": "FAB",
  "args": {
    "master_rev": "c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed",
    "mode": "DYNAMIC",
    "seed": 101
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"650d0fd6-6293-4bff-95eb-851ac632ae2d","applied_ms":0,"new_rev":1,"affected_ids":["FAB"],"epoch":0,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-play"></a>

### PLAY · 자동 진행

**OP** · target은 Run ID · [목록](#directory)

PAUSED에서만 시작한다. rate는 아래 배속 중 하나이며 until은 생략·null 또는 현재보다 큰 절대 ms다. 0배속은 가능한 사건을 순서대로 빠르게 수행한다.

**args 필수** `rate` · **선택** `until`

입력 타입 · `rate` integer · `until` integer/null

```json
{
  "id": "fc63e993-0aa5-49cf-8dc2-5a8fd5fbe98c",
  "op": "PLAY",
  "target": "FAB",
  "args": {
    "rate": 1
  },
  "reason": "integration",
  "epoch": 2,
  "expected_rev": 16
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"fc63e993-0aa5-49cf-8dc2-5a8fd5fbe98c","applied_ms":1,"new_rev":17,"affected_ids":["FAB"],"epoch":3,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-pause"></a>

### PAUSE · 일시 정지

**OP** · target은 Run ID · [목록](#directory)

AUTO일 때만 가능하다. 자동 종료 직후면 epoch가 바뀔 수 있으므로 재조회한다. 성공 시 목표 시각을 지우고 USER로 정지한다.

**args 필수** 없음 · **선택** 없음

```json
{
  "id": "3bbe6afe-2242-4421-a2cf-516c5df30172",
  "op": "PAUSE",
  "target": "FAB",
  "args": {},
  "reason": "integration",
  "epoch": 2,
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"3bbe6afe-2242-4421-a2cf-516c5df30172","applied_ms":2094,"new_rev":4,"affected_ids":["FAB"],"epoch":3,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-rate"></a>

### RATE · 배속 변경

**OP** · target은 Run ID · [목록](#directory)

PLAY와 같은 배속 목록을 쓴다. PAUSED 상태에서는 배속만 바뀐다. 자동 진행 중 요청 처리 직전에 자동 정지될 수 있다.

**args 필수** `rate` · **선택** 없음

입력 타입 · `rate` integer

```json
{
  "id": "517ce859-9165-4b4b-b8f5-91dbc3730da1",
  "op": "RATE",
  "target": "FAB",
  "args": {
    "rate": 60
  },
  "reason": "integration",
  "epoch": 1,
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"517ce859-9165-4b4b-b8f5-91dbc3730da1","applied_ms":21,"new_rev":3,"affected_ids":["FAB"],"epoch":2,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-step"></a>

### STEP · 다음 사건 진행

**OP** · target은 Run ID · [목록](#directory)

PAUSED에서 다음 가상 시점으로 간다. 대기 사건이 없으면 NO_NEXT와 flow를 확인한다.

**args 필수** 없음 · **선택** 없음

```json
{
  "id": "fb728fab-9878-414e-a914-79fbc5901333",
  "op": "STEP",
  "target": "Rebuilt",
  "args": {},
  "reason": "integration",
  "epoch": 0,
  "expected_rev": 4
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"fb728fab-9878-414e-a914-79fbc5901333","applied_ms":1,"new_rev":6,"affected_ids":["Rebuilt"],"epoch":1,"event_refs":[1],"master_rev":"d5d54298c79e8ae1578b70e693b3cad6c5a41604098f8c4e288adfee72729d58"}
```

<a id="op-advance"></a>

### ADVANCE · 지정 시각까지 진행

**OP** · target은 Run ID · [목록](#directory)

PAUSED에서 until은 현재 이상인 절대 ms다. 누적할 시간으로 보내지 않는다. 큰 작업은 완료 응답까지 기다린다.

**args 필수** `until` · **선택** 없음

입력 타입 · `until` integer

```json
{
  "id": "855de568-e0f2-443a-b3e0-da64544a0c44",
  "op": "ADVANCE",
  "target": "FAB",
  "args": {
    "until": 1
  },
  "reason": "integration",
  "epoch": 0,
  "expected_rev": 4
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"855de568-e0f2-443a-b3e0-da64544a0c44","applied_ms":1,"new_rev":6,"affected_ids":["FAB"],"epoch":1,"event_refs":[1,2,3],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-close"></a>

### CLOSE · Run 종료

**OP** · target은 Run ID · [목록](#directory)

PAUSED, 빈 사건 큐, 활성 정기 계획 없음, 모든 Lot DONE, 실험은 ISSUED·CANCELLED·REFERENCED이며 변경 검토가 없어야 한다. OPEN_WORK이면 남은 업무를 조회한다.

**args 필수** 없음 · **선택** 없음

```json
{
  "id": "be92af5e-c600-4d9c-aa11-db31001953cb",
  "op": "CLOSE",
  "target": "FAB",
  "args": {},
  "reason": "integration",
  "epoch": 3,
  "expected_rev": 4
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"be92af5e-c600-4d9c-aa11-db31001953cb","applied_ms":2094,"new_rev":5,"affected_ids":["FAB"],"epoch":4,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-checkpoint"></a>

### CHECKPOINT · 복구 지점 저장

**ADMIN** · target은 Run ID · [목록](#directory)

PAUSED에서 새 checkpoint_id를 지정한다. 같은 Run에서 중복은 EXISTS다. 성공하면 원본 Run.rev가 증가한다.

**args 필수** `checkpoint_id` · **선택** 없음

입력 타입 · `checkpoint_id` string

```json
{
  "id": "f73f61c7-1ec9-4a9c-9c71-7d52cdf4f439",
  "op": "CHECKPOINT",
  "target": "FAB",
  "args": {
    "checkpoint_id": "Empty"
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"f73f61c7-1ec9-4a9c-9c71-7d52cdf4f439","applied_ms":0,"new_rev":2,"affected_ids":["FAB"],"epoch":0,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="op-fork"></a>

### FORK · 분기 생성

**ADMIN** · target은 Run ID · [목록](#directory)

원본 PAUSED, 기존 checkpoint_id와 미사용 new_id가 필요하다. child의 epoch=0, rev=1이다. 응답 new_rev는 원본 기준이며 affected_ids에 자식 ID가 추가된다.

**args 필수** `checkpoint_id, new_id` · **선택** 없음

입력 타입 · `checkpoint_id` string · `new_id` string

```json
{
  "id": "17dc4a23-a7d3-4a59-b719-0d2f49aeecef",
  "op": "FORK",
  "target": "FAB",
  "args": {
    "checkpoint_id": "Issued",
    "new_id": "Copy"
  },
  "reason": "integration",
  "expected_rev": 68
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"17dc4a23-a7d3-4a59-b719-0d2f49aeecef","applied_ms":400000000,"new_rev":69,"affected_ids":["FAB","Copy"],"epoch":1,"event_refs":[],"master_rev":"c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"}
```

<a id="group2"></a>

## 2. Lot·입고·자동 투입

[자동 투입과 운영](API.md#ops) · [인계 사례](../tests/test_handoff.py)

- FULL 일반 Lot의 sort_stops는 M01.02, M07.05, M15.09, M16.03, M19.02 중 선택한다. auto_split=true는 21장 초과 FULL 일반 Lot에서만 가능하며 sort_stops와 함께 쓸 수 없다. Lot 실험이 연결된 경우 두 기능을 사용할 수 없다.
- 신규 Run의 SIM_INPUT은 model_rev=F08-UID@2, units=F08이다. 기존 Run에서는 저장된 model과 같은 model_rev를 쓴다. M15 P2는 F07-UID@1, F07, prior=FW-01 또는 FW-02이며 fail_uid는 대상 UID 중 하나다. LOT_OUTPUT은 선행 구간의 실제 출력과 후속 구간의 연속성을 확인한다.

<a id="op-create-lot"></a>

### CREATE_LOT · Lot 입고

**ENGR/OP** · target은 Lot ID · [목록](#directory)

product는 NMOS_01이다. qty 1~25와 slot_map의 UID 수가 같아야 한다. Slot은 중복 없는 1~25 정수다. carrier와 UID는 미사용이어야 한다. grade 기본은 STANDARD다.

**args 필수** `product, qty, plan_rev, carrier, slot_map` · **선택** `grade`

입력 타입 · `product` string · `qty` integer · `plan_rev` string · `carrier` string · `slot_map` object · `grade` string

```json
{
  "id": "b5f88526-da8a-4d5b-9339-70417ae959cb",
  "op": "CREATE_LOT",
  "target": "A",
  "args": {
    "product": "NMOS_01",
    "qty": 1,
    "carrier": "F-A",
    "slot_map": {
      "A-W01": 1
    },
    "plan_rev": "M23"
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"b5f88526-da8a-4d5b-9339-70417ae959cb","applied_ms":0,"new_rev":1,"affected_ids":["A"],"epoch":0,"event_refs":[]}
```

<a id="op-import-state"></a>

### IMPORT_STATE · 선행 물성 주입

**ENGR** · target은 Lot ID · [목록](#directory)

CREATED의 단축 경로에 적용한다. uid_map은 현재 slot_map과 동일하다. SIM_INPUT은 F08 또는 M15의 F07 입력, LOT_OUTPUT은 source_lot과 최신 source_rev를 요구한다. 외부 Snapshot 파일은 받지 않는다.

**args 필수** `source, model_rev, uid_map, units` · **선택** `prior, fail_uid, source_lot, source_rev`

입력 타입 · `source` string · `model_rev` string · `uid_map` object · `units` string · `prior` string · `fail_uid` string · `source_lot` string · `source_rev` integer

```json
{
  "id": "4695cf6a-12e7-46bc-94e7-407abb18f475",
  "op": "IMPORT_STATE",
  "target": "A",
  "args": {
    "source": "SIM_INPUT",
    "model_rev": "F08-UID@2",
    "uid_map": {
      "A-W01": 1
    },
    "units": "F08"
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"4695cf6a-12e7-46bc-94e7-407abb18f475","applied_ms":0,"new_rev":2,"affected_ids":["A"],"epoch":0,"event_refs":[]}
```

<a id="op-release-lot"></a>

### RELEASE_LOT · 투입 지시

**OP** · target은 Lot ID · [목록](#directory)

plan_rev 일치, ready_ms는 현재 이상이다. 단축은 선행 물성이 필요하고 관련 실험을 먼저 발행해야 한다. handoff 기본 AUTO, MANUAL은 M22.01 포함 경로에만 가능하다. sort_stops와 auto_split은 아래 제약을 따른다.

**args 필수** `plan_rev, ready_ms` · **선택** `handoff, sort_stops, auto_split`

입력 타입 · `plan_rev` string · `ready_ms` integer · `handoff` string · `sort_stops` array · `auto_split` boolean

```json
{
  "id": "ffdc8111-6b5c-4ac8-b14f-73d457dbc5ce",
  "op": "RELEASE_LOT",
  "target": "Source",
  "args": {
    "plan_rev": "Ox",
    "ready_ms": 0
  },
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"ffdc8111-6b5c-4ac8-b14f-73d457dbc5ce","applied_ms":0,"new_rev":3,"affected_ids":["Source"],"epoch":0,"event_refs":[]}
```

<a id="op-priority"></a>

### PRIORITY · 긴급도와 납기

**OP** · target은 Lot ID · [목록](#directory)

priority는 NORMAL 또는 HOT이다. due_ms는 비음수 정수, 생략 시 유지, null이면 해제한다. 완료·잠금 상태를 확인한다.

**args 필수** `priority` · **선택** `due_ms`

입력 타입 · `priority` string · `due_ms` integer/null

```json
{
  "id": "a0923cab-eb02-4062-9f43-b03ce4aba0cc",
  "op": "PRIORITY",
  "target": "L",
  "args": {
    "priority": "HOT",
    "due_ms": 0
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"a0923cab-eb02-4062-9f43-b03ce4aba0cc","applied_ms":0,"new_rev":4,"affected_ids":["L"],"epoch":0,"event_refs":[]}
```

<a id="op-set-intake"></a>

### SET_INTAKE · 재공 상한과 정기 생성

**OP** · target은 Run ID · [목록](#directory)

expected_rev는 intake.rev다. max_wip만 보내거나 plan을 함께 보낸다. at_ms와 delay_ms는 동시 사용 금지다. 단축 경로 계획은 ENGR 권한도 필요하다.

**args 필수** `max_wip` · **선택** `plan, at_ms, delay_ms`

입력 타입 · `max_wip` integer · `plan` object · `at_ms` integer · `delay_ms` integer

```json
{
  "id": "4f9c61a5-0657-4c60-ba1d-1b433851c804",
  "op": "SET_INTAKE",
  "target": "FAB",
  "args": {
    "max_wip": 3,
    "at_ms": 0,
    "plan": {
      "prefix": "AUTO",
      "plan_rev": "FULL",
      "qty": 1,
      "initial": 0,
      "batch": 1,
      "period_ms": 1000,
      "limit": 1,
      "auto_split": false
    }
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"4f9c61a5-0657-4c60-ba1d-1b433851c804","applied_ms":0,"new_rev":1,"affected_ids":["FAB"],"epoch":0,"event_refs":[]}
```

<a id="op-book-intake"></a>

### BOOK_INTAKE · 기존 Lot 예약

**OP** · target은 Run ID · [목록](#directory)

intake.rev를 쓴다. lots는 비어 있지 않은 배열이며 각 행에 id와 해당 Lot.rev, 선택 handoff·auto_split을 넣는다. 이미 예약된 Lot은 ALREADY_BOOKED다.

**args 필수** `lots` · **선택** `at_ms, delay_ms`

입력 타입 · `lots` array · `at_ms` integer · `delay_ms` integer

```json
{
  "id": "98ccab42-39c8-40f3-8a3c-3020702b903c",
  "op": "BOOK_INTAKE",
  "target": "FAB",
  "args": {
    "lots": [
      {
        "id": "L",
        "rev": 3
      }
    ],
    "at_ms": 0
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"98ccab42-39c8-40f3-8a3c-3020702b903c","applied_ms":0,"new_rev":1,"affected_ids":["FAB"],"epoch":0,"event_refs":[]}
```

<a id="op-control-intake"></a>

### CONTROL_INTAKE · 예약 제어

**OP** · target은 Run ID · [목록](#directory)

intake.rev를 사용한다. action은 PAUSE, RESUME, STOP, CANCEL이다. CANCEL에만 lot이 필수다. STOP은 활성 정기 생성 계획을 종료한다.

**args 필수** `action` · **선택** `lot`

입력 타입 · `action` string · `lot` string

```json
{
  "id": "58a55c69-4c9c-4277-b00a-498fce23ec09",
  "op": "CONTROL_INTAKE",
  "target": "FAB",
  "args": {
    "action": "STOP"
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"58a55c69-4c9c-4277-b00a-498fce23ec09","applied_ms":4001,"new_rev":4,"affected_ids":["FAB"],"epoch":2,"event_refs":[]}
```

<a id="op-hold"></a>

### HOLD · 보류 요청

**OP/QA** · target은 Lot ID · [목록](#directory)

scope는 LOT, reason_code는 비어 있지 않은 문자열이다. 응답 뒤 Lot.holds의 새 ID를 조회한다.

**args 필수** `scope, reason_code` · **선택** 없음

입력 타입 · `scope` string · `reason_code` string

```json
{
  "id": "99ab5660-7706-40ea-82b1-606ec5eff669",
  "op": "HOLD",
  "target": "E",
  "args": {
    "scope": "LOT",
    "reason_code": "QA"
  },
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"99ab5660-7706-40ea-82b1-606ec5eff669","applied_ms":0,"new_rev":3,"affected_ids":["E"],"epoch":0,"event_refs":[]}
```

<a id="op-release"></a>

### RELEASE · 보류 해제

**QA** · target은 Hold ID · [목록](#directory)

target과 hold_id는 같은 보류 ID, expected_rev는 Hold.rev다. evidence를 작성한다. 인수·Inline·Q-Time 등 처분이 필요한 보류는 전용 명령을 쓴다.

**args 필수** `hold_id, evidence` · **선택** 없음

입력 타입 · `hold_id` string · `evidence` string

```json
{
  "id": "c3e3afad-d8c0-46bf-ac8d-5e9503b98961",
  "op": "RELEASE",
  "target": "H1",
  "args": {
    "hold_id": "H1",
    "evidence": "ok"
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"c3e3afad-d8c0-46bf-ac8d-5e9503b98961","applied_ms":1000,"new_rev":2,"affected_ids":["H1"],"epoch":1,"event_refs":[]}
```

<a id="op-fab-out"></a>

### FAB_OUT · 수동 출고 승인

**OP/SYSTEM** · target은 Lot ID · [목록](#directory)

대상 Lot.rev와 slot_rev를 확인한다. manifest는 carrier와 slot_map을 담고 approval에 승인 근거를 보낸다. 수동 인계 시 사용한다.

**args 필수** `manifest, slot_rev, approval` · **선택** 없음

입력 타입 · `manifest` object · `slot_rev` integer · `approval` string

```json
{
  "id": "dc5baa23-4075-459d-877e-7157e71ac6d8",
  "op": "FAB_OUT",
  "target": "A",
  "args": {
    "manifest": {
      "carrier": "F-A",
      "slot_map": {
        "A-W01": 1
      }
    },
    "slot_rev": 1,
    "approval": "checked"
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"dc5baa23-4075-459d-877e-7157e71ac6d8","applied_ms":1,"new_rev":4,"affected_ids":["A"],"epoch":1,"event_refs":[]}
```

<a id="op-receive"></a>

### RECEIVE · 수동 인수 스캔

**OP/SYSTEM** · target은 Lot ID · [목록](#directory)

target은 Lot ID, expected_rev는 transfer.rev다. manifest_rev는 transfer.manifest_rev다. scan에 실제 carrier와 slot_map을 보낸다. 불일치 409도 격리 기록이 남는다.

**args 필수** `scan, manifest_rev` · **선택** 없음

입력 타입 · `scan` object · `manifest_rev` integer

```json
{
  "id": "9be5bdb8-9863-4b02-81dd-ea824aa4a4a3",
  "op": "RECEIVE",
  "target": "A",
  "args": {
    "scan": {
      "carrier": "F-A",
      "slot_map": {
        "A-W01": 1
      }
    },
    "manifest_rev": 1
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"9be5bdb8-9863-4b02-81dd-ea824aa4a4a3","applied_ms":1000000,"new_rev":4,"affected_ids":["A"],"epoch":2,"event_refs":[]}
```

<a id="group3"></a>

## 3. Lot 실험·공통 Plan·발행

[Lot 신청과 승인](API.md#eco) · [공통 Plan 시험](../tests/test_issuance.py) · [발행 후 Lot 조건 변경](../virfab/trial_changes.py)

- 같은 Run에서 target으로 쓴 실험 ID는 다른 Lot의 신규 신청에도 재사용할 수 없다. 각 발행 실험의 lot_scope를 먼저 확인한다. REVISE와 REQUEST_CANCEL은 두 유형의 인자 구조가 다르다.
- RESERVE에서 공통 Plan은 Lot별 `[0, 전체 방문 수]`, Lot 신청은 `[[방문 위치, 방문 위치+1], …]` 형태다. 위치는 0부터 시작한다. 공통 Plan의 uids는 전체 Lot의 UID를 순서대로 잇고, Lot 신청은 대상 UID 합집합을 Lot 순서로 배치한다. slot_revs는 `Lot ID → slot_rev`다.
- 발행 시 exp.lot_revs, 개정 발행 시 exp.change.job_revs를 사용한다. 공동 서명 ID는 exp.co_approvals에서 읽는다. 배정·발행 후 반환한 새 개정과 변경안의 상태를 다시 확인한다.

<a id="op-apply-lot"></a>

### APPLY_LOT · Lot 실험 신청

**ENGR** · target은 실험 ID · [목록](#directory)

신규 실험 ID와 expected_rev=0이다. rows는 step, recipe, target UID 배열을 갖는다. create가 있으면 신규 Lot과 함께 생성한다. copies는 기존 Lot 자동 배정 전용, draft는 동일 계정의 초안 키와 문자열 개정이다. 성공 시 기본 ALLOCATED다.

**args 필수** `lot, slot_rev, title, objective, rows` · **선택** `create, allocation, copies, draft`

입력 타입 · `lot` string · `slot_rev` integer · `title` string · `objective` string · `rows` array · `create` object · `allocation` string · `copies` array · `draft` object

```json
{
  "id": "f1b64666-28e2-4d5d-94d8-32792de125a9",
  "op": "APPLY_LOT",
  "target": "E",
  "args": {
    "lot": "L",
    "slot_rev": 1,
    "title": "E",
    "objective": "compare",
    "rows": [
      {
        "step": "M21.01",
        "recipe": "M21.FGA@1",
        "target": [
          "L-W02"
        ]
      }
    ]
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"f1b64666-28e2-4d5d-94d8-32792de125a9","applied_ms":0,"new_rev":3,"affected_ids":["E"],"epoch":0,"event_refs":[]}
```

<a id="op-create-exp"></a>

### CREATE_EXP · 공통 Plan 초안 생성

**ENGR** · target은 실험 ID · [목록](#directory)

title과 objective는 공백만 있을 수 없고 scope는 마스터의 flow 이름이다. read_samples에 공개 sample ID 배열을 주면 읽기 연결만 만드는 REFERENCED가 된다.

**args 필수** `title, scope, objective` · **선택** `read_samples`

입력 타입 · `title` string · `scope` string · `objective` string · `read_samples` array

```json
{
  "id": "041bb523-b49f-457b-a230-3fda79e84027",
  "op": "CREATE_EXP",
  "target": "Lead",
  "args": {
    "title": "Lead",
    "scope": "M23",
    "objective": "check"
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"041bb523-b49f-457b-a230-3fda79e84027","applied_ms":0,"new_rev":1,"affected_ids":["Lead"],"epoch":0,"event_refs":[]}
```

<a id="op-edit-plan"></a>

### EDIT_PLAN · 공통 조건 편집

**ENGR** · target은 실험 ID · [목록](#directory)

작성자의 DRAFT에서 base_rev=plan_rev, scope 일치가 필요하다. patch는 Step별 변경 Recipe ID다. flow는 전체 방문 배열이고 stops는 방문 뒤 정지할 0 기준 위치다. Plan 변경 후 Split을 확인한다.

**args 필수** `base_rev, patch, scope` · **선택** `flow, stops`

입력 타입 · `base_rev` integer · `patch` object · `scope` string · `flow` array · `stops` array

```json
{
  "id": "2fb91329-05a6-4256-8c73-2bd8aeeddc6e",
  "op": "EDIT_PLAN",
  "target": "FGA",
  "args": {
    "base_rev": 1,
    "scope": "M20",
    "patch": {
      "M21.01": "M21.FGA@1"
    }
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"2fb91329-05a6-4256-8c73-2bd8aeeddc6e","applied_ms":0,"new_rev":2,"affected_ids":["FGA"],"epoch":0,"event_refs":[]}
```

<a id="op-edit-split"></a>

### EDIT_SPLIT · 대상과 그룹 편집

**ENGR** · target은 실험 ID · [목록](#directory)

DRAFT의 Lot별 group_id, target UID 배열, step, tools 등과 criteria를 보낸다. 그룹 분할 시 destination, 조건 조합은 conditions를 쓴다. split_rev가 증가한다.

**args 필수** `rows, criteria` · **선택** 없음

입력 타입 · `rows` array · `criteria` string

```json
{
  "id": "9bf3cf8a-712d-43ab-bd8e-96d513497663",
  "op": "EDIT_SPLIT",
  "target": "Test",
  "args": {
    "rows": [
      {
        "lot": "A",
        "group_id": "EXP",
        "target": [
          "A-W01"
        ],
        "step": "M15.09",
        "tools": [
          "BS-01"
        ]
      }
    ],
    "criteria": "all"
  },
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"9bf3cf8a-712d-43ab-bd8e-96d513497663","applied_ms":0,"new_rev":3,"affected_ids":["Test"],"epoch":0,"event_refs":[]}
```

<a id="op-submit"></a>

### SUBMIT · 공통 Plan 제출

**ENGR** · target은 실험 ID · [목록](#directory)

현재 plan_rev와 split_rev를 보낸다. allocation 기본 auto이며 manual이면 SUBMITTED에 둔다. joint는 참여 실험 ID 배열이다. 변경안은 plan_rev에 change.version을 넣는다.

**args 필수** `plan_rev, split_rev` · **선택** `allocation, joint`

입력 타입 · `plan_rev` integer · `split_rev` integer · `allocation` string · `joint` array

```json
{
  "id": "fc9bbccb-20ae-470f-bcf3-08237c2c4267",
  "op": "SUBMIT",
  "target": "FGA",
  "args": {
    "plan_rev": 2,
    "split_rev": 1
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"fc9bbccb-20ae-470f-bcf3-08237c2c4267","applied_ms":0,"new_rev":6,"affected_ids":["FGA"],"epoch":0,"event_refs":[]}
```

<a id="op-reserve"></a>

### RESERVE · 수동 예약

**ENGR** · target은 실험 ID · [목록](#directory)

uids, windows, slot_revs는 대상 전체와 일치해야 한다. ttl은 양의 ms다. 일반 Plan과 Lot별 windows 형식이 다르다. 성공 시 RESERVED와 expires가 설정된다.

**args 필수** `uids, windows, slot_revs, ttl` · **선택** `joint`

입력 타입 · `uids` array · `windows` object · `slot_revs` object · `ttl` integer · `joint` array

```json
{
  "id": "85fc3ae4-e8ce-43b3-bdc8-8fd57549287c",
  "op": "RESERVE",
  "target": "Waiting",
  "args": {
    "uids": [
      "L-W01"
    ],
    "windows": {
      "L": [
        [
          2,
          3
        ]
      ]
    },
    "slot_revs": {
      "L": 1
    },
    "ttl": 1000
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"85fc3ae4-e8ce-43b3-bdc8-8fd57549287c","applied_ms":0,"new_rev":2,"affected_ids":["Waiting"],"epoch":0,"event_refs":[]}
```

<a id="op-allocate"></a>

### ALLOCATE · 수동 배정

**ENGR** · target은 실험 ID · [목록](#directory)

만료 전 RESERVED에서 reservation_rev는 현재 실험 rev다. assignments에는 서버의 rows 배열을 원순서로 넣는다. 변경안에서는 Lot별 change.rows 또는 공통 change.after를 쓴다.

**args 필수** `reservation_rev, assignments` · **선택** 없음

입력 타입 · `reservation_rev` integer · `assignments` array

```json
{
  "id": "7ec09313-2707-42e3-8651-c8088661221a",
  "op": "ALLOCATE",
  "target": "Lead",
  "args": {
    "reservation_rev": 4,
    "assignments": [
      {
        "group_id": "REF",
        "lot": "L",
        "step": "M23.01",
        "target": [
          "L-W01"
        ],
        "tools": [
          "ETEST-01",
          "ETEST-02"
        ]
      }
    ]
  },
  "reason": "integration",
  "expected_rev": 4
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"7ec09313-2707-42e3-8651-c8088661221a","applied_ms":0,"new_rev":5,"affected_ids":["Lead"],"epoch":0,"event_refs":[]}
```

<a id="op-auto-allocate"></a>

### AUTO_ALLOCATE · 자동 배정 재개

**ENGR** · target은 실험 ID · [목록](#directory)

SUBMITTED 또는 RESERVED의 실험을 검토 가능한 ALLOCATED까지 진행한다. Lot별 신청은 EXPIRED에서도 재예약 가능하다. joint는 아직 제출 상태인 공통 Plan 주관 신청에서만 사용한다.

**args 필수** 없음 · **선택** `joint`

입력 타입 · `joint` array

```json
{
  "id": "14f5cb83-1e4a-46f8-bd98-1d2726c4d033",
  "op": "AUTO_ALLOCATE",
  "target": "Gas",
  "args": {},
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"14f5cb83-1e4a-46f8-bd98-1d2726c4d033","applied_ms":0,"new_rev":3,"affected_ids":["Gas"],"epoch":0,"event_refs":[]}
```

<a id="op-return"></a>

### RETURN · 반려

**ENGR** · target은 실험 ID · [목록](#directory)

feedback은 비어 있지 않은 문자열이다. 일반 미발행 검토는 RETURNED가 된다. 발행된 실험의 검토 중에는 변경안만 반려한다.

**args 필수** `feedback` · **선택** 없음

입력 타입 · `feedback` string

```json
{
  "id": "b3904963-0291-48cd-a924-7235cddbf48e",
  "op": "RETURN",
  "target": "E",
  "args": {
    "feedback": "keep"
  },
  "reason": "integration",
  "expected_rev": 7
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"b3904963-0291-48cd-a924-7235cddbf48e","applied_ms":0,"new_rev":8,"affected_ids":["E"],"epoch":0,"event_refs":[]}
```

<a id="op-reopen"></a>

### REOPEN · 공통 초안 재개

**ENGR** · target은 실험 ID · [목록](#directory)

공통 Plan의 작성자가 RETURNED 또는 EXPIRED 상태에서 source_rev를 현재 실험 rev로 보내 DRAFT로 되돌린다. Lot별 반려 건은 새 신청으로 처리한다.

**args 필수** `source_rev` · **선택** 없음

입력 타입 · `source_rev` integer

```json
{
  "id": "c1e56fc7-a7d2-4cc4-ba7f-1335c4fed0fa",
  "op": "REOPEN",
  "target": "E",
  "args": {
    "source_rev": 5
  },
  "reason": "integration",
  "expected_rev": 5
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"c1e56fc7-a7d2-4cc4-ba7f-1335c4fed0fa","applied_ms":0,"new_rev":6,"affected_ids":["E"],"epoch":0,"event_refs":[]}
```

<a id="op-approve"></a>

### APPROVE · 내용 승인

**ENGR** · target은 실험 ID · [목록](#directory)

신청자가 ALLOCATED의 hash를 content_hash로 보내고 decision은 APPROVE다. 변경안은 change.hash를 쓴다. valid_until은 공통 변경안의 작업별 절대 만료 시각에 한한다.

**args 필수** `content_hash, decision` · **선택** `valid_until`

입력 타입 · `content_hash` string · `decision` string · `valid_until` object

```json
{
  "id": "725896ef-0b94-474f-a1ae-451caf6f8f24",
  "op": "APPROVE",
  "target": "All",
  "args": {
    "content_hash": "f2d3ad323c0eac67cd00194fffd2c4292188b4e9a92927e2b34f4d3677e09b4e",
    "decision": "APPROVE"
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"725896ef-0b94-474f-a1ae-451caf6f8f24","applied_ms":0,"new_rev":4,"affected_ids":["All"],"epoch":0,"event_refs":[]}
```

<a id="op-co-approve"></a>

### CO_APPROVE · 공동 소유자 서명

**ENGR** · target은 실험 ID · [목록](#directory)

주관 실험이 APPROVED여야 한다. 참여 작성자가 주관 실험을 target으로, 본인의 실험 ID를 participant로, 주관 hash를 content_hash로 보낸다.

**args 필수** `participant, content_hash` · **선택** 없음

입력 타입 · `participant` string · `content_hash` string

```json
{
  "id": "45521722-8310-4df6-8885-ae381282a0b1",
  "op": "CO_APPROVE",
  "target": "Lead",
  "args": {
    "participant": "Partner",
    "content_hash": "94d11ab1a2e5f67b1d866fb54b051d26c48a6637fb44387fbf5685598d06de98"
  },
  "reason": "integration",
  "expected_rev": 6
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"45521722-8310-4df6-8885-ae381282a0b1","applied_ms":0,"new_rev":7,"affected_ids":["Lead"],"epoch":0,"event_refs":[]}
```

<a id="op-issue"></a>

### ISSUE · EPS 발행

**ECO** · target은 실험 ID · [목록](#directory)

approval_ids에 필요한 서명을 모두 보내고 expected_revs에는 lot_revs를 복사한다. 변경안에는 change.job_revs를 쓴다. 신규 Lot의 투입은 별도 명령이다.

**args 필수** `approval_ids, expected_revs` · **선택** 없음

입력 타입 · `approval_ids` array · `expected_revs` object

```json
{
  "id": "70688d6f-04e7-4c41-bbcc-ba7377628a56",
  "op": "ISSUE",
  "target": "All",
  "args": {
    "approval_ids": [
      "f2d3ad323c0eac67cd00194fffd2c4292188b4e9a92927e2b34f4d3677e09b4e"
    ],
    "expected_revs": {
      "L": 1
    }
  },
  "reason": "integration",
  "expected_rev": 4
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"70688d6f-04e7-4c41-bbcc-ba7377628a56","applied_ms":0,"new_rev":5,"affected_ids":["All"],"epoch":0,"event_refs":[]}
```

<a id="op-revise"></a>

### REVISE · 발행 조건 개정

**ENGR** · target은 실험 ID · [목록](#directory)

미착수 대상만 지정한다. Lot 실험은 affected에 Step 배열, patch에 Step별 UID와 새 Recipe를 넣는다. 공통은 작업 ID와 작업별 recipe 또는 tools다. args.reason도 필수다.

**args 필수** `affected, patch, reason` · **선택** 없음

입력 타입 · `affected` array · `patch` object · `reason` string

```json
{
  "id": "c427b87a-5064-4102-bea2-ce376837c4e5",
  "op": "REVISE",
  "target": "X",
  "args": {
    "affected": [
      "L/M23.01"
    ],
    "patch": {
      "L/M23.01": {
        "tools": [
          "ETEST-02"
        ]
      }
    },
    "reason": "new assignment"
  },
  "reason": "integration",
  "expected_rev": 8
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"c427b87a-5064-4102-bea2-ce376837c4e5","applied_ms":450000,"new_rev":9,"affected_ids":["X"],"epoch":1,"event_refs":[]}
```

<a id="op-cancel"></a>

### CANCEL · 신청 또는 변경안 취소

**ENGR** · target은 실험 ID · [목록](#directory)

scope는 ALL이다. 발행 이전에는 신청을 취소하고 검토 중인 변경안이 있으면 변경안을 취소한다. 이미 발행한 작업의 철회는 REQUEST_CANCEL로 시작한다.

**args 필수** `scope` · **선택** 없음

입력 타입 · `scope` string

```json
{
  "id": "ca8b2725-4bea-4d40-bf36-81a8660eeee8",
  "op": "CANCEL",
  "target": "Gas",
  "args": {
    "scope": "ALL"
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"ca8b2725-4bea-4d40-bf36-81a8660eeee8","applied_ms":0,"new_rev":4,"affected_ids":["Gas"],"epoch":0,"event_refs":[]}
```

<a id="op-request-cancel"></a>

### REQUEST_CANCEL · 부분 철회 요청

**ENGR** · target은 실험 ID · [목록](#directory)

Lot 실험은 jobs에 Step ID, impact에 Step별 UID와 현재 Recipe를 넣는다. 공통 Plan은 Job ID 기준으로 DETACH 또는 CANCEL을 지정한다.

**args 필수** `jobs, impact` · **선택** 없음

입력 타입 · `jobs` array · `impact` object

```json
{
  "id": "224953af-3468-46b3-b1f5-f22b1f10bce7",
  "op": "REQUEST_CANCEL",
  "target": "Partner",
  "args": {
    "jobs": [
      "L/M23.01"
    ],
    "impact": {
      "L/M23.01": "DETACH"
    }
  },
  "reason": "integration",
  "expected_rev": 5
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"224953af-3468-46b3-b1f5-f22b1f10bce7","applied_ms":0,"new_rev":6,"affected_ids":["Partner"],"epoch":0,"event_refs":[]}
```

<a id="op-confirm-cancel"></a>

### CONFIRM_CANCEL · 철회 확정

**ECO** · target은 실험 ID · [목록](#directory)

검토 중인 change.hash를 approvals 배열로, 당시 change.job_revs를 job_revs로 보낸다. 작업 개정이나 권리 변경 시 최신 영향 범위를 다시 검토한다.

**args 필수** `approvals, job_revs` · **선택** 없음

입력 타입 · `approvals` array · `job_revs` object

```json
{
  "id": "0c485780-5b15-4897-88df-2a78ad7e78fa",
  "op": "CONFIRM_CANCEL",
  "target": "Partner",
  "args": {
    "job_revs": {
      "L/M23.01": 2
    },
    "approvals": [
      "d729734a0e673ca8570b9ee9c9cfe7b0b2ae484d20de75261f0db061b2db43b5"
    ]
  },
  "reason": "integration",
  "expected_rev": 6
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"0c485780-5b15-4897-88df-2a78ad7e78fa","applied_ms":0,"new_rev":7,"affected_ids":["Partner"],"epoch":0,"event_refs":[]}
```

<a id="group4"></a>

## 4. 반송·재편·처분

[반송과 예외 처리](API.md#ops) · [재편 상세 시험](../tests/test_sorting.py)

재편 destination의 기본 구조는 `{id,carrier,slot_map}`이다. 원본·대상별 실제 스캔은 `{Lot ID:{carrier,slot_map}}`으로 보낸다. M07 재작업은 M07.07 → M07.08 → M07.01 → M07.02 → M07.03 → M07.04 → M07.05 순서다.

<a id="op-move"></a>

### MOVE · FOUP 보관

**OP** · target은 FOUP ID · [목록](#directory)

target은 carrier ID이고 소속 Lot.rev를 보낸다. from과 slot_rev를 현재 위치·슬롯과 대조한다. to는 같은 구역의 다른 Stocker다. 성공 응답에서 move_id를 읽는다.

**args 필수** `from, to, slot_rev` · **선택** 없음

입력 타입 · `from` string · `to` string · `slot_rev` integer

```json
{
  "id": "d74a8116-1890-4d74-b681-c2d17ef011cf",
  "op": "MOVE",
  "target": "F-L0",
  "args": {
    "from": "IN-01",
    "to": "STK-02",
    "slot_rev": 1
  },
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"d74a8116-1890-4d74-b681-c2d17ef011cf","applied_ms":0,"new_rev":4,"affected_ids":["F-L0"],"epoch":0,"event_refs":[],"move_id":"T1"}
```

<a id="op-cancel-move"></a>

### CANCEL_MOVE · 반송 취소

**OP** · target은 Move ID · [목록](#directory)

target과 move_id는 같은 반송 ID다. 반송.rev 기준으로 실제 이동 단계에서 취소 가능한지 검사한다.

**args 필수** `move_id` · **선택** 없음

입력 타입 · `move_id` string

```json
{
  "id": "4079e29c-6aff-4cce-83a2-dadc8089c230",
  "op": "CANCEL_MOVE",
  "target": "T1",
  "args": {
    "move_id": "T1"
  },
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"4079e29c-6aff-4cce-83a2-dadc8089c230","applied_ms":0,"new_rev":3,"affected_ids":["T1"],"epoch":0,"event_refs":[]}
```

<a id="op-split"></a>

### SPLIT · Lot 분할

**OP** · target은 원본 Lot ID · [목록](#directory)

AT_SORTER에서 map_rev=slot_rev다. groups는 원 UID 전체를 정확히 한 번 포함한 둘 이상의 비어 있지 않은 배열이다. destinations에 같은 수의 새 id, carrier, slot_map을 지정한다.

**args 필수** `groups, destinations, map_rev, approval` · **선택** 없음

입력 타입 · `groups` array · `destinations` array · `map_rev` integer · `approval` string

```json
{
  "id": "72aeccba-84ca-4d6c-9e02-cb332b636221",
  "op": "SPLIT",
  "target": "A",
  "args": {
    "groups": [
      [
        "A1"
      ],
      [
        "A2"
      ]
    ],
    "destinations": [
      {
        "id": "B",
        "carrier": "F-B",
        "slot_map": {
          "A1": 1
        }
      },
      {
        "id": "C",
        "carrier": "F-C",
        "slot_map": {
          "A2": 1
        }
      }
    ],
    "map_rev": 1,
    "approval": "OP-1"
  },
  "reason": "integration",
  "expected_rev": 506
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"72aeccba-84ca-4d6c-9e02-cb332b636221","applied_ms":400000000,"new_rev":1,"affected_ids":["A","B","C"],"epoch":1,"event_refs":[],"record_id":"S1"}
```

<a id="op-merge"></a>

### MERGE · Lot 병합

**OP** · target은 첫 원본 Lot ID · [목록](#directory)

서로 다른 둘 이상의 sources 중 첫 Lot이 target이다. map_revs는 Lot별 rev와 slot_rev다. 제품·경로·등급·위치·후속 방문·납기 등이 일치해야 한다.

**args 필수** `sources, destination, map_revs, approval` · **선택** 없음

입력 타입 · `sources` array · `destination` object · `map_revs` object · `approval` string

```json
{
  "id": "f7591c1f-8578-405a-859b-53ffa35104d0",
  "op": "MERGE",
  "target": "B",
  "args": {
    "sources": [
      "B",
      "C"
    ],
    "map_revs": {
      "B": {
        "rev": 1,
        "slot_rev": 1
      },
      "C": {
        "rev": 1,
        "slot_rev": 1
      }
    },
    "destination": {
      "id": "Merged",
      "carrier": "F-Merged",
      "slot_map": {
        "A1": 1,
        "A2": 2
      }
    },
    "approval": "OP-2"
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"f7591c1f-8578-405a-859b-53ffa35104d0","applied_ms":400000000,"new_rev":1,"affected_ids":["B","C","Merged"],"epoch":1,"event_refs":[],"record_id":"S4"}
```

<a id="op-scan-sort"></a>

### SCAN_SORT · 재편 확인

**OP** · target은 재편 ID · [목록](#directory)

target은 record_id, 개정은 sorts[id].rev다. moved에는 이동한 UID, scan에는 Lot ID별 carrier와 slot_map을 넣는다. 최초·불일치 재대조는 빈 moved다. 409에서도 스캔 이력을 읽는다.

**args 필수** `moved, scan` · **선택** 없음

입력 타입 · `moved` array · `scan` object

```json
{
  "id": "6fb3da61-315a-40e8-a2f3-90a31cef9848",
  "op": "SCAN_SORT",
  "target": "S1",
  "args": {
    "scan": {
      "A": {
        "carrier": "F-A",
        "slot_map": {
          "A2": 2
        }
      },
      "B": {
        "carrier": "F-B",
        "slot_map": {
          "A1": 1
        }
      },
      "C": {
        "carrier": "F-C",
        "slot_map": {}
      }
    },
    "moved": []
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"6fb3da61-315a-40e8-a2f3-90a31cef9848","applied_ms":400000000,"new_rev":4,"affected_ids":["A","B","C"],"epoch":1,"event_refs":[],"record_id":"S1"}
```

<a id="op-cancel-sort"></a>

### CANCEL_SORT · 재편 취소

**OP** · target은 재편 ID · [목록](#directory)

sorts[id].rev를 사용한다. 한 장이라도 이동한 후에는 STAGED로 거절한다.

**args 필수** 없음 · **선택** 없음

```json
{
  "id": "ddcc3d06-7f2e-4b39-9385-597b8fb6bb5e",
  "op": "CANCEL_SORT",
  "target": "S1",
  "args": {},
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"ddcc3d06-7f2e-4b39-9385-597b8fb6bb5e","applied_ms":400000000,"new_rev":2,"affected_ids":["S1"],"epoch":1,"event_refs":[]}
```

<a id="op-resume-lot"></a>

### RESUME_LOT · 재개

**OP** · target은 Lot ID · [목록](#directory)

Lot.rev를 사용한다. 보관 완료 또는 검사·재편 검토 후 남은 작업을 재개한다. 다른 잠금이 해제됐는지 확인한다.

**args 필수** 없음 · **선택** 없음

```json
{
  "id": "60d47c63-f5bd-4bec-a254-9817500fb62b",
  "op": "RESUME_LOT",
  "target": "Merged",
  "args": {},
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"60d47c63-f5bd-4bec-a254-9817500fb62b","applied_ms":400000000,"new_rev":2,"affected_ids":["Merged"],"epoch":1,"event_refs":[]}
```

<a id="op-request-disposition"></a>

### REQUEST_DISPOSITION · 처분안 생성

**ENGR/OP** · target은 Wafer UID · [목록](#directory)

target은 UID, 개정은 소속 Lot.rev다. kind=REWORK는 PR_REVIEW에서 지정 route가 필요하다. SCRAP은 재편 지점에서 route를 생략한다. record_id가 처분안 ID다.

**args 필수** `kind, reason` · **선택** `route`

입력 타입 · `kind` string · `reason` string · `route` array

```json
{
  "id": "d124d2e6-c627-47d2-a354-3583bd16ab0e",
  "op": "REQUEST_DISPOSITION",
  "target": "A1",
  "args": {
    "kind": "SCRAP",
    "reason": "defect"
  },
  "reason": "integration",
  "expected_rev": 506
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"d124d2e6-c627-47d2-a354-3583bd16ab0e","applied_ms":400000000,"new_rev":1,"affected_ids":["A1"],"epoch":1,"event_refs":[],"record_id":"D1"}
```

<a id="op-approve-disposition"></a>

### APPROVE_DISPOSITION · 처분 검토

**QA** · target은 처분안 ID · [목록](#directory)

dispositions[id].rev와 근거 evidence를 보낸다. decision은 APPROVE 또는 REJECT다. 승인 후 실행은 OP가 별도 지시한다.

**args 필수** `evidence, decision` · **선택** 없음

입력 타입 · `evidence` string · `decision` string

```json
{
  "id": "973d73bc-52ac-44a9-916b-682441da06d9",
  "op": "APPROVE_DISPOSITION",
  "target": "D1",
  "args": {
    "decision": "APPROVE",
    "evidence": "check"
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"973d73bc-52ac-44a9-916b-682441da06d9","applied_ms":400000000,"new_rev":2,"affected_ids":["D1"],"epoch":1,"event_refs":[]}
```

<a id="op-rework"></a>

### REWORK · PR 재작업

**OP** · target은 Wafer UID · [목록](#directory)

UID와 소속 Lot.rev를 사용한다. approval은 승인한 처분 ID다. new_route는 승인된 M07 재작업 경로와 동일해야 한다.

**args 필수** `approval, new_route` · **선택** 없음

입력 타입 · `approval` string · `new_route` array

```json
{
  "id": "5e4a7e72-0d96-42f6-a798-3c19573365be",
  "op": "REWORK",
  "target": "PR1",
  "args": {
    "approval": "D1",
    "new_route": [
      "M07.07",
      "M07.08",
      "M07.01",
      "M07.02",
      "M07.03",
      "M07.04",
      "M07.05"
    ]
  },
  "reason": "integration",
  "expected_rev": 232
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"5e4a7e72-0d96-42f6-a798-3c19573365be","applied_ms":400000000,"new_rev":233,"affected_ids":["PR1"],"epoch":1,"event_refs":[]}
```

<a id="op-scrap"></a>

### SCRAP · Wafer 폐기

**OP** · target은 Wafer UID · [목록](#directory)

UID, 소속 Lot.rev, 승인된 처분 ID가 필요하다. uid_set에는 대상 UID를 담는다. 실제 폐기를 기록하므로 중복 실행 전 이력을 조회한다.

**args 필수** `approval, uid_set` · **선택** 없음

입력 타입 · `approval` string · `uid_set` array

```json
{
  "id": "91f7263e-1ae7-485c-b8d6-b392401a3386",
  "op": "SCRAP",
  "target": "A1",
  "args": {
    "approval": "D1",
    "uid_set": [
      "A1"
    ]
  },
  "reason": "integration",
  "expected_rev": 508
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"91f7263e-1ae7-485c-b8d6-b392401a3386","applied_ms":400000000,"new_rev":509,"affected_ids":["A1"],"epoch":1,"event_refs":[]}
```

<a id="group5"></a>

## 5. 장비·정비·이상

[정비·장비 모델 필드별 제한](API.md#ops) · [고장과 복구 시나리오](REALISM.md)

PVD Unit 이름은 CH1, CH2, CH3, CH4, LI, LO, AL, VR, ATM이다. 차량은 OHT, 일반 장비는 TOOL을 구분한다. 수동 고장과 확률적 고장은 처리 시점과 재개 방식이 다르다.

<a id="op-set-pm"></a>

### SET_PM · 정비 예약

**EQ** · target은 장비 ID · [목록](#directory)

IDLE 장비에 scope=TOOL, 현재보다 뒤인 start_ms와 더 큰 end_ms를 준다. 기존 정비와 겹칠 수 없다.

**args 필수** `start_ms, end_ms, scope` · **선택** 없음

입력 타입 · `start_ms` integer · `end_ms` integer · `scope` string

```json
{
  "id": "5104bf77-eaf5-46c2-81fb-53b32c131deb",
  "op": "SET_PM",
  "target": "MET-01",
  "args": {
    "scope": "TOOL",
    "start_ms": 2000000,
    "end_ms": 4700000
  },
  "reason": "integration",
  "expected_rev": 2
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"5104bf77-eaf5-46c2-81fb-53b32c131deb","applied_ms":0,"new_rev":3,"affected_ids":["MET-01"],"epoch":0,"event_refs":[]}
```

<a id="op-set-auto-pm"></a>

### SET_AUTO_PM · 자동 정비 기준

**EQ** · target은 장비 ID · [목록](#directory)

enabled 불리언 필수. 선택 limit_wafers·duration_min은 정수다. reset=true와 개별 설정은 함께 사용할 수 없다.

**args 필수** `enabled` · **선택** `limit_wafers, duration_min, reset`

입력 타입 · `enabled` boolean · `limit_wafers` integer · `duration_min` integer · `reset` boolean

```json
{
  "id": "53cceabd-7e1b-464b-ba14-bcca42ba1a7a",
  "op": "SET_AUTO_PM",
  "target": "CMP-01",
  "args": {
    "enabled": true,
    "duration_min": 5
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"53cceabd-7e1b-464b-ba14-bcca42ba1a7a","applied_ms":0,"new_rev":2,"affected_ids":["CMP-01"],"epoch":0,"event_refs":[]}
```

<a id="op-set-tool-model"></a>

### SET_TOOL_MODEL · 장비 모델 교체

**EQ** · target은 장비 ID · [목록](#directory)

settings 생략 항목은 모델 기본값으로 교체한다. fleet_rev를 넣으면 Run.rev와 일치할 때 전체 장비에 적용한다. 단일 장비에는 fleet_rev 키를 빼야 한다.

**args 필수** `settings` · **선택** `fleet_rev`

입력 타입 · `settings` object · `fleet_rev` integer

```json
{
  "id": "f1304349-f06b-4109-9f72-3cb2410ddfc7",
  "op": "SET_TOOL_MODEL",
  "target": "FGA-01",
  "args": {
    "settings": {
      "enabled": true,
      "drift_pct": 0,
      "bias_pct": 0
    }
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"f1304349-f06b-4109-9f72-3cb2410ddfc7","applied_ms":0,"new_rev":2,"affected_ids":["FGA-01"],"epoch":0,"event_refs":[]}
```

<a id="op-set-dummy"></a>

### SET_DUMMY · 더미 Wafer 관리

**EQ** · target은 장비 ID · [목록](#directory)

IDLE Batch 장비의 유효 Slot에 적용한다. status는 APPROVED, REVOKED, CONTAMINATED, RETIRED, REPLACE다. limit은 null 또는 양의 정수다. 교체한 더미는 REVOKED부터 시작한다.

**args 필수** `slot, status, limit` · **선택** 없음

입력 타입 · `slot` integer · `status` string · `limit` integer/null

```json
{
  "id": "8c34988d-77f2-4a8a-a130-bc97cc975a5f",
  "op": "SET_DUMMY",
  "target": "FGA-01",
  "args": {
    "slot": 1,
    "status": "REPLACE",
    "limit": 1
  },
  "reason": "integration",
  "expected_rev": 4
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"8c34988d-77f2-4a8a-a130-bc97cc975a5f","applied_ms":12000000,"new_rev":5,"affected_ids":["FGA-01"],"epoch":1,"event_refs":[]}
```

<a id="op-fail"></a>

### FAIL · 고장 등록

**EQ/SYSTEM** · target은 장비 또는 차량 ID · [목록](#directory)

scope는 TOOL, OHT 또는 해당 PVD Unit이다. cause와 영향을 받는 작업·반송 ID 배열 affected를 보낸다. 장비 가동 중에는 실행 작업을 정확히 지정한다.

**args 필수** `scope, cause, affected` · **선택** 없음

입력 타입 · `scope` string · `cause` string · `affected` array

```json
{
  "id": "f95a62a3-1936-4adc-8d85-dd854e0b9fa3",
  "op": "FAIL",
  "target": "ETEST-02",
  "args": {
    "scope": "TOOL",
    "cause": "check",
    "affected": []
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"f95a62a3-1936-4adc-8d85-dd854e0b9fa3","applied_ms":0,"new_rev":2,"affected_ids":["ETEST-02"],"epoch":0,"event_refs":[]}
```

<a id="op-repair"></a>

### REPAIR · 수리 기록

**EQ** · target은 장비 또는 차량 ID · [목록](#directory)

DOWN 대상과 repair_record를 지정한다. 격리한 PVD Unit 수리 시에만 unit을 보낸다. 수리 후 QUALIFY를 수행한다.

**args 필수** `repair_record` · **선택** `unit`

입력 타입 · `repair_record` string · `unit` string

```json
{
  "id": "3ef18ee8-cd15-4b20-8ebb-250a9812ece1",
  "op": "REPAIR",
  "target": "IN-01",
  "args": {
    "repair_record": "done"
  },
  "reason": "integration",
  "expected_rev": 3
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"3ef18ee8-cd15-4b20-8ebb-250a9812ece1","applied_ms":80000,"new_rev":4,"affected_ids":["IN-01"],"epoch":2,"event_refs":[]}
```

<a id="op-qualify"></a>

### QUALIFY · 자격 확인

**EQ** · target은 장비 또는 차량 ID · [목록](#directory)

고장 범위에 맞는 scope와 PASS인 test_result를 보낸다. 중단 작업이 있으면 REVIEW와 QA 보류를 확인한다.

**args 필수** `test_result, scope` · **선택** 없음

입력 타입 · `test_result` string · `scope` string

```json
{
  "id": "bdaeb36b-1b2f-4a44-9bc6-a7690d24bbf1",
  "op": "QUALIFY",
  "target": "FE1",
  "args": {
    "scope": "OHT",
    "test_result": "PASS"
  },
  "reason": "integration",
  "expected_rev": 5
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"bdaeb36b-1b2f-4a44-9bc6-a7690d24bbf1","applied_ms":157768,"new_rev":6,"affected_ids":["FE1"],"epoch":4,"event_refs":[]}
```

<a id="op-review-rewash"></a>

### REVIEW_REWASH · 재세정 하한 검토

**QA** · target은 Lot ID · [목록](#directory)

Q-Time 초과 묶음에 대해 UID마다 lower_nm, loss_nm과 evidence를 기록한다. 둘 다 0 이상이며 남은 하한이 938nm 이상이어야 승인할 수 있다.

**args 필수** `uid, lower_nm, loss_nm, evidence` · **선택** 없음

입력 타입 · `uid` string · `lower_nm` number · `loss_nm` number · `evidence` string

```json
{
  "id": "4670e62f-2982-4efe-8f18-370c21252fc8",
  "op": "REVIEW_REWASH",
  "target": "L",
  "args": {
    "uid": "L-W01",
    "lower_nm": 940,
    "loss_nm": 0.9,
    "evidence": "metrology"
  },
  "reason": "integration",
  "expected_rev": 14
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"4670e62f-2982-4efe-8f18-370c21252fc8","applied_ms":8000000,"new_rev":15,"affected_ids":["L"],"epoch":3,"event_refs":[]}
```

<a id="op-approve-rewash"></a>

### APPROVE_REWASH · 재세정 승인

**QA** · target은 Lot ID · [목록](#directory)

대상 전 장 검토 후 evidence를 보낸다. 미검토 또는 하한 미달 시 THICKNESS_REQUIRED다. 일반 RELEASE로 대체하지 않는다.

**args 필수** `evidence` · **선택** 없음

입력 타입 · `evidence` string

```json
{
  "id": "2ae3ddb4-74e5-478d-ae91-698e2f930a88",
  "op": "APPROVE_REWASH",
  "target": "L",
  "args": {
    "evidence": "verified"
  },
  "reason": "integration",
  "expected_rev": 15
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"2ae3ddb4-74e5-478d-ae91-698e2f930a88","applied_ms":8000000,"new_rev":16,"affected_ids":["L"],"epoch":3,"event_refs":[]}
```

<a id="group6"></a>

## 6. 측정·분석·마스터

[관측](API.md#data) · [Inline](API.md#inline) · [저장 분석](API.md#admin) · [설계 검증](../virfab/design.py)

EDIT_MASTER의 change_set은 행 순서대로 적용된다. 모든 행에 kind와 id가 필요하다. 아래는 추가 필드다. 장비 도형, 자원 중복, 선로 연결, 공정 경로, Recipe 허용값을 서버에서 재검사한다.

| kind | 추가 필드 | 값과 조건 |
|---|---|---|
| EMPTY, REMOVE | 없음 | 빈 배치로 초기화 또는 지정한 기존 설비·Stocker 제거 |
| MOVE | node, y | 마스터의 선로 노드, 정수 y 1~51 중 해당 구역·방향에 맞는 위치 |
| STOCKER | node, y, slots | slots 1~1000 |
| TOOL | node, y, template, qualified | 기본 장비 ID를 복제하고 자격은 불리언으로 지정 |
| LINK | node, enabled | id와 node는 같은 구역 인접 선로. enabled는 불리언 |
| CELL | template, analyzer, card, qualified | ETEST 템플릿과 중복 없는 자원 ID, 불리언 자격 |
| FLOW | first, last, visits? | first와 last는 Step ID다. 구간 경계와 선택 방문 목록은 [설계 시험](../tests/test_design.py) 참조 |
| RECIPE | template, unit, value? | 기존 조건과 같은 단위. 값은 문자열, 신규 ID에 @ 포함 |

<a id="op-retry-inline"></a>

### RETRY_INLINE · Inline 재판독

**ENGR/QA** · target은 Lot ID · [목록](#directory)

Lot의 inline_review.samples에 있는 미재시도 UID들을 uids 배열에 넣고 evidence를 보낸다. 원 계측 장비에서 검토 중이고 재측정 대기열이 비어 있어야 한다.

**args 필수** `uids, evidence` · **선택** 없음

입력 타입 · `uids` array · `evidence` string

```json
{
  "id": "964d516b-d181-4d67-ba90-fa06223c1e07",
  "op": "RETRY_INLINE",
  "target": "L",
  "args": {
    "uids": [
      "L-W02"
    ],
    "evidence": "repeat"
  },
  "reason": "integration",
  "expected_rev": 26
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"964d516b-d181-4d67-ba90-fa06223c1e07","applied_ms":25000000,"new_rev":27,"affected_ids":["L"],"epoch":1,"event_refs":[]}
```

<a id="op-accept-inline"></a>

### ACCEPT_INLINE · Inline 검토 완료

**QA** · target은 Lot ID · [목록](#directory)

실패한 모든 표본을 재측정한 뒤 QA가 evidence와 함께 해제한다. 일부 누락 시 REMEASURE_REQUIRED다.

**args 필수** `evidence` · **선택** 없음

입력 타입 · `evidence` string

```json
{
  "id": "bfbdb470-5794-42eb-97f8-86334b6d1f90",
  "op": "ACCEPT_INLINE",
  "target": "L",
  "args": {
    "evidence": "ok"
  },
  "reason": "integration",
  "expected_rev": 139
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"bfbdb470-5794-42eb-97f8-86334b6d1f90","applied_ms":101000000,"new_rev":140,"affected_ids":["L"],"epoch":2,"event_refs":[]}
```

<a id="op-request-remeasure"></a>

### REQUEST_REMEASURE · M15 P2 재측정

**ENGR/QA** · target은 P2 obs_id · [목록](#directory)

target은 실패한 obs_id다. metric은 loss_obs, repeat_id는 실패한 원 관측의 repeat_id다. read_hold가 있어야 하며 args.reason도 필수다.

**args 필수** `metric, repeat_id, reason` · **선택** 없음

입력 타입 · `metric` string · `repeat_id` integer · `reason` string

```json
{
  "id": "e24ee6ec-65ae-4bb4-a14c-bce11c2ad285",
  "op": "REQUEST_REMEASURE",
  "target": "O8bc7ae253515805ebffe437a8596bb8e",
  "args": {
    "metric": "loss_obs",
    "repeat_id": 2,
    "reason": "recheck"
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"e24ee6ec-65ae-4bb4-a14c-bce11c2ad285","applied_ms":400000000,"new_rev":2,"affected_ids":["O8bc7ae253515805ebffe437a8596bb8e"],"epoch":1,"event_refs":[]}
```

<a id="op-correct"></a>

### CORRECT · P2 정정

**QA** · target은 P2 obs_id · [목록](#directory)

실패하지 않은 P2 관측에서 supersedes는 원 version이다. evidence.source는 비어 있지 않은 문자열, unit은 기존과 동일, value는 숫자 또는 RESIDUE의 CLEAR·REVIEW다.

**args 필수** `supersedes, reason, evidence` · **선택** 없음

입력 타입 · `supersedes` string · `reason` string · `evidence` object

```json
{
  "id": "38a26311-ddc6-49cc-a5c1-64f07efd2f4a",
  "op": "CORRECT",
  "target": "O3d2bac9edcbbe43e093fdc58c6ff3293",
  "args": {
    "supersedes": "O3d2bac9edcbbe43e093fdc58c6ff3293@1",
    "reason": "audit",
    "evidence": {
      "value": "CLEAR",
      "unit": "enum",
      "source": "test log"
    }
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"38a26311-ddc6-49cc-a5c1-64f07efd2f4a","applied_ms":401700000,"new_rev":2,"affected_ids":["O3d2bac9edcbbe43e093fdc58c6ff3293"],"epoch":2,"event_refs":[]}
```

<a id="op-save-analysis"></a>

### SAVE_ANALYSIS · 분석 버전 저장

**ENGR/QA** · target은 분석 ID · [목록](#directory)

분석 ID의 마지막 rev를 사용하고 첫 저장은 0이다. metric_rev는 M23-DIE@1 또는 INLINE@1이다. 가상 ms인 as_of와 해당 조회용 filters 객체를 보낸다.

**args 필수** `as_of, filters, metric_rev` · **선택** 없음

입력 타입 · `as_of` integer · `filters` object · `metric_rev` string

```json
{
  "id": "d26eeaa1-f55b-4feb-a75c-23e00f99a3d1",
  "op": "SAVE_ANALYSIS",
  "target": "T",
  "args": {
    "as_of": 400000000,
    "filters": {},
    "metric_rev": "M23-DIE@1"
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"d26eeaa1-f55b-4feb-a75c-23e00f99a3d1","applied_ms":400000000,"new_rev":1,"affected_ids":["T"],"epoch":1,"event_refs":[]}
```

<a id="op-edit-master"></a>

### EDIT_MASTER · 기준 개정 작성

**ADMIN/EQ** · target은 신규 개정 ID · [목록](#directory)

대상은 새 개정 ID다. base_rev는 현재 Run의 master_rev, change_set은 비어 있지 않은 순서 있는 변경 객체 배열이다. 이미 있는 결과와 같은 개정은 EXISTS다.

**args 필수** `base_rev, change_set` · **선택** 없음

입력 타입 · `base_rev` string · `change_set` array

```json
{
  "id": "65279208-d66b-4683-b2e5-a66eb276ade6",
  "op": "EDIT_MASTER",
  "target": "Pilot",
  "args": {
    "base_rev": "c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed",
    "change_set": [
      {
        "kind": "EMPTY",
        "id": "Blank"
      }
    ]
  },
  "reason": "integration",
  "expected_rev": 0
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"65279208-d66b-4683-b2e5-a66eb276ade6","applied_ms":0,"new_rev":1,"affected_ids":["Pilot"],"epoch":0,"event_refs":[],"master_rev":"217628560bfbe6e0ee7d5d5a3b2d9a5bd20975a00ba859526b0c7dace1e88b4b"}
```

<a id="op-publish-master"></a>

### PUBLISH_MASTER · 기준 개정 발행

**ADMIN** · target은 개정 ID · [목록](#directory)

미발행 ID, expected_rev=1, review_ids=[작성 결과의 master_rev], effective_ms=0을 보낸다. 새 Run을 만들 때 발행 버전을 선택한다. 기존 Run의 기준은 유지된다.

**args 필수** `review_ids, effective_ms` · **선택** 없음

입력 타입 · `review_ids` array · `effective_ms` integer

```json
{
  "id": "5f22ebb6-d0ea-4d8a-8598-c7b4352656dd",
  "op": "PUBLISH_MASTER",
  "target": "Pilot",
  "args": {
    "review_ids": [
      "7b26d2f5c82061750f779a23e06fb480e718de1674628ebbe95aba9fc554ac7f"
    ],
    "effective_ms": 0
  },
  "reason": "integration",
  "expected_rev": 1
}
```

**HTTP 200 응답**

```json
{"ok":true,"code":"OK","command_id":"5f22ebb6-d0ea-4d8a-8598-c7b4352656dd","applied_ms":0,"new_rev":2,"affected_ids":["Pilot"],"epoch":0,"event_refs":[],"master_rev":"7b26d2f5c82061750f779a23e06fb480e718de1674628ebbe95aba9fc554ac7f"}
```
