# HTTP API와 명령 계약

[프로젝트 안내](../README.md) · [시험 결과와 예제](../results/README.md)

[설계와 분석](#설계와-분석-api) · [Lot별 신청](#lot별-신청-api) · [ENGR 초안과 공정 추적](#engr-초안과-공정-추적-api) · [가동률과 분기](#가동률-계측-대조와-분기-api) · [공동 실험](#공동-실험과-변경-명령)

## HTTP 계약

`Authorization: Bearer <token>`과 JSON을 사용한다. `GET /api/me`로 역할, 지원 명령, 기본 master_rev를 확인한다. 원본 54개 명령 중 48개와 확장 명령 12개를 지원한다. 계정과 전체 DB 백업은 로컬 CLI에서 처리한다.

- `CREATE_RUN`의 선택 필드 policy로 제약 우선, FIFO, EDD, SPT를 선택한다. Run 조회의 `dispatch`에서 후보 순서와 Q 여유를 확인한다. OP는 `PRIORITY`로 HOT 지정과 납기 설정·해제를 할 수 있다. [필드와 동작](DISPATCH.md) 및 [배정 회귀 시험](../tests/test_dispatch.py)을 참고한다.
- OP는 Run을 대상으로 `SET_INTAKE`로 재공 상한과 신규 정기 투입을 설정한다. `BOOK_INTAKE`로 입고한 Lot을 예약하고 `CONTROL_INTAKE`로 일시정지, 재개, 정기 종료, 개별 예약 취소를 처리한다. [요청 예시와 대기 규칙](INTAKE.md)을 참고한다.
- OP는 `RELEASE_LOT`에 `auto_split: true`를 추가해 M19 자동 분할을 승인한다. EQ는 `SET_AUTO_PM`의 target에 MET-01, expected_rev에 현재 장비 개정, args에 `{"enabled": true}` 또는 `{"enabled": false}`를 보낸다. 장비의 automatic_services에는 시작과 종료 시각, 직전 누적량, 설정자가 남는다.
- Run 조회의 `flow`에는 status와 waits가 포함된다. 각 항목은 lot, reason, resources, owners를 제공한다. `STEP` 대상 사건이 없으면 NO_NEXT 응답에 flow도 포함된다. [생산 운전 시험](../tests/test_production.py)을 참고한다.

- `GET /api/runs`와 `POST /api/runs`로 운전을 조회하고 생성한다. CREATE_RUN의 target은 새 ID, expected_rev는 0, args에는 master_rev, mode=DYNAMIC, seed를 준다.
- `GET /api/runs/{run}`에서 현재 상태와 개정을 읽는다. `POST /api/runs/{run}/commands`에 id, op, target, expected_rev, reason, args를 전송한다. 시계 제어는 epoch도 필요하다. 동일 ID·동일 본문은 최초 응답을 사용한다. 변경된 본문은 KEY_CONFLICT다.
- 하위 조회는 `lots`, `jobs`, `experiments`, `eps`, `equipment`, `holds`, `moves`, `vehicles`, `masters`, `events`, `audit`, `results`, `yield`, `observations`, `curves`를 지원한다. 결과의 as_of는 가상 ms다. `observations`는 uid, lot, experiment, step, tool, recipe, eps, sample로 필터링한다. 목록의 next_cursor를 after로 넘긴다. 현 구현은 숫자 커서여서 변경 중 목록의 고정 watermark 페이지 조회가 남아 있다.
- `results`의 공개 항목 id를 sample로 URL 인코딩한다. `curves?sample=...&index=310`은 기준 Die 순서상 중심 위치다. `export.csv?sample=...`은 해당 Wafer 방문의 공개 행을 반환한다. CSV 다운로드도 요청 시 계정을 확인한다.
- 현재 지원하는 각 명령의 실제 인자는 [시나리오](../tests/scenario.py)와 [브라우저 호출](../virfab/app.js)에 있다. Plan은 변경 Recipe 사전과 방문 순서, 중단 위치를 받는다. Split은 원본 Lot별 또는 그룹별 대상 UID 목록과 Recipe 및 장비 제한을 받는다.
- Run의 `stations`에는 장비와 Stocker별 capacity, free와 칸별 slots가 있다. OP의 `MOVE`는 target에 FOUP ID, expected_rev에 소속 Lot의 개정, args에 from, to, slot_rev를 넣는다. 수동 목적지는 동일 구역 Stocker로 제한한다. 응답의 move_id로 `moves`에서 예약을 찾는다. `CANCEL_MOVE`는 반송 ID와 해당 반송 개정을 사용하고 args.move_id도 같은 ID를 지정한다. 보관 후 `RESUME_LOT`은 Lot ID와 개정을 사용한다.
- EQ의 차량 명령은 target에 차량 ID, expected_rev에 차량 개정을 사용한다. `FAIL`은 scope=OHT, cause, affected에 현재 반송 ID 목록을 보낸다. 유휴 차량은 빈 목록을 사용한다. `REPAIR`에는 repair_record를, `QUALIFY`에는 scope=OHT와 test_result=PASS를 지정한다. [반송 시험](../tests/test_transport.py)에 호출 예가 있다.
- 장비 고장의 `FAIL`은 scope=TOOL, cause와 affected를 받는다. 가동 중이면 affected에 현재 Job ID 하나를 넣고 유휴 상태면 빈 배열을 보낸다. 장비의 최신 rev로 `REPAIR`와 `QUALIFY`를 순서대로 수행한다. 가동 중 고장은 QA가 작업의 마지막 interruptions 항목에 있는 hold ID를 target과 hold_id에 넣고 해당 보류의 rev와 evidence로 `RELEASE`한다. [중단 및 복원 시험](../tests/test_recovery.py)에 예가 있다.
- `RELEASE_LOT`의 선택 인자 `handoff`는 AUTO 또는 MANUAL이다. 수동 `FAB_OUT`은 Lot 개정과 manifest, slot_rev, approval을 받는다. `RECEIVE`는 Lot과 같은 ID를 쓰는 `lot.transfer`의 개정과 scan, manifest_rev를 받는다. manifest와 scan은 각각 carrier와 UID별 slot_map으로 구성한다. 스캔 불일치는 HTTP 409 SCAN_MISMATCH와 함께 시도와 격리를 저장한다. 재대조는 최신 transfer.rev와 새 명령 ID를 사용한다.
- 확장 명령 `SET_DUMMY`는 EQ가 장비에 slot, status, limit을 지정한다. `REVIEW_REWASH`는 QA가 Lot에 uid, lower_nm, loss_nm, evidence를 지정한다. 원본 ZIP의 계약표는 유지했다.
- 기본 FULL에서 CREATE_LOT의 grade와 RELEASE_LOT의 sort_stops는 선택 인자다. SPLIT·MERGE 후 record_id를 대상으로 `SCAN_SORT`에 moved와 scan을 보낸다. 첫 스캔 및 재대조는 moved가 빈 목록이다. 불일치는 409로 응답하면서 STAGED 위치와 스캔 기록을 저장한다. `CANCEL_SORT`는 첫 이동 전 취소, `RESUME_LOT`은 검토 후 진행 명령이다. Wafer 대상 처분의 expected_rev는 현재 소속 Lot의 개정을 사용한다. [재편·처분 예제](../tests/test_sorting.py)와 [Chamber 고장 예제](../tests/test_pvd.py)를 참고한다.
- M15의 `IMPORT_STATE`에서 model_rev=F07-UID@1, units=F07, prior=FW-01 또는 FW-02를 지정하고 필요하면 fail_uid를 추가한다. `GET /api/runs/{run}/p2?experiment={id}&as_of={ms}`는 발행된 P2 실험의 군별 집계를 반환한다. 공개 기록의 obs_id와 rev를 대상으로 `REQUEST_REMEASURE`는 metric, repeat_id, reason을, `CORRECT`는 supersedes(현재 version), reason, evidence(source, unit, value)를 받는다. [P2 시험](../tests/test_p2.py)에 호출 예를 제공한다.

### 설계와 분석 API

- `EDIT_MASTER`의 base_rev에 현재 Run의 기준 개정, change_set에 순서가 있는 행 목록을 넣는다. EMPTY, TOOL, STOCKER, MOVE, REMOVE, LINK, FLOW, RECIPE, CELL을 지원한다. [설계 통합 시험](../tests/test_design.py)에 각 형식과 발행 절차가 있다.
- `IMPORT_STATE`의 source가 LOT_OUTPUT이면 source_lot과 source_rev를 지정한다. 대상 uid_map, model_rev와 units는 F08 입력 규칙을 따른다.
- `EDIT_SPLIT` 행에 `"conditions": {"M05.02":"GOX84@1","M10.01":"RTA45@1"}`을 추가할 수 있다. 같은 방문을 행의 recipe와 중복 지정할 수 없다.
- `GET /api/runs/{run}/yield?group_by=recipe&source_step=M21.01&metric=ion_uA`는 해당 방문에 실제 적용된 조건별로 공개된 M23 Die를 집계한다. results와 같은 필터 및 as_of를 지원한다.

### Lot별 신청 API

`APPLY_LOT`은 엔지니어가 실험 ID를 target, expected_rev를 0으로 보내는 신규 신청 명령이다. args에 lot, slot_rev, title, objective와 rows를 넣는다. 각 행은 step, recipe, 원래 Slot 순서의 UID 배열 target으로 구성한다. 기존 Lot은 현재 slot_rev를 쓴다. 신규 입고를 함께 요청할 때는 slot_rev를 0으로 두고 create에 qty, carrier, plan_rev를 지정한다. M15 P2는 선택 필드 prior에 FW-01 또는 FW-02를 넣는다.

- `APPLY_LOT`과 공통 Plan의 `SUBMIT`은 기본적으로 예약과 배정까지 처리해 `ALLOCATED`로 저장한다. 배정자는 `SYSTEM`이며 신청자와 감사 기록의 실행 계정은 유지된다. 응답의 `new_rev`와 최신 실험의 `hash`를 사용해 신청자가 `APPROVE`한 후 ECO가 `ISSUE`한다. Lot 조건 변경은 `REVISE`, 공통 Plan 개정은 개정안의 `SUBMIT`에서 자동 배정한다.
- 기존 단계별 API를 사용하는 클라이언트는 `APPLY_LOT` 또는 `SUBMIT`의 args에 `"allocation": "manual"`을 추가하고 기존 `RESERVE`, `ALLOCATE`를 호출한다. 공동 참여 실험도 이 방식으로 제출 상태에 두고 주관 실험의 `SUBMIT`에 `joint`로 참여 ID 목록을 보낸다. 기존 제출·예약 상태에서 자동 배정으로 전환하는 명령은 `AUTO_ALLOCATE`다. [권한과 자동 배정 시험](../tests/test_engineer.py)을 참고한다.
- Lot의 trial_ids는 연결된 신청, trial_route는 회차 분리 전 경로, trial_jobs는 EPS별 UID와 실행 작업의 연결이다. 발행본의 visit_id는 원래 방문 ID다. 관측에는 해당 UID에서 실행된 trial_eps와 trial_jobs를 같은 순서로 기록한다.

### ENGR 초안과 공정 추적 API

- `GET /api/runs/{run}/notebook`은 현재 ENGR 계정의 저장본을 반환한다. 같은 주소에 `POST`로 id, rev, body를 전달한다. 새 저장본의 rev는 빈 문자열이며, 수정·삭제 시 저장 응답의 rev를 쓴다. body를 null로 보내면 삭제한다. 개정 충돌은 `DRAFT_CHANGED`로 반환한다. [저장 형식과 검증](../virfab/notebook.py)을 참고한다.
- `APPLY_LOT`의 선택 필드 copies에는 추가 신청마다 id, lot, slot_rev를 넣는다. 자동 배정하는 기존 Lot에만 허용한다. 각 Lot의 UID는 같은 Slot으로 매핑하며 하나라도 실패하면 신청 전체를 취소한다. draft에 현재 초안의 id와 rev를 지정하면 성공한 신청과 같은 트랜잭션에서 초안을 삭제한다.
- `GET /api/runs/{run}/journey?lot=L`은 현재 경로, 단계별 소요 시간, 후보 장비와 완료 예상을 반환한다. `GET /api/runs/{run}/wafer?uid=L-W01`은 해당 UID의 계보, 실적, 변경 이력과 공개된 관측을 반환한다. 시각과 소요 시간은 가상 밀리초 단위다. [시험 예시](../tests/test_workspace.py)에서 응답 사용법을 확인한다.

### 가동률, 계측 대조와 분기 API

경로는 `/api/runs/{run}/` 기준이다. [통합 시험](../tests/test_monitoring.py)에 권한·오류·복구 사례가 있다.

- `GET utilization?tool=FGA-01&from_ms=0&to_ms=5000000`으로 단일 장비를 조회한다. tool을 생략하면 전체 장비 집계, to_ms를 생략하면 현재 시각까지 조회한다. 상세 동작은 after로 건너뛸 행 수를 지정한다.
- `GET coverage?experiment=Compare`는 최초 EPS 기준으로 집계한다. lot, uid, step, as_of로 범위를 줄일 수 있다. `GET statistics?x=vth_V&y=ion_uA&time=published_ms`는 공개된 M23 관측을 집계한다. experiment, lot, uid, tool, recipe, eps, as_of를 선택할 수 있다.
- `POST inline`, `POST inline.csv`, `POST inline.xlsx`에서 필수 step과 metric을 지정한다. [필터와 저장본 요청 예시](INLINE.md)를 참고한다.
- `SAVE_ANALYSIS`의 target은 분석 ID이며 expected_rev는 해당 ID의 마지막 버전이다. 최초에는 0이다. args에 as_of, filters와 metric_rev 값 `M23-DIE@1` 또는 `INLINE@1`을 넣는다. `GET analyses`에서 M23 목록을, `GET analyses?metric_rev=INLINE%401`에서 Inline 목록을 확인한다. 조회 시 id, rev를 함께 지정하면 저장한 결과를 조회한다.
- 정지 상태에서 Run ID와 현재 개정으로 `CHECKPOINT`에 checkpoint_id, `FORK`에 checkpoint_id와 new_id를 보낸다. `GET checkpoints`에 id를 지정하면 저장한 시점의 상태를 확인한다. 물성과 미래 사건 목록은 응답에서 제외한다.

### 공동 실험과 변경 명령

자세한 요청 예는 [발행 회귀 시험](../tests/test_issuance.py)에 있다. 기존 명령의 target은 실험 ID, expected_rev는 해당 실험의 현재 rev다.

- `EDIT_MASTER`의 FLOW 행은 first부터 last까지의 구간에 선택 필드 visits로 Step ID 배열을 받는다. `EDIT_PLAN`은 flow에 실험의 전체 Step ID 배열, stops에 방문 후 보류할 위치 배열을 받는다. 위치는 0부터 센다.
- `EDIT_SPLIT`에서 한 Lot을 분할하려면 원본 lot이 같은 행을 2~3개 보낸다. 각 행에 group_id, 원본 Slot 순서의 UID 배열 target, 새 Lot과 FOUP을 담은 `destination` 객체(`id`, `carrier`), step과 tools를 지정한다. 예비 행은 `group_id`를 `SPARE`, `spare`를 true로 두고 조건을 비운다. 발행 후 원본은 lots, 발행 대상은 issued_lots, 예비 Lot은 spare_lots에서 확인한다. 실험군별 수율은 `group_by=group_id`로 조회한다. [공정·편성 회귀 시험](../tests/test_planning.py)에 요청 예가 있다.
- `RESERVE`의 joint는 제출된 참여 실험 ID 목록이다. `CO_APPROVE`에서는 participant에 참여 실험 ID, content_hash에 주관 실험의 hash를 넣는다. `ISSUE`의 approval_ids에는 주관 승인 ID와 co_approvals의 각 승인 ID를 모두 포함한다.
- `CREATE_EXP`의 read_samples에 공개 관측 묶음 ID를 전달하면 REFERENCED 상태가 된다. `results`와 `observations`의 experiment 필터가 JOINT와 READ를 반영한다. 원시 관측의 experiment는 발행 당시 대표 실험을 유지하며 experiments에는 실행 권리를 가진 실험이 기록된다.
- `REVISE`의 affected는 Job ID 배열, patch는 Job ID별 recipe 또는 tools 변경 사전이며 reason은 변경 사유다. 실험의 change에 별도 개정안이 생성된다. `SUBMIT`에는 change.version과 기존 split_rev, `ALLOCATE`에는 현재 실험 rev와 change.after를 보낸다. `APPROVE`에는 change.hash를 사용하며 선택 필드 valid_until로 작업별 승인 만료 절대 시각(ms)을 지정할 수 있다. `ISSUE`에는 change.hash를 담은 approval_ids와 change.job_revs를 expected_revs로 보낸다. 한 건이라도 만료되거나 장비 자격이 없으면 전체를 거절한다.
- `REQUEST_CANCEL`은 jobs와 Job ID별 impact(DETACH 또는 CANCEL)를 받는다. `CONFIRM_CANCEL`은 change.hash를 담은 approvals와 change.job_revs를 받는다. 변경·취소 검토 중 `CANCEL`과 `RETURN`은 검토안에 적용된다.
