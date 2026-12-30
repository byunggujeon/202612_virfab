# Virtual Fab HTTP API 명세

**2026-12-30 · 개발자 전용 · 빌드 7c46a17933754dac** · [명령 72개](API-commands.md) · [모델 및 RMS](RMS.md) · [연구 계정 전용 계약](RESEARCH_API.md)

## RMS 추가 계약

이 절은 아래 2026-12-27 기본 계약에 우선한다. 인증된 공통 API 6개 메서드·경로와 Run 조회 4개를 추가한다. 여기서 R은 `/api/runs/{run}`이다. 신규 공통 명령은 7개, 기존 Run 명령 경로에 추가한 명령은 1개다.

| 메서드와 경로 | 요청과 응답 |
|---|---|
| GET `/api/recipe-schemas` | 기본 Master 또는 `run, master_rev` 기준. `step`을 지정하면 단일 객체, 생략하면 model과 items를 반환한다. |
| GET `/api/recipes` | 공통 목록과 `policy, library_rev, catalog_rev, next_cursor`. `run, step, process_type, category, status, family, revision, q, condition_hash, after, limit` 지원. `scope, model, device_id, recipe_schema_version, master_rev`를 주면 권한과 호환성을 확인한다. |
| GET `/api/recipes/{id}` | 표준 또는 공통 자산 상세. `?run=A`로 확인하면 해당 Run의 binding과 usage를 볼 수 있다. 등록 전 문서는 작성자 및 검토 중인 EQ에 한한다. |
| GET `/api/recipes/{family}/revisions` | 계열별 개정 목록. family는 @ 앞 부분이다. |
| POST `/api/recipes/validate` | `base, overrides, step?, run?`. 저장 없이 valid, 전체 설정, 조건·스키마 해시, 기준과의 차이와 기존 match를 반환한다. |
| POST `/api/recipe-commands` | 등록 업무의 독립적인 명령 및 재전송 경로. [명령 계약](API-commands.md#rms) 참조. |
| GET `R/parameter-catalog` | Run 전용 Schema. `?step=M15.05` 지원. |
| GET `R/recipes` 및 `R/recipes/{id}` | Run에 고정된 표준과 활성화 이력. 중지 개정의 enabled가 참이어도 available은 거짓이다. |
| GET `R/trace` | 완료된 UID별 장비, Step, Job, 시각, 조건과 해시, EPS. `lot, step, uid, recipe, condition_hash, as_of, after, limit` 지원. |

기본 목록은 ARCHIVED 및 DELETED를 제외한다. `status=ARCHIVED`는 등록 당시 원본 초안, `status=DELETED`는 삭제 이력을 반환한다. 상세의 `can_delete`가 true일 때만 삭제 버튼을 제공한다. 삭제된 초안은 작성자만, 삭제된 등록 개정은 해당 영역에서 조회할 수 있다. Run의 `enabled`는 기존 바인딩 존재 여부를 가리킨다. 새 실험 가능 여부는 `available`을 사용한다.

`GET /api/me`은 research_scope와 recipe_schema_version을 포함한다. `POST /api/runs`의 신규 선택지는 `args.response="PARAMETRIC@1"`이다. 기존 모델의 505개 조건은 내부 계정으로 `GET /api/recipes?model=F08` 또는 `LINKED@1`, `LINKED@2`에서 원본 ID로 조회한다. 레거시 조회에 run을 함께 보내지 않는다. Run 없는 등록에서는 기본 Master와 해당 영역을 사용한다.

일반 계정은 `GET /api/recipes?run=A&step=M16.01&q=M16.LOW%401`로 대응 공통 개정을 조회한다. Step과 기존 ID를 함께 검색하면 `S-M16.01-C1@1`의 `diff`에 `rf_W=280`이 표시된다. `legacy_ids`는 기존 검색명 배열이고 `alternative=true`는 결과·효과 지정 대신 독립 제어값으로 실행하는 개정이다. 두 필드는 내부 표시용이며 기존 ID를 PARAMETRIC의 실행 명령에 직접 보내지 않는다. 제한 프로필에는 두 필드와 기존 ID 검색을 제공하지 않는다.

원본 단독 조회는 `GET /api/recipes?model=F08&step=M16.01&q=LOW`를 사용한다. `master_rev`를 전달하면 해당 발행본을 따른다. 기존 ID, 조건명, 설정식과 대응 공통 ID를 대소문자 구분 없이 검색한다. 목록과 상세의 `classification`은 POR 또는 [변경 조건 분류](RMS.md#공개-설정과-내부-대응)다. `parametric_id`는 대응 개정 ID이며 별도 발행한 비표준 조건에 대응 정보가 없으면 null이다.

신규 Run의 `masters, doe, experiments, eps, jobs, inline, observations, export.csv`는 exact 개정을 따른다. UID별 미리보기·실험 행은 Step, Recipe, 대상만 받는다. Inline의 source_condition_hash와 source_effective_parameters는 제조 방문 기준이다. 연구 계정에서 journey와 wafer는 완료된 trace 형식이다. 일반 계정도 신규 Run의 yield-screen, yield-plan, yield-experiment.xlsx를 호출할 수 없다.

제한 프로필은 `GET /api/me`와 배정 영역의 Run·RMS만 조회한다. 서버가 Run 내부 필드, 미래 이벤트, 모형 계수, 물성 원본을 응답에서 제거한다. 내부 비교, study, notebook, 진단, 범용 로그, checkpoint와 연결 export도 제한한다. 같은 영역 내부의 등록 설정·사유와 실험 설명은 공유될 수 있으므로 기밀을 적지 않는다. 거절은 FORBIDDEN 또는 NOT_FOUND다. 역할과 허용 목록 양쪽을 통과해야 한다. 전체 공개 계약·예제·예외 처리는 [연구 문서](RESEARCH_API.md)에 수록했다. [실제 요청과 응답 발췌](../results/tests/rms_requests.json)는 내부 시험 전용이다.

## 기존 모델과 공통 API

**2026-12-27 · Python 3.11 · 기준 빌드 `6806ff0a9564ec5f`**
[프로젝트 안내](../README.md) · [개발 명세](../Virtual_Fab_Spec_v1.0.md) · [명령 상세 사전](API-commands.md) · [시험 결과와 예제](../results/README.md)

HTTP 클라이언트를 작성하는 개발자와 연동 AI를 위한 문서다. 기본 주소는 `http://127.0.0.1:8011/api`다. **조회는 경로별로 호출하고, 운전 변경은 공통 명령 경로에 `op`를 보낸다.** Run 생성, 개인 초안, 이력 삭제에는 각각 전용 진입점이 있다. 계정 관리와 DB 백업·복원은 [로컬 CLI](ADMIN.md)에서 수행한다.

| 하려는 일 | 읽을 곳 |
|---|---|
| 설치 후 첫 요청 | [접속과 인증](#connect) → [실행 가능한 4장 실험](#demo) |
| 특정 기능 찾기 | [메서드·경로 54개](#paths) · [64개 op와 역할](API-commands.md#directory) |
| 상태 변경과 재시도 | [명령 형식과 개정](#write) · [실험 ID 중복과 장애 대응](#errors) |
| 생산 운영 연동 | [객체·목록·시각](#read) · [자동 투입·장비·배정](#ops) |
| Lot별 실험과 공통 Plan | [신청·발행·변경](#eco) · [초안과 DOE](#draft) |
| 원시 데이터와 분석 | [계측·전기검사](#data) · [Inline·SPC](#inline) · [분석·개선 실험](#analytics) |
| 외부 파일과 관리 | [CSV·XLSX](#files) · [저장·복구 지점·이력 삭제](#admin) · [검증](#tests) |

**대조 기준** · 실제 [HTTP 처리기](../main.py), [저장소와 조회 분기](../virfab/store.py), [명령 검증](../virfab/commands.py)이 기준이다. 원본 ZIP의 계약표는 초기 설계다. 현재 지원 여부는 `GET /api/me`의 `ops`와 이 문서를 대조한다. HTTP 경로에 `/v1` 접두어는 없다.

<a id="connect"></a>

## 1. 접속과 인증

실습용 빈 DB를 쓸 때만 아래 예를 실행한다. 세 명령은 프로젝트 루트에서 실행한다. 계정 생성 시 출력되는 토큰을 클라이언트 터미널에서 입력한다. 같은 DB의 같은 이름으로 계정을 다시 만들면 기존 토큰과 역할이 교체된다. 서버가 이미 실행 중이면 다른 포트와 DB를 쓰고 클라이언트 주소도 함께 바꾼다.

```bash
uv sync --frozen
uv run main.py --db api-demo.db account api_demo ADMIN ENGR ECO OP EQ QA VIEW
uv run main.py --db api-demo.db serve --port 8011
```

```bash
read -rsp 'Virtual Fab token ' VF_TOKEN
echo
export VF_TOKEN
export VF_API=http://127.0.0.1:8011/api
curl -sS -H "Authorization: Bearer $VF_TOKEN" "$VF_API/me"
curl -sS -H "Authorization: Bearer $VF_TOKEN" "$VF_API/runs"
```

- 모든 API에 `Authorization: Bearer <token>`을 보낸다. 브라우저 정적 자산에는 인증이 필요 없다. 로그인·토큰 갱신용 HTTP 경로는 없다. 운영 계정은 업무별 권한만 부여한다. 토큰을 URL, 로그, 소스에 기록하지 않는다.
- GET은 URL 쿼리, POST는 `Content-Type: application/json`과 UTF-8 JSON 객체다. `Content-Length`는 1~1,000,000바이트다. 본문 없는 POST, 최상위 배열, 청크 전송은 사용하지 않는다. GET의 빈 값은 제외되며 중복 키는 마지막 값만 남는다. 배열 조건은 지원되는 POST를 쓴다.
- 성공 응답은 생성도 HTTP 200이다. 일반 응답은 `application/json; charset=utf-8`과 `Cache-Control: no-store`다. 조회 성공에는 `ok`가 없는 경우가 많으므로 HTTP 상태를 먼저 본다. 파일은 [다운로드 계약](#files)을 따른다.
- 경로와 쿼리 값은 각각 UTF-8 URL 인코딩한다. 필드명, ID, 명령명은 대소문자를 구별한다. Run·실험·Lot·명령 ID 등의 일반 식별자는 Python `re.fullmatch(r"[\w][\w.@-]{0,95}", x)`다. 한글을 쓸 수 있다. Job ID와 sample은 서버가 준 문자열 전체를 사용한다.
- 일반 정수 검증의 기본 범위는 0~9,223,372,036,854,775,807이다. JSON true/false는 정수가 아니다. 자바스크립트에서는 안전한 정수 범위 안의 값을 사용한다. 가상 시간은 Run 시작 기준 밀리초, `audit.utc`·초안 `updated`는 실제 UTC 시각이다. 필드의 `?`는 생략 가능을 뜻한다. 명시적으로 허용한 값만 null로 보낸다.

### 역할과 계정

`GET /api/me`는 `actor` 문자열, `roles` 문자열 배열, 해당 계정에 허용된 `ops` 배열, 기본 마스터 해시 `master_rev` 및 `model`, `p2_model`을 준다. 모든 활성 계정이 VIEW를 가지며 같은 설치의 Run을 조회할 수 있다. 업무 명령은 대상 상태·서명자도 검사한다. 기존 역할 PI·PNA·참여 PI는 ENGR로 해석한다.

| 역할 | 범위 |
|---|---|
| VIEW | 공개 관측과 상태 조회, 분석·비교·미리보기·파일 생성 |
| ENGR | Lot 신청, Plan, 승인, 개인 초안, 계측 재시도와 분석 저장 |
| ECO | 실험 발행·개정 발행·철회 확정 |
| OP | 투입·배정, 시계, 이동·재편·인수 |
| EQ | 장비 정비, 모델, 고장·자격, 기준 개정 작성 |
| QA | 보류·처분과 측정 검토, 재세정 승인, 분석 저장 |
| ADMIN | Run 생성, 기준 발행, 감사·이력 관리, 복구 지점·분기 |

ADMIN도 다른 업무 역할을 별도로 받아야 한다. SYSTEM은 내부 처리 주체다. 역할을 여러 개 가진 경우 명령 사전에서 `/`로 구분한 역할 중 하나면 된다. 추가 권한과 신청자 검사는 해당 명령에서 확인한다.

<a id="demo"></a>

## 2. 4장짜리 Lot을 신청해 M23 수율까지 확인하기

신규 Run의 `model`은 `F08-UID@2`다. 기존 `F08-UID@1` Run의 실행·복원·분기에는 생성 시점 계산식이 유지된다. `statistics`, `study`, `yield-screen`과 운전 비교의 `sources`에서 `base_model`로 F08 버전을 확인한다. `model`은 LINKED를 선택한 경우 확장 버전을 나타낼 수 있다. 같은 UID를 짝지을 때 두 버전이 모두 일치해야 한다. 아래 수치는 신규 Run 기준이다.

앞 절에서 `VF_TOKEN`을 설정한 터미널에서 Python 3.11로 실행한다. 표준 라이브러리만 사용한다. **실행할 때마다 새 Run 하나와 실험 이력이 저장된다.** 기존 운전과 분리된 실습 서버를 사용한다. 짧은 M20 경로에서 2장은 기본 N₂, 2장은 FGA를 적용한다. 발행은 실제로 반환된 승인 ID와 개정을 사용한다. 응답을 잃은 상황의 재시도는 [4절](#write)을 따른다.

```python
import json
import os
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8011/api"
TOKEN = os.environ["VF_TOKEN"]
run = "Api-" + uuid.uuid4().hex[:10]
R = "/runs/" + run

def api(path, body=None):
    headers = {"Authorization": "Bearer " + TOKEN}
    raw = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        raw = json.dumps(body, allow_nan=False).encode()
    try:
        with urlopen(Request(BASE + path, raw, headers), timeout=120) as res:
            return json.load(res)
    except HTTPError as err:
        raise RuntimeError(err.code, err.read().decode()) from err

def command(op, target, rev, args, **extra):
    body = dict(id=uuid.uuid4().hex, op=op, target=target, expected_rev=rev,
                reason="4장 API 실습", args=args, **extra)
    return api("/runs" if op == "CREATE_RUN" else R + "/commands", body)

me = api("/me")
needed = {"CREATE_RUN", "APPLY_LOT", "APPROVE", "ISSUE", "RELEASE_LOT", "ADVANCE"}
assert needed <= set(me["ops"])
command("CREATE_RUN", run, 0, dict(master_rev=me["master_rev"], mode="DYNAMIC", seed=101))
print(run)
exp = "Gas"
args = dict(lot="L", slot_rev=0, title="Gas", objective="M21 POR vs FGA",
            create=dict(qty=4, carrier="C", plan_rev="M20"),
            rows=[
                dict(step="M21.01", recipe="R-M21.01@1", target=["L-W01", "L-W02"]),
                dict(step="M21.01", recipe="M21.FGA@1", target=["L-W03", "L-W04"]),
            ])
command("APPLY_LOT", exp, 0, args)
e = api(R)["experiments"][exp]
assert e["status"] == "ALLOCATED"
command("APPROVE", exp, e["rev"], dict(decision="APPROVE", content_hash=e["hash"]))
e = api(R)["experiments"][exp]
command("ISSUE", exp, e["rev"],
        dict(approval_ids=[e["approval"]["id"]], expected_revs=e["lot_revs"]))
lot = api(R)["lots"]["L"]
command("RELEASE_LOT", "L", lot["rev"], dict(plan_rev=lot["plan_rev"], ready_ms=0))
s = api(R)
command("ADVANCE", run, s["rev"], dict(until=400000000), epoch=s["epoch"])
print(api(R + "/yield-insights?experiment=Gas&reason=SS")["totals"])
```

기본 마스터, Die Spec v2, Seed 101과 위 UID를 사용한 확인값이다. `ADVANCE`는 절대 시각으로 진행한다. 첫 M23 공개 이전으로 `as_of`를 옮기면 같은 합계가 나오지 않는다. `/yield-insights`의 `totals` 부분만 아래에 보였다.

```json
{
  "effective": 4,
  "failed": 1373,
  "held": 0,
  "ig_pA": 6.302562218196457,
  "ioff_pA": 10.906246042673107,
  "ion_uA": 121.20316800322061,
  "lots": 1,
  "passed": 1111,
  "ss_mVdec": 129.6134504025765,
  "valid": 2484,
  "vth_V": 2.3513670950080514,
  "wafers": 4,
  "yield_pct": 44.72624798711755
}
```

추가 대조는 [개발 명세 부록 G](../Virtual_Fab_Spec_v1.0.md#appG)의 11개 작업 시각과 8개 공개 묶음을 사용한다. 실험 ID는 Run 전체에서 고유하다. 다른 Lot에 같은 실험 ID를 재사용한 경우 [중복 진단](#errors)을 확인한다.

<a id="paths"></a>

## 3. 메서드별 경로와 응답 목록

표에는 `/api`를 포함한 전체 경로를 썼다. `R`은 `/api/runs/{run}` 전체를 뜻한다. 예를 들어 `R/clock`은 `/api/runs/Api-123/clock`이다. 표의 매개변수는 GET 쿼리 또는 POST 본문이다. 생략 가능한 필드에는 `?`를 붙였다. 마지막 열은 실습 DB의 HTTP 성공 응답에서 확인한 최상위 키다. 항목 내용과 상태에 따라 선택 키가 더 있다. 기본 권한은 VIEW다.

- **페이지**는 `after?, limit?`다. **시점**은 `as_of?`다. 해당 표시가 있는 경우만 과거 시각을 사용한다.
- **공개 필터**는 `lot?, uid?, step?, tool?, recipe?, eps?, experiment?, sample?, as_of?`다.
- **상태**는 [5절](#read)의 Run 객체, **명령**은 [4절](#write)의 본문이다. `POST R/clock`과 `POST R/commands`는 동일 디스패처다. 클라이언트는 시계 명령도 `commands`로 통일할 수 있다.
- JSON·CSV·XLSX를 포함한 클라이언트용 경로 목록이다. 라우터가 같은 조회 함수에 넘기더라도 배열이나 중첩 객체를 표현할 수 없는 GET 방식은 제외했다.

### 시스템과 운전

| HTTP | 용도·권한 | 입력 | 응답 키 또는 파일 |
| --- | --- | --- | --- |
| `GET /api/me` | 계정과 허용 op | 없음 | actor · master_rev · model · ops · p2_model · roles |
| `GET /api/masters` | 발행된 추가 개정 | 없음 | versions |
| `GET /api/runs` | Run 목록 | 없음 | items |
| `POST /api/runs` | ADMIN 신규 Run | CREATE_RUN 명령 | 명령 응답 |
| `GET /api/runs/{run}` | 현재 Run | 없음 | 상태 |
| `GET /api/runs/{run}/masters` | Run의 실제 기준표 | 없음 | die_spec · spec · cells · coordinates · flows · grid · inline · inspections · layout · limits · links · locked · optional · pm_defaults · rails · steps · stockers · templates · tools · variants · versions · washes |
| `GET /api/runs/{run}/clock` | 시계와 상태 | 없음 | 상태 |
| `POST /api/runs/{run}/clock` | op별 권한 | 명령 | 명령 응답 |
| `POST /api/runs/{run}/commands` | op별 권한 | 명령 | 명령 응답 |
| `GET /api/runs/{run}/checkpoints` | ADMIN 목록 또는 저장 시점 상태 | id? | items |
| `GET /api/history` | ADMIN 삭제 전 영향 확인 | 없음 | items |
| `POST /api/history/delete` | ADMIN 영구 삭제 | scope, runs, confirm, lots? | deleted · ok · scope |

### 현황과 엔지니어 업무

| HTTP | 용도·권한 | 입력 | 응답 키 또는 파일 |
| --- | --- | --- | --- |
| `GET /api/runs/{run}/lots` | Lot | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/jobs` | 작업 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/experiments` | 실험 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/eps` | 발행 지시 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/equipment` | 장비 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/holds` | 보류 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/moves` | 반송 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/vehicles` | 차량 | 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/events` | 사건 | 페이지, 시점 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/audit` | ADMIN 감사 | 페이지, 시점 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/journey` | Lot 경로 | lot | blocked · cursor · done · eta · lot · ms · remaining · steps |
| `GET /api/runs/{run}/wafer` | Wafer 이력 | uid | events · ms · wafer |
| `GET /api/runs/{run}/fab` | 생산과 병목 | days? | as_of_ms · cycle_ms · days · detours · estimated_lots · fab_out · from_ms · input_wafers · opening · port_waits · stockers · tested · tools · wip · wph |
| `GET /api/runs/{run}/utilization` | 장비·Unit 점유 | tool?, from_ms?, to_ms?, after? | from_ms · intervals · items · to_ms · total |
| `GET /api/runs/{run}/notebook` | ENGR 개인 초안 | 없음 | items |
| `POST /api/runs/{run}/notebook` | ENGR 저장 또는 삭제 | id, rev, body | body · id · rev · updated |
| `POST /api/runs/{run}/doe` | 배정 미리보기 | lot, factors, seed, repeats, shuffle, start | assignments · combinations · remaining · rows · steps |

### 관측·집계·분석

| HTTP | 용도·권한 | 입력 | 응답 키 또는 파일 |
| --- | --- | --- | --- |
| `GET /api/runs/{run}/results` | 공개 묶음 | 공개 필터 | as_of_ms · bins · items · valid · yield_ratio |
| `GET /api/runs/{run}/observations` | 개별 측정 | 공개 필터, 페이지 | as_of_ms · counts · items · next_cursor · watermark |
| `GET /api/runs/{run}/curves` | M23 전류 곡선 | sample, index, 시점 | body · id_A · output · vd_V · vg_V |
| `GET /api/runs/{run}/coverage` | 계측 대조 | experiment?, lot?, uid?, step?, 시점 | as_of_ms · items · spare_wafers · totals |
| `GET /api/runs/{run}/p2` | M15 P2 | experiment, 시점 | as_of_ms · attempts · expected · experiment · failed · groups · inspected · lots · pairs · repeat_sd_nm · residue · unresolved · valid |
| `GET /api/runs/{run}/inline` | 간단한 Inline | step, metric, 문자열 필터?, 시점 | as_of_ms · attempts · chart · excluded · filters · groups · lots · metric_rev · options · rows · run · summary · uids · unit |
| `POST /api/runs/{run}/inline` | 전체 Inline·SPC | Inline 필터 또는 snapshot | as_of_ms · attempts · chart · excluded · filters · groups · lots · metric_rev · options · rows · run · summary · uids · unit |
| `GET /api/runs/{run}/statistics` | M23 통계 | x?, y?, time?, 범위 필터?, 시점 | as_of_ms · base_model · correlation · excluded_pairs · filters · histogram · lots · master_rev · metric_rev · model · pair_count · points · policy · reason · run · summary · time · trend · units · x · y |
| `GET /api/runs/{run}/analyses` | 목록 또는 저장된 보고서 | metric_rev? 또는 id, rev | items |
| `GET /api/runs/{run}/yield` | 조건별 수율 | 공개 필터, group_by?, source_step?, metric? | as_of_ms · group_by · items · metric · source_step |
| `GET /api/runs/{run}/m23-summary` | Lot·Wafer 요약 | lot?, uid?, experiment?, 시점 | as_of_ms · filters · lots · metrics · run · wafers |
| `GET /api/runs/{run}/study` | Recipe 연구 비교 | step?, metric?, lot?, uid?, experiment?, control?, 시점 | as_of · base_model · confounds · correlations · filters · grid · groups · maps · master · metric · model · por · run · run_rev · seed · settings · step · wafers |
| `POST /api/compare` | Run·Lot 비교 | sources, step, metric, minimum | metric · minimum · pairs · sources · step · warnings |
| `GET /api/runs/{run}/yield-insights` | 수율·특성·실행 검증 | start?, 시점, step?, lot?, experiment?, reference?, metric?, reason? | as_of_ms · base · candidates · comparisons · controls · correlations · diagnosis · filters · matched · reasons · reference · run · services · spec · tools · totals · trends · verification · wafers |
| `POST /api/runs/{run}/yield-screen` | 수율 모의 비교 | changes, reason, target | base_model · cohort · equipment_model · master_rev · model · reason · rows · run · seed · settings · steps · target |
| `POST /api/runs/{run}/yield-plan` | 개선 실험 배정 | changes, lot, seed, start, repeats | assignments · combinations · remaining · rows · steps |

### 다운로드

| HTTP | 용도·권한 | 입력 | 응답 키 또는 파일 |
| --- | --- | --- | --- |
| `GET /api/runs/{run}/export.csv` | 관측 한 페이지 | 공개 필터 중 sample 필수, after? | csv |
| `GET /api/runs/{run}/study.csv` | Wafer 연구표 | study 조건, ref | csv |
| `GET /api/runs/{run}/study.xlsx` | 연구 비교 | study 조건, ref | xlsx |
| `GET /api/runs/{run}/m23-summary.xlsx` | 요약 | m23-summary 조건, wafer_lot? | xlsx |
| `GET /api/runs/{run}/yield-insights.xlsx` | 분석 | yield-insights 조건 | xlsx |
| `POST /api/compare.xlsx` | 다중 비교 | compare 본문 | xlsx |
| `POST /api/runs/{run}/inline.csv` | 계측 | inline 본문 | csv |
| `POST /api/runs/{run}/inline.xlsx` | 계측 분석 | inline 본문 | xlsx |
| `POST /api/runs/{run}/yield-experiment.xlsx` | 개선 실험 | filters, target, screen, plan | xlsx |

<a id="write"></a>

## 4. 명령, 개정과 멱등성

### HTTP 계약

`POST /api/runs`에는 CREATE_RUN만 보낸다. 그 외 운전 명령은 `POST /api/runs/{run}/commands`에 한 건씩 보낸다. `/api/runs/{run}/experiments/{id}` 같은 개별 수정 경로는 없다. [명령 사전](API-commands.md#directory)에 모든 입력 예와 추가 조건이 있다.

| 필드 | JSON 타입 | 의미 |
|---|---|---|
| id | string | 호출자가 생성한 요청 ID. 네트워크 재전송에만 재사용 |
| op | string | 대문자 명령명 |
| target | string | 해당 명령 대상 ID. Run, Lot, 실험, 장비, 개별 관측 등 |
| expected_rev | integer | 대상 개정. 신규 객체는 보통 0. 아래 예외 참조 |
| reason | string | 공백만으로 구성할 수 없는 감사 사유. args 내부의 reason과 별개 |
| args | object | 필수 키와 허용된 선택 키만 포함. 인자가 없어도 `{}` 전송 |
| epoch | integer | PLAY, PAUSE, RATE, STEP, ADVANCE, CLOSE에 필수. 나머지 명령에 넣으면 400 |

성공 사례는 `POST /api/runs`의 생성 요청과 서버 응답이다. `master_rev`는 `GET /api/me`의 값 또는 발행된 버전으로 교체한다.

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

```json
{
  "ok": true,
  "code": "OK",
  "command_id": "650d0fd6-6293-4bff-95eb-851ac632ae2d",
  "applied_ms": 0,
  "new_rev": 1,
  "affected_ids": [
    "FAB"
  ],
  "epoch": 0,
  "event_refs": [],
  "master_rev": "c2883671335f6814bab2b54cd92c79651c3b7a4f88bd601bfea5ad339134c2ed"
}
```

| 응답 | 해석 |
|---|---|
| ok, code, command_id | 정상은 true, OK, 입력 id. 오류에는 command_id가 없을 수 있다 |
| applied_ms, epoch | 실제 적용한 가상 시각과 시계 개정 |
| affected_ids | 대상 목록. 일괄 신청은 추가 실험, 분기는 새 Run, 재편은 관련 Lot 포함 |
| new_rev | 반환 객체의 개정. 다음 명령의 대상이 바뀌면 새 객체를 다시 조회 |
| event_refs | 이번 처리 중 추가된 사건 position 목록. 미래의 완료 예정 시각과 별개 |
| master_rev, move_id, record_id | 기준 발행·생성, 반송, 재편·처분 등의 명령에서 선택 반환 |
| diff | 인수·재편 스캔이 불일치한 경우 기록된 차이 |

### 어떤 개정을 보낼 것인가

| 작업 | expected_rev | 함께 확인할 값 |
|---|---|---|
| CREATE_RUN, CREATE_LOT, CREATE_EXP, APPLY_LOT, EDIT_MASTER | 0 | 같은 네임스페이스에 이미 존재하는 ID 금지 |
| 시계 6종 | Run.rev를 보낸다 | 현재 서버의 시계 분기는 Run ID와 epoch를 비교한다. epoch는 매 성공 시계 명령과 자동 정지 때 바뀐다 |
| 예약·자동 투입 3종 | Run.intake.rev | target은 Run. BOOK_INTAKE는 각 항목의 Lot.rev도 필요 |
| CHECKPOINT, FORK | Run.rev | PAUSED이고 target은 원본 Run |
| 일반 Lot, 실험, 장비, 차량, Hold | 해당 id의 rev | 슬롯 배열은 별도의 slot_rev, 발행은 별도의 승인 hash |
| MOVE / CANCEL_MOVE | 소속 Lot.rev / move.rev | target은 FOUP / 반송 ID |
| RECEIVE | lot.transfer.rev | target은 Lot ID. manifest_rev 추가 |
| 처분 요청·재작업·폐기 | UID 소속 Lot.rev | target은 UID. 처분 승인은 dispositions[id].rev |
| SET_TOOL_MODEL 전체 적용 | 지정 장비.rev | fleet_rev에 Run.rev를 추가해야 전체 장비 적용 |
| 분석 저장·기준 발행 | 최신 분석 버전 또는 최초 0 / 미발행 개정 1 | 분석 ID마다 별도 증가. PUBLISH_MASTER는 review_ids도 확인 |
| P2 재측정·정정 | 해당 관측의 rev | target은 obs_id. CORRECT에는 기존 version도 명시 |

- 요청 식별 범위는 `(run, actor, id)`다. 역할·필드 검사 뒤 전체 JSON을 키 정렬, 공백 없는 UTF-8로 정규화해 SHA-256으로 비교한다. 배열 순서, reason과 개정도 포함한다. 같은 ID·같은 본문은 저장된 HTTP 상태와 응답을 돌려준다. 내용이 다르면 409 KEY_CONFLICT다.
- 타임아웃으로 처리 여부를 모르면 **같은 ID와 같은 본문**으로 재전송한다. 개정·승인·조건을 수정하면 **새 명령 ID**를 만든다. 검증 후 저장되는 거절 응답도 재사용될 수 있다. 요청 ID 변경만으로 중복 실험 ID는 해결되지 않는다.
- 명령별 트랜잭션이다. 여러 요청을 보내는 동안 다른 사용자의 변경이나 자동 운전 진행이 가능하다. 변경 실패는 보통 롤백하지만 409 SCAN_MISMATCH는 실제 격리·재편 이력을 남긴다. 미리보기, 초안과 이력 삭제에 이 멱등성 규칙을 적용하지 않는다.

<a id="read"></a>

## 5. 상태 객체, 과거 시점과 페이지

`GET R`의 `die_spec`은 운전 생성 시 고정한 M23 판정 기준 버전이다. `GET R/masters`는 `die_spec`과 `spec`을 반환한다. `spec`의 값은 하한·상한을 포함하는 배열이며 `null`은 해당 방향의 한계가 없음을 뜻한다. v2는 `{"vth_V":[2.25,2.45],"ion_uA":[110,null],"ioff_pA":[null,20],"ig_pA":[null,10],"ss_mVdec":[null,130]}`이다. Ig는 절댓값으로 판정한다. 버전 필드 없이 저장된 운전은 v1이다.

`GET /api/masters`는 발행된 추가 개정 `versions[].{id,version}`을 나열한다. 기본값은 `GET /api/me`의 `master_rev`에서 받는다. `GET /api/runs`의 `items[]`는 id, status, ms를 제공한다. 개정 값은 `GET R`에서 읽는다. `GET R/masters`의 `steps[step].recipe`와 `variants[id].step`을 대조해 Recipe를 고른다. 기존 모델의 설치 기준 선택지는 101개 Step에 505개다. Run에 적용한 개정에 따라 달라질 수 있다.

`GET R`과 `GET R/clock`은 같은 현재 상태를 반환한다. `queue, suspended, free, anchor_ms, anchor_ns`는 노출하지 않는다. 아래는 자주 사용하는 경로다. `[id]`는 사전 키, `[]`는 배열을 나타낸다.

| 경로 | 값과 연결 규칙 |
|---|---|
| id, rev, epoch, status, ms, next_ms, rate, until, stop_reason | 운전 개정·시간·진행. 다음 사건이나 목표가 없으면 해당 시각은 null |
| lots[id] | rev, state, lifecycle, plan_rev, carrier, uids[], slot_map[uid], slot_rev, steps[], cursor, jobs[], holds[] |
| experiments[id] | pi는 작성자 계정. status, rev, lots[], rows[], hash, approval, lot_revs, change는 단계에 따라 생성 |
| eps[id], jobs[id] | 발행 지시와 실제 작업. job의 lot, step, recipe, tool, start_ms, end_ms, completed[uid]로 실행 여부 판단 |
| equipment[id], vehicles[id], moves[id], holds[id] | 개정, 장비·차량·반송 상태나 보류 사유·해제 시각. 이동과 작업 ID 구분 |
| publications[] | id가 sample. lot, uid, job, step, recipe, tool, measured_ms, published_ms, count와 experiment·eps 계열 연결 |
| inventory, stations, flow, dispatch, intake | 재공·Slot·대기 원인·배정 순서·투입 예약. next_ms가 null이면 flow.waits를 먼저 확인 |

**페이지 조회** · 기본 `after=0&limit=100`, after는 0 이상, limit은 1~1000이다. `items`는 이번 페이지, `counts`는 반환 건수, `next_cursor`는 다음 after 값 또는 null이다. 동일 필터를 유지한다. 사건과 감사는 `position > after` 순서이고 나머지는 행 오프셋이다. 감사 position은 Run 사이에 건너뛸 수 있다. `watermark`는 현재 Run의 사건 번호이며 페이지를 고정하는 토큰으로 쓸 수 없다.

**과거 조회** · `0 ≤ as_of ≤ Run.ms`인 정수 ms가 유효하다. 기본은 현재다. `results, observations, curves, yield, m23-summary, yield-insights, events, audit, p2, coverage, statistics, study, inline`에 적용한다. 파일도 기반 조회 규칙을 따른다. 미래·음수는 FUTURE_DATA, 과거를 지원하지 않는 Run 조회는 NO_HISTORY다. 조회 결과의 `as_of_ms` 또는 `study.as_of`를 고정하고 후속 조회에 전파한다. 현재 객체 전체를 과거로 돌리는 기능은 [복구 지점](#admin)을 쓴다.

**예외** · `results`, `yield`는 일반 목록 페이지 형식으로 잘리지 않는다. `m23-summary`는 after와 limit 자체를 허용하지 않는다. `utilization`의 after는 별도의 200행 창이다. 일반 컬렉션에 `?id=...`를 붙여도 단일 객체 검색으로 동작하지 않는다. `GET R`의 사전이나 개별 페이지를 사용한다.

<a id="ops"></a>

## 6. 자동 투입, 장비와 생산 운영

- `CREATE_RUN`의 선택 필드 policy로 제약 우선, FIFO, EDD, SPT를 선택한다. Run 조회의 `dispatch`에서 후보 순서와 Q 여유를 확인한다. OP는 `PRIORITY`로 HOT 지정과 납기 설정·해제를 할 수 있다. [필드와 동작](DISPATCH.md) 및 [배정 회귀 시험](../tests/test_dispatch.py)을 참고한다.
- OP는 Run을 대상으로 `SET_INTAKE`로 재공 상한과 신규 정기 투입을 설정한다. `BOOK_INTAKE`로 입고한 Lot을 예약하고 `CONTROL_INTAKE`로 일시정지, 재개, 정기 종료, 개별 예약 취소를 처리한다. [요청 예시와 대기 규칙](INTAKE.md)을 참고한다.
- OP는 `RELEASE_LOT`에 `auto_split: true`를 추가해 M19 자동 분할을 승인한다.
- EQ의 `SET_TOOL_MODEL`은 장비 ID와 최신 장비 개정으로 설정을 교체한다. 예시 args는 `{"settings":{"enabled":true,"bias_pct":null,"drift_pct":0.5,"mtbf_h":120,"mttr_min":30,"event":"TEMPERATURE","chance_pct":2,"magnitude":3,"review":false}}`다. 전체 장비에는 args에 `fleet_rev`로 최신 Run rev도 보낸다. 개정 불일치는 409 STALE이다. 생략한 설정은 기본값으로 돌아간다. [장비 모델과 적용 범위](REALISM.md)를 참고한다.
- `settings` 기본값은 enabled·review가 false, bias_pct가 null, drift_pct가 0.5, mtbf_h가 0, mttr_min이 30, event가 NONE, chance_pct·magnitude가 0이다. MTBF 범위는 0~1,000,000시간, MTTR은 0.01~10,080분이다. event는 NONE, PARTICLE, TEMPERATURE, MEASUREMENT 중 하나다. magnitude는 PARTICLE일 때 Die별 확률(%), TEMPERATURE일 때 °C, 나머지는 0이다.
- ENGR 또는 QA가 Lot에 `RETRY_INLINE`으로 `{"uids":["L-W01"],"evidence":"계측기 확인"}`을 보낸다. 실패한 Wafer가 남아 있으면 QA의 `ACCEPT_INLINE`은 409 REMEASURE_REQUIRED를 반환한다. 재측정 후 Lot에 `{"evidence":"결과 검토 완료"}`로 승인한다. 일반 보류 해제로 대체할 수 없다.
- QA는 현재 세정 묶음의 모든 UID에 `REVIEW_REWASH`를 기록하고 Lot에 `APPROVE_REWASH`로 `{"evidence":"잔존 하한 확인"}`을 보낸다. 미검토 또는 938 nm 미만이면 409 THICKNESS_REQUIRED다. 새 작업은 rewash_of로 원 작업과 연결된다.
- EQ의 `SET_AUTO_PM`은 target에 장비 ID, expected_rev에 현재 장비 개정, args에 예를 들어 `{"enabled":true,"limit_wafers":300,"duration_min":40}`을 보낸다. enabled는 필수 불리언이다. 정수 한도는 25~10,000장(MET 25~127장), 시간은 1~1,440분이다. 생략한 값은 유지한다. `{"enabled":true,"reset":true}`는 종류별 기준으로 복원하며 개별 값과 동시에 지정할 수 없다. masters의 pm_defaults가 장비별 초기값과 상한을 제공한다. automatic_services에는 시작·종료 시각, 정비 직전 누적량, 당시 한도와 설정자가 남는다.
- `GET /api/runs/{run}/fab?days=7`은 현재 가상 일자를 포함해 1·7·14·30·90일 중 선택한 기간을 조회한다. 기본 7일이다. 응답의 days는 일별 실적, tools는 장비별 대기 순위와 대기 Lot, stockers는 보관·예약 현황이다. from_ms와 as_of_ms는 조회 당시의 기간을 나타낸다. 과거 대기열을 재구성하지 않는다. [지표 정의](FAB.md)를 참고한다.
- Run 조회의 `flow`에는 status와 waits가 포함된다. 각 항목은 lot, reason, resources, owners를 제공한다. `STEP` 대상 사건이 없으면 NO_NEXT 응답에 flow도 포함된다. [생산 운전 시험](../tests/test_production.py)을 참고한다.

### 자동 투입의 시각과 수량

[SET_INTAKE](API-commands.md#op-set-intake), [BOOK_INTAKE](API-commands.md#op-book-intake), [CONTROL_INTAKE](API-commands.md#op-control-intake) 모두 Run을 target으로 하고 `intake.rev`를 보낸다. 아래는 정기 생성 계획이 있는 `args` 예다.

```json
{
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
}
```

- `max_wip`는 1 이상인 원본 Lot 재공 상한이다. 상한만 갱신할 때는 이 키만 보낸다. `plan`을 주면 예제의 내부 키 8개가 모두 필요하다. prefix는 64자 이내 ID, plan_rev는 FULL/M15/M20/M23, qty는 1~25다. 단축 경로는 OP와 ENGR가 모두 필요하다.
- initial은 최초 생성 수 0 이상, batch와 period_ms는 1 이상, limit은 null 또는 max(1, initial) 이상이다. auto_split은 불리언이며 true는 FULL 22~25장에 한한다. 활성 계획이 있으면 먼저 STOP한다.
- `at_ms`는 현재 이상의 절대 시각, `delay_ms`는 현재부터의 지연이다. 둘 중 최대 하나를 준다. 기본은 지연 0이다. 최초 수량 0이면 첫 주기 후에 시작한다. 예약과 즉시 생성도 가장 빨라야 현재+1ms다.
- `BOOK_INTAKE.lots[]`는 `{id,rev,auto_split?,handoff?}`다. 해당 Lot은 CREATED 상태여야 한다. 실험 발행 전에는 예약해도 발행을 기다린다. `CONTROL_INTAKE.action`은 PAUSE, RESUME, STOP 또는 CANCEL이다. STOP은 정기 계획 종료, CANCEL은 `lot` ID의 개별 예약 취소다.

### 장비와 반송

`SET_TOOL_MODEL`에 `fleet_rev`를 넣으면 전체 장비에 적용한다. `bias_pct`는 null 또는 −3~3, `drift_pct`는 −5~5, `chance_pct`는 0~100이다. `magnitude`는 PARTICLE 0.01~100, TEMPERATURE −10~10 중 0 제외, 나머지는 0이다. 설정은 이후 작업 시작 시 복제된다. `SET_AUTO_PM`과 갱신 방식이 다르다.

- Run의 `stations`에는 장비와 Stocker별 capacity, free와 칸별 slots가 있다. OP의 `MOVE`는 target에 FOUP ID, expected_rev에 소속 Lot의 개정, args에 from, to, slot_rev를 넣는다. 수동 목적지는 동일 구역 Stocker로 제한한다. 응답의 move_id로 `moves`에서 예약을 찾는다. `CANCEL_MOVE`는 반송 ID와 해당 반송 개정을 사용하고 args.move_id도 같은 ID를 지정한다. 보관 후 `RESUME_LOT`은 Lot ID와 개정을 사용한다.
- EQ의 차량 명령은 target에 차량 ID, expected_rev에 차량 개정을 사용한다. `FAIL`은 scope=OHT, cause, affected에 현재 반송 ID 목록을 보낸다. 유휴 차량은 빈 목록을 사용한다. `REPAIR`에는 repair_record를, `QUALIFY`에는 scope=OHT와 test_result=PASS를 지정한다. [반송 시험](../tests/test_transport.py)에 호출 예가 있다.
- 장비 고장의 `FAIL`은 scope=TOOL, cause와 affected를 받는다. 가동 중이면 affected에 현재 Job ID 하나를 넣고 유휴 상태면 빈 배열을 보낸다. 장비의 최신 rev로 `REPAIR`와 `QUALIFY`를 순서대로 수행한다. 가동 중 고장은 QA가 작업의 마지막 interruptions 항목에 있는 hold ID를 target과 hold_id에 넣고 해당 보류의 rev와 evidence로 `RELEASE`한다. [중단 및 복원 시험](../tests/test_recovery.py)에 예가 있다.
- `RELEASE_LOT`의 선택 인자 `handoff`는 AUTO 또는 MANUAL이다. 수동 `FAB_OUT`은 Lot 개정과 manifest, slot_rev, approval을 받는다. `RECEIVE`는 Lot과 같은 ID를 쓰는 `lot.transfer`의 개정과 scan, manifest_rev를 받는다. manifest와 scan은 각각 carrier와 UID별 slot_map으로 구성한다. 스캔 불일치는 HTTP 409 SCAN_MISMATCH와 함께 시도와 격리를 저장한다. 재대조는 최신 transfer.rev와 새 명령 ID를 사용한다.
- 확장 명령 `SET_DUMMY`는 EQ가 장비에 slot, status, limit을 지정한다. `REVIEW_REWASH`는 QA가 Lot에 uid, lower_nm, loss_nm, evidence를 지정한다. 원본 ZIP의 계약표는 유지했다.
- 기본 FULL에서 CREATE_LOT의 grade와 RELEASE_LOT의 sort_stops는 선택 인자다. SPLIT·MERGE 후 record_id를 대상으로 `SCAN_SORT`에 moved와 scan을 보낸다. 첫 스캔 및 재대조는 moved가 빈 목록이다. 불일치는 409로 응답하면서 STAGED 위치와 스캔 기록을 저장한다. `CANCEL_SORT`는 첫 이동 전 취소, `RESUME_LOT`은 검토 후 진행 명령이다. Wafer 대상 처분의 expected_rev는 현재 소속 Lot의 개정을 사용한다. [재편·처분 예제](../tests/test_sorting.py)와 [Chamber 고장 예제](../tests/test_pvd.py)를 참고한다.

`GET R/utilization`은 `0 ≤ from_ms < to_ms ≤ 현재`인 구간을 사용한다. 선택한 tool의 intervals는 최신순으로 최대 200행이며 `after`에 누적 행 수를 넘긴다. 응답의 `total`과 비교해 중단한다. `GET R/fab`의 days는 가상 일자 단위이며 현재를 포함한다.

<a id="eco"></a>

## 7. 실험 신청, 발행과 변경

### Lot별 신청 API

`APPLY_LOT`은 엔지니어가 실험 ID를 target, expected_rev를 0으로 보내는 신규 신청 명령이다. args에 lot, slot_rev, title, objective와 rows를 넣는다. 각 행은 step, recipe, 원래 Slot 순서의 UID 배열 target으로 구성한다. 기존 Lot은 현재 slot_rev를 쓴다. 신규 입고를 함께 요청할 때는 slot_rev를 0으로 두고 create에 qty, carrier, plan_rev를 지정한다. M15 P2는 선택 필드 prior에 FW-01 또는 FW-02를 넣는다.

- `APPLY_LOT`과 공통 Plan의 `SUBMIT`은 기본적으로 예약과 배정까지 처리해 `ALLOCATED`로 저장한다. 배정자는 `SYSTEM`이며 신청자와 감사 기록의 실행 계정은 유지된다. 응답의 `new_rev`와 최신 실험의 `hash`를 사용해 신청자가 `APPROVE`한 후 ECO가 `ISSUE`한다. Lot 조건 변경은 `REVISE`, 공통 Plan 개정은 개정안의 `SUBMIT`에서 자동 배정한다.
- 기존 단계별 API를 사용하는 클라이언트는 `APPLY_LOT` 또는 `SUBMIT`의 args에 `"allocation": "manual"`을 추가하고 기존 `RESERVE`, `ALLOCATE`를 호출한다. 공동 참여 실험도 이 방식으로 제출 상태에 두고 주관 실험의 `SUBMIT`에 `joint`로 참여 ID 목록을 보낸다. 기존 제출·예약 상태에서 자동 배정으로 전환하는 명령은 `AUTO_ALLOCATE`다. [권한과 자동 배정 시험](../tests/test_engineer.py)을 참고한다.
- Lot의 trial_ids는 연결된 신청, trial_route는 회차 분리 전 경로, trial_jobs는 EPS별 UID와 실행 작업의 연결이다. 발행본의 visit_id는 원래 방문 ID다. 관측에는 해당 UID에서 실행된 trial_eps와 trial_jobs를 같은 순서로 기록한다.

### 신규 실험을 기존 Lot에 붙이기

1. `GET R`의 `experiments`에서 새 실험 ID가 미사용인지 확인한다. `lots[lot].slot_map`을 Slot 순으로 정렬해 UID를 선택한다. `jobs`에서 대상 Step과 묶음의 선행 작업이 미착수인지 확인한다. M20.01·M20.02·M21.01이 함께 있으면 M20.01이 기준이다. M23.01은 인수 전 경로에 M22.01이 있으면 M22.01을 검사하며 이미 인계가 시작되면 제한된다.
2. `GET R/masters`의 steps·variants에서 각 Step에 유효한 Recipe를 고른다. rows 한 행은 `{step,recipe,target:[uid,...]}`다. 동일 신청에서 같은 Step·UID는 한 번만 넣는다. 서로 다른 신청은 같은 Recipe이면 공유할 수 있다. 다른 Recipe이면 CONDITION_CONFLICT다.
3. `APPLY_LOT`의 expected_rev는 0이다. `args.slot_rev`는 Lot의 슬롯 개정이다. `args.lot`은 기존 Lot ID이고 신규 생성용 create는 생략한다. 자동 배정은 내부적으로 1,800,000ms 예약 후 배정한다. 승인과 발행은 별도 명령이다.
4. `APPROVE`와 `ISSUE` 전에는 실험을 다시 읽는다. `expected_revs`는 서버가 제공한 `lot_revs` 전체를 그대로 보낸다. Lot 신청은 slot_rev, 공통 Plan은 Lot.rev를 기준으로 한다. 이미 투입된 Lot이라면 발행 후 RELEASE_LOT를 중복 호출하지 않는다.

[APPLY_LOT](API-commands.md#op-apply-lot)으로 기존 Lot에 신청해 성공한 요청이다. 아래 개별 요청은 예시 DB의 객체를 사용하므로 처음부터 실행하려면 [2절](#demo)을 사용한다.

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

### Lot별 발행본의 개정과 철회

`lot_scope=true`에서는 `REVISE.affected`와 `REQUEST_CANCEL.jobs`의 원소가 **Step ID**다. patch와 impact는 `Step → UID → Recipe ID`다. 개정은 새 Recipe, 철회는 기존 Recipe를 보낸다. 대상은 아직 시작하지 않은 작업이어야 한다. 공유 권리를 철회하면 해당 소유자만 분리하고, 단독 권리 철회는 기본 조건으로 복귀한다. 아래 두 형식은 각각 독립 사례다.

```json
{
  "id": "3a5e8a62-eadd-4aa4-8252-2e1bd4798fa9",
  "op": "REVISE",
  "target": "E",
  "args": {
    "affected": [
      "M21.01"
    ],
    "patch": {
      "M21.01": {
        "L-W01": "R-M21.01@1"
      }
    },
    "reason": "review"
  },
  "reason": "integration",
  "expected_rev": 5
}
```

```json
{
  "id": "a580b92a-c8bb-4f38-9a39-26bd10986970",
  "op": "REQUEST_CANCEL",
  "target": "E",
  "args": {
    "jobs": [
      "M21.01"
    ],
    "impact": {
      "M21.01": {
        "L-W01": "M21.FGA@1"
      }
    }
  },
  "reason": "integration",
  "expected_rev": 9
}
```

개정은 `change.hash`를 승인한 뒤 `approval_ids=[change.hash]`, `expected_revs=change.job_revs`로 ISSUE한다. 철회는 `approvals=[change.hash]`와 `job_revs=change.job_revs`로 CONFIRM_CANCEL한다. 변경 중 기존 발행 상태와 변경안 상태를 구별한다.

**공통 Plan**은 아래 순서로 처리한다. `CREATE_EXP → EDIT_PLAN → EDIT_SPLIT → SUBMIT → APPROVE → ISSUE` 순서다. 개정·철회 대상은 여기서는 **Job ID**다.

### 공동 실험과 변경 명령

자세한 요청 예는 [발행 회귀 시험](../tests/test_issuance.py)에 있다. 기존 명령의 target은 실험 ID, expected_rev는 해당 실험의 현재 rev다.

- `EDIT_MASTER`의 FLOW 행은 first부터 last까지의 구간에 선택 필드 visits로 Step ID 배열을 받는다. `EDIT_PLAN`은 flow에 실험의 전체 Step ID 배열, stops에 방문 후 보류할 위치 배열을 받는다. 위치는 0부터 센다.
- `EDIT_SPLIT`에서 한 Lot을 분할하려면 원본 lot이 같은 행을 2~3개 보낸다. 각 행에 group_id, 원본 Slot 순서의 UID 배열 target, 새 Lot과 FOUP을 담은 `destination` 객체(`id`, `carrier`), step과 tools를 지정한다. 예비 행은 `group_id`를 `SPARE`, `spare`를 true로 두고 조건을 비운다. 발행 후 원본은 lots, 발행 대상은 issued_lots, 예비 Lot은 spare_lots에서 확인한다. 실험군별 수율은 `group_by=group_id`로 조회한다. [공정·편성 회귀 시험](../tests/test_planning.py)에 요청 예가 있다.
- `RESERVE`의 joint는 제출된 참여 실험 ID 목록이다. `CO_APPROVE`에서는 participant에 참여 실험 ID, content_hash에 주관 실험의 hash를 넣는다. `ISSUE`의 approval_ids에는 주관 승인 ID와 co_approvals의 각 승인 ID를 모두 포함한다.
- `CREATE_EXP`의 read_samples에 공개 관측 묶음 ID를 전달하면 REFERENCED 상태가 된다. `results`와 `observations`의 experiment 필터가 JOINT와 READ를 반영한다. 원시 관측의 experiment는 발행 당시 대표 실험을 유지하며 experiments에는 실행 권리를 가진 실험이 기록된다.
- `REVISE`의 affected는 Job ID 배열, patch는 Job ID별 recipe 또는 tools 변경 사전이며 reason은 변경 사유다. 실험의 change에 별도 개정안이 생성된다. `SUBMIT`에는 change.version과 기존 split_rev, `ALLOCATE`에는 현재 실험 rev와 change.after를 보낸다. `APPROVE`에는 change.hash를 사용하며 선택 필드 valid_until로 작업별 승인 만료 절대 시각(ms)을 지정할 수 있다. `ISSUE`에는 change.hash를 담은 approval_ids와 change.job_revs를 expected_revs로 보낸다. 한 건이라도 만료되거나 장비 자격이 없으면 전체를 거절한다.
- `REQUEST_CANCEL`은 jobs와 Job ID별 impact(DETACH 또는 CANCEL)를 받는다. `CONFIRM_CANCEL`은 change.hash를 담은 approvals와 change.job_revs를 받는다. 변경·취소 검토 중 `CANCEL`과 `RETURN`은 검토안에 적용된다.

<a id="draft"></a>

## 8. 초안, 공정 추적과 배정 미리보기

### ENGR 초안과 공정 추적 API

- `GET /api/runs/{run}/notebook`은 현재 ENGR 계정의 저장본을 반환한다. 같은 주소에 `POST`로 id, rev, body를 전달한다. 새 저장본의 rev는 빈 문자열이며, 수정·삭제 시 저장 응답의 rev를 쓴다. body를 null로 보내면 삭제한다. 개정 충돌은 `DRAFT_CHANGED`로 반환한다. [저장 형식과 검증](../virfab/notebook.py)을 참고한다.
- `APPLY_LOT`의 선택 필드 copies에는 추가 신청마다 id, lot, slot_rev를 넣는다. 자동 배정하는 기존 Lot에만 허용한다. 각 Lot의 UID는 같은 Slot으로 매핑하며 하나라도 실패하면 신청 전체를 취소한다. draft에 현재 초안의 id와 rev를 지정하면 성공한 신청과 같은 트랜잭션에서 초안을 삭제한다.
- `GET /api/runs/{run}/journey?lot=L`은 현재 경로, 단계별 소요 시간, 후보 장비와 완료 예상을 반환한다. `GET /api/runs/{run}/wafer?uid=L-W01`은 해당 UID의 계보, 실적, 변경 이력과 공개된 관측을 반환한다. 시각과 소요 시간은 가상 밀리초 단위다. [시험 예시](../tests/test_workspace.py)에서 응답 사용법을 확인한다.

### 초안 본문 예

아래는 신규 M20 Lot을 위한 초안이다. `body`의 문자열·수량·행 키를 유지한다. `id`는 일반 명령 ID와 달리 길이 1~160의 저장 키다. `rev`는 문자열이다. `body`의 정규 JSON 길이는 최대 200,000자다.

```json
{
  "id": "new/M20/4/",
  "rev": "",
  "body": {
    "name": "Next",
    "title": "Gas",
    "objective": "Test",
    "profile": "M20",
    "prior": "",
    "lot": "",
    "newId": "L2",
    "carrier": "C2",
    "label": "",
    "qty": 4,
    "rows": [
      {
        "step": "M21.01",
        "recipe": "M21.FGA@1",
        "slots": [
          3,
          4
        ]
      }
    ]
  }
}
```

- 신규는 `new/{profile}/{qty}/{prior}`다. prior가 비면 마지막 슬래시를 유지한다. 기존 Lot은 `lot/{lot}` 키와 `body.slotRev`, `body.slots`에 현재 slot_rev와 slot_map을 보낸다. 템플릿은 `template/`으로 시작하고 label은 필수이며 lot·newId는 빈 문자열이다.
- `rows[].slots`에는 1~25 정수 배열을 보낸다. Step·Slot 쌍은 중복될 수 없다. 실제 신청 전 UID 배열로 변환한다. 저장 응답은 id, rev, updated, body이고 삭제 응답은 `{"ok":true}`다. CLOSED Run에는 새로 저장할 수 없다.

### POST R/doe

아래 6개 키를 모두 보낸다. 기존 Lot은 lot을 `{"id":"L","slot_rev":1}`로 바꾼다. 신규는 qty 1~25, profile은 마스터 flow, prior는 M15 P2 여부다. factors는 경로에 한 번씩만 등장하는 1~4개의 Step이며 각 Step에 유효하고 서로 다른 Recipe 2~6개를 지정한다. P2는 M15.05의 POR와 SELECT만 허용한다. seed는 0 이상 정수, shuffle은 불리언, repeats와 시작 Slot start는 각각 1~25다.

```json
{
  "lot": {
    "qty": 4,
    "profile": "FULL",
    "prior": false
  },
  "seed": 101,
  "start": 1,
  "repeats": 2,
  "factors": {
    "M21.01": [
      "R-M21.01@1",
      "M21.FGA@1"
    ]
  },
  "shuffle": true
}
```

`수준 조합 수 × repeats`가 start 이상인 사용 가능 Slot 수를 초과하면 422 DOE_CAPACITY와 need, available을 받는다. `assignments[]`의 uid, slot, block, combination, recipes는 배정 근거다. `rows`는 신청용이다. 신규 Lot의 임시 `W01`은 실제 `{lot}-W01`로 치환한다. 미리보기는 예약이나 승인을 만들지 않는다.

<a id="data"></a>

## 9. 공개 관측과 전기검사

1. `GET R/results?lot=L&step=M23.01`에서 `items[].id`를 고른다. id가 예를 들어 `L/M23.01/L-W01`이면 쿼리의 sample은 `L%2FM23.01%2FL-W01`이다. `valid`는 PASS+FAIL이고 HOLD는 수율 분모에서 제외한다.
2. `GET R/observations?sample=L%2FM23.01%2FL-W01&limit=100`으로 행을 받는다. 다음 호출에는 같은 조건과 `after=next_cursor`를 사용한다. `sample`을 생략하면 일치하는 묶음 전체에 걸쳐 페이지를 나눈다. 공개 메타데이터와 측정 행이 한 객체로 합쳐진다. P2는 as_of 시점의 정정 상태를 반영한다.
3. `GET R/curves?sample=L%2FM23.01%2FL-W01&index=310`으로 중심 Die 전류 곡선을 읽는다. index는 기준 `masters.grid`의 0부터 시작하는 순번이다. 기본 범위는 0~620이다. 비공개·곡선 없음·범위 밖이면 404다. `id_A`는 A, `vg_V`와 `vd_V`는 V 단위다.
4. `GET R/coverage?experiment=Gas`는 최초 EPS 기준 기대 측정과 공개 실적을 비교한다. `GET R/p2?experiment=Test`에는 M15에서 F07-UID@1을 사용한 발행 실험이 필요하다. 공개 전·대상 불일치는 404다.

**공개 필터 규칙** · 기본은 AND 일치다. experiment는 JOINT·READ의 연결을, eps는 trial_eps도 고려한다. `published_ms ≤ as_of`인 묶음만 읽는다. 측정과 공개 사이에는 데이터가 보이지 않는다. Lot별 수율에는 `m23-summary`, 원인 공정의 조건별 비교에는 `yield`의 source_step을 사용한다. `step` 필터로 원인 공정을 지정하면 M23 자료까지 제외될 수 있다.

**관측 한 행** · 2절의 첫 M21.02 판독에서 받은 형식이다. 전기검사와 Inline은 값의 키와 단위가 다르다.

```json
{
  "arrived_ms": 14451281,
  "attempt": 1,
  "bins": {},
  "count": 15,
  "eps": null,
  "experiment": "Gas",
  "experiments": [
    "Gas"
  ],
  "id": "L/M21.02/L-W01",
  "job": "L/M21.02",
  "lot": "L",
  "measured_ms": 14451281,
  "metric": "sspost",
  "model": "F08-UID@2",
  "obs_id": "L/M21.02/L-W01/0",
  "published_ms": 14451281,
  "quality": "OK",
  "recipe": "R-M21.02@1",
  "step": "M21.02",
  "tool": "MON-01",
  "trial_eps": [
    "Gas/L/M21.01/R1@1"
  ],
  "trial_jobs": [
    "L/M21.01"
  ],
  "uid": "L-W01",
  "unit": "mV/dec",
  "value": 128.445,
  "x_mm": 0,
  "y_mm": 0
}
```

- M15의 `IMPORT_STATE`에서 model_rev=F07-UID@1, units=F07, prior=FW-01 또는 FW-02를 지정하고 필요하면 fail_uid를 추가한다. `GET /api/runs/{run}/p2?experiment={id}&as_of={ms}`는 발행된 P2 실험의 군별 집계를 반환한다. 공개 기록의 obs_id와 rev를 대상으로 `REQUEST_REMEASURE`는 metric, repeat_id, reason을, `CORRECT`는 supersedes(현재 version), reason, evidence(source, unit, value)를 받는다. [P2 시험](../tests/test_p2.py)에 호출 예를 제공한다.

<a id="inline"></a>

## 10. Inline 계측 조회와 SPC

`GET R/inline?step=M21.02&metric=sspost`는 간단한 조회다. GET 쿼리는 문자열이므로 정수인 기간이나 배열 필터가 필요하면 `POST R/inline`으로 보낸다. `GET R/masters`의 inline에서 해당 Run 기준을 확인한다.

| 필수 step | 기본 source | metric과 단위 |
| --- | --- | --- |
| M03.19 | M03.15 | STI (nm) |
| M05.03 | M05.02 | tox (nm) |
| M06.02 | M06.01 | poly (nm) |
| M07.09 | M07.06 | Lg (μm) |
| M10.02 | M10.01 | Rsheet (Ω/□) |
| M11.02 | M11.01 | ILD (nm) |
| M12.02 | M12.01 | cap (nm) |
| M14.02 | M14.01 | Al (nm), Ti (nm), TiN (nm) |
| M15.08 | M15.05 | loss_obs (nm), RESIDUE (enum) |
| M16.02 | M16.01 | ox (nm), nit (nm) |
| M18.01 | M17.05 | sspre (mV/dec), vtpre (V), igpre (pA) |
| M21.02 | M21.01 | sspost (mV/dec), vtpost (V), igpost (pA) |

**POST 예제** · 아래 시점에서 최근 24시간에 측정한 L의 M21.02를 조회한다.

```json
{
  "step": "M21.02",
  "metric": "sspost",
  "lots": [
    "L"
  ],
  "last_hours": 24,
  "as_of": 25000000
}
```

| 선택 필드 | 형식과 경계 |
|---|---|
| as_of | 공개 상한 ms. 기본 Run.ms |
| lots, uid, experiment | Lot ID 배열과 개별 UID·실험 ID 문자열. 단수 lot은 허용하지 않는다 |
| start, end | 최초 측정 시각의 양끝 포함 구간. 기본 0~as_of, start ≤ end |
| last_hours | 정수 8, 24, 72. start·end와 병용 금지. 시작은 max(0, as_of − 시간×3600000) |
| source | 계측 Step과 다른 마스터 Step. 선행 공정 비교에 사용 |
| tool, chamber, recipe, model | 계측 장비, Chamber, Recipe, 모델 문자열 |
| source_tool, source_chamber, source_recipe | 원인 공정의 실제 장비·Chamber·Recipe 문자열 |
| lsl, target, usl | 제공한 값끼리 엄격한 오름차순인 규격. 유한한 수, 절댓값 ≤ 10¹⁵ |
| lcl, cl, ucl | 관리한계 지정 시 양쪽 필수. cl 생략 시 중간값. lcl < cl < ucl |
| snapshot | 단독으로 `{"snapshot":{"id":"Report","rev":1}}` 사용. 저장된 INLINE@1만 허용 |

`RESIDUE`에는 규격과 관리한계를 줄 수 없다. `rows`는 Wafer 방문 단위이고 `attempts`는 재측정 이력을 포함한다. `summary, chart, groups, excluded`로 통계·관리도·장비 비교·제외 사유를 확인한다. `filters`에는 최근 기간이 절대 start, end로 변환된다. `metric_rev`와 `as_of_ms`를 함께 보존한다. [Inline 분석 예제](INLINE.md)에서 계산 기준을 확인할 수 있다.

<a id="analytics"></a>

## 11. 전기 특성, 수율과 개선 실험

### 설계와 분석 API

- `EDIT_MASTER`의 base_rev에 현재 Run의 기준 개정, change_set에 순서가 있는 행 목록을 넣는다. EMPTY, TOOL, STOCKER, MOVE, REMOVE, LINK, FLOW, RECIPE, CELL을 지원한다. [설계 통합 시험](../tests/test_design.py)에 각 형식과 발행 절차가 있다.
- `IMPORT_STATE`의 source가 LOT_OUTPUT이면 source_lot과 source_rev를 지정한다. 대상 uid_map, model_rev와 units는 F08 입력 규칙을 따른다.
- `EDIT_SPLIT` 행에 `"conditions": {"M05.02":"GOX84@1","M10.01":"RTA45@1"}`을 추가할 수 있다. 같은 방문을 행의 recipe와 중복 지정할 수 없다.
- `GET /api/runs/{run}/m23-summary`는 [Lot·Wafer 요약](ELECTRICAL.md)의 열과 Spec(`metrics`), Lot별 결과(`lots`), UID별 결과(`wafers`)를 반환한다. 선택 필터는 `lot`, `uid`, `experiment`, `as_of`다. 수율 `yield_ratio`는 0~1이며 분모가 없으면 null이다. `published`는 공개 장수, `wafers`는 대상 장수다. 각 행의 `metrics`는 특성별 통계와 판정 이탈 수 `out`을 제공한다.
- `GET /api/runs/{run}/m23-summary.xlsx`는 같은 조건의 Excel이다. `as_of`에 조회 결과의 `as_of_ms`를 사용한다. `wafer_lot`을 추가하면 Wafer 시트만 선택한 Lot으로 제한한다.
- `GET /api/runs/{run}/yield-insights?step=M21.01&metric=ss_mVdec&reason=SS`는 [수율·특성 분석](INSIGHTS.md)을 반환한다. `start`와 `as_of`는 양끝 포함 M23 공개 시각(ms)이며 기본은 0부터 현재까지다. `lot`, `experiment`로 대상을 제한한다. `reference`는 같은 기간의 비교 기준 Lot이다. 생략하면 선택한 공정의 POR를 기준으로 한다.
- `step`의 기본값은 M21.01, `metric`은 yield_pct(기본), vth_V, ion_uA, ss_mVdec, ioff_pA, ig_pA 중 하나다. `reason`은 VTH, ION, SS, IOFF, IG, OTHER 중 하나이며 기본은 최대 손실 항목이다. 응답의 `trends`는 day, week, lot 순의 집계다. `reasons`, `candidates`, `correlations`, `wafers`, `tools`, `services`, `base`, `controls`, `comparisons`에서 분석 결과와 근거를 확인한다. 계산할 수 없는 통계량은 null이다.
- `GET /api/runs/{run}/yield-insights.xlsx`에 JSON 응답의 `filters`를 쿼리 문자열로 보내면 동일한 시각과 조건의 16개 시트를 받는다.
- `GET /api/runs/{run}/yield?group_by=recipe&source_step=M21.01&metric=ion_uA`는 해당 방문에 실제 적용된 조건별로 공개된 M23 Die를 집계한다. results와 같은 필터 및 as_of를 지원한다.

### 통계·연구·다중 비교

- 전기 특성 필드는 `vth_V, ion_uA, ss_mVdec, ioff_pA, ig_pA`다. `yield_ratio`는 0에서 1, `yield_pct`는 0에서 100, `delta_pp`는 퍼센트포인트다. null은 계산 불가이며 0과 다르다.
- `GET R/yield`는 group_by에 lot(기본), uid, tool, recipe, eps, group_id 중 하나를 쓴다. 기본 source_step은 M23.01, 기본 metric은 ion_uA다. 측정 당시 장비 필터와 source_step의 그룹 기준을 분리한다.
- `GET R/statistics`의 범위 필터는 lot, uid, experiment, tool, recipe, eps다. x와 y는 서로 다른 전기 특성이다. 기본 x=vth_V, y=ion_uA, time=measured_ms이며 time=published_ms도 허용한다. `pair_count`와 `excluded_pairs`를 확인한 뒤 correlation을 해석한다.
- `GET R/study`는 M21.01과 ion_uA가 기본값이다. `control=include`를 주면 실험 선택 시 같은 Lot의 POR 대조군을 추가한다. 응답의 `maps` 키 중 하나가 파일 생성 시 필수 ref다.
- `POST /api/compare`는 1~25개 sources를 비교한다. 각 원소는 run, lot과 선택 experiment, as_of다. 같은 Run·Lot을 반복하면 DUPLICATE_SOURCE다. 첫 원소가 기준이고 minimum은 1~25 정수다. pairs와 warnings에서 UID 대조 가능 여부를 확인한다.

```json
{
  "sources": [
    {
      "run": "SpecRun",
      "lot": "L"
    }
  ],
  "step": "M21.01",
  "metric": "ss_mVdec",
  "minimum": 1
}
```

### 수율 개선 실험 API

경로는 `/api/runs/{run}/` 기준이다. [수율 개선 실험 안내](IMPROVEMENT.md)와 [실행 예제](../tools/improvement_example.py)를 참고한다. 조회와 미리보기에는 Lot 생성·예약·발행 효과가 없다.

- `GET yield-insights`의 `diagnosis`는 현재 Run에서 선택 가능한 물성 조건과 불량 항목별 초기 후보, 해당 불량 수를 담는다. 발행된 Lot 실험을 선택하면 `verification`에서 조회 시점의 발행 개정, 조합별 집계와 UID별 대조 결과를 확인한다. 해당 발행본이 없으면 null이다. `verification.audit[].equipment`는 검증 대상 공정과 M23, 이상 발생 방문의 장비·편차·이상·중단·재세정 기록을 담는다. `incident_wafers`는 이상·중단·재세정이 한 번이라도 있었던 UID 수다. 검증 대상이지만 조회 범위 안에 M23 결과가 없는 UID는 장비 이력도 비워 둔다.
- `POST yield-screen`은 1~3개 Step에서 변경 Recipe 하나씩을 받아 POR를 포함한 모든 조합을 계산한다. 아래 요청의 목표 수율은 99%다. 응답의 `rows`는 모의 수율 순으로 정렬한다. `combination`은 입력 공정의 경로 순서로 부여한 번호이며 순위와 다르다.

```json
{"changes":{"M16.01":"M16.LOW@1","M17.05":"M17.LOW@1","M21.01":"M21.FGA@1"},"reason":"SS","target":99}
```

- `POST yield-plan`은 검증할 조합의 `changes`에 대해 `assignments`와 `rows`를 생성한다. 다음 요청은 신규 FULL Lot에 24장을 배정한다. 기존 Lot은 `lot`에 `{"id":"Trial","slot_rev":1}` 형식을 사용한다. 신규 Lot의 W01 형식 임시 UID는 신청할 때 Lot ID를 앞에 붙여 변환한다.

```json
{"changes":{"M16.01":"M16.LOW@1","M17.05":"M17.LOW@1","M21.01":"M21.FGA@1"},"lot":{"qty":24,"profile":"FULL","prior":false},"seed":101,"start":1,"repeats":3}
```

- `POST yield-experiment.xlsx`는 `filters`, `target`, `screen`, `plan`을 모두 받는다. `filters`에는 조회된 `yield-insights`의 필터를 보내고 `target`에 0~100 사이의 수율을 지정한다. `screen`과 `plan`은 위 두 요청의 본문 또는 null이다. 모의 비교의 항목과 목표가 조회 및 저장 조건과 일치해야 한다. 배정 조건은 모의 비교에서 선택한 변경의 일부 또는 전부여야 한다. 검증만 저장할 때는 둘 다 null로 지정한다.

요청할 수 있는 변경 Recipe는 `diagnosis`에서 확인한다. 기본 Recipe 외의 임의 조합을 보내면 DOE_LEVELS가 발생할 수 있다. `yield-plan`은 shuffle을 내부에서 켜며 신규는 FULL과 prior=false, 기존은 M23.01이 있는 경로를 요구한다. 계획을 실행하려면 `APPLY_LOT` 이후 승인·발행이 별도로 필요하다.

<a id="files"></a>

## 12. CSV와 Excel 파일

- `export.csv`는 sample이 필수이고 limit을 1000으로 고정한다. after는 건너뛰는 행 수다. 결과가 없으면 404다. 응답 열은 해당 행 키의 합집합을 정렬한다. UTF-8 BOM을 포함한다. 페이지 수를 확인하려면 observations에서 같은 sample을 먼저 조회한다.
- `study.csv`와 `study.xlsx`는 `ref`를 생략할 수 없다. `GET R/study`의 `maps` 키 중 하나를 선택한다. 기본 POR가 대상에 없으면 실제 키를 사용한다. 비교 시각은 보고서의 as_of로 고정한다.
- `m23-summary.xlsx`의 wafer_lot은 Wafer 시트의 Lot 선택이다. `yield-insights.xlsx`는 조회한 filters를 쿼리로 직렬화한다. `compare.xlsx`, `inline.csv`, `inline.xlsx`는 대응 POST와 본문 구조가 같다. 저장된 Inline 판본도 받을 수 있다.
- CSV는 `text/csv`, XLSX는 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`다. 서버가 MIME 끝에 `charset=utf-8`을 붙여도 XLSX는 바이너리로 보존한다. Content-Disposition으로 파일명이 제공되지 않는다. 실패 시 JSON이므로 상태를 검사한다.

실습 Run ID를 VF_RUN에 넣은 다음 아래처럼 원시 CSV를 받는다. 경로를 고정하는 대신 분석 파일의 범위와 시각이 드러나는 이름을 사용한다.

```bash
mkdir -p results/analysis
curl --fail --silent --show-error --get \
  -H "Authorization: Bearer $VF_TOKEN" \
  --data-urlencode 'sample=L/M23.01/L-W01' \
  --data-urlencode 'as_of=400000000' \
  "$VF_API/runs/${VF_RUN:?Set VF_RUN}/export.csv" \
  -o "results/analysis/${VF_RUN}_400000000ms_L-W01.csv"
```

<a id="admin"></a>

## 13. 분석 저장, 복구 지점과 이력 관리

### 가동률, 계측 대조와 분기 API

경로는 `/api/runs/{run}/` 기준이다. [통합 시험](../tests/test_monitoring.py)에 권한·오류·복구 사례가 있다.

- `GET utilization?tool=FGA-01&from_ms=0&to_ms=5000000`으로 단일 장비를 조회한다. tool을 생략하면 전체 장비 집계, to_ms를 생략하면 현재 시각까지 조회한다. 상세 동작은 after로 건너뛸 행 수를 지정한다.
- `GET coverage?experiment=Compare`는 최초 EPS 기준으로 집계한다. lot, uid, step, as_of로 범위를 줄일 수 있다. `GET statistics?x=vth_V&y=ion_uA&time=published_ms`는 공개된 M23 관측을 집계한다. experiment, lot, uid, tool, recipe, eps, as_of를 선택할 수 있다.
- `POST inline`, `POST inline.csv`, `POST inline.xlsx`에서 필수 step과 metric을 지정한다. 측정 시작·종료 ms는 `start`, `end`다. 최근 기간은 두 필드를 생략하고 `last_hours`에 정수 8, 24, 72 중 하나를 넣는다. 응답의 `filters`에는 공개 시점에서 역산한 `start`, `end`가 들어간다. [필터와 저장본 요청 예시](INLINE.md)를 참고한다.
- `SAVE_ANALYSIS`의 target은 분석 ID이며 expected_rev는 해당 ID의 마지막 버전이다. 최초에는 0이다. args에 as_of, filters와 metric_rev 값 `M23-DIE@1` 또는 `INLINE@1`을 넣는다. `GET analyses`에서 M23 목록을, `GET analyses?metric_rev=INLINE%401`에서 Inline 목록을 확인한다. 조회 시 id, rev를 함께 지정하면 저장한 결과를 조회한다.
- 정지 상태에서 Run ID와 현재 개정으로 `CHECKPOINT`에 checkpoint_id, `FORK`에 checkpoint_id와 new_id를 보낸다. `GET checkpoints`에 id를 지정하면 저장한 시점의 상태를 확인한다. 물성과 미래 사건 목록은 응답에서 제외한다.

`SAVE_ANALYSIS`는 서버가 주어진 필터와 시각으로 계산해 저장한다. 같은 ID는 metric_rev를 바꿀 수 없다. M23은 trend, Inline은 rows가 비어 있으면 NO_DATA다. analyses 목록의 `items[]`는 id, rev, ms, actor를 제공한다. id와 rev를 주면 당시 계산한 원문을 받는다. 복구 지점 저장과 달리 시뮬레이션 상태를 복제하지 않는다.

### 영구 삭제 전 미리보기

`GET /api/history`와 `POST /api/history/delete`는 ADMIN 전용이다. 선택한 데이터는 영구 삭제된다. **먼저 별도 DB 백업을 확보하고, 미리보기에서 선택한 대상과 의존 관계를 검토한다.** 자동 운전 중인 대상은 거절된다. 삭제 요청은 명령 경로를 거치지 않는다.

1. 미리보기의 `items[]`에서 id, version, status, lots, experiments, snapshots, families, checkpoints, analyses를 확인한다. version은 삭제 검증용 문자열이며 Run.rev와 다르다.
2. `runs`에 `Run ID → 미리보기 version` 사전을 보낸다. `scope="lots"`는 하나의 Run과 중복 없는 비어 있지 않은 `lots` 배열이 필요하다. `scope="runs"`는 지정 Run들, `scope="all"`은 현재 설치의 모든 Run과 버전이 일치해야 한다. 마지막 두 경우 lots 키를 보내지 않는다.
3. `confirm`은 정확히 DELETE다. 아래 값은 구조 예시로 실제 버전이 아니다. 성공은 `{"ok":true,"scope":"lots","deleted":1}`처럼 삭제 대상 단위의 수를 준다. 응답이 유실되면 먼저 상태를 다시 조회한다. 사용자 계정과 발행된 마스터는 Run 삭제 대상에서 제외한다.

```json
{
  "scope": "lots",
  "runs": {
    "Demo": "REPLACE_WITH_PREVIEW_VERSION"
  },
  "lots": [
    "L"
  ],
  "confirm": "DELETE"
}
```

Lot별 삭제가 연관 데이터에 미치는 영향과 복구 절차는 [테스트 이력 관리](ADMIN.md)와 [이력 처리 코드](../virfab/history.py)를 확인한다. 작업 중이거나 연결된 Lot이 있으면 자동으로 선택을 넓히지 않는다.

<a id="errors"></a>

## 14. 오류 진단과 재시도

실패는 보통 `{"ok":false,"code":"…"}`에 세부 필드를 추가한 형태다. 모든 오류가 current_rev나 메시지를 제공하지는 않는다. 서버 로그와 연계할 때 Run·actor·명령 ID·op·target·가상 시각과 상태 코드를 기록하고 Bearer 토큰은 제외한다.

### ECO의 신규 신청에서 409 STALE이 올 때

웹 화면의 “개정이 변경됐습니다. 최신 정보를 확인하세요.”는 여러 STALE 응답에 공통으로 쓰인다. 2절 실행 완료 후 동일한 실험 ID Gas에 새 요청 ID로 APPLY_LOT을 보냈을 때의 실제 응답이다.

```json
{
  "affected_ids": [
    "Gas"
  ],
  "code": "STALE",
  "current_rev": 5,
  "ok": false
}
```

1. `GET R`의 `experiments.Gas`에서 lots, status, rev를 확인한다. 실험 ID는 Run 전체에 속하므로 대상 Lot만 바꿔도 중복된다. 서버는 존재 여부 검사에 앞서 현재 rev와 신규 요청의 0을 비교한다.
2. 새 실험이라면 기존 실험은 유지하고 **사용하지 않은 실험 ID와 새 명령 id**를 정한다. expected_rev는 여전히 0이다. 예를 들어 Gas-2가 비어 있으면 target으로 선택한다. 기존 실험을 개정하려면 REVISE 절차를 사용한다.
3. 중복이 없으면 Lot의 slot_rev와 slot_map, 복사 대상 Lot, 초안 저장 시점과 작업 착수를 확인한다. 최신 슬롯 기준으로 UID 선택을 재검토하고 승인한다. STALE을 받았다고 current_rev를 자동 대입해 강제 재전송하지 않는다.

### 주요 응답별 처리

| HTTP | code | 확인·재시도 방법 |
|---|---|---|
| 400 | FIELD, UNKNOWN_OP | 본문 타입·길이·필수 키·철자·epoch를 확인한다. fields가 있으면 기본 args 목록과 비교 |
| 401 | UNAUTHENTICATED | Bearer 누락, 교체·비활성화된 토큰 점검 |
| 403 | FORBIDDEN, MISSING_OWNER | me.roles, me.ops와 실제 신청자·공동 서명자 확인 |
| 404 | NOT_FOUND | 경로·Run·대상 ID와 지정 시점의 공개 여부 대조 |
| 409 | KEY_CONFLICT | 같은 요청 id로 다른 내용을 전송함. 최초 의도와 결과 확인 후 새 요청에만 새 ID 사용 |
| 409 | STALE, STALE_CLOCK, DRAFT_CHANGED | 대상 개정·슬롯, 시계 epoch, 개인 초안 rev 각각 재조회 |
| 409 | CONDITION_CONFLICT, WIP_CONFLICT, SHARED_RIGHT | experiment, step, uid 등 충돌 정보와 기존 권리 확인. 조건이나 할당 범위 재검토 |
| 409 | STARTED, LOCKED, SORT_CONFLICT, CHANGED | 착수·재편·검토 중 상태 확인. 이전 서명 재사용 금지 |
| 409 | SCAN_MISMATCH | diff와 저장된 격리·스캔 이력 확인. 최신 transfer 또는 재편 rev로 재대조 |
| 409 | MODE, NO_NEXT | 시계 상태와 flow.waits, hold, 반송, EPS, 입고 예정 확인 |
| 409 | REMEASURE_REQUIRED, THICKNESS_REQUIRED | 실패 UID 재측정 또는 재세정 대상별 하한 검토 완료 |
| 409 | HISTORY_CHANGED, RUN_ACTIVE, LOT_BUSY, SHARED_LINEAGE, SHARED_EXPERIMENT | 대상 상태와 미리보기 재확인. 삭제 범위를 임의 확장하지 않는다 |
| 422 | FIELD, INVALID_WINDOW, INVALID_LIMIT, DOE_LEVELS, DOE_CAPACITY | 자료형·단위·기간·수준과 need, available 재검토 |
| 422 | FUTURE_DATA, NO_HISTORY, NO_DATA, EPS_REQUIRED, PREREQUISITE | 현재 시각·조회 지원 여부·발행과 선행 물성 확인 |
| 500 | SERVICE | URL, 재현 입력, 서버 로그 확인. 쓰기 결과 확인 전 다른 id로 중복 호출 금지 |

명령과 단계에 따라 같은 code가 400과 422 또는 409와 422 양쪽에 쓰일 수 있다. 결과 해석에는 HTTP 상태와 code를 함께 사용한다. `GET R/audit`는 ADMIN 전용 명령 감사이며 일반 조회·형식 오류까지 모두 기록하는 HTTP 접속 로그는 아니다.

<a id="tests"></a>

## 15. 연동 확인과 구현 근거

| 검증할 동작 | 대조할 결과 |
|---|---|
| 첫 연결 | /me에 필요한 역할과 ops, /runs에 기존 Run 목록 |
| 재전송 | 동일 CREATE_RUN ID와 본문은 최초 응답 재사용, 같은 ID의 다른 reason은 KEY_CONFLICT |
| 신청과 발행 | 신청 직후 ALLOCATED, 승인 후 APPROVED, 발행 후 ISSUED. 4장·유효 Die 2484개·PASS 1111개 |
| 공개와 저장 | Inline 조회 후 SAVE_ANALYSIS, snapshot으로 같은 행을 조회. 공개 직전 as_of에서 해당 표본이 제외되는지 확인 |
| 파일 | CSV의 헤더와 데이터, XLSX의 ZIP 구조와 시트, 필터·시각 일치 |
| 권한과 삭제 | 별도 테스트 DB의 ADMIN 미리보기로만 삭제 검증. 다른 역할·오래된 version 요청의 거절 확인 |

초판 작성 시 임시 DB와 로컬 HTTP 서버에서 위 경로 표의 54개 조합을 호출했다. [명령 사전](API-commands.md)에는 64개 op마다 명령 처리기를 통과한 성공 예를 하나씩 실었다. 각 예는 개별 사전 상태를 전제로 한다. 모든 오류·역할·조합을 전수 검증했다는 의미는 아니다.

- [일반 명령과 실험](../virfab/commands.py) · [Lot별 권리 검사](../virfab/lot_trials.py) · [발행 후 변경](../virfab/trial_changes.py) · [공통 Plan](../virfab/issuance.py)
- [운영·복구](ADMIN.md) · [장비 효과](REALISM.md) · [실험 사용법](EXPERIMENTS.md) · [조회 시험](../tests/test_monitoring.py) · [통합 시험 시나리오](../tests/scenario.py)
- 기본 회귀시험은 프로젝트 루트에서 `uv run python -m unittest discover -v`로 실행한다. 실행 결과를 보관하면 `results/tests/`를 사용한다. 별도 인수시험 범위는 [검증 안내](VALIDATION.md)를 따른다.

### 분석 응답에서 행을 연결하는 법

| 경로와 행 | 식별 키 | 해석할 필드 |
|---|---|---|
| `results.items[]` | id | sample 단위의 count와 bins, 공개 시각. 1개 묶음은 여러 판독을 가질 수 있다 |
| `observations.items[]` | id와 개별 관측 키 | 표본마다 다른 metric, unit, value, quality, 좌표 또는 Die 특성·판정. 같은 Wafer라도 방문과 시도를 구분한다 |
| `inline.rows[]` | lot, uid, job, visit, sample | raw와 n, mean, sd, min, q1, median, q3, max, points, alerts. 장비 자체의 tool·age와 원인 공정의 source_tool·source_age를 구분한다 |
| `m23-summary.lots[]` | lot | 대상 wafers, 공개 published, bins, valid, yield_ratio와 metrics. Lot 합산 수율은 유효 Die 수를 분모로 쓴다 |
| `m23-summary.wafers[]` | lot, uid | Lot 행과 같은 집계 필드. 대상 Wafer라도 비공개면 유효한 수율이 없을 수 있다 |
| `yield-insights.wafers[]` | lot, uid, sample | published_ms, valid, passed, failed, held, yield_pct, reasons, 다섯 전기 특성, inline, sources, changes. 선택 Step의 recipe와 tool을 함께 본다 |
| `yield-insights.verification.audit[]` | uid | expected와 actual을 대조하고 status 및 equipment로 실행 조건과 장비 이상을 구분한다 |
| `study.wafers[]` | lot, uid, sample | recipe, role, tool, parameters, other로 선택 조건 밖의 차이를 본다 |

다른 Run에 같은 Lot 또는 UID 문자열이 존재할 수 있다. 외부 저장소에서는 Run ID를 함께 저장하고, 조회본에는 모델·기준 개정과 조회 시각을 보존한다. 임시 배정 UID와 실제 입고 UID는 Slot 매핑으로 연결한다.
