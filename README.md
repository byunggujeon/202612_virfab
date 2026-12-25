# Virtual Fab · NMOS_01

5 μm급 Planar NMOS 공정을 가상 시간으로 운전하는 단일 PC용 반도체 Fab 시뮬레이터입니다. **Lot별로 실험을 신청하고, Wafer마다 다른 공정 조건을 적용한 뒤, Inline 계측과 최종 전기검사 결과를 비교**할 수 있습니다.

[처음 실행하기](#처음-실행하기) · [첫 Lot 운전](#첫-lot-운전) · [실험 신청과 분석](#실험-신청과-분석) · [업무별 안내](#업무별-안내) · [시험 결과와 예제](results/README.md)

## 시스템 구조

| 단위 | 의미 |
|---|---|
| Run | 독립된 가상 Fab입니다. 같은 Run의 Lot들은 가상 시계, 장비, 반송 자원을 공유합니다. |
| Lot | 함께 입고하고 추적하는 Wafer 묶음입니다. 한 Lot에 여러 실험을 신청할 수 있습니다. |
| Wafer UID | 개별 Wafer의 식별자입니다. Lot 분할·병합 이후에도 공정 이력과 계측값을 연결합니다. |
| Step과 Recipe | Step은 공정 순서의 한 단계이고 Recipe는 그 단계에서 장비가 실행할 조건입니다. |
| EPS | 승인된 실험의 실행 지시입니다. 발행된 지시를 실제 장비·Recipe·측정 기록과 대조할 수 있습니다. |

기본 Fab은 장비 42대와 Stocker 6개를 사용합니다. **FULL** 경로는 입고부터 최종 검사까지 108개 공정 방문을 거칩니다. 일부 구간부터 시작할 때는 먼저 선행 물성을 계산하거나 이전 Lot의 종료 상태를 복제합니다.

## 처음 실행하기

Python 3.11과 uv를 사용합니다. 프로젝트 루트에 있는 `Virtual_Fab_Spec_v1.0.zip`에서 장비·공정 기준표를 읽으므로 파일명과 위치를 유지하세요.

```bash
uv sync --frozen
uv run main.py check
uv run main.py account lab ADMIN ENGR ECO OP EQ QA VIEW
uv run main.py serve
```

[로컬 운영 화면](http://127.0.0.1:8011)을 열고 `account`가 출력한 토큰으로 로그인합니다. 위 명령은 개인 실습용 계정에 모든 역할을 부여합니다.

**기존 사용자**는 `uv run main.py serve`로 서버를 시작하면 됩니다. 같은 이름으로 계정을 다시 만들면 기존 토큰과 권한이 교체됩니다. 기본 DB는 `virfab.db`이며 DB 하나당 서버 하나만 실행합니다. 서버를 다시 시작하면 자동 운전이 정지 상태로 전환됩니다.

## 첫 Lot 운전

먼저 실험을 걸지 않은 Wafer 두 장으로 입고부터 결과 조회까지 확인해 보세요.

1. **운전 생성**에서 기본 Fab을 선택하고 Run ID와 seed를 입력합니다. 예시로 `Demo`와 `101`을 사용합니다.
2. **MES → 입고 정보**에서 Lot ID `L01`, FOUP `F-L01`, Wafer 수 `2`, 경로 **M22 인계 → M23 시험**을 선택하고 **입고**를 누릅니다.
3. **대상 Lot**에서 `L01`을 고르고 **선행 상태 계산 → 투입**을 진행합니다. M22 인계는 자동 진행으로 둡니다.
4. 상단 배속을 **MAX**로 선택하고 **재생**을 누릅니다. 정지한 경우 **현황**에서 완료 여부와 보류·대기 사유를 확인합니다.
5. **데이터**에서 해당 Lot과 UID를 선택해 M23 Die 판정, Wafer Map과 전기 특성을 확인합니다. 기본 조건에서는 SS 규격 때문에 전량 검사 후에도 수율이 0%일 수 있습니다.

[운전 화면 예시](docs/screens/home.png) · [Lot 진행 현황](docs/screens/board.png) · [Wafer 이력](docs/screens/timeline.png)

## 실험 신청과 분석

노광 시간과 Gate CD의 관계를 보려면 새 운전에서 **물성 모델 → 공정 연계 실험 · LINKED@1**과 **FULL** 경로를 선택하세요. 기본 모델과 연계 모델은 물성에 반영하는 조건이 다릅니다. [Step별 조건표](results/examples/conditions.csv)에서 먼저 확인할 수 있습니다.

| 순서 | 화면과 작업 | 담당 |
|---|---|---|
| 1. 신청 | **ECO → 신규 Lot과 함께 신청** 또는 **MES → 이 Lot의 실험 신청·조회**에서 공정과 대상 Wafer를 지정합니다. | ENGR |
| 2. 승인 | 자동 배정한 UID와 조건을 검토하고 신청자가 직접 **ENGR 승인**을 누릅니다. | ENGR |
| 3. 발행 | 승인된 실험의 **EPS 발행**을 진행합니다. | ECO |
| 4. 투입 | **MES → 투입**으로 시작하거나 **예약 투입**에서 시각을 지정합니다. | OP |
| 5. 분석 | **Lot 실험 → Inline 계측**에서 `M07.09 · Lg`를 고릅니다. **공정·장비 분석**에서 선행 공정을 `M07.02`, 비교 기준을 **공정 Recipe**로 선택합니다. | 조회 권한 |

같은 Lot 안의 기준 Wafer까지 비교하려면 **실험** 필터를 **전체**로 두세요. [Gate CD 비교 Excel](results/examples/inline_gate.xlsx)과 [위치별 원시 CSV](results/examples/inline_gate.csv)에서 두 Lot의 예시를 확인할 수 있습니다.

**자동 투입**은 운전별로 설정하며 기본값은 꺼짐입니다. **MES → 자동 투입 관리**에서 신규 Lot을 정기 생성하거나 입고된 Lot을 예약합니다. 예약한 실험 Lot은 모든 관련 EPS가 발행되고 가상 시각과 재공량 조건을 충족해야 투입됩니다. [예약과 대기 사유](docs/INTAKE.md)에서 처리 순서를 확인하세요.

## 업무별 안내

| 하려는 작업 | 관련 문서 |
|---|---|
| 화면과 담당 업무 찾기 | [메뉴와 Lot 관리](docs/WORKSPACE.md) · [ENGR 업무와 Wafer 추적](docs/ENGINEER.md) · [명세 화면 26개](docs/SCREENS.md) |
| 실험 설계·승인·변경 | [Lot별 신청과 공통 Plan](docs/EXPERIMENTS.md) · [조건 변경과 수율 분석](docs/RESEARCH.md) |
| 생산 운전과 장비 관리 | [자동 투입](docs/INTAKE.md) · [배정과 납기](docs/DISPATCH.md) · [Fab 설계·장비·반송·공정 실습](docs/OPERATIONS.md) |
| 계측과 품질 비교 | [Inline 계측과 SPC](docs/INLINE.md) · [DOE와 여러 운전 비교](docs/OPTIMIZATION.md) |
| 계정, 이력 정리, 백업과 복원 | [계정과 데이터 관리](docs/ADMIN.md) |

**데이터 보관** · 운전 이력은 SQLite DB에 저장됩니다. 파일로 내보낸 [시험 보고서와 실습 예제](results/README.md)는 별도로 관리합니다. 웹에서 테스트 이력을 삭제하기 전에는 `uv run main.py backup snapshot.db`로 DB를 백업하고 함께 생성된 SHA-256 파일도 보관하세요.

## 개발과 검증

| 위치 | 내용 |
|---|---|
| [main.py](main.py) · [virfab/](virfab/) | 서버 실행, 시뮬레이션 엔진, SQLite 저장소, 웹 화면 |
| [tests/](tests/) · [tools/](tools/) | 회귀·인수 시험, 예제 생성과 배포 도구 |
| [docs/](docs/) · [results/](results/README.md) | 업무별 문서, 화면 예시, 시험 결과와 분석 파일 |
| `dist/` · `archive/` | 로컬 배포본과 이전 파일 보관소. 소스 배포 ZIP에는 포함되지 않습니다. |

[개발 명세](Virtual_Fab_Spec_v1.0.md) · [요구사항과 구현 위치](docs/IMPLEMENTATION.md) · [HTTP API](docs/API.md) · [개발 이력](docs/HISTORY.md)

전체 회귀 시험은 `uv run --frozen python -m unittest discover`로 실행합니다. [인수 시험](results/tests/acceptance.csv)은 90건 중 89건 통과이며, AT-055의 Gate CD 기준값과 계산값 차이가 남아 있습니다. [시험 결과와 배포 절차](docs/VALIDATION.md)에 재현 명령, 판정 근거와 성능 측정 조건을 정리했습니다.
