# Virtual Fab 연구 API · PARAMETRIC@1

외부 실험관리 클라이언트용 계약이다. 연구자가 사용할 입력은 설비 제어 설정과 측정 조건이며, 분석에는 공정 이후 공개된 관측을 사용한다. 전제는 같은 연구 영역에 발급된 역할별 토큰과 관리자가 개설한 호환 Run이다. 운영 중인 Fab에 예제 Lot을 자동 투입하지 않는다.

## 연결과 범위

기본 주소는 `http://127.0.0.1:8011/api`다. 모든 요청에 `Authorization: Bearer <token>`, POST에 `Content-Type: application/json`을 쓴다. 아래에서 `R`은 `/runs/{run}`이다. 시간은 가상 시계의 정수 ms다.

1. `GET /me`의 `actor, research_scope, roles, ops, model, master_rev, recipe_schema_version`을 확인한다. 연구 영역은 서버에서 고정한다. 토큰을 공유 문서나 요청 로그에 남기지 않는다.
2. `GET /runs` 중 하나를 선택한다. `GET R`에서 `id, ms, epoch, rev, status, master_rev, model, catalog_rev`와 Lot, 실험, EPS, Job, 장비, 보류, 공개 계측 목록을 읽는다. 현재 연구 프로필은 `PARAMETRIC@1` Run을 사용한다.
3. `GET R/masters`의 `flows`로 방문 순서를 확인한다. `GET R/parameter-catalog`는 전체 방문, `?step=M15.05`는 단일 Schema다. `GET /recipe-schemas`도 지원하며 특정 운전 기준이면 `?run=A`를 지정한다. `device_id, step_id, supported_routes, supported_tools, capability_ref, schema_hash, por_recipe_id, dynamic_recipe_enabled, unavailable_reason`을 확인한다.
4. 각 `parameter_defs` 항목의 `key, label, description, kind, unit, por_value, category, domain`과 Step의 `combination_constraints`를 읽는다. 정수와 소수는 min 이상 max 이하이며 min에서 resolution의 정수 배만큼 이동한다. 임의 실수는 반올림하지 않는다. enum은 values에 있는 표기만 허용한다. 추가 시간은 POR 대비 증분이다. 물류·인계 방문은 읽기 전용이다.

`GET R`의 `die_spec`은 운전 생성 시 고정한 M23 판정 기준 버전이다. `GET R/masters`는 `die_spec`과 `spec`을 반환한다. `spec`의 값은 하한·상한을 포함하는 배열이며 `null`은 해당 방향의 한계가 없음을 뜻한다. v2는 `{"vth_V":[2.25,2.45],"ion_uA":[110,null],"ioff_pA":[null,20],"ig_pA":[null,10],"ss_mVdec":[null,130]}`이다. Ig는 절댓값으로 판정한다. 버전 필드 없이 저장된 운전은 v1이다.

## N1 · 조건 검색, 비교, 등록

| 요청 | 사용법 |
|---|---|
| `GET /recipes?run=A&step=M15.05&status=RELEASED` | 호환 공통 목록. 활성 전 개정도 포함한다. `category`는 POR, STANDARD_SPLIT, EXPERIMENTAL이다. `q`는 ID·이름 부분 일치, `family, revision, condition_hash, process_type`은 일치 필터다. |
| `GET /recipes/{id}?run=A` | 이름, exact ID, family, revision, base, supersedes, rev, author, history, usage, 상태, 호환 정보, 해시와 설정을 확인한다. history와 usage는 각각 최대 100건이다. |
| `GET /recipes/{family}/revisions?run=A` | 동일 계열을 조회한다. 실제 배정에는 반드시 `@개정번호`까지 사용한다. |
| `GET R/recipes?step=M15.05`, `GET R/recipes/{id}` | 해당 Run에 고정된 항목과 catalog_rev를 확인한다. 신규 사용에는 `available=true`가 필요하다. |
| `POST /recipes/validate` | 변경값을 검증하고 동일한 기존 조건을 찾는다. 저장이나 설비 예약은 없다. |

목록은 `items`와 `next_cursor`를 반환한다. `after=0&limit=50`으로 시작해 다음 커서를 after로 보낸다. limit은 최대 200이다. `library_rev`는 공통 등록·중지·등록본 삭제 이력, `catalog_rev`는 Run별 활성화 개정이다. `rev`는 작업 대상 객체의 수정 번호다.

예를 들어 아래 본문을 validate로 보낸다. 숫자는 Schema 단위를 따르며 단위를 함께 적을 수도 있다.

```json
{"run":"A","step":"M15.05","base":"P-M15.05@1","overrides":{"main_s":{"value":99,"unit":"s"},"finish_s":125}}
```

`effective_parameters`는 고정 base의 미지정 값을 모두 상속한 전체 설정이다. `diff`에는 POR와 다른 키의 최종값이 들어간다. 두 개정을 비교할 때는 같은 Step·Schema인지 확인하고 전체 설정을 키별로 비교한다. `condition_hash`는 동일 조건 확인용이고 `content_hash`는 해당 문서 확인용이다. `match`가 있으면 해당 개정을 다시 조회해 재사용한다. 등록은 설정 유효성과 사용 가능성을 뜻한다. 성능이나 양산 적합성을 보증하지 않는다.

공통 명령은 `POST /recipe-commands`로 보낸다. 아래 예에서 id는 요청마다 새로 생성하고 네트워크 재전송에서만 본문 전체와 함께 재사용한다. 동일 계정의 같은 id로 다른 내용을 전송하면 KEY_CONFLICT다. 성공 시 `ok, code, command_id, new_rev, library_rev, recipe`를 받는다.

```json
{"id":"req-01","op":"CREATE_RECIPE_DRAFT","target":"D-demo","expected_rev":0,"reason":"두 시간 인자 비교","args":{"run":"A","base":"P-M15.05@1","overrides":{"main_s":99,"finish_s":125},"name":"시간 조합 A"}}
```

| op | 권한과 target | args와 처리 |
|---|---|---|
| CREATE_RECIPE_DRAFT | ENGR, 새 초안 ID, rev 0 | 위 예와 같다. 기존 실험 개정을 base로 `revise:true`를 주면 같은 family의 다음 개정이다. 생략하면 별도 계열이다. |
| UPDATE_RECIPE_DRAFT | 작성자 ENGR, 초안 | `{"overrides":{"finish_s":126}}` 또는 name. 직전 설정 일부를 변경하면 이전 검증·검토가 풀린다. |
| VALIDATE_RECIPE_DRAFT | 작성자 ENGR, 초안 | `{}`. VALIDATED 상태의 rev, content_hash와 match를 확인한다. |
| SUBMIT_RECIPE_REVIEW | 작성자 ENGR, 초안 | EQ_REVIEW 정책에서 `{"content_hash":"검증된 해시"}`를 보내 IN_REVIEW로 바꾼다. |
| RELEASE_RECIPE | EXPERIMENTAL_AUTO는 작성자 ENGR, EQ_REVIEW는 다른 EQ | 초안 ID와 현재 rev, 검증된 content_hash를 보낸다. 반환된 `recipe.id`가 RELEASED 개정이다. 원래 초안은 ARCHIVED가 된다. |
| RETIRE_RECIPE | 작성자 ENGR 또는 EQ, 등록된 실험 개정 ID | `{}`. 현재 rev로 요청한다. 같은 영역 전반에서 신규 선택을 중지한다. 이미 고정한 실행 이력은 보존된다. |
| DELETE_RECIPE | 작성 ENGR이 초안 또는 등록·중지 개정을 삭제한다. EQ는 등록·중지 개정을 삭제할 수 있다. | `{}`. 상세의 `can_delete`와 최신 rev를 확인한다. 삭제하면 DELETED로 전환되며 기존 실행 이력은 유지된다. |

기본 조회에서는 삭제본과 등록 시 보관한 초안이 빠진다. `status=DELETED` 또는 `status=ARCHIVED`로 별도 조회한다. 새 신청에는 `available=true` 개정만 사용한다.

## N2 · Run 활성화와 배정

Run 명령은 같은 형식으로 `POST R/commands`에 보낸다. ENGR가 `ENABLE_RECIPE`를 호출한다. target은 Run ID, expected_rev는 방금 읽은 **catalog_rev**, args는 `{"recipe":"X-…@1"}`이다. 활성화 후 `GET R/recipes/{id}`로 다시 확인한다. POR와 표준 Split은 처음부터 활성이다. 다른 Run에서 같은 개정을 쓸 때도 활성 여부를 따로 확인한다.

`POST R/doe`는 배정 미리보기다. 동일 Step 두 인자 2×2는 네 조합을 먼저 각각 조회·등록·활성화하고 네 개의 exact ID를 한 배열로 보낸다. 여러 Step은 factors의 서로 다른 키로 보낸다. 아래는 두 수준 예다. 실제 조회한 가용 ID로 치환한다.

```json
{"lot":{"profile":"FULL","qty":4,"prior":false},"factors":{"M15.05":["P-M15.05@1","X-…@1"]},"repeats":2,"shuffle":true,"seed":101,"start":1}
```

seed는 배정 순서를 위한 값이다. 1~4 Step, Step당 서로 다른 2~6수준, Lot당 최대 25장이다. 기존 WIP는 lot을 `{"id":"기존Lot","slot_rev":현재번호}` 형태로 지정하고 아직 작업되지 않은 방문과 배정 가능한 UID를 확인한다. `need`는 수준 수의 곱에 반복 수를 곱한 값이다.

## N3 · 실험과 진행

1. ENGR가 `APPLY_LOT`에 새 실험 ID, rev 0, args `lot, slot_rev, title, objective, rows`를 보낸다. 행에는 `step, recipe, target`만 사용한다. 신규 Lot은 slot_rev 0, `create={"qty":4,"plan_rev":"FULL","carrier":"C-L1"}`을 추가하고 미리보기의 W01을 L1-W01로 바꾼다. 기존 Lot은 create 없이 실제 slot_rev와 UID를 쓴다.
2. `GET R`의 `experiments[실험ID]`를 읽고 ENGR가 `APPROVE`에 현재 실험 rev와 `decision="APPROVE", content_hash=실험.hash`를 보낸다. 이 해시는 승인할 실험 전체를 가리킨다.
3. ECO가 `ISSUE`에 승인 후 실험 rev와 `approval_ids=[실험.hash], expected_revs=실험.lot_revs`를 보낸다. `GET R/eps`에서 지시를 확인한다. 중간에 변경되면 현재 상태를 다시 확인한다.
4. OP는 투입 대기 Lot에 `RELEASE_LOT`을 실행한다. target은 Lot ID, rev는 Lot의 현재 rev, args는 `plan_rev, ready_ms`다. 이미 진행 중인 Lot은 다시 투입하지 않는다.
5. OP가 `ADVANCE`에 Run ID, 최신 Run rev, 본문 최상위 epoch, args `{"until":400000000}`처럼 현재 이후의 절대 시각을 보낸다. 시간 진행은 Run 전체에 영향을 준다. `GET R/clock`에서 진행 상태와 보류를 확인한다. 예외는 운영 담당자가 처리한다.

## N4·N5 · 당시 조건과 공개 결과 연결

- `GET R/trace?lot=L1&step=M15.05`의 완료된 행을 `uid, step, id, completed_ms`로 구분한다. `recipe, params, condition_hash, content_hash, por_recipe_id, tool, trial_eps`를 보존한다. `uid, recipe, condition_hash, as_of, after, limit`도 지원한다. 한 페이지 최대 1,000행이다.
- `GET R/inline?step=M15.08&metric=loss_obs`에서 `source_condition_hash, source_effective_parameters, uid`를 실제 Job에 연결한다. 같은 필터를 JSON으로 `POST R/inline.csv`에 보내 내보낸다.
- `GET R/observations?sample={id}`, `GET R/export.csv?sample={id}`, `GET R/m23-summary?lot=L1`, `GET R/m23-summary.xlsx`로 측정과 최종 결과를 읽는다. `GET R/yield?group_by=recipe&source_step=M15.05`는 조건별 집계다. 공개 시각 이전에는 관측이 없다. 다른 Step의 조건과 최종 결과는 Wafer UID를 따라 연결한다.
- 후속 실험은 이전 조건을 대조군으로 남기고 변경할 값만 정해 검색부터 반복한다. 설비, 시간, 재측정 여부와 공통 조건을 확인하고 충분한 반복을 확보한다.

오류 응답의 `code`를 확인한다. TYPE, UNIT, ENUM, UNKNOWN_PARAMETER, PARAMETER_RANGE, PARAMETER_RESOLUTION, PARAMETER_COMBINATION이면 Schema에 맞게 입력을 고친다. DUPLICATE_CONDITION은 existing을 조회한다. STALE, DRAFT_CHANGED는 최신 rev와 내용을 다시 검토한다. RECIPE_INCOMPATIBLE, RECIPE_NOT_ENABLED, RECIPE_RETIRED, INVALID_FLOW는 대상과 사용 가능 여부를 확인한다. CONDITION_CONFLICT는 UID·Step별 중복을 정리한다. DOE_CAPACITY는 need와 available을 확인한다. 접근은 할당된 영역, 역할과 공개된 관측에 한정한다.

## 실행 예제

제공된 `research_client.py`는 Python 3.11 표준 라이브러리와 HTTP만 사용한다. 비어 있는 전용 시험 Run A, 자동 등록 정책, 역할별 환경 변수 `FAB_ENGR`, `FAB_ECO`, `FAB_OP`를 준비한다. 아래 실행은 실제로 새 Lot을 신청하고 운전 시간을 진행한다.

```bash
python research_client.py http://127.0.0.1:8011 A Demo
```

라이브러리로 쓸 때 `Client.library`는 목록 순회, `Client.condition`은 기존 조건 검색과 필요한 등록·활성화, `Client.experiment`는 실험 진행을 수행한다. 검토 정책이면 초안 제출에서 대기하며 EQ 승인 이후 다시 조회한다. 첫 결과에서 실험 개정 ID를 골라 `follow_up(url, "A", tokens, "Next", original_id, {"finish_s":127})`로 대조군과 후속 조건을 실행할 수 있다. tokens 순서는 ENGR, ECO, OP다. 예제는 정상 운전 흐름용이다. 응답 유실에 대비한 운영 클라이언트는 전송 전에 요청 ID와 본문을 보관한다.

통합 확인 범위는 첫 Run의 4장, 후속 2장, 두 번째 Run의 2장과 공동 개정 재사용, 계측·최종 결과 조회, 공개 자료 내보내기다. 이 규모로 조건의 우수성을 판정할 수 없다.
