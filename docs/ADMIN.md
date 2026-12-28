# 계정과 데이터 관리

[프로젝트 안내](../README.md) · [시험 결과와 예제](../results/README.md)

## 계정과 운전 환경

`account`가 출력한 토큰으로 [로컬 운영 화면](http://127.0.0.1:8011)에 로그인한다. [처음 실행하기](../README.md)의 계정 생성 명령은 개인 실습용 복수 역할 계정을 만든다. 역할별 검증에서는 `uv run main.py account researcher ENGR`처럼 계정을 따로 만든다. ADMIN은 관리 권한을 가지며 ENGR·ECO 등 업무 권한은 명시적으로 부여한다. 모든 활성 역할에 VIEW가 포함된다. 같은 이름으로 다시 생성하면 토큰과 역할을 교체한다. `uv run main.py disable lab`으로 비활성화한다. 토큰 해시와 역할은 SQLite에, 로그인 토큰은 탭의 sessionStorage에 보관한다. 현재 설치의 모든 계정은 모든 Run에 대한 조회 권한을 공유한다. 개인 초안과 조건 템플릿은 각 Run에서 저장한 ENGR 계정만 조회·수정할 수 있다.

기본 DB는 `virfab.db`다. `uv run main.py --db other.db serve --port 8012`로 별도 설치를 실행할 수 있다. DB당 서버 프로세스 하나를 사용한다. 서버가 시작되면 진행 중인 AUTO를 PAUSED로 바꾼다. 각 운전의 가상 시간과 장비 예약은 독립적이다.

## 저장과 복구

```bash
uv run main.py backup snapshot.db
uv run main.py --db restored.db restore snapshot.db
uv run main.py --db restored.db serve --port 8012
```

DB 전체와 SHA-256 파일을 함께 보관한다. 복원은 새 경로에서 수행한다. 해시, SQLite 무결성, 스키마와 모델 버전, 사건 수 및 공개 시각을 확인한다. 복원본은 당시 계정도 포함한다. 이관 시 동일 코드, uv.lock, ZIP, 백업과 해시를 복사하고 새 경로에 복원한다. 롤백은 서버를 종료하고 기존 버전과 이전 정상 사본으로 실행한다. 현재 스키마는 v1이며 다른 버전으로의 자동 변환은 제공하지 않는다.

## 테스트 이력 관리

ADMIN 계정으로 로그인한 뒤 상단 **테스트 이력 관리**를 연다. 운전을 정지하고 삭제 범위와 대상, 관측 건수를 확인한 다음 삭제 버튼과 확인창에서 확정한다. 여러 사용자가 공유하는 DB에 적용된다.

- **현재 운전에서 Lot 선택**은 선택한 Lot의 Wafer, 작업, 반송, 보류, 물성, 관측·곡선 및 연결된 실험과 EPS를 정리한다. 같은 실험에 묶인 Lot과 재편으로 연결된 부모·자식 Lot은 함께 선택한다. 예약·반송·차량 복귀·처리·재편 중인 Lot은 작업이 끝난 뒤 선택할 수 있다. 삭제한 Lot이 포함된 복구 지점과 저장 분석 버전도 함께 정리한다. 독립된 분기본은 별도로 선택한다. 가상 시각과 장비 누적 사용량은 유지된다. 기간별 가동률은 남아 있는 작업을 기준으로 집계한다.
- **운전 선택**은 선택한 Run과 그 안의 테스트 이력을 모두 제거한다. 같은 ID로 새 운전을 생성하면 시각 0부터 다시 시작한다.
- **전체 운전**은 DB에 있는 모든 Run을 제거한다. 계정과 Fab 기준 정보는 유지된다. 삭제 계정과 시각, 범위, 수량은 설치 관리 이력에 기록한다.

Lot을 개별 삭제하면 해당 Lot에 연결된 개인 초안도 삭제한다. 운전을 삭제하면 그 운전에서 모든 계정이 저장한 초안과 템플릿도 삭제한다.

목록을 연 뒤 다른 사용자가 대상을 변경하면 삭제를 중단한다. 창을 다시 열어 최신 목록을 확인한다. 삭제한 데이터 복구에는 삭제 전 백업이 필요하다.

## 공통 RMS 적용과 계정 범위

서버를 정지하고 **기존 버전에서** 전체 백업과 해시를 먼저 보관한다. 아래에서 백업과 복원 대상은 아직 존재하지 않는 파일 경로로 지정한다. 실 DB를 직접 이관하기 전에 새 버전에서 복사본을 점검할 수 있다.

```bash
uv run main.py --db virfab.db backup /path/to/before-rms.db
# 새 버전으로 전환한 뒤
uv run python -m tools.rms_migration_check /path/to/before-rms.db
uv run main.py --db /path/to/verify.db restore /path/to/before-rms.db
uv run main.py --db /path/to/verify.db check
```

Store가 DB를 열 때 SQLite v1에 다음 테이블과 인덱스를 없을 때만 추가한다. 원본 Master·계정·기존 Run·물성·측정 테이블은 이관 단계에서 다시 쓰지 않는다. 적용 후 서버 재시작 시 종전과 같이 자동 운전은 일시 정지된다.

| 테이블 | 범위와 복구 단위 |
|---|---|
| research_profiles | actor에 고정된 연구 영역 |
| recipe_assets | (scope,id) 기본키, 문서·계열·상태·조건 해시. RELEASED 조건은 영역별 유일 |
| recipe_events | 증가 순번, 시각, op, 작업자, 사유와 대상 문서 또는 활성화 근거 |
| recipe_commands | (scope,actor,id)와 요청 해시, HTTP 상태 및 응답 |

운전별 고정값은 runs.state의 rms에 저장된다. 전체 DB를 함께 백업한다. CHECKPOINT와 FORK는 공통 자산 백업을 대신하지 않는다. Lot·Run 이력 삭제는 공통 등록 및 초안을 제거하지 않는다. 롤백은 이전 코드와 변경 전 백업을 별도 경로에 복원해 수행한다. 새 자산이 있는 DB를 이전 코드로 열지 않는다.

외부 계정에는 **반드시 --research-scope를 지정**한다. 기존 계정과 옵션이 없는 계정은 일반 내부 계정이다. 같은 actor로 재발급하면 기존 토큰과 프로필이 교체되므로 재발급할 때도 이 옵션을 유지한다. ADMIN과 제한 프로필은 겸할 수 없다. 실제 토큰을 저장소에 남기지 않는다.

```bash
uv run main.py account eng1 ENGR --research-scope SHARED
uv run main.py account eco1 ECO --research-scope SHARED
uv run main.py account op1 OP --research-scope SHARED
```

SHARED는 기본 공통 연구 영역이다. 다른 평가에는 독립된 이름을 사용하고 ADMIN이 같은 scope의 Run을 만들어 준다. REVIEW_로 시작하면 별도 EQ가 검토한다. 예를 들어 REVIEW_LAB의 ENGR와 EQ를 서로 다른 actor로 발급한다. 그 외 영역의 ENGR는 유효한 설정을 직접 등록한다. STANDARD는 시스템 예약 영역이다. 제한 계정의 외부 연동은 [공개 계약](RESEARCH_API.md)만 허용한다. 운영자와 평가용 데이터의 완전 분리가 필요하면 DB와 서버도 분리한다.
