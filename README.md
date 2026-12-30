# Virtual Fab · NMOS_01

5 μm급 Planar NMOS 공정을 가상 시간으로 운전하는 단일 PC용 반도체 Fab 시뮬레이터입니다. **Lot별로 실험을 신청하고, Wafer마다 다른 공정 조건을 적용한 뒤, Inline 계측과 최종 전기검사 결과를 비교**할 수 있습니다.

[처음 실행하기](#처음-실행하기) · [첫 Lot 운전](#첫-lot-운전) · [실험 신청과 분석](#실험-신청과-분석) · [업무별 안내](#업무별-안내) · [시험 결과와 예제](results/README.md)

## 공정 조건을 직접 설계하려면

새 운전에서 **물성 모델 → 공정 제어 · PARAMETRIC@1 (RMS)**을 고릅니다. **Recipe 관리**에서 Step별 POR와 Split을 검색하고, 필요한 조건이 없으면 기존 개정을 복제해 여러 제어값을 함께 바꿉니다. 초안을 검증하고 등록한 뒤 **현재 운전에 활성화**합니다. 실험 신청에서는 확정된 개정을 Wafer별로 배정합니다. 같은 개정은 다른 호환 Run에서도 활성화해 재사용할 수 있습니다.

이미 등록한 Recipe는 `RELEASED` 개정을 선택하세요. **현재 운전에 활성화 → ECO에서 선택**을 누른 뒤 Wafer를 지정하고 신청합니다. F08·LINKED 운전에서는 관리자 계정으로 **PARAMETRIC 운전 생성**을 눌러 같은 기준 정보의 공정 제어 운전을 만들 수 있습니다. 새 운전에서 사용할 개정마다 활성화하세요.

**Recipe 관리 → 초안 삭제 / Recipe 삭제**로 사용자 작성 항목을 제거합니다. 등록 개정을 삭제하면 같은 영역의 모든 운전에서 신규 사용이 중지됩니다. 삭제한 항목은 **상태 → 삭제됨**에서 확인하며, 과거 EPS와 실행 이력은 유지됩니다. [권한과 상세 절차](docs/RMS.md#recipe-삭제)

기본 운전은 계속 F08-UID@2를 사용합니다. 기존 운전은 자동 전환되지 않습니다. 운영 DB는 [백업과 적용 절차](docs/ADMIN.md)를 확인한 뒤 새 서버에서 여세요.

일반 계정으로 **Recipe 관리 → Step → 공통 라이브러리**에서 기존 ID를 검색하고 **ECO에서 선택**을 누릅니다. F08·LINKED에서는 원본이 선택됩니다. PARAMETRIC에서는 `M16.LOW@1`은 RF 280 W, `M17.LOW@1`은 바이어스 92 V로 실행합니다. **제어값 대안**으로 표시된 항목의 결과는 새 모델에서 계산하므로 기존 효과와 다를 수 있습니다. [기존 조건 505개 대응표](results/examples/rms_mapping.csv)

[Recipe 관리와 지원 범위](docs/RMS.md) · [연구 API](docs/RESEARCH_API.md) · [공개 설정표](results/examples/parameter_catalog.json) · [검증 보고서](docs/RMS_VALIDATION.md)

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
5. **데이터**에서 해당 Lot과 UID를 선택해 M23 Die 판정, Wafer Map과 전기 특성을 확인합니다. 새 Run의 기본 조건에서는 Lot 수율 20~50%를 목표로 설계했습니다. SS와 Ig를 개선한 뒤에도 Ion과 Ioff 불량이 남는지 확인하세요.

**데이터 → Lot · Wafer 수율 및 전기 특성 요약**에서 다섯 특성과 Die Spec을 한 번에 비교합니다. Lot을 누르면 아래 Wafer 표가 해당 Lot으로 좁혀집니다. **Inline 계측 → 측정 기간**에서 최근 8시간·24시간·3일 또는 직접 지정한 가상 시간 범위를 조회합니다.

**데이터 → [수율·특성 분석](docs/INSIGHTS.md)**에서 M23 공개 기간과 Lot을 지정합니다. **불량 기여도**에서 이탈 항목을 고르면 공정별 조건 차이와 Inline 상관을 볼 수 있습니다. **Wafer 통합표**에서 UID별 계측값을 확인하고 **장비·정비 전후**와 **실험 효과**에서 기본 조건 또는 기준 Lot과 비교하세요. [예제 Excel](results/examples/yield_insights.xlsx)에서 16개 시트를 확인할 수 있습니다.

**데이터 → 수율·특성 분석 → [개선 실험](docs/IMPROVEMENT.md)**에서 목표 수율과 후보 공정을 정해 모의 계산합니다. 비교할 조합을 고르고 **배정 미리보기 → 신청 초안으로**를 누르면 ECO에서 Wafer별 조건을 검토할 수 있습니다. M23 결과가 공개되면 대상 실험을 선택하고 **실행 검증**에서 배정과 실적을 대조하세요.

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

### 수율을 높이는 실험

**서버 재시작 후 새 Run에서 FULL Lot을 생성**하면 `F08-UID@2`를 사용합니다. 기존 `F08-UID@1` Run의 새 Lot, 백업 복원과 분기는 이전 계산식을 유지합니다. 운전 개요에서 모델과 Die Spec 버전을 확인하세요.

새 운전의 **Die Spec v2**는 Vth 2.25~2.45 V, Ion ≥ 110 µA, Ioff ≤ 20 pA, |Ig| ≤ 10 pA, SS ≤ 130 mV/dec입니다. 경계값은 합격입니다. 기존 운전과 그 복원·분기본은 새 Lot도 기존 기준으로 판정합니다.

**데이터 → 수율·특성 분석 → 개선 실험**에서 M16.01 보호막 적층(`M16.LOW@1`), M17.05 Pad 개방(`M17.LOW@1`), M21.01 최종 열처리(400°C·30분 유지, N₂ → `M21.FGA@1`)를 함께 비교하세요. M20부터 시작하면 앞의 두 공정은 이미 끝난 상태입니다.

Seed 101의 24장 FULL Lot에서 8가지 조합을 3장씩 실행한 결과입니다.

| 기본 조건 | FGA만 변경 | 두 공정 변경 | 세 공정 변경 |
|---:|---:|---:|---:|
| 33.66% | 58.78% | 70.85~86.10% | 84.76% |

저손상 조건이 계면 손상을 줄이면 FGA의 SS 개선 효과가 커지고 게이트 누설도 줄어듭니다. 조합마다 다른 Wafer를 배정했으므로 수율 차이에는 Wafer 편차도 포함됩니다. Seed, UID, 장비 상태에 따라 달라지며 20~50%는 기본 Lot의 설계 목표입니다. [8개 조합과 재현 절차](docs/IMPROVEMENT.md#예제-결과-해석) · [5개 Seed 모의 결과](results/examples/yield_window.csv)

### Lot 자동 투입

**자동 투입**은 운전별로 설정하며 기본값은 꺼짐입니다. **MES → 자동 투입 관리**에서 신규 Lot을 정기 생성하거나 입고된 Lot을 예약합니다. 예약한 실험 Lot은 모든 관련 EPS가 발행되고 가상 시각과 재공량 조건을 충족해야 투입됩니다. [예약과 대기 사유](docs/INTAKE.md)에서 처리 순서를 확인하세요.

### 장비 자동 정비

모든 장비에 [종류별 정비 기준](docs/FAB.md#장비별-정비-기준)이 기본 적용됩니다. **운영 관리 → 장비 선택**에서 EQ가 해당 장비의 정비 주기와 시간을 변경할 수 있습니다. MET-01의 기본값은 127장·가상 45분입니다.

### 장비 편차와 공정 이상

**운영 관리 → 장비 선택 → 장비 편차 · Drift · 확률 고장 · 공정 이상**에서 EQ가 선택 장비나 전체 장비에 모델을 켭니다. 기본값은 꺼짐이며 다음 작업부터 적용됩니다. 장비별 고유 편차와 정비 전후 Drift를 비교하거나 MTBF·MTTR, Particle 증가, 온도 편차, Inline 계측 실패를 설정할 수 있습니다.

**MES → 대상 Lot**에서 일반 Inline 재측정과 QA 승인, Q-Time 초과 후 두께 검토 및 재세정을 진행합니다. [설정 예시와 복구 절차](docs/REALISM.md)에서 적용 범위와 가상 모델의 가정을 확인하세요.

### 생산 추이와 병목 확인

**현황 → 생산 추이·병목 분석**에서 일별 투입·Fab Out·WIP·평균 CT와 시간당 생산량을 확인하세요. **장비별 병목**에서 장비를 누르면 대기 Lot과 사유가 표시됩니다. **Port·Stocker**에서 도착 Port가 가득 찬 Lot과 Stocker 여유를 확인할 수 있습니다. [지표 정의와 화면 예시](docs/FAB.md)

## 업무별 안내

| 하려는 작업 | 관련 문서 |
|---|---|
| 화면과 담당 업무 찾기 | [메뉴와 Lot 관리](docs/WORKSPACE.md) · [ENGR 업무와 Wafer 추적](docs/ENGINEER.md) · [명세 화면 26개](docs/SCREENS.md) |
| 실험 설계·승인·변경 | [수율 개선 실험과 실행 검증](docs/IMPROVEMENT.md) · [Lot별 신청과 공통 Plan](docs/EXPERIMENTS.md) · [조건 변경과 수율 분석](docs/RESEARCH.md) |
| 생산 운전과 장비 관리 | [자동 투입](docs/INTAKE.md) · [배정과 납기](docs/DISPATCH.md) · [Fab 설계·장비·반송·공정 실습](docs/OPERATIONS.md) |
| 계측과 품질 비교 | [수율 추이와 실험 효과](docs/INSIGHTS.md) · [Lot·Wafer 수율과 Spec](docs/ELECTRICAL.md) · [Inline 기간 조회와 SPC](docs/INLINE.md) · [DOE와 여러 운전 비교](docs/OPTIMIZATION.md) |
| 계정, 이력 정리, 백업과 복원 | [계정과 데이터 관리](docs/ADMIN.md) |

**데이터 보관** · 운전 이력은 SQLite DB에 저장됩니다. 파일로 내보낸 [시험 보고서와 실습 예제](results/README.md)는 별도로 관리합니다. 웹에서 테스트 이력을 삭제하기 전에는 `uv run main.py backup snapshot.db`로 DB를 백업하고 함께 생성된 SHA-256 파일도 보관하세요.

## 개발과 검증

| 위치 | 내용 |
|---|---|
| [main.py](main.py) · [virfab/](virfab/) | 서버 실행, 시뮬레이션 엔진, SQLite 저장소, 웹 화면 |
| [tests/](tests/) · [tools/](tools/) | 회귀·인수 시험, 예제 생성과 배포 도구 |
| [docs/](docs/) · [results/](results/README.md) | 업무별 문서, 화면 예시, 시험 결과와 분석 파일 |
| `dist/` · `archive/` | 로컬 배포본과 이전 파일 보관소. 소스 배포 ZIP에는 포함되지 않습니다. |

[개발 명세](Virtual_Fab_Spec_v1.0.md) · [요구사항과 구현 위치](docs/IMPLEMENTATION.md) · [HTTP API 명세](docs/API.md) · [명령 72개와 요청·응답 예제](docs/API-commands.md) · [개발 이력](docs/HISTORY.md)

새 문서는 `docs/`, 화면 자료는 `docs/screens/`에 둡니다. 생성 데이터는 [결과물 저장 규칙](results/README.md)에 따라 시험, 실습 예제, 개별 운전 분석으로 나눕니다. 이전 버전과 정리 대상 파일은 삭제하지 않고 `archive/`에 보관합니다.

전체 회귀 시험은 `uv run --frozen python -m unittest discover`로 실행합니다. [인수 시험](results/tests/acceptance.csv)은 90건 중 89건 통과이며, AT-055의 Gate CD 기준값과 계산값 차이가 남아 있습니다. [시험 결과와 배포 절차](docs/VALIDATION.md)에 재현 명령, 판정 근거와 성능 측정 조건을 정리했습니다.
