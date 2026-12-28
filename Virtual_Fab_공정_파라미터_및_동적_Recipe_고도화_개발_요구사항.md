# Virtual Fab Recipe 관리 시스템 및 공정 파라미터 고도화 개발 요구사항

- 최초 작성일: 2026-12-28
- 개정: v1.1 (Recipe 관리 시스템 중심으로 변경)
- 개발 대상: 기존 Virtual Fab (5 μm planar NMOSFET, NMOS_01)
- 요청 대상: Virtual Fab 프로그램 개발 AI
- 문서 성격: 기존 구현에 대한 변경 요구사항 및 상세 설계 지침
- 목표: 실험관리 ARC 및 엔지니어가 등록된 POR 및 Split Recipe를 조회하고, 필요에 따라 Recipe 관리 시스템에서 신규 공정 Recipe를 설계/등록/재사용하며, 실험을 통해 공정 지식을 확보할 수 있는 가상 Fab 환경 구축
- 이 문서는 이전 변경 요구사항을 대체한다. 이전 문서에 있던 공정 파라미터 기반 물성 모델 고도화, 정보 격리, 기존 Fab 기능의 호환성 및 검증 요구는 유지하되 Recipe의 생애주기와 저장 및 실행 체계를 변경한다.

## 0. 개발 AI에 대한 요청

본 문서는 기존 Virtual Fab을 새로 개발하기 위한 전체 스펙서가 아니다. 이미 구현된 Virtual Fab에 **Fab 공통 Recipe 관리 시스템(Recipe Management System, RMS)**을 추가하고, 해당 시스템에서 관리하는 Recipe가 기존 실험 신청, WIP 배정, EPS 발행, 공정 진행 및 결과 수집/분석에 연결되도록 하는 변경 명세이다. 공정 제어 파라미터로부터 물성 및 결과를 계산하는 모델의 고도화도 함께 수행한다.

현재 Virtual Fab은 108개 공정 방문 중 물류 및 인계 전용 7개를 제외한 101개의 공정/계측/시험 Step에 Step별 5개의 실험 Recipe를 제공한다. POR Recipe는 별도이며, 실험 변경 조건은 총 505개이다. 현재 방식에서도 미리 등록된 Recipe를 활용한다는 점은 실제 Fab 업무 방식과 유사하고, 이 장점은 유지할 필요가 있다. 문제는 적용 가능한 조건이 사전 등록 목록에 한정되고, 연구자가 직접 공정 파라미터를 선정하여 신규 Recipe를 만들고 이후 업무에서 재사용하는 체계가 충분하지 않다는 것이다.

실제 업무 방식에 맞춰 Recipe를 실험계획에 포함되는 일회성 파라미터 조합이 아닌 별도의 관리 대상이자 재사용 가능한 Fab 자산으로 정의한다. 엔지니어 또는 외부 AI Agent는 먼저 해당 Step의 등록 Recipe를 조회하고, 원하는 조건이 이미 존재하면 해당 Recipe를 사용한다. 적합한 Recipe가 없다면 Recipe 관리 시스템에서 기존 POR 또는 적절한 Split Recipe를 복제하거나 기반으로 하여 실제 공정 제어값을 조정하고, 검증 및 등록 후 신규 Recipe의 ID와 개정을 확보한다. 실험 신청에는 직접 파라미터 값을 넣지 않고 등록된 Recipe의 참조만 포함한다.

**최종 개발 목표는 현재의 505개 조건을 제거하거나 실험마다 파라미터를 직접 변경하는 구조로 전환하는 것이 아니다. 기본 POR와 주요 Split 조건을 등록 Recipe로 유지하고, 필요할 때 신규 Recipe를 자유롭게 생성 및 관리하여 반복 활용할 수 있는 Fab을 구현하는 것이다.**

다음 개발 원칙을 준수한다.

1. 기존 Virtual Fab의 소스, Master, DB Schema, 명령 계약, 기존 시험과 문서를 우선 확인한다. 제안한 이름과 저장 방식은 기존 구조에 맞게 조정할 수 있으나 업무 요구사항과 인수기준을 임의로 완화하지 않는다.
2. 기존 NMOSFET 구조, Process Flow, Lot/Wafer/FOUP, 장비 및 물류, 공정 진행, EPS, 실험 배정, 계측 결과 공개, 검사 및 분석 기능을 유지한다.
3. 기존 POR 및 주요 Split Recipe는 RMS에서 조회하고 활용할 수 있게 한다. 기존 조건 중 내부 물성/결과를 직접 설정하는 조건은 기존 모델에서 보존하되, 신규 연구 모델에서는 실제 제어값 기반으로 재정의된 조건만 사용한다.
4. RMS는 특정 실험 또는 Run에 종속되지 않는 공통 관리 모듈로 구현한다. Recipe의 생성, 수정 초안, 검증, 사용 가능 상태 등록, 개정, 재사용 및 사용 중지를 지원한다. 독립 Service/MSA 또는 범용 기업용 RMS 제품의 구축은 요구하지 않는다.
5. 실험 업무에서는 등록된 Recipe ID와 개정을 사용한다. 실험 신청/배정/EPS에 임의 공정 parameter override를 포함하지 않으며 내부 물성값 직접 지정도 금지한다.
6. 신규 Recipe의 설정값은 실제 공정 제어 파라미터이며 물성 및 전기적 특성 결과는 Fab에서 공정을 수행한 후 계산/공개한다. 실제 반도체 공정의 정밀한 물리 예측이나 TCAD는 이번 변경의 목적이 아니다.
7. 기존 모델 및 Run의 이력을 유지한다. 활성 등록 Recipe는 불변 개정으로 관리하며, 동일 Recipe의 후속 개정이 기존 실험, EPS 또는 실행 결과를 변경하지 않도록 한다.
8. Recipe 등록/사용 가능 상태 검토와 개별 실험 승인 및 EPS 발행은 별개의 업무로 관리한다. 연구용 신규 Recipe의 등록이 곧 양산 조건의 적합성 검증 또는 실제 생산 투입 승인을 의미하지 않는다.
9. 단순 화면 구현, 하드코딩된 정답, 시뮬레이션을 거치지 않는 가짜 결과로 완료 판단하지 않는다. UI와 HTTP API로 실제 Recipe를 생성하고 여러 실험에서 활용하여 결과를 확인한다.
10. 개발용 내부 모델, 검증 정답과 외부 연구 Agent에 제공하는 업무용 API/문서를 분리한다. 일반적인 표준/주요 Split Recipe의 공개는 허용하지만, 가상 Fab 내부의 최적 조건이나 민감도를 정답처럼 알려주는 목적으로 제공하지 않는다.

### 0.1 요구사항의 수준

- MUST: 본 변경의 필수 구현 및 검증 항목. 단계로 지정된 경우 해당 단계에서 실동작 검증을 완료해야 한다.
- DEFAULT: 초기 구현 권장값 또는 설계 선택. 근거를 남기고 적절한 대체안을 적용할 수 있다.
- OPTIONAL: 추가 기능 또는 장기 확장 사항. 필수 기능의 미구현을 보완하거나 대체하지 않는다.
- BLOCKED: 자료나 원래 구현 기능이 없어 구현 또는 검증할 수 없는 경우. 해당 사유, 현재 제한, 후속 조치를 명시한다.

### 0.2 기준 자료 및 확인된 현 상태

기준 자료는 기존 Virtual Fab 개발 프로젝트의 현재 소스 및 아래 문서이다.

- Virtual_Fab_Spec_v1.0(1).md: 기존 구현 명세, 특히 18단계 물성 모델, 23단계 시간 전용 조건 검토, 부록 A 공정 방문, 부록 C 실험 조건, 부록 D 모델 함수, 부록 F 명령 및 부록 G 연동 예시.
- API.md: HTTP API 공개 계약, 명령 및 개정 체계, Run/Master 조회, APPLY_LOT, APPROVE, ISSUE, DOE, 계측 및 분석 API.
- 기존 프로젝트에 제공된 Master 원본 ZIP, API-commands.md, 테스트, 실제 DB 및 API 응답이 있다면 반드시 함께 대조한다.
- Experiment_ARC_Spec_v1.0.md는 연동 대상의 참고 자료이다. 본 변경은 Virtual Fab 측에 대한 요구사항이며 ARC 자체를 구현하거나 변경하는 작업은 포함하지 않는다.

기존 명세서와 API 명세를 기준으로 확인한 사항은 다음과 같다.

| 항목 | 기존 구현 내용 |
|---|---|
| 공정과 Recipe | 23개 모듈, 108개 방문, 101개 Step별 변경 Recipe 5개씩, 총 505개 조건과 별도 POR |
| 기존 모델 | F08, LINKED@1, LINKED@2 |
| 기존 조건 구조 | 부록 C의 (Step, parameter=value) 기준 개별 Recipe, 한 조건에 두 개 이상의 입력을 동시에 덮지 않음 |
| 물성 관련 조건 수 | F08: 물성 70, 물성/시간 20, 계측 위치 60, 시간만 355. LINKED@1: 70/225/60/150. LINKED@2: 70/260/60/115 |
| Master 및 Recipe 확인 | GET /api/runs/{run}/masters의 steps 및 variants. 기존 Master 개정 발행과 새 Run 생성 지원 |
| 실험 신청 | APPLY_LOT의 rows: {step, recipe, target:[uid,...]}; 실제 Recipe ID 기준, Wafer/Step 충돌 검증 |
| 승인 및 실행 | ENGR APPROVE, ECO ISSUE, OP RELEASE_LOT. 조건 변경 시 기존 개정/재승인/재발행 계약 |
| DOE | POST /api/runs/{run}/doe; 기존 계약은 Step별 2~6개 Recipe 수준, 1~4개 Step, 미리보기는 부작용 없음 |
| 예측 API | yield-screen, yield-insights, yield-plan 등 내부 모델 기반 또는 추천 정보 포함 기능 존재 |

위 숫자는 전달받은 구현 명세에 기재된 해당 기준 빌드의 상태이며 개발 AI가 실제 서버를 실행해 확인한 최신 값으로 갱신한다. 기존 프로젝트의 소스와 API가 이 문서의 설명과 다르면 현 구현을 먼저 확인하고 변경 영향 및 실제 계약을 기록한다.

## 1. 변경 필요성 및 최종 사용 시나리오

### 1.1 기존 방식의 근본적 한계

기존 Step별 5개 조건의 설계 의도는 다양한 공정 조건을 쉽게 선택하고 Lot 실험, DOE 및 물성 변화의 흐름을 검증하는 것이다. 기존 방식은 해당 목적에는 적합하지만, 실험관리 ARC의 자율적인 연구개발 능력을 검증하는 환경으로서는 한계가 있다.

첫째, 사전 정의된 조건에는 개발자가 이미 선정한 실험 인자와 변경 수준이 포함되어 있다. AI는 어떤 실험을 수행해야 할지 판단할 수 있지만 새로운 파라미터 값이나 사전 정의되지 않은 조합을 자유롭게 설정하지 못한다.

둘째, 하나의 Step에서 여러 공정 파라미터를 동시에 변경하고 그 상호작용을 검증하는 실험이 제한된다. 기존의 서로 다른 Step별 Recipe 조합 DOE만으로는 동일 공정 안에서 다양한 인자를 설계하는 실험을 충분히 반영하기 어렵다.

셋째, 일부 기존 조건은 실제 장비 설정값이 아니라 공정 결과 또는 내부 물성에 가까운 값이다. 예를 들어 M05.02의 tox_nm, M03.08의 trench_nm, M02.01의 removal_pct, M12.01의 remove_nm, M15.05의 select 및 M16.01의 condition=LOW 등은 내부 모형에서 물성의 목표량, 결과량 또는 효과를 직접 바꾸는 방식일 수 있다. 이런 변수를 실제 공정 제어 변수처럼 사용하면 실험을 하기 전에 결과의 일부를 사실상 지정하는 셈이다.

따라서 새 연구용 모델에서는 물성 결과를 직접 지정하는 변수와 장비에 설정하는 공정 파라미터를 분리하고, 기존 조건의 공개 여부 및 실행 가능 범위를 모드에 따라 제어한다.

### 1.2 목표 시나리오

실험관리 ARC 또는 인간 엔지니어가 다음 업무를 수행할 수 있어야 한다.

1. NMOSFET의 전체 Process Flow, 공정 유형, 계측 항목, 전기적 특성 Spec 및 POR을 확인한다.
2. R&D 문제와 가설에 따라 대상 공정 Step 및 검증할 파라미터/수준/조합을 판단한다.
3. RMS에서 해당 Step의 POR, 주요 Split 및 이전에 등록한 실험 Recipe를 검색하고, 해당 Recipe의 실제 제어 파라미터와 적용 제약을 확인한다.
4. 검증하려는 조건과 일치하는 유효한 기존 Recipe가 있으면 이를 재사용한다.
5. 일치하는 Recipe가 없다면 POR 또는 호환 가능한 등록 Recipe를 기반으로 새 Recipe 초안을 만든다. 원하는 공정 파라미터의 값과 복수 인자 조합을 연구자가 직접 결정한다.
6. RMS가 설정의 유효성, 적용 공정 및 설비 제약을 검증하고 정해진 등록 정책을 거쳐 불변 Recipe 개정을 발급한다. 생성 및 등록 단계에서는 물성/수율을 예측하거나 결과를 반환하지 않는다.
7. 등록 Recipe를 현재 Run에서 사용할 수 있도록 활성화하거나 해당 Run의 기존 가용 Recipe를 참조한다. DOE 및 개별 실험의 각 그룹은 이 Recipe ID와 고정 개정을 참조한다.
8. 기존 Lot 신청, 승인, EPS 발행, 공정 진행 및 계측을 수행하여 공개된 Inline/공정 이력/전기검사/수율 결과를 조회한다.
9. 후속 Cycle에서는 같은 Recipe를 새로운 대조군이나 재현성 검증에 사용할 수 있다. 추가적인 공정 조건을 확인해야 하면 RMS에서 기존 Recipe를 기반으로 새 Recipe 또는 신규 개정을 등록한다.
10. 다른 호환 가능한 Run에서도 등록된 Recipe를 재사용한다. 필요 없어진 Recipe는 신규 적용을 중지하되 과거 실행 이력에서 참조할 수 있어야 한다.

중요한 것은 연구자가 목표 조건을 정의하고 RMS에서 이를 실행 가능한 관리 자산으로 만든 후, 실험관리 시스템은 해당 Recipe를 지정하여 실행하는 것이다. 신규 Recipe 생성 과정과 실험계획 제출은 연계되지만 독립적인 업무이다. Fab은 가설이나 최적 조건의 추천자가 아니다.

### 1.3 비범위

- 실제 장비 제어, 물리적으로 검증된 양산 Recipe 제공, 특정 사업장 제조조건의 재현.
- TCAD, 플라즈마/유동 상세 해석, 분자 단위 공정 시뮬레이션.
- 실험관리 ARC의 N1~N5 실행 Engine, WIP 최적화 Agent, R&D AI Note, LLM 연동 자체 개발.
- 사용자가 임의의 Python 코드, 계산식 또는 물성 모델을 가상 Fab에 업로드하여 실행하는 기능.
- 전체 Process Flow 또는 신소자 구조를 자유롭게 변경하는 기능. 기존 지원 경로 및 변경 절차 유지.
- 임의로 기존 실험의 승인 절차나 이미 착수한 공정의 변경 금지 규칙을 우회하는 기능.

## 2. 설계 개요

### 2.1 세 계층의 분리

새 모델에서는 다음 세 종류의 데이터를 구분한다.

| 계층 | 내용 | 외부 연구 Agent 접근 |
|---|---|---|
| Process Control Parameters | 장비 설정값, 유효 범위, 단위, 변경 가능 여부, 호환 제약, POR | 허용 |
| Internal Process State / Model | 내부 Wafer 물성, 미공개 중간 상태, 파라미터-물성 응답 함수, 계수, 숨겨진 환경 변수 및 Seed | 금지 |
| Observed Process Results | 실제 운영 이력, 공개된 계측 결과, 관측된 전기적 특성 및 수율 | 공개된 범위에서 허용 |

공정 제어 파라미터의 예는 온도 설정, 공정 시간, 가스 조성 및 유량, 압력, RF Power, 노광 Dose 및 Focus, Implant Dose/Energy 등이다. 이들은 장비에서 변경하는 설정값이다.

막 두께, 실제 식각 깊이, CD, 잔류물, Particle 제거율, 플라즈마 손상 수준, 실제 Selectivity, 활성화율 등은 원칙적으로 공정 모델이 계산하는 결과 또는 내부 상태에 해당한다. 실제 계측 가능한 항목만 공개 데이터로 반환하며, 아직 측정되지 않은 내부 값은 공개하지 않는다.

목표 막 두께, 목표 CD 등은 실험의 목표나 장비 레벨의 target 설정을 나타낼 수 있다. 그러나 target을 입력했다고 해당 결과량을 그대로 보장하는 방식은 금지한다. 만일 장비 target을 공정 제어 변수로 지원한다면 별도의 controller 모델(실행 시간, endpoint, 오차 등)을 구현하고 실제 물성 결과는 별도로 계산한다.

계측 Step의 측정 Site 수와 측정 설정은 생산 공정의 물성 제어 파라미터와 구분한다. 계측 파라미터의 변경이 실제 Wafer 물성 자체를 임의로 개선시키지 않도록 한다.

### 2.2 기존 모델과 신규 모델의 공존

DEFAULT: 신규 모델 버전을 `PARAMETRIC@1`로 명명한다. 현재 구현의 모델 식별 체계에 맞춰 변경 가능하다.

- F08, LINKED@1, LINKED@2는 기존 Run 및 기존 실험 검증에 사용한다. 기존 POR와 505개 변경 조건을 삭제하거나 의미를 바꾸지 않는다.
- PARAMETRIC@1은 신규 Run 생성 시 선택한다. 기존 Flow와 POR 개념을 유지하되 실제 제어값에서 물성을 계산하는 새로운 모델을 적용한다.
- RMS는 공통 Recipe 저장소로 사용하되 해당 Recipe가 적용 가능한 Device, Step, Master/Schema 및 모델 호환성을 기록한다. 정의가 같은 제어값이라도 서로 다른 모델의 물성 계산은 각자의 모델 버전에 따른다.
- 기존 기준 Master 수정/발행은 EQ/ADMIN의 업무로 유지한다. 신규 연구 Recipe의 등록은 Master 개정 발행이 아니며 현재 Run의 모델/기초 Master를 변경하지 않는다.
- 기존 P2 및 특수 경로의 제한은 유지한다. 신규 모델 비지원 기능은 명시적으로 비활성화하며 기존 모델에서의 정상 동작을 보존한다.

MUST: 기존 POR와 주요 Split Recipe를 유지한다. 신규 연구 모델에서는 실제 제어값으로 구성되고 검증된 POR와 Split Recipe를 RMS 초기 등록본으로 제공한다. 기존 505개 중 실제 제어값 기반으로 의미가 보존되는 조건은 해당 모델에서 합리적으로 재사용할 수 있다. tox_nm, removal_pct 등 결과 직접 입력 또는 LOW와 같이 효과 자체가 설정된 조건은 이전 모델의 Legacy Recipe로 보존하고, 신규 연구 모델에서는 중립적인 실제 제어값으로 정당하게 재정의된 대체 Recipe만 정상 등록/활성화한다. 아직 적절한 대체 조건이 정해지지 않은 경우 억지로 이전 물성 결과를 맞추거나 임의의 값을 부여하지 말고 기존 모델 전용으로 명시한다. POR/주요 Split의 의미, 숫자 및 실제 제어값은 개발 AI가 소스에 근거하여 명세한다.

### 2.3 RMS와 Fab 실행 시스템의 역할 구분

| 구성 | 주요 기능 |
|---|---|
| RMS | Fab 공통 Recipe 목록/검색, 신규 Recipe 설계, 초안, validation, 등록/개정, 사용 중지, 이력, 적용 호환성 |
| Fab Master | Flow, Step, 장비, Parameter Schema, POR 지정 및 기준 개정 관리 |
| Run Recipe Catalog | 해당 Run에서 사용 가능한 고정 Recipe 개정 목록 및 적용 이력 |
| ECO/실험관리 | 등록 Recipe의 ID/개정을 이용한 실험군 설계, Wafer 배정, 실험 승인, EPS 발행 |
| Fab Execution Engine | EPS/Job에 고정된 실제 파라미터를 해석하고 작업 수행 및 물성 계산 |
| Data/Analysis | 실제 실행 Recipe, 제어값 및 공개 관측 결과를 연결하여 제공 |

RMS는 독립적인 업무 기능이자 공통 데이터 관리 영역이다. 단일 Virtual Fab 애플리케이션과 DB에 논리적 Module로 구현하는 것을 기본으로 한다. 모든 Recipe를 Step별로 검색하고, 신규 Recipe를 생성하거나 기존 Recipe를 이후 실험에서 재사용할 수 있게 한다. Fab Execution Engine이나 실험 신청 UI에서만 임시 Recipe를 생성하는 방식은 사용하지 않는다.

### 2.4 전체 업무 흐름

1. RMS 및 Parameter Catalog에서 POR, 주요 Split과 기존 연구 Recipe 검색.
2. 적절한 기존 Recipe 선택 또는 초안 생성 및 전체 parameter 설정.
3. 유효성 검증, 등록 정책에 따른 사용 가능 상태 전환, 불변 개정 확정.
4. 해당 Run의 호환성 및 적용 가능 여부 확인 후 고정 개정 활성화.
5. 실험계획/DOE/실험 신청에서 활성 Recipe의 참조만 사용.
6. 기존 ENGR 승인 및 ECO EPS 발행, OP 투입.
7. 실제 Recipe의 설정값 및 Wafer/장비 상태에 따른 공정 실행.
8. 계측/전기검사 진행 및 공개 시점 정책에 따른 관측 결과 반환.
9. 동일 Recipe의 반복 실험 활용 또는 RMS에서 새로운 조건/개정 생성.

기존 Recipe를 사용할 때는 2~3번 과정을 반복할 필요가 없다. 이는 사용자가 정상적인 R&D 업무에서 매 실험마다 개별 Step의 설정값을 다시 입력하지 않고, 이미 만들어져 있는 Recipe를 사용하는 관행을 반영한 것이다.

## 3. 공정 파라미터 체계

### 3.1 Parameter Catalog의 구성

기존 Master의 Step 및 기본 Recipe 정의에 공정 유형과 파라미터 Schema를 연결한다.

MUST: 전체 108개 Step에 대해 아래 분류가 존재해야 한다.

- MATERIAL_PROCESS: Wafer 물성 및 구조를 변화시키는 실제 공정.
- METROLOGY: 물리/전기 계측, 검사, 측정 및 샘플링.
- LOGISTICS: 물류 및 인계.
- OTHER: 특수 절차이며 분류 사유 또는 비지원 이유 명시.

공정 유형은 최소한 기존 Flow를 실제 확인하여 산화, 증착, PR 도포/Bake, 노광, 현상, 식각, 박리, 세정, 주입, 열처리, CMP, 계측/전기검사를 구분한다. 서로 다른 공정 유형에 동일한 파라미터 목록을 일괄 부여하지 않는다.

Step별 공개 정보는 다음과 같다.

| 필드 | 내용 |
|---|---|
| step_id, module_id | 기존 식별자 유지 |
| display_name, process_type | 공정 명칭과 유형 |
| recipe_schema_version | Run에 고정되는 파라미터 Schema 버전 |
| por_recipe_id | 해당 Master/model/Step의 기본 Recipe 불변 개정 참조 |
| supported_tools / capability_ref | 적용 가능 설비 및 실행상 제한 |
| parameter_defs | 파라미터별 정의 및 허용 범위 |
| combination_constraints | 실행 가능한 조합의 물리/장비/Recipe 제약 |
| supported_routes | 해당 Step이 존재하는 경로 |
| dynamic_recipe_enabled | 신규 동적 Recipe에 대한 지원 여부 |
| unavailable_reason | 지원하지 않을 경우 사유 |

ParameterDefinition의 필수 필드:

- key: 안정적인 파라미터 키. 대소문자, 변경 불가 ID 규칙 명시.
- label, description: 파라미터의 장비 설정상 의미. 내부 모델 효과 및 개선 방향은 포함하지 않음.
- kind: DECIMAL, INTEGER, ENUM, BOOLEAN 중 하나.
- unit: 숫자형일 경우 표준 단위. enum/boolean은 별도 타입 처리.
- por_value: 해당 Step의 기본 공정 값.
- editable: 연구 실험을 통해 변경할 수 있는지 여부.
- domain: min/max/resolution 또는 enum values. 유효 범위, 장비 capability 등의 근거를 기록.
- capability_ref: 관련 장비 또는 공정 제약 참조.
- category: PROCESS_CONTROL, MEASUREMENT_CONTROL, OPERATION_CONTROL 중 하나.
- default_behavior: 미지정 시 POR 유지 여부. 신규 Recipe는 기본적으로 POR 기반의 완전한 설정값으로 확장.

외부에 제공되는 description, constraint message 및 필드 이름이 내부 모델의 실제 응답 방향이나 정답을 암시하지 않도록 한다. 예를 들어 `LOW_DAMAGE_MODE`, `yield_optimum`, `high_impact_on_SS` 등을 신규 제어 변수 이름으로 노출하지 않는다. 실제 장비 모드는 가능한 조성명 또는 기술적으로 중립적인 설정명으로 표시한다.

파라미터의 데이터 타입 등에 대한 유효성 검증은 deterministic하게 수행한다. 모든 허용 수치가 사전에 Recipe로 등록되어 있지 않아도 domain 및 resolution 내에서는 실행 가능해야 한다.

### 3.2 공정 유형별 파라미터 예시

아래 표는 가능한 공정 제어 파라미터와 새 모델에서 계산할 수 있는 중간 물성의 방향을 설명한 것이다. 모든 입력을 무조건 구현하라는 목록이 아니며 기존 소자/공정 Flow와 Step 특성에 맞게 개발 AI가 확정한다. 단순히 파라미터 이름만 추가하는 것은 지원으로 인정하지 않는다. 실제 물성 또는 운영 결과에 연결되거나, 의도적인 약한/무효 영향의 실험 인자로 정의되어 검증되어야 한다.

| 공정 유형 | 공개 가능한 제어 파라미터 후보 | 내부 처리 및 관측 결과 후보 |
|---|---|---|
| 열산화 | 온도, 유지 시간, 분위기, 가스 유량 또는 압력 | 생성된 산화막 두께, 균일도, 관련 물성 |
| CVD/PVD 등 증착 | 온도, 압력, 유량, Power(해당 설비만), 증착 시간, 재료/가스 모드 | 막 두께, 균일도, 막질, 응력 및 관련 결함 상태 |
| PR 도포/Bake | 회전 속도, 회전 시간, Bake 온도/시간, 재료 종류 | PR 막 두께, 상태, 후속 노광/현상 특성 |
| 노광 | 노광량, Focus, 필요 시 노광 시간 또는 광학 설정 | CD 편차, 노광 편차 및 후속 패턴 상태 |
| 현상 | 현상 시간, 온도, 농도 또는 공정 모드, 린스 조건 | 패턴 CD, 잔류물, 후속 식각 입력 상태 |
| 건식/습식 식각 | Power, Bias Power, 압력, 가스 조성/유량, 주 식각/마무리 시간 또는 약액 조건 | 식각률, 실제 제거량, CD, Selectivity, 손상 및 잔사 |
| 박리 | 박리 시간, 온도, Power 또는 약액 조건 | PR 잔사 및 후속 세정 부담 |
| 세정 | 접촉 시간, 약액 조성/농도, 온도, Rinse 조건 | Particle/잔류물 변화, 표면 상태 |
| 이온 주입 | Dose, Energy, Tilt, 필요한 경우 Rotation 또는 주입 모드 | 농도 및 깊이 관련 상태, 후속 활성화 입력 |
| 열처리 | 온도, Soak Time, 분위기, Ramp 조건 | 활성화율, 열 이력, 관련 계면/결함 상태 |
| CMP | 압력, 회전 속도, Slurry 유량/모드, 연마 시간 | 실제 제거량, 균일도, 잔여 막 두께 |
| 계측/검사 | Site 수, 샘플링 방식, 측정 조건, 안정화 시간 | 관측 표본 수, 측정 불확실성, 점유 시간 |

공정의 상세 물리적 경향을 정밀하게 재현하지 않더라도 제어 변수별 특성과 공정 결과 간 관계가 일관되게 계산되어야 한다. 모델의 구조는 developer-only 문서로 작성한다.

### 3.3 기존 POR, 주요 Split 및 505개 조건의 RMS 이관

기존 POR 및 505개 실험 조건을 RMS에서 식별/조회할 수 있도록 이관한다. 실제 원본 파라미터, 효과 정의를 읽어 전체 조건을 분류하고 적용 모델/Step을 기록한다. 모든 조건을 신규 모델의 정상 연구 후보로 자동 이관하지는 않는다. 신규 모델의 POR 및 주요 Split Recipe는 통상적인 기준 조건/공정 분할 비교 조건 중심으로 developer가 선별해 초기 등록한다. 신규 split의 설정값, 선택 이유 및 적합성은 연구자가 확인할 수 있는 실제 장비 설정 정보에 근거하며 모델 정답을 선별 기준으로 사용하지 않는다. 아래 분류에 따라 제어값 기반 조건을 우선 이관하고, 효과 직접 지정 조건은 기존 모델에 남긴다. 매핑 기록은 별도 파일로 작성한다.

| 분류 | 처리 |
|---|---|
| DIRECT_CONTROL | 실제 시간, Dose 등 장비에서 제어 가능한 입력. 신규 Schema에 동일 의미 또는 일관된 단위로 매핑 |
| DERIVED_TARGET | 막 두께, 깊이, 제거량 등 공정에서 발생하는 결과/목표 값. 신규 모델에서 직접 override 금지. 필요한 경우 실제 제어값 모델을 통해 결과 생성 |
| EFFECT_PRESET | LOW, SELECT 등 내부 효과를 미리 정의한 조건. 신규 연구 모드에 노출/실행하지 않음. 구체적인 제어 변수로 재설계 |
| MEASUREMENT_CONTROL | sites, 측정 설정 등. 물성 변화와 분리하여 유지 |
| OPERATION_ONLY | 추가 점유 시간, 물류 관련 제어 등. 운영 변수로 관리 |
| UNSUPPORTED / REVIEW | 소스 확인 전 또는 안전하게 연결하기 어려운 경우. 이유, 영향과 추후 조치 기록 |

기존 명세서에 기재된 사례를 바탕으로 다음 항목을 우선 점검한다.

- M02.01 removal_pct: 모델 내부의 Particle 제거율을 직접 변경하는지 확인한다. 새 모델에서는 세정 제어 조건에 따른 내부 제거율 계산으로 전환한다.
- M03.08 trench_nm: Trench 깊이 자체의 직접 override 여부를 확인하고 실제 식각 레벨 및 시간으로 전환한다.
- M05.02 tox_nm: Gate 산화막의 결과량을 직접 설정하는 방식 대신 산화 조건에서 두께를 계산한다.
- M06.01 poly_nm, M11.01 ild_nm, M14.01 AlCu_nm/TiN_nm/Ti_nm: 증착 결과와 공정 제어값의 분리.
- M07.06 Lg_um: Gate CD 결과/목표와 실제 패턴 및 식각 조건을 분리.
- M12.01 remove_nm: CMP 제거량 직접 설정 대신 공정 제어값으로 제거량 계산.
- M15.05 main_s 및 finish_s: 실제 공정 시간이라면 유지하되 select는 산화막 손실 배율/모델 입력으로 확인 후 내부화.
- M16.01 condition=LOW 및 M17.05 condition=LOW: 미리 정한 손상 효과를 노출하지 않고 공정 조건 및 손상 계산으로 재구성.
- M04.02/M08.06/M09.05 dose_pct 및 M10.01 soak_s: 실제 제어값에 해당하는 부분은 연속값, 관련 인자 및 유효 범위를 확장.
- M21.01 gas: 실제 가스 설정인 경우 유지. 온도, 시간 및 가스 관련 제어값을 추가하는 방안 검토.
- extra_s/extra_ms, contact_extra_s, rinse_extra_s: 기존 Step별 물성/시간 처리의 의미를 확인한다. 순수 점유 시간과 실제 처리 시간을 구분하고 새 모델의 기본 절대값 또는 delta 규칙을 일관되게 정의.

기존 Recipe 개별 효과를 새로운 제어값으로 역산하거나 목표 성능을 일방적으로 맞추는 매핑은 사용하지 않는다. 정확한 의미 보존이 어려운 조건은 기존 모델에서만 실행 가능하도록 남겨 둔다. 신규 모델 초기 등록에는 각 지원 Step의 실제 POR가 반드시 존재해야 하며 주요 Split Recipe 및 호환 가능한 기존 실험 조건은 사용 가능 개정으로 제공한다. 주요 Split 수량을 기존 5개로 강제하지 않고 실행 가능하고 의미 있는 표준 변경 조건을 기본으로 제공한다. 신규 연구자는 이들 Recipe를 복제해 수정할 수 있어야 하며, 별도의 설정 변경 없이 기존 등록 Recipe를 곧바로 실험에서 지정할 수도 있어야 한다.

### 3.4 지원 범위의 확대 전략

새 모델에서는 각 실제 제조 Step별로 연구자가 인자를 선택할 수 있는 탐색 공간을 구성한다. 아래 수량은 개발 범위를 설명하는 초기 권장 수준이며, 장비/공정 특성상 합리적 근거가 있다면 조정 가능하다.

- 모든 Step: 공정 분류, POR, 파라미터 정의, 지원 여부 및 이유 공개.
- 주요 제조 공정: 공정 특성에 따라 최소 수 개의 실제 제어 인자(권장 3~8개 이상)를 제공하고, 수치 파라미터는 기존 5개 수준보다 많은 유효한 설정값을 허용한다. 가능한 경우 POR 양측의 값 및 복수 파라미터 조합을 지원한다.
- 단순 조작/운영/계측 Step: 목적상 필요한 파라미터만 제공한다. 수량을 맞추기 위해 의미 없는 공정 제어 인자를 추가하지 않는다.
- 복잡한 다층 증착 또는 주/마무리 식각: 기존 Step을 임의 분할하지 않고 각 하위 공정 구간을 구분한 키 또는 중첩 Schema를 정의할 수 있다.

MUST: 1차 구현에서 주요 공정 유형을 대상으로 동적 변경 및 물성 연결을 실제로 검증하고, 이어 전체 제조 Step의 적용 여부를 명시적으로 점검한다. SS 개선에만 특화된 소수 Step을 선택하고 나머지를 이름뿐인 파라미터로 채우지 않는다. 전체 Flow에서 물성 모델이 지원하지 않는 Step은 비지원으로 명시하고 그 수와 이유를 개발 결과서에 남긴다.

## 4. Recipe 관리 시스템의 상세 구현

### 4.1 Recipe의 관리 단위

Recipe는 특정 Device 및 공정 Step에서 정상적으로 실행하기 위해 필요한 전체 설정값을 정의하는 관리 자산이다. 하나의 Recipe는 여러 개의 공정 제어 파라미터를 포함한다. 실제 Fab과 유사하게 공정 Step마다 사용할 Recipe가 정해지며 실험계획의 각 행은 해당 Recipe를 선택한다.

- RecipeFamily: 사용자에게 인식되는 논리적인 이름 및 식별자. 예: R-M15.05-POR, R-M15.05-SPLIT-A. revision history를 갖는다.
- RecipeRevision: 특정 RecipeFamily의 하나의 불변 등록 개정. 예: R-M15.05-SPLIT-A@1, R-M15.05-SPLIT-A@2.
- RecipeDraft: 사용자/Agent가 등록 전에 편집하는 작업본. 등록된 개정 자체가 아님.
- RunRecipeBinding: 특정 Run에서 사용할 수 있도록 고정된 RecipeRevision 참조 및 조건 snapshot.
- RecipeLifecycleEvent: 생성, 수정, 검증, 검토, 등록, 활성화, 사용 중지, 개정 및 사용 이력.

DEFAULT: 기존 Master Recipe 식별자의 @1 형태를 가급적 유지하며 신규 Recipe에도 동일한 개정 개념을 적용한다. 기존 명령의 recipe 문자열에서 특정 revision을 확정할 수 있도록 한다. 내부 구현은 RecipeFamily ID 및 revision number를 분리하여 저장해도 무방하다.

Recipe 분류:

| 분류 | 의미 |
|---|---|
| POR | 해당 Device, Master/model, Step에 지정된 기본 공정 Recipe. 개별 연구자는 POR 지정을 변경할 수 없음 |
| STANDARD_SPLIT | 사전에 등록된 주요 Split 또는 공정 변경 Recipe. 유효한 실제 제어 설정으로 구성 |
| EXPERIMENTAL | 엔지니어 또는 AI가 연구 목적에 따라 생성한 Recipe. 등록 후 반복 실험에서 재사용 가능 |
| LEGACY | 기존 모델 전용 Recipe. 신규 연구 모델에서 결과/효과 직접 변경 경로가 되지 않도록 분리 |

Recipe의 관리 분류와 과학적 검증 수준을 분리한다. 등록/사용 가능하다는 것은 장비/공정 계약상 실행 가능하다는 의미이며 성능 개선, 제품 적합성 또는 양산 Qualification을 보장하지 않는다. 필요하면 별도 evidence_ref 및 검증 상태를 보존하지만 등록 정책이 실험 이전부터 실험 결과를 요구하는 순환 의존이 되지 않도록 한다.

### 4.2 RecipeDefinition 및 데이터 구조

신규 RecipeRevision의 예시:

```json
{
  "recipe_id": "R-M15.05-EXP-001@1",
  "family_id": "R-M15.05-EXP-001",
  "revision": 1,
  "scope_id": "fab-research-shared",
  "step_id": "M15.05",
  "device_id": "NMOS_01",
  "recipe_schema_version": "1",
  "schema_hash": "canonical-schema-hash",
  "source_master_rev": "master-hash",
  "compatible_models": ["PARAMETRIC@1"],
  "por_recipe_id": "R-M15.05@1",
  "derived_from_recipe_id": "R-M15.05@1",
  "category": "EXPERIMENTAL",
  "overrides_from_por": {"main_s": 101, "finish_s": 123},
  "effective_parameters": {"main_s": 101, "finish_s": 123},
  "condition_hash": "canonical-condition-hash",
  "content_hash": "immutable-recipe-content-hash",
  "status": "RELEASED",
  "created_by": "ENGR-user",
  "released_by": "authorized-reviewer",
  "qualification_status": "NOT_EVALUATED"
}
```

예시의 main_s, finish_s는 기존 계약의 키를 활용한 설명용이며 값, 허용 범위, Schema 및 실제 ID는 개발 후 Catalog에서 확인한다. effective_parameters는 변경하지 않은 값을 포함하는 모든 설정값의 snapshot이다. scope_id는 해당 Fab의 공용 Recipe 자산 또는 별도 연구/검증 workspace를 식별한다. 특정 Run이 Recipe의 소유자라는 의미가 아니다.

필수 정보:

- Recipe 계열 및 개정 식별자, 유형, 이름, 설명, 생성/수정 사유.
- Device, Step, 적용 가능 모델, Master/Schema 호환성, 지원 설비 조건.
- 기준 POR와 이전 또는 복제 원본의 불변 참조.
- POR 대비 변경값 및 검증 후 완전한 effective_parameters.
- canonical condition hash 및 문서/내용 전체를 식별하는 content hash.
- 등록 상태, 생성/검증/등록 주체와 시각, 관련 정책 및 검토 결과.
- 적용 및 사용 이력, supersedes 등 이전 개정 연결.
- 내부 모델 정보, 계수, 정답은 포함하지 않는다.

condition_hash는 동일한 공정 의미와 실제 파라미터 map의 동등성 확인에 사용한다. scope/label, 생성 시간, 사용 횟수 등은 물리 효과를 결정하지 않으며 내용 및 이력 변경의 식별은 별도 content_hash를 사용한다.

### 4.3 신규 Recipe 생성 및 편집

1. RMS에서 해당 Step의 POR, 기존 Split 또는 호환 가능한 실험 Recipe를 조회한다.
2. 새 RecipeFamily 또는 동일 계열의 새 개정을 위한 작업 초안을 생성한다. 기본값은 선택한 base Recipe의 완전한 설정값이다.
3. 엔지니어/AI는 필요한 파라미터만 변경한다. 기존 POR뿐 아니라 모든 호환 가능한 등록 Recipe를 기반으로 새로운 Recipe를 설계할 수 있다.
4. 허용 범위 및 resolution 내의 복수 파라미터를 조합한다. 이미 등록된 이산 수준만 선택하도록 제한하지 않는다.
5. 해당 Step, Device, 호환 모델, Master 및 장비의 실행 제약을 확인한다. 허용되지 않은 값, 비제어 입력, 잘못된 enum/단위 또는 조합을 reject한다. 임의 clipping을 적용하지 않는다.
6. 변경할 값은 overrides로 제출해도 되지만 validation/등록 시점에 서버가 모든 값을 확정하여 완전한 설정 snapshot을 저장한다. 이후 원래 POR나 복제된 Recipe가 개정되어도 기존 등록 개정의 내용은 변하지 않는다.
7. 초안 내용에 변경이 있으면 기존 validation 결과 및 검토 승인을 무효화한다. 등록은 검증한 정확한 content hash에 대해서만 이루어진다.
8. 이미 동일한 실제 조건의 등록 Recipe가 존재하면 해당 조건을 조회하고 재사용할 수 있도록 한다. 동일 조건 등록의 중복 방지 또는 명시적인 별칭 허용은 정책으로 처리하되 물리 효과를 동일하게 유지한다.

실험 신청 기능이 임의의 파라미터 override를 받거나 암묵적으로 임시 Recipe를 생성해서는 안 된다. 실험 계획 중 필요한 레시피를 찾지 못한 경우 RMS의 신규 생성 기능으로 이동하거나 외부 ARC가 동일한 RMS API를 호출한다. 편의 UI에서 신규 Recipe를 만든 뒤 자동으로 실험계획에 선택하도록 할 수 있지만 등록/권한 경계 및 실제 Recipe ID가 유지되어야 한다.

### 4.4 Recipe의 생애주기 및 검토 정책

기본 상태를 다음과 같이 정의한다.

| 상태 | 의미 |
|---|---|
| DRAFT | 설정을 변경할 수 있는 작업본. 실험 Recipe로 적용 불가 |
| VALIDATED | 최신 초안의 실행 조건 검증 완료. 변경 시 DRAFT로 되돌아감 |
| IN_REVIEW | 필요한 경우 역할 및 정책에 따른 검토 대기 |
| RELEASED | 등록/사용 가능 상태. 완전한 파라미터와 버전이 불변이며 호환 Run의 실험에서 선택 가능 |
| RETIRED | 신규 활성화/실험 적용을 중지. 과거 참조, 데이터 분석 및 audit 유지 |

INVALID/REJECTED 등은 필요 시 검증 또는 검토 결과로 별도 관리한다. DRAFT/VALIDATED/IN_REVIEW는 활성 Recipe가 아니라 동일 작업의 상태로 구현할 수 있다.

등록 및 권한 기본안:

- 엔지니어(ENGR) 또는 해당 업무를 위임받은 AI가 초안을 작성/편집하고 유효성 검증 및 등록을 요청한다.
- 연구용 EXPERIMENTAL Recipe는 실행 조건 검증 및 사전 허용 정책이 충족되면 권한 있는 자동 등록 서비스가 RELEASED로 확정할 수 있다. 별도 검토가 필요한 정책은 EQ/ECO 또는 실제 역할 mapper의 지정된 권한자가 등록을 승인한다. 등록 주체 및 정책/사람의 판단 여부는 이력에 남긴다.
- POR 및 Fab 공통 STANDARD_SPLIT의 등록/개정/공식 지정은 기준 관리 담당자 권한에 한정한다. POR 지정을 변경할 때는 기존 Master 기준 개정 정책을 따른다. 연구자가 POR을 덮어써서는 안 된다.
- EXPERIMENTAL 등록은 장비 capability와 조건 제약의 유효성 승인에 해당한다. 이후 실제 실험의 ENGR 승인, ECO EPS 발행, OP 투입은 기존 절차로 별도 수행한다.
- 검토자가 필요하든 자동 등록 정책이 적용되든 현재 단계의 연구 업무에 불필요하게 별도 인간 승인을 모든 Recipe에 강제하지 않는다. ARC의 자율성 수준/권한 운용 정책과 독립적으로 mandatory policy를 적용하며 등록 요구사항을 우회하지 않는다.
- 연구용 Recipe가 성능 목표의 확인 없이 생성되는 것은 정상이다. 연구 결과, 검증 수준 또는 재현 여부를 향후 evidence로 연결할 수 있지만 Fab이 연구 성과를 사전에 추정해 등록을 거절하거나 등록을 승인하지 않는다.

이 상태 및 역할 이름은 신규 상세 설계 기본안이다. 개발 AI는 기존 Virtual Fab의 ENGR/EQ/ECO/ADMIN 권한과 일관되도록 확정하고 변경 사유를 기록한다.

### 4.5 Recipe 개정 및 재사용

- RELEASED 개정은 불변으로 유지한다. 수정하려는 경우 해당 개정을 base로 새 초안을 열고 검증/등록하여 새로운 개정을 만든다. 기존 승인/실행이 자동으로 새 개정을 사용하지 않는다.
- 이미 등록된 조건을 다른 문제/연구에서 이용할 때는 새로운 Recipe 생성이나 승인 작업을 반복할 필요 없이 기존 개정을 선택할 수 있다(실험 승인 자체는 별도).
- 같은 계열의 최신 개정과 현재 Run이 활성화한 개정을 명확히 구분한다. 편의상 latest를 표시할 수 있으나 DOE/실험의 참조는 정확한 revision으로 해석되어야 한다. 실행 시 latest를 다시 해석하지 않는다.
- 실험 조건을 변경하면 Recipe를 직접 수정하는 대신 등록된 다른 개정으로의 교체를 기존 REVISE 및 재승인/재발행 절차에서 처리한다. 이미 실행된 Step 변경 금지.
- 사용 중지된 Recipe는 이후 신규 활성화 및 신규 실험 적용을 제한한다. 이미 발행/착수된 업무의 안전한 지속 또는 보류 정책을 정의한다. 과거 실행 이력 및 관측의 조회는 가능해야 한다. 삭제로 이력을 훼손하지 않는다.
- Recipe의 설정과 적용 가능 범위의 변경을 구분한다. 장비/기준/schema 호환성 변경 시 기존 Recipe를 소급 수정하지 않고 재검토/새 개정 또는 호환 대상 추가 정책을 적용한다.

### 4.6 Fab 공통 저장소 및 Run 적용

RMS는 해당 설치 또는 권한 범위 내의 공통 자산 저장소이다. 여러 Run에서 동일한 등록 Recipe 개정을 재사용할 수 있어야 한다. 이전 문서에서 요구했던 Run 내부 생성 전용 Registry 대신 공통 저장소와 Run별 적용 목록을 분리한다.

- 기본 Scope: 해당 Fab의 공유 Recipe Library. 관리자/프로젝트별 접근을 필요에 따라 제한할 수 있는 논리적 scope를 둔다. 초기에는 하나의 연구용 공유 영역과 별도의 평가 영역이면 충분하다.
- Run 생성 시 해당 Master, 모델, Device 및 허용 scope에 적합한 POR/기본 Split 및 필요한 등록 Recipe의 현재 개정 목록을 고정한다. 독립 비교 시험용 Run은 동일한 catalog snapshot과 private evaluation scope를 사용할 수 있어야 한다.
- Run 생성 이후 등록된 새로운 Recipe는 호환성과 접근 권한을 확인하고 명시적으로 Run에 활성화(또는 가용 목록에 등록)할 수 있어야 한다. 신규 Recipe를 사용하기 위해 Global Master 개정 발행이나 Run 재생성을 요구하지 않는다.
- 기본 구현은 RMS에서 사용 가능 개정 등록 후 해당 Run에 별도의 활성화 요청으로 연결하는 방식이다. 편의상 자동 활성화를 제공할 수 있으나 actor/Run/개정/호환성을 명시하고 같은 검증 및 기록을 수행한다. 신규 활성화 자체는 기존 WIP에 자동 적용하지 않는다.
- 동일한 RMS RecipeRevision을 서로 다른 호환 Run에 활성화할 수 있다. 이미 다른 Run에서 실행된 이력은 전파하지 않는다. 반대로 권한 없는 비공유 Recipe나 평가 정답이 저장된 scope의 Recipe는 조회/활성화할 수 없어야 한다.
- 서로 다른 Master/Schema/model 간 적용은 명시적으로 검사한다. 호환성이 확정되지 않은 경우 reject하고, 필요하면 해당 모델용 Recipe 초안으로 복제/재검증하여 새 개정을 등록한다. 단순히 Step 이름이 같거나 parameter key가 일부 일치한다고 호환으로 처리하지 않는다.
- RunRecipeBinding에는 exact recipe revision, source content/condition hash, effective parameter snapshot/ref, 활성화 조건 및 시점, Run catalog revision을 기록한다.
- 공유 RMS에 신규 또는 개정 Recipe가 등록되어도 기존 Run의 활성 상태나 진행 계획이 자동으로 변경되지 않는다. 연구 권한에 따라 목록에서 신규 후보를 조회하는 것은 가능하되 해당 Run에서 실제 사용 가능 여부를 표시한다.

Scope는 계정/권한, 테스트 환경 구분 및 자료 유입의 방지에 필요한 논리적 구조이다. 범용 대규모 기업용 멀티 테넌트 제품이나 별도 배포 시스템을 만들라는 의미는 아니다.

### 4.7 EPS/Job 실행 및 Recipe Resolver

공통 인터페이스 예시:

```text
resolve_recipe(run_id, step_id, exact_recipe_revision_id)
  -> EffectiveRecipe
     - immutable recipe version 및 condition_hash
     - validated complete parameter map
     - internal model binding
     - tool eligibility 및 duration resolver
```

- 기존 Master Recipe 및 RMS 등록 개정을 동일 인터페이스를 통해 해석한다.
- 해당 Run의 고정 가용 개정, Step 및 호환성/권한을 재검증한다.
- EPS 발행 시 승인된 Recipe의 정확한 개정 및 content/condition hash와 실행 대상이 일치하는지 확인한다.
- Job 착수 시점의 Recipe 및 실제 설정 snapshot을 보존한다. 공정이 시작된 후 기존 실행된 Recipe 수정 금지.
- 실제 장비 편차 또는 이상으로 관측 가능한 값이 달라지는 경우 예정값과 실제 이력을 구분한다.
- 스케줄, 작업 시간, 장비 자격 및 Batch 계산이 사용하는 Recipe와 물성 계산에 쓰이는 설정값이 일치해야 한다.
- 동일 UID/Step에 서로 다른 실제 조건을 부여할 수 없게 한다. 동일 조건 hash의 공유는 기존 배정/소유권/공동 실험 규칙을 모두 충족하는 경우에만 허용한다.

### 4.8 동시성 및 데이터 수명

- 초안 편집 및 등록은 기존 명령 idempotency, expected_rev 등의 충돌 검증을 적용한다. 동일 id/actor/body 재전송은 기존 응답, 변경 본문은 KEY_CONFLICT.
- 동일 조건의 동시 등록, 동일 계열의 동시 개정/검토 및 활성화 충돌을 통제한다. canonicalization의 숫자/정밀도/단위/key 정렬/enum 규칙 명시.
- Fab Master 개정, Fab 공통 RMS catalog 개정, Run별 적용 catalog 개정은 독립적으로 추적하되 현재의 transaction 및 revision 정책과 일관되게 연결한다.
- 등록 이후 아직 적용되지 않은 Recipe도 영속 저장한다. 서버 재시작 및 DB 복구 후 등록된 Recipe를 다시 활용할 수 있어야 한다.
- CHECKPOINT에는 당시의 RunRecipeBinding, 고정된 Recipe 개정/설정 snapshot 및 적용 이력이 포함된다. immutable 공통 객체를 안전하게 참조하거나 스냅샷을 복제할 수 있다. FORK는 그 시점의 활성 개정 목록을 재현하고 이후 각 Run의 활성 Recipe 목록 및 상태를 독립적으로 관리한다.
- 공통 Recipe의 새 개정 등록 또는 retire가 기존 snapshot/과거 수치/Job 조건을 변경하지 않는다.
- 보존 정책의 purge는 기존 관리 계약과 참조 무결성을 만족할 때만 가능하다. 실행 데이터 참조를 끊는 삭제 금지.
- RMS 목록의 성장에 대응하여 검색, 필터링, pagination 및 합리적인 크기/호출 제한을 적용한다. 선택용 UI가 모든 Recipe 개정을 한 번에 조회하는 구조를 요구하지 않는다.

## 5. 공정 파라미터 기반 물성 모델

### 5.1 개발 목표 및 범위

신규 모델은 단순화된 공정 응답 모델로 구현한다. 모델이 최종적으로 만족해야 하는 것은 다음이다.

- POR 부근에서 기존 모델의 정상적인 물성 및 전기적 특성 범위 유지.
- 공정 제어값의 변화에 따라 내부 물성 및 공정 시간이 일관성 있게 변화.
- 제어값에 대한 직접적인 정답 또는 목적함수 피드백을 실험 전 제공하지 않음.
- 동일 Step에서 복수 파라미터를 동시에 변경할 수 있고 일부 공정에서는 상호작용 발생.
- 공정 이력, 장비 및 Wafer의 상태에 따라 동일 Recipe의 결과가 달라질 수 있음.
- 가상 물성 값이 기존 후속 공정과 최종 전기검사 계산 흐름에 전달됨.
- 여러 특성의 개선/악화가 함께 발생할 수 있는 탐색 문제 제공.
- 재현성과 현실적인 변동성의 균형.

물성 모델은 제조 파라미터 기반이더라도 정밀한 물리적 수치를 검증한 모델은 아니다. 모든 계산식과 계수는 모사 목적으로 선택된 것임을 developer 문서에 명시한다.

### 5.2 공정 유형별 공통 모델과 Step별 Adapter

108개 Step마다 완전 독립적인 복잡한 모델을 생성하면 개발 비용이 크고 유지보수가 어렵다. 기존 모델을 최대한 재사용하면서 공정 유형별 공통 함수를 구성하는 접근을 기본으로 한다.

DEFAULT 구현 구조:

```text
StepModelRegistry
  -> OxidationModel
  -> DepositionModel (필요시 재료/방식별 subclass)
  -> PhotoCoatBakeModel
  -> ExposureDevelopModel
  -> EtchModel
  -> StripModel
  -> CleanModel
  -> ImplantModel
  -> AnnealModel
  -> CMPModel
  -> MetrologyModel

StepBinding
  - step_id, model_type
  - input/output state field mapping
  - private step-specific parameters
  - POR reference 및 model version
  - duration/resource constraints
```

기존 코드의 response 함수, F08 기준 물성, LINKED@1/@2의 연결 로직은 실제 구현을 확인한 후 활용한다. 기존 모델이 모듈 단위 또는 뒤 단계에서 특정 Step의 입력을 함께 적용하는 구조라면, 신규 Step별 모델과 중복 반영되지 않도록 명확한 물성 전이 시점 및 소유 함수를 정의한다.

예를 들어 기존 LINKED@2의 박리 시간과 후속 세정 연계가 이미 존재한다. 이를 새로운 박리/세정 모델에서 다시 계산한다면 기존 경로를 비활성화하거나 동일한 전이 함수를 재사용하여 잔사 효과가 이중 반영되지 않게 한다.

### 5.3 제어 변수에서 물성으로의 변환

공통 함수의 개념적 형태는 다음과 같다.

```text
Recipe effective settings, incoming state, qualified tool state, process context
    -> deterministic nominal process response
    -> correlated lot/wafer/tool/time variation
    -> validated outgoing wafer state, execution duration, recordable process status
```

예를 들어 산화막 두께 결과를 계산할 때 기존 tox_nm을 외부 override로 받지 않고, 신규 Recipe의 온도와 시간 등 실제 제어값과 이전 막 상태를 모델 입력으로 사용해 내부 tox_nm을 산출한 후 기존 소자 모델의 입력으로 전달한다.

개발 AI는 기존 POR와의 연속성 및 합리적인 응답 범위를 확보하는 방식으로 각 모델을 구현한다.

가능한 방법은 다음과 같다.

- 기존 기준 모델을 POR nominal response로 사용하고, 공정 파라미터의 normalized deviation으로 변화량 계산.
- 적절한 공정 유형에서는 단순 비례, 곱셈, 포화, 지수 또는 다항식과 구간별 함수를 조합.
- 물성의 증가/감소 방향, 상한/하한/보존 조건, incumbent 상태 의존성 및 특정 장비 mode의 차이를 내부적으로 정의.
- 공정 시간이 필요한 경우 actual task duration과 nominal process response에 같은 조건을 연결.
- 최종 전기특성 계산은 기존 입력 물성 및 소자 계산 구조를 가능하면 유지. 변경이 불가피할 경우 기준 결과와 차이, 모델 버전 및 영향 기록.

아래 식은 구현 구조를 설명하기 위한 일반적인 예시이며 특정 실제 공정의 물리 공식이나 채택해야 하는 모델 계수가 아니다.

```text
x_i = normalize(parameter_i, POR_i, range_i)
response = reference_response(incoming_state)
           + f_1(x_1) + f_2(x_2) + ...
           + interaction(x_i, x_j, incoming_state)
           + variation(tool, lot, wafer, time)
outgoing_state = physical_state_update(incoming_state, response)
```

MUST: 제어 파라미터의 변경 후 기존 모델의 결과값을 이름만 변경하여 고정적으로 매핑하는 방식, 특정 실험 ID/Recipe ID별 사전 지정 최종 수율, parameter selection 시 자동 최적 처방 반환 방식은 금지한다.

### 5.4 공정 유형별 모델링 요구사항

아래는 구현의 최소 방향이다. 정밀한 공정 물리는 요구하지 않으나 신규 모델에서 공개하는 실제 제어값을 이용하여 결과를 계산하는 구조를 구현한다.

#### 산화 및 열처리

- 온도, 시간, 분위기 등 모델이 지원하는 실제 제어값을 정의한다.
- 기존 막 상태 및 열 이력을 고려하고, 산화막 두께나 관련 상태를 결과로 계산한다.
- 열처리에서는 제어값과 기존 주입/계면/열 이력의 영향을 반영한다. 특정 방향의 개선율을 상수로 외부에 제공하지 않는다.
- 서로 다른 처리 범위에서 완만한 변화, 포화 또는 특정 특성 간 Trade-off 등을 나타낼 수 있도록 한다.

#### 증착

- 증착 시간, 온도, 압력, 재료 및 해당 방식에 유효한 장비 설정을 사용한다.
- 막 두께, 막질/균일도/관련 상태를 내부 결과로 산출한다.
- 다층 증착 Step에 대해서는 재료별 실제 설정과 결과의 순서를 유지하며 기존 막 구조를 보존한다.
- 장비별 편차 및 과도한 조건의 결과 악화를 표현할 수 있도록 한다.

#### PR, 노광 및 현상

- 도포와 Bake가 내부 PR 상태를 변화시키고 이후 노광/현상이 해당 상태를 사용하도록 한다.
- 노광 Dose/Focus 및 관련 설정에 따라 패턴 형성의 응답을 계산한다. 이후 실제 식각 결과와 구분한다.
- 현상 및 린스 조건에 따라 패턴 상태, 잔사 등 연결 가능한 상태를 갱신한다.
- 기존 모듈의 패턴/CD 계측이 실제 해당 물성 상태를 읽도록 연결한다.

#### 식각 및 박리

- 주 식각 및 마무리 처리 시간, 장비 유형에 적합한 Power, Bias, Pressure, Gas 설정 등에서 제거량과 관련 상태를 계산한다.
- 깊이, 막 손실 배율 및 실제 Selectivity의 직접 override를 금지한다.
- 식각에 의해 변경되는 목표 막과 하부막을 구분하고 음수 두께, 비현실적으로 무한한 제거량 등을 방지한다.
- 플라즈마 손상, 잔사, 패턴 편차 등의 영향을 후속 공정 또는 소자 결과에 연결한다.
- 박리의 제거 결과를 세정 모델의 입력으로 사용할 경우 기존 파라미터 적용과 중복되지 않도록 한다.

#### 세정

- 접촉 시간, 온도, 약액 또는 세정 모드 및 린스 등 설정값을 사용하여 Particle 및 잔류물 변화를 계산한다.
- Particle 제거율 자체를 연구 사용자가 직접 지정하지 못한다.
- 초기 오염 상태, 선행 박리 이력 및 설비 상태가 결과에 반영될 수 있어야 한다.
- 기존의 Particle map 및 Wafer 위치 경향성은 유지한다. 입자 발생 또는 제거를 전후 상태의 변화로 반영한다.

#### 이온 주입

- 기존 Dose의 POR 대비 비율 입력을 유지하거나 절대값으로 일관되게 매핑하고, 필요 시 Energy/Tilt 등의 제어 파라미터를 추가한다.
- 내부 주입 상태를 갱신하고 후속 열처리에서 해당 상태를 사용한다.
- 동일 Dose를 모든 공정/모듈에서 동일한 전기적 특성 효과로 직접 연결하지 않는다.

#### CMP

- 압력, 연마 시간, 속도, Slurry 관련 설정 중 기존 CMP 처리에 맞는 값을 선택한다.
- 실제 제거량 및 잔존 막 두께를 계산한다. 목표량의 직접 입력으로 결과를 보장하지 않는다.
- 기존 막 상태 및 위치/균일도 변화가 관측 또는 후속 공정에 반영될 수 있도록 한다.

#### 계측 및 검사

- 기존 계측 Site 수/유효 Die 및 관측 데이터 구조를 유지한다.
- 측정 파라미터는 표본 수, 시간, 오차, 측정 품질에 영향을 줄 수 있으나 제조 공정의 실제 물성을 임의로 변경하지 않는다.
- 재측정 시 생산 Step의 물성 결과를 다시 변경하지 않는다. 기존 재측정/QA 정책 및 관측 버전 관리 유지.

### 5.5 R&D 탐색에 필요한 반응 특성

신규 모델은 모든 파라미터를 일률적으로 최종 수율에 연결하지 않는다. 실제 평가 목표에 관련성이 낮은 인자도 포함하고, 특정 공정의 결과에만 영향을 주는 인자도 구성한다.

MUST: 내부 모델 전반에 다음 특성을 포함시키고 private test에서 확인한다. 모든 공정 Step에 아래 모든 특성을 인위적으로 삽입할 필요는 없다.

1. 단조적 증가 및 감소: 제어값 변화가 관련 물성에 일관되게 영향을 주는 구간.
2. 비선형 관계: 포화, 내부 최적점 또는 특정 범위에서 효과가 달라지는 관계.
3. 같은 Step 내 파라미터의 상호작용: A 변화의 효과가 B 설정에 따라 달라질 수 있음.
4. 공정 간 상호작용: 선행 공정 상태가 이후 제어값의 효과에 영향을 미침.
5. 효과가 작거나 없는 인자: 실제 실험을 통해 relevant factor를 발견하는 업무 지원.
6. 복수 전기적 특성 간 Trade-off: 하나의 지표 개선과 다른 지표 변화가 동시에 나타날 수 있음.
7. Lot/Wafer/Tool/시간에 따른 산포: 동일 Recipe라도 관측 결과가 항상 동일하지 않음.
8. 경계 조건: 실행 가능하지만 소자 성능이 좋지 않은 조건 존재. 정상 Recipe 검증은 성능 기준이 아니라 장비/공정 실행 가능 범위 기준.

모델에서 특정 공정의 영향이 없거나 약한 경우와 아직 구현되지 않은 상태를 구분한다. 겉으로만 파라미터 변경을 허용하고 내부에서는 읽지 않는 무효 구현을 의도적인 무효 영향으로 간주하지 않는다. developer-only binding/hook/coverage 자료에 연결 위치, 의도된 효과 유형, 검증 근거를 기록한다.

### 5.6 공정 모델 및 관측 모델의 일관성

- 물성 모델의 결과는 내부 Wafer state에 저장하며, 관측 가능한 계측 결과는 해당 state로부터 측정 모델을 통해 생성한다.
- 이전 Step의 물성 상태, 장비/트랙/Batch 상태, 실제 Recipe, 정비/이상 상태가 이후 상태의 입력으로 유지될 수 있어야 한다.
- 계측 결과가 공개되기 전에는 내부 물성 값을 API, 로그, 상태 snapshot, 운영 대시보드에서 연구 사용자에게 노출하지 않는다.
- 기존 `as_of` 및 데이터 공개 시점 규칙을 유지한다. 이후 공정 데이터나 아직 공개하지 않은 보정 측정값을 요청한 경우 기존 오류/빈 결과 계약을 적용한다.
- 물성량의 음수, non-finite 수치, 정의되지 않은 단위, 비현실적인 상태 누적을 검증한다. 모델 정의를 벗어난 조건은 예외로 기록하고 적절한 사업상 실패/보류 처리를 거친다. 단순히 NaN을 0 또는 POR로 대체하여 성공 결과를 만들지 않는다.
- clipping이 물리 상태 모델의 정당한 경계 조건인 경우 내부 모델로 명시할 수 있다. 장비 설정값을 몰래 clamp하는 것과는 구분한다.
- 스펙 미충족은 정상적인 실험 결과로서 기록한다. 나쁜 결과를 실행 오류로 숨기지 않는다.

### 5.7 난수, 산포 및 재현성

기존 가상 Fab의 Seed, 장비 편차, Drift, 고장, Wafer 위치 경향성 및 계측 산포를 활용하되 신규 공정 응답과 중복으로 적용하지 않는다.

- 동일 Master/model, 초기 상태, Seed, 동일 실제 조건, 동일 가상 운영 이력 및 동일 실행 순서이면 결과를 재현할 수 있어야 한다.
- Recipe ID, 표시 이름, 등록 순서, 단순 조회 횟수 및 wall-clock thread timing이 물리 효과를 변경해서는 안 된다.
- DEFAULT: 기존 deterministic RNG/seed 체계를 유지하면서 효과 종류, physical wafer lineage/slot, Step, 방문/측정 attempt 등 안정적인 식별 정보를 사용한다. 신규 namespace로 Fork한 경우 비교 평가에 필요한 matched cohort의 물리적 재현성은 명시적으로 보장하거나 차이를 기록한다.
- 서로 다른 실제 운영 이력, 설비, Lot 또는 Wafer에서는 적절한 산포/편차를 제공한다.
- 시뮬레이터의 Seed와 DOE 배정 난수(무작위화 마킹) 및 모델 호출 Seed는 서로 구분한다.
- 모델 내부의 Seed 및 샘플 생성 변수는 외부 Agent가 조회하거나 제어할 수 없도록 한다. 시험 관리자에게만 제공한다.

### 5.8 POR 보존 및 모델 검증

기존 모델의 물성 기준치를 사용하여 새 모델의 POR가 합리적인 범위를 갖도록 개발한다.

- 기존 Run 및 기존 모델은 결과를 변경하지 않는다.
- 신규 모델 POR 조건에서 원래 모델과 비교한 Inline, 전기적 특성 및 수율의 차이를 dev-only 비교 결과에 기록한다.
- POR 차이가 존재하는 경우 모델 구조 변경에 따른 정당한 이유를 명시한다. 기존 모델과 신규 모델의 모든 개별 결과가 원래와 bit-exact하게 동일해야 하는 것은 아니지만, 비교 가능성을 확보한다.
- 모델 baseline의 기준 수치 및 허용 오차를 실제 인수시험 실행 전에 정의한다. 기존의 실패한 원형 시험을 통과시키기 위해 수치나 기존 허용 오차를 사후 조정하지 않는다.
- 모델별로 실제 영향이 있는 파라미터를 단독/복합 변경하는 private 검증을 작성하여 제어값에서 중간 물성, 측정 결과 및 최종 특성까지 전파되었는지 확인한다.
- 수치의 정밀한 실재성 자체가 아니라 모사된 관계의 일관성, 복합성, 실험을 통한 검증 가능성이 목적이다.

## 6. Recipe 관리 시스템 및 Fab의 API 연동 요구사항

### 6.1 설계 원칙

기존 HTTP API 및 명령 처리 방식과 일관되도록 확장한다. 아래 신규 API 경로/명령 및 Schema 예시는 권장 계약이다. 실제 기존 서버의 라우팅, JSON 검증, idempotency, expected_rev, 역할 구조와 대조하여 확정하고, 다르게 구현하는 경우 동등 기능 및 명확한 이행 방법을 문서화한다.

- BASE는 /api, 기존 Run 경로 R=/api/runs/{run_id}.
- Fab 공통 RMS 경로는 /api/recipes, 명령 입구는 /api/recipe-commands로 별도 정의하는 것을 권장. 현재 Run이 없어도 권한과 제어 Schema가 확정되면 Recipe 생성/개정 가능.
- Run 경로는 해당 Run에 적용 가능한 Recipe 조회 및 불변 개정 활성화, 기존 실험 실행을 담당.
- Authorization: Bearer <token>.
- 기존 명령 envelope의 id, op, target, expected_rev, reason, args 및 멱등성/권한 정책을 신규 명령에도 적용. 시계 명령이 아닌 경우 epoch를 임의로 사용하지 않음.
- 신규 op 및 권한은 GET /api/me의 capability/ops와 명령 사전에 반영.
- 조회/검증 preview, 공통 RMS의 실제 변경, Run의 활성화 및 실험 적용을 서로 구분.
- 기존 Recipe ID 및 API 계약은 최대한 유지하여 기존 Client가 Core 기능을 계속 이용할 수 있도록 한다.
- 신규 연구용 Profile과 scope 제한이 기존 역할 및 객체 권한을 완화하지 않는다.

### 6.2 신규 및 확장 API 목록

| 방법 및 경로/명령 | 기능 | 필수 구현 |
|---|---|---|
| GET /api/recipes?step=...&category=...&scope=...&status=...&cursor=... | 공통 RMS의 POR/Split/실험 및 개정 검색, 권한 및 호환 필터 | MUST |
| GET /api/recipes/{recipe_revision_id} | 관리 대상 개정의 전체 제어값 및 공개 관리 이력 조회 | MUST |
| GET /api/recipes/{family_id}/revisions | 정확한 Recipe 계열의 개정 목록 조회 | MUST |
| GET /api/recipe-schemas?master_rev=...&model=...&step=... | Recipe 설계용 공개 Parameter Catalog, POR/제약 조회 | MUST |
| GET R/parameter-catalog?step=... | 현재 Run과 일치하는 공개 Schema를 편하게 조회 | MUST |
| GET R/recipes?step=...&after=...&limit=... | 해당 Run에서 활성화된 고정 개정 목록 | MUST |
| GET R/recipes/{recipe_revision_id} | 해당 Run에 고정된 Recipe 조건 snapshot 조회 | MUST |
| POST /api/recipes/validate | 전달한 초안 또는 신규 조건의 부작용 없는 validation | MUST |
| POST /api/recipe-commands: CREATE_RECIPE_DRAFT, UPDATE_RECIPE_DRAFT | 신규 또는 복제/개정 초안 생성, 수정, 작업 revision 관리 | MUST |
| POST /api/recipe-commands: VALIDATE_RECIPE_DRAFT | 저장된 초안의 현재 hash에 대한 검증 결과 기록(등록하지 않음) | MUST |
| POST /api/recipe-commands: RELEASE_RECIPE | 검증/권한 정책 이후 불변 개정 등록. 인간 검토가 필요한 정책인 경우 제출 및 검토 op 별도 구현 | MUST |
| POST /api/recipe-commands: RETIRE_RECIPE | 신규 사용 중지, 과거 이력 보존 | MUST |
| POST R/commands: ENABLE_RECIPE | 등록 Recipe의 호환성/권한 확인 후 해당 Run에 개정 활성화 | MUST |
| POST R/doe | 기존 Recipe 및 활성화된 RMS Recipe 기반 DOE preview | MUST |
| POST R/commands: APPLY_LOT | 기존 rows 형태의 정확한 Recipe 개정을 이용한 신청 | MUST |
| POST R/commands: APPROVE, ISSUE, RELEASE_LOT 및 변경/철회 | 기존 업무 흐름 유지 | MUST |
| GET R/jobs, eps, journey, wafer, experiments 등 | 예정/실제 Recipe와 관측 가능 설정 이력 | MUST |
| GET R/results, observations, inline, statistics, yield, m23-summary | 실제 실행된 신규 Recipe의 결과 비교 | MUST |
| POST /api/recipes/design-preview | 복수 파라미터 수준 조합 생성(설계 편의, 결과 예측 없음) | DEFAULT |
| Batch draft/release/enable API | 복수 Recipe의 묶음 처리. 필요 시 구현 | OPTIONAL |

GLOBAL API에서 반드시 master_rev, device_id, model, step_id 및 schema 참조를 확인한다. Current Run context를 지정하면 해당 Run의 고정 schema와 자동 대조할 수 있지만 Recipe의 공통 소유/재사용 가능성을 없애지 않는다.

기존 GET R/masters의 fields를 유지한다. 신규 Recipe Schema 요약, RMS/Run Recipe Catalog 링크 및 capability를 추가할 수 있다. 필요 시 현재 Run의 활성 Recipe를 기존 variants 조회에서 호환 방식으로 반환하되 정확한 개정과 effective 값의 snapshot을 참조한다. 신규 연구용 projection에서는 금지된 Legacy/effect preset을 포함하지 않는다.

### 6.3 파라미터 조회 및 공통 Recipe 검색 계약

예시 GET R/parameter-catalog?step=M15.05의 응답:

```json
{
  "run_id": "Research-001",
  "master_rev": "active-master-hash",
  "recipe_schema_version": "1",
  "schema_hash": "canonical-schema-hash",
  "step_id": "M15.05",
  "module_id": "M15",
  "display_name": "공정 Master의 실제 명칭",
  "process_type": "ETCH",
  "dynamic_recipe_enabled": true,
  "por_recipe_id": "R-M15.05@1",
  "parameter_defs": [
    {
      "key": "main_s",
      "label": "주 식각 시간",
      "kind": "DECIMAL",
      "unit": "s",
      "por_value": 100,
      "editable": true,
      "category": "PROCESS_CONTROL",
      "domain": {"min": 90, "max": 110, "resolution": 1},
      "description": "주 식각 구간의 설정 시간"
    },
    {
      "key": "finish_s",
      "label": "마무리 식각 시간",
      "kind": "DECIMAL",
      "unit": "s",
      "por_value": 122,
      "editable": true,
      "category": "PROCESS_CONTROL",
      "domain": {"min": 110, "max": 135, "resolution": 1},
      "description": "마무리 식각 구간의 설정 시간"
    }
  ],
  "combination_constraints": [],
  "supported_tools": ["existing-tool-id"],
  "capability_ref": "step-capability-ref"
}
```

위의 domain 및 resolution 등 수치는 계약 설명용 예시다. 기존 Fab 명세가 이 범위를 실제로 지원한다고 해석하지 않는다. 개발 AI가 실제 모델에 맞게 확정한다.

공통 RMS의 목록 조회는 Device, Step, model/master/schema compatibility, 유형(POR/STANDARD_SPLIT/EXPERIMENTAL/LEGACY), scope, 등록 상태, Recipe명, 개정 및 condition hash 필터를 지원한다. 실제로 전달되는 아이템에는 exact recipe revision ID, 공개 제어 설정 또는 상세 조회 참조, 등록 상태 및 현재 Run에서의 적용 가능/활성 여부를 포함한다.

엔지니어/AI는 이 기능을 사용해 같은 조건의 기존 Recipe 존재 여부를 확인하고 불필요한 중복 생성 없이 기존 자산을 활용한다. 신규 연구 모델의 Legacy/effect preset은 적용 불가이며 연구용 목록에서 차단한다. POR와 신규 모델에 적합한 주요 Split은 정상 제공한다. 응답의 파라미터 설명, 민감도, 모델 설정, 숨은 최적값 등을 통해 정답을 유출하지 않는다.

### 6.4 Recipe 초안의 작성 및 validation

POST /api/recipe-commands: CREATE_RECIPE_DRAFT 예시:

```json
{
  "id": "cmd-draft-001",
  "op": "CREATE_RECIPE_DRAFT",
  "target": "draft-001",
  "expected_rev": 0,
  "reason": "신규 식각 비교 조건 설계",
  "args": {
    "family_id": "R-M15.05-EXP-001",
    "scope_id": "fab-research-shared",
    "device_id": "NMOS_01",
    "step_id": "M15.05",
    "master_rev": "active-master-hash",
    "model": "PARAMETRIC@1",
    "recipe_schema_version": "1",
    "base_recipe_id": "R-M15.05@1",
    "category": "EXPERIMENTAL",
    "overrides": {"main_s": 101, "finish_s": 123}
  }
}
```

실제 scope, 식별자, schema 및 값은 조회한 정보에 맞춰 제출한다. 새 계열/기존 계열의 신규 개정 또는 다른 Recipe의 복제를 지원한다. 서버가 ID를 생성하는 방식도 동일한 참조 및 멱등성 보장이 있다면 가능하다.

UPDATE_RECIPE_DRAFT는 저장된 draft ID, 직전 expected_rev 및 변경 요청을 사용한다. 이전 등록 Recipe의 직접 수정은 불가하다.

POST /api/recipes/validate는 초안 또는 신규 제안의 제어값 유효성을 확인하나 상태를 바꾸지 않는 preview이다. 기존 Recipe로부터 설정 상속, 공개 타입/범위/단위/조합, Step 및 Device, Schema/model, 설비 호환성, scope/권한을 검증한다. 내부 숨은 상태 및 outcome 파라미터의 직접 수정 요청은 거절한다.

저장된 초안에 대해 VALIDATE_RECIPE_DRAFT 명령을 호출하면 동일한 검증을 수행하고 해당 초안의 immutable content hash 및 검증 revision과 결과를 연결한다. 초안을 수정하면 기존 검증 및 검토는 무효화된다.

정상 응답에 포함할 정보:

```json
{
  "valid": true,
  "draft_id": "draft-001",
  "draft_rev": 2,
  "draft_content_hash": "canonical-draft-content-hash",
  "recipe_schema_version": "1",
  "schema_hash": "canonical-schema-hash",
  "effective_parameters": {"main_s": 101, "finish_s": 123},
  "condition_hash": "canonical-condition-hash",
  "violations": [],
  "warnings": [],
  "eligible_tools": ["existing-tool-id"]
}
```

실제 effective map은 변경하지 않은 값까지 포함한 전체 map이다. Preview는 Recipe/Run/예약/물성/실험 승인 상태를 변경하지 않는다. Draft validation 명령은 해당 작업본의 검증 이력만 갱신하며 실험 신청이나 활성화를 수행하지 않는다.

검증 결과에 물성 예상, 예상 수율, 개선 방향, 추천/민감도, 최적 수준을 제공하지 않는다. 유효성 검증은 장비/절차상 실행 가능한지 평가하는 과정이지 공정 Window를 추정하는 과정이 아니다.

### 6.5 신규 Recipe 개정 등록

POST /api/recipe-commands의 RELEASE_RECIPE 권장 예시:

```json
{
  "id": "cmd-release-001",
  "op": "RELEASE_RECIPE",
  "target": "draft-001",
  "expected_rev": 2,
  "reason": "실험용 레시피 등록",
  "args": {
    "draft_content_hash": "검증한_초안_hash",
    "schema_hash": "검증한_schema_hash"
  }
}
```

- 권한 있는 등록 주체/서비스가 검증된 고정 버전 및 정책을 확인하여 release. 별도의 검토가 필요한 경우 실제 검토 승인 ID를 연결한다.
- 서버는 해당 시점에 최신 초안, Schema, 허용 scope 및 정책을 다시 검증한다. 검증 결과와 다른 조건이 등록되지 않도록 한다.
- 성공 시 actual recipe_family_id, exact recipe_revision_id(예: R-M15.05-EXP-001@1), condition_hash, content_hash, 상태, RMS catalog revision을 반환한다.
- 동일 조건/계열의 동시 등록 및 개정 번호 충돌을 방지하고, 동일 조건이 이미 있을 경우 명시적으로 재사용 제공 또는 허용된 새 계열/개정 규칙을 적용한다.
- 등록된 개정의 파라미터가 변경되지 않아야 한다.
- 등록은 기존 실험 승인과 EPS 발행을 수행하지 않는다. 연구용 등록 정책은 실행 가능한 설정인지 평가하고, 실제 공정 적합성 또는 양산 qualification에 해당하지 않는다.

### 6.6 Run에 등록 개정 활성화

POST R/commands, ENABLE_RECIPE:

```json
{
  "id": "cmd-enable-001",
  "op": "ENABLE_RECIPE",
  "target": "Research-001",
  "expected_rev": 12,
  "reason": "등록 레시피를 현재 연구 Run에서 사용",
  "args": {
    "recipe_revision_id": "R-M15.05-EXP-001@1",
    "recipe_content_hash": "actual-recipe-content-hash",
    "expected_schema_hash": "run-compatible-schema-hash"
  }
}
```

expected_rev와 대상 ID는 현재 Run 상태를 조회한 실제 값으로 제출한다. Run별 catalog revision의 별도 검증을 추가할 수 있다. 서버는 해당 개정이 RELEASED인지, 사용자에게 scope 접근 및 활성화 권한이 있는지, Run과 Device/Step/Schema/model/Master/설비가 호환되는지 재검증한다.

- 성공 시 RunRecipeBinding, exact revision ID 및 hash와 적용 catalog 개정을 반환한다.
- 이미 같은 고정 개정이 존재하면 멱등 처리. 최신 개정 또는 비슷한 Recipe를 암묵적으로 치환하지 않는다.
- 다른 호환 Run에서 동일 개정을 다시 ENABLE할 수 있다. Run-specific 실험 이력은 공유되지 않는다.
- Run을 새로 만들거나 Master를 재발행할 필요가 없다. 신규 Recipe를 활성화해도 기존 Job/EPS/다른 실험의 조건을 변경하지 않는다.
- 활성화하지 않은 신규 개정은 DOE 및 실험 신청에서 직접 참조하여 우회할 수 없다.
- Run 생성 시 이미 기본 활성화된 POR 및 주요 Split Recipe는 별도 활성화 절차 없이 즉시 활용 가능하다.

### 6.7 역할 적용

| 역할 | 신규 업무 |
|---|---|
| VIEW | 권한 범위 내 RMS 검색, 공개 Recipe/Schema 조회, 무부작용 validation/DOE preview |
| ENGR | 연구용 초안/개정 초안 작성, 검증 및 등록 요청, 정책에 따른 등록 또는 승인된 서비스 이용, Run 활성화 및 기존 실험 신청/승인 |
| EQ | 기존 장비/기준 정보 관리 및 필요 시 Recipe 설정 적합성 검토 |
| ECO | 기존 EPS 발행/개정 발행 및 RMS 등록 검토를 담당하도록 설정한 경우 별도 권한 수행 |
| OP | 승인 및 발행된 계획에 따른 기존 Fab 운전 |
| ADMIN | 기존 Master 발행, Model/Run/평가 scope 관리, 별도 지정 받은 RMS 기준관리 권한 |
| SYSTEM 또는 위임된 서비스 | 사전 정의된 연구 등록 정책 처리, 내부 모델 계산. 정해진 권한의 범위 내에서만 허용 |

기본 역할 배치는 변경 가능하다. 단 Admin이 자동으로 모든 업무 역할을 보유한다고 가정하지 않고 기존 actor/서명자 제약을 준수한다. Recipe 검토/등록 권한과 개별 실험 승인/발행 권한은 별개로 추적한다. 연구용 restricted profile 또는 evaluation scope는 권한을 더 제한하는 정책으로 작동해야 한다.

### 6.8 신규 오류 계약

기존 오류 코드를 우선 재사용하며 다음 사례를 명확하게 구분한다.

| 실패 유형 | 처리 원칙 / 신규 코드 후보 |
|---|---|
| 없는 parameter 또는 타입/단위 오류 | 400/422 FIELD 또는 UNKNOWN_PARAMETER |
| 물성/결과 직접 override 등 금지 입력 | 403 FORBIDDEN 또는 422 NOT_EDITABLE |
| 허용 범위, resolution, 조합 제약 위반 | 422 PARAMETER_RANGE / PARAMETER_RESOLUTION / PARAMETER_COMBINATION |
| 비호환 Schema/Step/Master/model/장비 | 422 RECIPE_INCOMPATIBLE 또는 기존 PREREQUISITE |
| 비공개 scope/권한 | 403 FORBIDDEN 또는 404 NOT_FOUND; 비공개 Recipe 정보 노출 금지 |
| 검증/검토/기준 개정 변경 | 409 STALE / DRAFT_CHANGED / SCHEMA_CHANGED |
| 미등록 초안, retire, 미활성화 개정 | 409/422 RECIPE_NOT_RELEASED / RECIPE_RETIRED / RECIPE_NOT_ENABLED |
| 동일 명령 ID 또는 개정 충돌 | 409 KEY_CONFLICT / STALE |
| 같은 Wafer/Step 다른 실제 조건 | 기존 CONDITION_CONFLICT, STARTED/LOCKED 등 유지 |
| 실제 공정/물성 계산 실패 | 기존 오류/보류 계약에 따른 명시적인 기록 |

구체적인 code/status는 서버 구현과 통합 시험에서 확정한다. 실제 실험의 낮은 수율은 정상적인 과학적 관측일 수 있으며 Recipe validation의 실패 사유로 사용하지 않는다. 오류 메시지에 내부 모델 정보 또는 성능 예측을 포함하지 않는다.

## 7. DOE 및 실험 수행 연계

### 7.1 동일 Step에서 복수 파라미터를 조합하는 DOE

기존 DOE는 여러 Step의 Recipe 수준 조합을 생성한다. 신규 모델의 조건 조합은 Step 내부 파라미터 수준의 Cartesian Product와 여러 Step의 조합을 모두 뒷받침해야 한다.

예를 들어 한 식각 Step에서 main_s와 finish_s를 두 수준씩 선정하는 경우 다음 4개 조건이 존재한다.

| 조건 | main_s | finish_s |
|---|---:|---:|
| POR 대조군 | 100 | 122 |
| A | 101 | 122 |
| B | 100 | 123 |
| A+B | 101 | 123 |

수치는 계약 설명을 위한 가상의 변경안이며 실제 Parameter Catalog의 값을 사용한다.

기존에는 해당 Step의 A와 B가 별도 Recipe로 존재할 수 있더라도 A+B가 사전에 등록되지 않는다면 한 Wafer에 두 Recipe를 동시에 적용할 수 없다. 새 구조에서는 A+B를 하나의 유효한 완전 Recipe로 등록하고 기존의 동일 UID/Step당 Recipe 하나 원칙을 유지한다.

MUST: 실제 신규 조건의 파라미터 간 조합을 이러한 방식으로 생성/등록하고 기존 DOE 또는 실험 신청 기능에서 사용할 수 있어야 한다.

### 7.2 DOE Preview 방식

기존 DOE API를 최대한 유지하기 위해 초기에는 다음 방식을 권장한다.

1. 엔지니어 또는 외부 Agent가 필요한 인자, 수준 및 조합을 정의하고 RMS에서 이미 등록된 Recipe를 조회한다. POR와 기존 Split/실험 Recipe를 재사용하며 존재하지 않는 조건만 새 초안을 검증하여 등록한다.
2. 현재 Run에 필요한 개정이 활성화되었는지 확인하고, 미활성화 개정은 ENABLE_RECIPE로 적용 가능 상태로 전환한다.
3. 기존 POST R/doe의 factors에 해당 Step에 유효한 exact Recipe revision ID들을 넣고 Wafer 후보에 배정한다.

예시:

```json
{
  "lot": {"qty": 12, "profile": "FULL", "prior": false},
  "factors": {
    "M15.05": [
      "R-M15.05@1",
      "DR-M15.05-A@1",
      "DR-M15.05-B@1",
      "DR-M15.05-AB@1"
    ]
  },
  "seed": 42,
  "repeats": 3,
  "shuffle": true,
  "start": 1
}
```

실제 POR ID는 active Master의 값을 조회한다. FULL 경로에서 전체 조건 조합 및 Wafer 수가 장비/Batch/배정 제약을 만족하는지 확인해야 한다. 예시의 할당 성공을 전제하지 않는다.

DOE의 응답에는 기존 assignments, combinations, remaining, rows에 추가하여 실제 분석용 인자 수준과 해당 Recipe의 매핑을 제공할 수 있다.

기존 API의 1~4개 Step 및 2~6개 Recipe 수준 제한은 최초 호환성 단계에서는 유지할 수 있다. 단 전체 조합에 대한 장기 연구를 지원할 수 있도록 이후 다음을 고려한다.

- 2개 이상 인자가 같은 Step 내에 있을 때 각 인자의 수준별 차이를 결과에서 식별 가능하게 함.
- 많은 조건과 반복 수에 대해 적절한 용량 검사 및 분할 배정 지원. Wafer 수를 초과하는 조합을 자동 축소하지 않음.
- DOE preview를 특정 Lot과 무관하게 인자별 수준 조합/설계 행을 계산하는 편의 API 추가.
- 외부 ARC가 복수 Lot, 불완전 요인 설계, 부분 요인 설계, 사용자 정의 실험군 등을 설계해 전달할 수 있도록 임의의 합법적인 rows를 수용.
- 현재의 규칙상 모든 실험 조건을 한 번의 DOE로 처리할 수 없더라도 Recipe 개별 등록 및 여러 Lot/실험을 이용하여 수행할 수 있어야 한다.

필요한 실험 수준을 자동 추천하는 것은 필수 사항이 아니다. 외부 ARC가 실험 설계를 수행할 수 있으며 Fab은 정확한 조합, 등록, 배정 및 결과를 제공하는 역할에 집중한다.

### 7.3 DOE와 일반 실험 신청에 대한 일관성

- DOE preview는 예약, 저장, 승인 또는 공정 시뮬레이션을 수행하지 않는다.
- 임의의 Seed로 DOE 배정을 바꾸더라도 Recipe 자체의 물성 효과는 변하지 않는다. 물리적으로 다른 Wafer의 배정 차이에 따른 관측 산포는 가능하다.
- P2 및 특수 경로의 기존 제한은 유지한다. 신규 모델에서 지원하지 않는 경우 명확하게 표시한다.
- 신규 Recipe를 DOE가 허용하더라도 APPLY_LOT에서 실제 최신 slot_rev, 대상 UID, 경로, Step 착수 여부 및 Recipe 조건 충돌을 다시 검증한다.
- DOE의 factor 명칭이 Step key 또는 파라미터 key로 확장되는 경우 기존 계약을 모호하게 혼용하지 않는다. 별도 version 또는 별도 API를 정의한다.

### 7.4 Lot 신청, 승인 및 EPS 발행

Recipe의 실제 공정 적용에는 기존 업무 계약을 사용한다.

```json
{
  "lot": "L",
  "slot_rev": 0,
  "title": "신규 공정 인자 조합 비교",
  "objective": "공정 조건의 효과 확인",
  "create": {"qty": 4, "carrier": "C", "plan_rev": "FULL"},
  "rows": [
    {"step": "M15.05", "recipe": "R-M15.05@1", "target": ["L-W01"]},
    {"step": "M15.05", "recipe": "DR-M15.05-A@1", "target": ["L-W02"]},
    {"step": "M15.05", "recipe": "DR-M15.05-B@1", "target": ["L-W03"]},
    {"step": "M15.05", "recipe": "DR-M15.05-AB@1", "target": ["L-W04"]}
  ]
}
```

위 내용은 신규 Recipe의 등록 및 Run 활성화 이후 기존 APPLY_LOT args를 사용한다는 예시이다. 명령 envelope, 실제 Run, carrier, Lot, UID, 경로, 개정 및 역할을 실서버에서 확인한다.

실행 검증 순서:

1. 모든 Recipe가 해당 Run에서 활성화된 불변 등록 개정이고 Master, Step, model 및 설비와 호환되는지 확인.
2. APPLY_LOT로 Lot별 실험 신청 및 배정 수행.
3. Fab에 저장된 실험, Wafer별 조건, 배정 해시 및 실제 Recipe 조건을 조회하여 검증.
4. ENGR APPROVE 수행. 승인 근거는 정확한 Recipe 값 또는 이를 고정한 해시에 연결.
5. ECO ISSUE 수행. 실제 EPS row, Job, Recipe 및 조건 연결을 확인.
6. 필요한 경우 신규 Lot에 대해 OP RELEASE_LOT.
7. 가상 시간을 진행하여 해당 Step에서 실제 설정값을 적용한 계산을 수행.
8. 계측 공개 이후 Inline 및 M23의 실제 결과를 조회.

RMS의 신규 Recipe 등록, 해당 Run 개정 활성화, APPLY_LOT는 서로 다른 작업이다. 등록된 Recipe는 다른 실험과 호환 Run에서 재사용할 수 있으며 매번 파라미터를 입력할 필요가 없다. 단 실제 생산/실험 계획 적용에는 기존 WIP 검증과 실험 승인, EPS 및 실행 절차를 각각 준수한다.

기존 Run 내 복수 Lot, 동일 Lot 내 복수 실험, Wafer별 조건 차이, 공동 실험, 기존 WIP에 대한 추가 배정 및 동적 Recipe가 혼재하는 상황에서도 동일한 규칙을 적용한다.

### 7.5 실험 진행 중 변경

- 변경이 필요한 경우 기존 REVISE 또는 기존 구현에서 해당 업무를 처리하는 공식 명령을 사용한다.
- 기존 등록 Recipe 및 활성 개정을 우선 탐색하고 필요 시 RMS에 신규 Recipe/개정을 등록해 Run에서 활성화. 미착수 공정에 대해서만 Recipe 참조를 변경.
- 변경으로 영향받는 UID, Job, 기존 및 신규 Recipe version/hash를 명시.
- 기존 승인, EPS 발행 및 필요한 업무 권한을 준수.
- 이미 시작된 공정의 Recipe 값이나 이전 관측값을 변경하지 않음.
- 변경 이력에는 예정 조건과 실제 조건 간의 차이 및 적용 시점을 남김.
- 여러 Lot의 일부 명령만 성공하는 상황은 기존 동시성/개정/복구 계약으로 처리. 이미 성공한 실험을 임의 삭제하여 롤백한 것처럼 보이지 않게 함.

## 8. 공정 운영 및 결과 데이터 연계

### 8.1 스케줄 및 장비 운전

Recipe 고도화가 물성 계산에만 적용되고 공정 운영에는 영향을 주지 않는 구조를 피한다. 공정 파라미터 변경으로 공정 시간 및 장비 사용 패턴이 달라질 수 있다.

- 시간 제어 파라미터의 변경은 실제 Job duration, 장비 점유, Batch 및 일정 계산에 일관되게 반영한다. 처리 시간과 로봇/반송시간의 의미를 혼동하지 않는다.
- 장비가 지원하지 않는 파라미터의 조합을 해당 설비에 배정하지 않는다.
- 장비 간 capability 차이는 공개적으로 확인 가능한 운영 제약과 내부 성능 편차를 구분하여 관리한다.
- 동일 Batch의 Recipe 동질성, FOUP, 장비 용량, 도착 시점, queue time 및 기존 경로 제약을 유지한다.
- 동일 조건 hash의 Recipe가 서로 다른 표시 ID를 갖더라도 공정 조건상 동일하게 취급할 수 있도록 실제 grouping 기준을 확인한다.
- 실제 설정 변경으로 인해 일정이 변경되면 초기 추정 및 실제 실행 이력이 일치하도록 갱신한다. 공정 수행 중 장비 고장 및 재측정/재세정 등 기존 현실성 기능 유지.
- 독립 Run에서 가속 실행, 공용 Run에서 복수 Lot/실험 공유 시 공통 RMS의 immutable Recipe와 각 Run의 활성 catalog/실험 승인 정보가 분리/관리되도록 한다.

### 8.2 공개 가능한 공정 결과의 기록

기존 계측 데이터 및 관측 계약에 추가로 연구자가 실제 실험에서 사용한 제어값을 추적할 수 있도록 한다.

공개 가능한 이력 예시:

- logical/physical experiment, run, lot, uid, step/visit 및 attempt 식별자.
- Recipe ID, version, condition hash, source POR, planned effective parameters.
- 실제 실행 장비, 관측 가능한 설정값, 실행 시작/완료 시각, 이벤트 및 EPS 이력.
- 계측 결과의 measurement id, metric, units, sample position, publication time, status, remeasure history.
- 결과를 해석할 때 필요한 이전 공정 조건 및 변경 이력의 참조.

모든 조회 및 export는 기존 버전 정보와 실제 관측 공개 시점 정책을 준수한다. 모델 엔진의 숨은 물성을 실제 관측 데이터와 혼동하지 않도록 한다.

기존 /api/runs/{run}/results 및 관련 관측/통계 기능은 새 동적 Recipe에 대해서도 동작해야 한다. Recipe별 평균/분포/수율 집계 외에도 Recipe condition hash 및 실행 조건 값을 조회할 수 있어야 한다. 분석 Tool이 개별 파라미터 수준을 직접 식별할 수 있도록 canonical map을 제공하거나 Recipe 조회를 통해 연결되는 명확한 참조를 제공한다.

### 8.3 그룹 비교 및 실험 분석

- 기존 통계/그룹/Recipe 필터가 동적 Recipe ID에도 작동한다.
- POR와 다른 조건을 실제로 적용한 Wafer를 정확하게 구분한다. 미할당 Wafer를 무조건 대조군으로 포함하지 않는다.
- 동일 Step과 같은 실제 조건이 여러 Recipe ID로 저장되는 경우 비교 시 condition hash를 이용한 동등성 정보를 제공할 수 있다.
- 여러 실험이 동일 Wafer에 배정된 경우 교락 정보의 근거가 되는 실제 공정 조건 이력을 유지한다.
- 통계 결과에서 조건별 사용 Wafer 및 유효 Die 수를 구분하고 기존 yield denominator와 HOLD 정책, 누락/재측정 규칙을 유지한다.
- Fab 분석기능은 공개 데이터에 기반한 집계, 관측 비교 및 결과 구성을 제공한다. raw/derived 결과와 내부 simulation oracle을 구별한다.
- 공정 Step 간 영향 관계를 탐색하는 것은 ARC/엔지니어의 역할이다. 공개 데이터 상관관계 조회를 제공할 수 있으나 숨겨진 모델의 인과관계 또는 최적 Recipe를 직접 반환하는 진단 기능은 신규 연구 환경에서 사용할 수 없게 한다.

## 9. AI가 정답을 직접 획득하지 못하도록 하기 위한 정보 격리

### 9.1 제공 원칙

본 변경의 목적은 AI가 실제 실험을 수행하고 그 과정에서 새로운 Fab-specific Domain Knowledge를 발견하게 하는 것이다. 따라서 외부 연구 Agent에게 제공하는 정보와 개발/검증을 위해 필요한 내부 정보를 분리한다.

| 데이터 | 외부 연구 Agent |
|---|---|
| 전체 Process Flow와 공정 유형 | 제공 |
| Device 기본 정의 및 전기검사 항목/Spec | 제공 |
| 설정 가능한 공정 파라미터, 단위, 의미 및 POR | 제공 |
| 공개된 장비 capability 및 실행상 허용 조건 | 제공 |
| 등록/승인/실행된 공정 설정 이력 | 공개 업무 권한 범위 내 제공 |
| 공개된 Inline 및 전기검사 결과 | 제공 |
| 공개된 장비 상태, 작업 상태, 예외, 일정 정보 | 제공 |
| 내부 물성 계산식, 민감도, step-specific coefficient 및 계수 파일 | 미제공 |
| 효과가 높은 파라미터 목록, 최적 Recipe 및 모델 기반 원인 추천 | 미제공 |
| 숨겨진 Wafer state, 미공개 계측, 미래 이벤트 및 정답 | 미제공 |
| Seed 및 내부 구성 응답 settings | 연구 Agent에 미제공 |
| developer-only 시험/Benchmark 정답 | 미제공 |

연구 Agent가 공정 파라미터의 의미와 장비 제약을 이해할 수 있어야 하므로 이를 숨기지는 않는다. 대신 해당 Fab에서 어떤 영향을 실제로 발생시키는지, 얼마나 효과가 있는지는 실험으로 확인하도록 한다. 일반적인 도메인 지식을 제한하는 것은 본 Fab 개발의 역할이 아니다.

### 9.2 공개 경계 및 권한

현재 API 명세에서는 모든 활성 계정의 VIEW 조회 범위와 미리보기 권한이 넓고 /study, /yield-screen, /yield-insights 등의 응답에 model, seed, settings 또는 추천/진단 필드가 포함될 수 있다. 따라서 신규 동적 Recipe 환경의 정보 격리는 단순히 신규 API에서 비공개 필드를 생략하는 것만으로는 부족하다.

MUST: 기존 역할에 추가되는 연구용 제한 Profile 또는 동등한 서버 측 인증/접근 정책을 구현한다.

- 연구 Agent용 API token은 내부 모델 조회, 직접 수치 예측, 내부 진단/추천 및 관리자 기능을 호출할 수 없어야 한다. ENGR 등 기존 역할의 필요한 mutation은 허용하되 제한 Profile이 역할을 확장하지 않는다.
- 연구용 Profile은 접근할 수 있는 Run 범위와 모델 및 RMS scope를 제어한다. 다른 연구/평가용 Run 또는 제한된 RMS scope의 Recipe와 기존 내부 효과 조건을 검색, 직접 ID 참조, 복제, 등록, 활성화 또는 실행하는 방식으로 우회할 수 없어야 한다.
- 일반 연구 UI에도 동일한 정책으로 데이터를 제공한다. 브라우저 UI의 숨겨진 API 요청/JSON payload, 개발자 console용 상세 상태에서도 연구 권한으로 숨은 변수를 읽을 수 없어야 한다.
- 기존 관리자 및 private simulation/test harness의 기능은 보존하되 인증정보, 접근 경로 및 출력 데이터를 분리한다.
- API 응답은 명시적인 공개 allowlist를 사용한다. 새 필드의 default 공개 금지. 정상 UI와 연구 Agent용 export에도 동일한 규칙 적용.
- 외부 실험관리 ARC에서도 별도의 restricted Fab Adapter를 구현할 예정이지만 Fab 내부 보호가 이를 대신하거나 ARC 보호를 전제해서는 안 된다.

### 9.3 특히 제한할 기존 기능

| 기능 | 연구용 Profile에서의 변경 |
|---|---|
| POST R/yield-screen | 금지. 내부 물성 모델 기반의 결과 모의 계산 조회 |
| GET R/yield-insights | 전체 금지 또는 공개 관측만으로 계산된 별도 안전한 projection 제공. diagnosis, candidates, 내부 모델 예측 제거 |
| POST R/yield-plan | 기존 내부 추천 또는 진단 기반이라면 금지 |
| GET R/study | seed, settings, 내부 model/master 정보 등 제거 후 관측 기반 부분만 허용 또는 금지 |
| 일반 Master/Run/Job 조회 | 실제 업무 정보와 공개 제어 설정만 허용. 내부 물성, Seed, model configuration, 향후 이벤트 제외 |
| CHECKPOINT/FORK 및 관리 기능 | 연구 token에서 직접 조회/호출 금지; 평가/운영 관리자가 제공하는 분리된 테스트 실행 경로 사용 |
| CSV/XLSX/기타 export 및 저장된 분석 | 원본과 동일한 공개 정책. 금지 데이터가 포함된 기존 저장 보고서/다운로드로 우회 금지 |

주의: 위 제한은 기존 모델 및 관리자용 실습 기능의 제거 요청이 아니다. 연구 Agent의 접근 범위를 제한하는 것이며 기존 허용된 운영 환경의 regression을 보장해야 한다.

### 9.4 숨겨진 최적 조건에 대한 우회 방지

- Recipe 등록 및 validate 단계에서 내부 물성 또는 최종 수율을 계산한 preview를 제공하지 않는다.
- 공개 파라미터의 설명, 표시 순서, 하이라이트 및 오류 메시지에 실제 모델의 최적 조건, 영향도 또는 문제의 정답을 삽입하지 않는다.
- 현재 505개 조건의 일부 이름 및 자료가 특정 문제의 솔루션을 암시할 수 있다. 신규 모델의 연구용 RMS에서는 내부 효과 preset을 제외하고 실제 설정값으로 구성된 POR, 정상적인 주요 Split, 연구자가 생성한 등록 Recipe를 보여준다. 주요 Split의 존재를 없애서 문제를 인위적으로 어렵게 만들 필요는 없으나 내부 모델의 정답을 기반으로 최적화된 Recipe를 추천하거나 선별해 등록하는 것은 금지한다. Benchmark에서 사용하는 초기 RMS snapshot 및 사전 등록된 Split의 범위를 기록하고 공정하게 비교한다.
- Benchmark 평가용 정답, 시뮬레이터 내부 소스 및 계수 파일을 외부 ARC의 Prompt, Skill, RAG, LLM Wiki 패키지 또는 Agent용 API 문서에 포함하지 않는다.
- 공개 Artifact는 정상 업무상 필요한 공정/관측 정보를 포함하되 비공개 영역의 로그/trace 또는 evaluator raw report를 참조하지 않는다.
- 내부 모델이 동일한 초기 정보에서 일정 부분 일반적인 반도체 지식과 일치할 수 있어도, 정확한 Fab-specific 응답을 사전에 알려주는 API를 통해 얻을 수 없어야 한다.

## 10. UI 변경 사항

기존 Virtual Fab 웹 UI에는 독립된 Recipe 관리 메뉴를 추가한다. 기존 ECO/실험 신청에서만 조건을 직접 변경하는 구조가 되지 않도록 하며 RMS와 Fab의 실행 UI를 명확하게 구분한다.

### 10.1 Run 생성 및 Recipe Catalog

- 기존 Run의 모델 선택은 유지하고 새 모델을 추가.
- Run 생성 시 지정된 Master/model에 호환되는 POR와 주요 Split이 기본 활성화되는 것을 확인.
- 해당 Run의 현재 활성 Recipe, RMS에서 검색할 수 있으나 아직 활성화되지 않은 등록 Recipe의 구분 및 적용 가능 여부를 표시.
- 신규 등록 개정을 사용하려는 경우 해당 Run에서 명시적으로 활성화. 기존에 고정된 개정은 변경하지 않음.

### 10.2 Recipe 관리 시스템 기본 화면

기존 Fab UI 내 별도 메뉴(예: Recipe Management, RMS)를 제공하며 최소 다음 기능을 포함한다.

1. **Recipe 목록 및 검색:** Device/Flow 또는 Step/공정 유형, Recipe 종류, 이름, 개정, 등록 상태, 호환 모델/Schema, 허용된 scope별 검색/필터. POR와 주요 Split이 정상 등록된 상태로 조회된다.
2. **Recipe 상세:** 정확한 개정, 기준/복제 원본, 전체 설정값과 단위, POR 또는 다른 Recipe 대비 변경값, 적용 설비/Step, 상태/등록자/이력, 사용 가능한 Run 정보.
3. **신규 Recipe 생성:** 적절한 POR나 Split/기존 실험 Recipe로부터 복제하여 초안 생성. 변경 가능 파라미터, 현재 값, 단위, 범위 및 resolution, 실행상 제약 확인. 복수 변경 가능.
4. **조건 비교:** 두 개 이상의 같은 Step의 호환 가능한 Recipe를 비교해 어떤 실제 공정 파라미터 값이 다른지 표시. 임의의 내부 결과/영향도 시각화가 아닌 설정 비교 기능.
5. **검증 및 등록:** 유효성 검사, 오류/수정 요청, 필요한 등록 검토 및 불변 개정 확정. 작업본의 DRAFT/VALIDATED/검토 상태와 RELEASED를 혼동하지 않도록 표시.
6. **개정 관리:** 등록 Recipe는 직접 수정하지 않으며 새 개정 또는 별도 Recipe를 생성. 변경 이력 및 적용된 과거 개정 조회.
7. **재사용 및 사용 중지:** 현재 Run에 등록 Recipe 활성화, 다른 호환 Run에서 같은 Recipe 재사용, 신규 사용 중지 및 과거 실행 이력 조회.

단일 화면에 모든 기능을 무조건 펼쳐 놓을 필요는 없다. 목록-상세-초안 편집/검증-등록 흐름으로 구성한다. 이미 존재하는 Fab 기준 정보 개정 화면은 장비/Schema 및 POR 지정 등 Master 변경 업무에 사용하며 연구자 Recipe 작성과 분리한다.

Recipe Editor에는 예상 물성, 예상 수율, 내부 정답/효과 추천 차트를 제공하지 않는다. 사용자가 직접 정할 수 있는 제어값과 제약, 변경값 및 조건 비교만 제공한다.

### 10.3 DOE 및 실험 신청 화면

- 기존 ECO 및 실험 계획 화면에서는 단일 Step의 조건을 등록 Recipe 선택으로 지정.
- 해당 Run의 활성/호환 개정만 최종 선택 가능하도록 구성.
- 일반적인 실험에서는 기존 POR/주요 Split 및 이전 연구 Recipe를 선택하는 것만으로 계획 수립 가능.
- 필요한 Recipe를 찾지 못하면 RMS에서 신규 Recipe 생성 또는 개정 후 활성화하여 해당 실험에서 선택하는 경로 제공. 편의상 별도 패널이나 이동 버튼을 둘 수 있으나 기존 Recipe를 임시로 변경하거나 미등록 draft를 EPS에 전달하지 않음.
- DOE를 이용할 경우 등록 Recipe의 수준 조합으로 처리하고, 같은 Step의 복수 인자 조합은 RMS에 등록된 개별 Recipe로 나타냄.
- 각 Wafer와 Step별 배정된 Recipe 명칭 및 exact revision, 조건 상세 비교/참조, POR, 변경 이력 및 승인 정보를 표시.
- 기존 Wafer 그룹/Slot 배정, 신청, 승인, EPS 발행, 투입 및 변경 절차를 유지.

### 10.4 결과 화면

- 기존 Inline, M23, Wafer Map, 수율, 공정 이력 및 차트 기능 모두 신규 Recipe 데이터 표시.
- 실제 실행된 Recipe 개정 및 값, POR 대비 조건 차이 및 해당 Recipe 상세 조회 지원.
- 현재 RMS의 최신 개정이 아니라 해당 실험에서 당시 적용한 정확한 개정을 표시.
- 설정된 수준과 실제 관측값을 연결하는 데이터 export.
- 기존 권한 및 공개 시점 적용, 내부 모델 및 평가 정답을 화면에 표시하지 않음.

UI는 RMS/Fab API의 표현으로 구현하며 UI만 존재하는 비공개 변환/계산/권한 우회 경로를 만들지 않는다. 외부 Agent가 같은 API를 통해 등록하고 실험에 지정할 수 있어야 한다.

## 11. 저장 구조, 프로젝트 구조 및 문서

### 11.1 저장 및 마이그레이션

현재 DB 구조 및 Master 저장 형식을 검토하여 아래 엔티티 또는 동등한 저장 구조를 추가한다.

- ProcessParameterSchema: master_rev, schema_rev/hash, step_id, Device/model compatibility, 공개 definitions 및 조합/장비 제약.
- RecipeFamily: Fab 공통 scope, 식별자/명칭/카테고리, Step, 등록 개정 목록 및 latest 표시 포인터. 기존 Master Recipe 계열과의 연결.
- RecipeDraft: 초안 작업 ID/revision, POR/base/previous revision 참조, 설정값, content hash, validation/review state, 생성/수정 주체.
- RecipeRevision: exact recipe ID/version, scope, Step, source schema/master/model compatibility, full effective parameters, condition/content hash, immutable 등록 내용과 상태 및 등록 주체. RETIRED와 같은 운영 상태 변경을 내용 수정과 분리.
- RunRecipeBinding/RunRecipeCatalog: Run ID, 활성화된 개정 참조, 설정 snapshot, 호환성 확인, 적용/활성화 개정 및 이력. POR 및 기본 Split의 초기 고정 목록.
- RecipeLifecycleEvent/CommandJournal: 기존 명령/개정/audit 구조에 연결한 생성/검증/검토/등록/적용/사용 중지 이력.
- PrivateModelBinding: Step/model version 및 hidden response settings. 연구 API의 접근 금지.
- RecipeExecutionSnapshot: 기존 plan/EPS/job/observation에 exact Recipe revision 및 condition hash와 실제 설정/effective map을 고정.
- 선택 사항: 연구 결과/검증 근거 참조 또는 qualification 상태. Fab의 내부 예측 결과를 기반으로 연구자에게 자동 추천하지 않는다.

기존 DB를 파괴적으로 수정하지 않는다. 기존 Master Recipe를 RMS에서 조회할 수 있도록 mapping/projection 또는 초기 등록 이관을 구현하되 legacy Run이 사용하는 기존 immutable 원본의 의미 변경 금지. 동일 이름 충돌은 기존 ID를 유지하는 호환 mapping으로 해결하거나 신규 계열을 명시한다. 신규 모델의 POR 및 주요 Split은 신규 모델 호환 Schema에 연결한다. 기존 505개 조건의 등록 및 제한 상태를 기록한다.

마이그레이션 전후에 기존 Run의 개수, 실행 상태, Recipe 참조 및 결과 데이터의 동일성을 확인한다. 신규 모델 미사용 환경에서도 기존 API 및 화면이 정상작동해야 한다. Backup/restore, CHECKPOINT/FORK와 Recipe 공통 객체 및 Run 활성화 snapshot의 참조 관계를 테스트한다.

### 11.2 권장 구현 경계

기존 소스 구조를 검토하여 실제 파일 경로로 매핑한다.

- Master/Schema loading 및 Step Parameter Catalog 관리
- RMS 공통 Recipe catalog/초안/검증/등록/개정/권한/검색 및 Run activation/resolver
- 기존 command handler 및 권한 정책
- Scheduler, job grouping, time calculation 및 실행 엔진
- 공정 유형별 response model 및 Step-specific binding
- Measurement 및 결과 분석/Export
- 웹 UI 및 API 문서
- DB migration, checkpoint/fork, regression/contract/e2e/private model tests

이미 유사한 모듈/기능이 있는 경우 새 모듈로 중복 개발하지 않고 공통 코드로 리팩토링하도록 한다. 동시에 기존 모델과 신규 모델의 분리가 필요하다면 adapter 또는 versioned strategy를 사용한다.

### 11.3 개발자용 및 연구자용 문서 분리

변경 완료 후 다음 자료를 생성 또는 갱신한다.

1. 갱신된 Virtual Fab 구현 스펙서: 전체 변경 및 모델 구현 기준. developer-only.
2. API.md 및 API-commands.md: 실제 API, command, 권한, 예외, 연동 예제 갱신. 원본의 보호/제한 API 설명 포함 시 developer 전용으로 관리.
3. 연구 Agent용 별도 API 문서(예: RESEARCH_API.md): 허용된 공정/Recipe 설정 및 실험 수행, 공개 관측 조회만 포함. 내부 모델 및 정답 경로는 포함하지 않음.
4. 기존 POR 및 주요 Split과 전체 505개 조건의 RMS 이관/분류 및 신규 모델 매핑 목록.
5. 전체 108개 Step의 공정 유형/파라미터 지원 목록과 모델 적용 범위 보고서. 외부 제공용 공개 Catalog와 developer-only 내부 모델 연결표를 분리.
6. 변경된 DB schema 및 migration/backup/restore 절차.
7. 인수시험 결과서 및 자동 테스트, 실제 API 요청/응답 예시, 기존 회귀시험 결과.
8. ARC 연동 개발 AI가 활용할 연구용 API 예제: 기존 POR/Split/등록 Recipe 검색 및 재사용, 파라미터 조회, RMS 초안 생성/검증/등록, Run 활성화, DOE, APPLY_LOT, 실험 승인/발행, 공개 결과 조회 및 후속 개정. 테스트 과정의 내부 solution 및 최종 기준값은 배제한다.

## 12. 개발 단계 및 구현 우선순위

본 변경은 기존 Fab이 가진 물성 및 운영 모델의 복잡도를 감안하여 단계적으로 개발한다. 각 단계의 인수기준을 충족하기 이전에 다음 단계가 완료되었다고 보고하지 않는다. 단계 구분이 최종 요구사항의 축소를 의미하지 않는다.

### S0. 현 구조 점검 및 기준 고정

구현 내용:
- 실제 기존 소스의 Master, Recipe 구조, command handler, model, EPS, scheduler, analysis, checkpoint 등을 확인.
- 기존 505개 변경 조건의 전체 분류 및 파라미터 매핑, POR 및 주요 Split의 공통 RMS 이관 계획.
- 실제 108개 Step의 공정 유형과 물성 상태 입력/출력 현황 파악.
- 공개 가능한 공정 제어 설정과 내부 물성 직접 override 목록 구분.
- 기존 동작/모델/시험의 기준 snapshot 확보.
- 신규 모델을 개발할 구체적인 변경 파일 및 DB/API 경계 정의.

완료 기준:
- 기존 회귀시험 기준과 실제 결과(기존 실패 포함) 확보.
- 개발 범위, Step별 지원 예정 조건, 기존 제한 및 신규 변경 리스트 작성.
- 이전 구현 자료와 실제 소스/API의 불일치 및 영향 정리.

### S1. 공통 Recipe 관리 시스템 및 기존 실행 구조 연동

구현 내용:
- Parameter Catalog, 공통 RMS 저장 및 검색, 기존 POR/Split 등록 및 호환성 표기, 초안 생성/수정/검증/등록/개정/사용 중지, immutable Recipe resolver 및 관리 UI.
- Run별 초기 가용 목록과 신규 등록 개정 활성화, 공통 Recipe 재사용 및 실험 이력 고정.
- 기존 제어 파라미터(예: 실제 공정 시간, Dose 등)부터 연속값 및 복합 변경 지원.
- 기존 DOE, APPLY_LOT, APPROVE, ISSUE, RELEASE_LOT 및 실제 result/analysis 흐름 연계.
- 기존 모델의 사용 가능한 실제 제어값에 대해 신규 Recipe가 적용되는 구조를 검증.
- 정상/오류 처리, idempotency, scope, revision 및 권한.

완료 기준:
- 기존 POR 및 주요 Split의 조회/재사용, 사전 등록되어 있지 않은 실제 제어 설정을 담은 신규 Recipe의 초안 생성, 검증, 등록 및 조회.
- 동일 Step에서 복수 제어 파라미터 변경의 성공적인 저장 및 실행.
- 최소 4장의 Wafer를 가진 Lot에서 명시적인 POR와 신규 조건들을 적용하고 기존 업무 절차 및 결과 조회까지 완료.
- 기존 Master 수정 및 Run 재생성 없이 RMS에서 신규 Recipe를 등록하고 현재 Run에 활성화 가능.
- 서로 다른 호환 Run 두 개에서 동일한 exact Recipe 개정 ID로 실험을 실행하고 결과 이력은 각각 독립적으로 유지.
- 초안 또는 비호환/비활성 개정은 실험에 적용 불가. 신규 개정/사용 중지가 기존 승인, EPS, Job 및 과거 이력을 변경하지 않음.
- 예상 결과를 제공하지 않는 무부작용 validation 및 DOE.
- 실제 모델 연결이 아직 확보되지 않은 제어 인자는 완료 기능으로 표시하지 않음.

S1에서는 기존 제어값을 변경하는 초기 모델 연결만 가능할 수 있다. 하지만 이것을 최종 개선 완료로 판단하지 않는다.

### S2. 공정 제어값과 결과의 분리 및 공정 유형별 신규 물성 모델

구현 내용:
- PARAMETRIC@1 또는 최종 확정 모델 추가.
- 공정 유형별 모델/Adapter와 Step-specific binding.
- 내부 결과량 직접 입력 금지 및 실제 제어 변수 기반의 물성 계산.
- 공정 상태 전이/계측, 기존 소자 계산, 실제 Job duration 연계.
- 주요 공정의 파라미터 종류 확대(적용 가능한 과학적/운영상 의미 고려).
- 비선형, 복수 인자 상호작용, 낮은 영향도의 인자 및 Trade-off 모델 구현.

완료 기준:
- 산화/증착, 노광/패턴 형성, 식각, 세정, 주입/열처리 및 CMP의 대표적인 경로를 각각 실제로 수행하여 계산의 연결성 확인.
- 새 연구용 모드에서 tox_nm, trench_nm, removal_pct, select 등 내부 결과/효과 직접 override가 불가능.
- 기존 POR와의 비교 및 제어 인자 변화에 따른 결과의 일관성 검증.
- 동일 물리 조건을 갖는 서로 다른 Recipe label/ID를 적용했을 때 이름에 따른 임의의 물성 변화가 없는지 확인.
- 효과가 약한/없는 인자와 실제 미구현 인자 구분.
- 모든 제조 Step의 지원 여부를 기록하고 실제로 미지원된 경우 명확히 제한. 주요 공정 유형 중 하나라도 동적 물성 연결 미완료라면 대표 검증 단계가 완료된 것으로 표시하지 않음.

### S3. 전체 Flow 확대, 현실적인 운영 및 정보 격리

구현 내용:
- 전체 제조 Step으로 파라미터 Schema 및 모델 적용을 확장.
- 기존 Step별 실제 제어값 및 공정별 주요 인자 선택의 폭 확대.
- Wafer 위치, 설비 편차, Lot/Wafer 산포, 공정/측정 시간 및 장비 경합 등 기존 기능과 연결.
- 공용 Run, 기존 WIP 적용, 복수 Lot/복수 실험, EPS 변경 및 결과 순차 공개 검증.
- 제한된 연구용 인증 Profile, 공개 allowlist 및 모든 조회/진단/Export 경로의 차단 정책.
- CHECKPOINT/FORK, DB restore 및 기존 모델/Run의 호환성.

완료 기준:
- 전체 108개 Step에 대한 분류 및 지원표, 실제 제조 Step의 동적 Recipe 적용 결과, 주요 공정 및 다양한 Step의 representative test 통과.
- 사용자에게는 실제 지원하는 기능만 공개. 남은 비지원 기능은 명확한 사유/영향 및 후속 조치 기록.
- 신규 Recipe가 동일 공정 내 복수 실험, 다른 Step 조합, 여러 Lot 및 기존 WIP에서 동작. 공통 자산의 재사용과 평가 scope 격리를 함께 검증.
- 실행 중 RMS에서 새 Recipe/개정을 등록하여 필요한 Run에 명시적으로 활성화하고 기존 승인/발행본의 불변성 및 공정 변경 규칙을 준수.
- 연구 Profile에서 직접 결과 예측, 숨겨진 물성 변화, 모델 계수, Seed, 미래 이벤트 및 기존 정답 후보 조회가 불가능.
- 기존 Fab의 회귀시험을 다시 수행하여 신규 변경으로 인한 regression을 모두 해결하거나 명시적으로 BLOCKED 처리.

### S4. 실험관리 ARC 연동 인수 및 활용성 검증

구현 내용:
- 외부 연구용 API 계약을 실제 HTTP에서 사용해 End-to-End 실험 수행.
- 특정 문제 정답에 고정하지 않은 다양한 파라미터 설계 사례.
- 내부 테스트 harness에서 모델 조건을 변형하여 다른 탐색 경향 및 초기 Fab 상태 구성.
- 기존 등록 후보만을 사용하는 방식과 RMS에서 기존 조건 재사용 및 신규 Recipe 설계를 모두 수행하는 방식을 독립 Run에서 비교할 수 있도록 구성. 비교 시 학습 정보/기존 평가용 Recipe의 유입을 제한.
- 관련 문서, 샘플, 테스트 및 구현 결과 정리.

완료 기준:
- 개발/검증용 외부 클라이언트가 정상 연구자 권한만 갖고, RMS에서 기존 Recipe를 검색/재사용하거나 공개 Parameter Catalog를 기반으로 초안을 저장, 검증, 등록, 활성화하고 실제 실험 결과를 획득.
- 첫 실험 결과를 읽은 후 기존 Recipe를 대조군으로 재사용하고 또 다른 조건을 등록/활성화하여 같은 Run에서 후속 실험까지 수행. 다른 호환 Run에서도 동일 등록 Recipe를 재사용.
- 사용자에게 제공할 개발 인계 자료가 실제 API와 동일.
- 기존 물성 모델과 신규 모델의 선택/비교, 다수 인자 탐색 및 공개 권한 제한에 대한 시험 결과 제출.

이 단계에서 실제 LLM/ARC를 Fab 개발 프로젝트 자체에서 구현하는 것은 요구하지 않는다. 외부 Client의 실험 실행 및 데이터 수집 계약을 검증하면 된다. 별도 실험관리 ARC의 실제 문제 해결 성능은 이후 해당 프로젝트에서 검증한다.

## 13. 인수시험 목록

아래 74개 시험 항목은 필수 인수시험의 최소 목록이다. 세부 테스트와 데이터는 실제 구현에 맞게 추가한다.

결과는 PASS, FAIL, BLOCKED, NOT_RUN으로 구분하고 사용한 Source commit/build, Master/model/schema revision, DB fixture/Seed(비공개 기록), 요청 및 응답, 로그/증거, 결함/제한 사항을 남긴다. 수치 시험은 시험 수행 전에 기준 및 허용 오차를 developer-only fixture로 정의한다.

| ID | 검증 항목 | 합격 기준 |
|---|---|---|
| VF-P-001 | Step 분류 및 기존 조건 조사 | 전체 108개 Step 및 505개 기존 변경 조건의 분류와 지원/매핑/제한 정보 존재 |
| VF-P-002 | 공개 Catalog | 실제 Step, POR, 의미, 단위, 허용 범위, resolution 및 제약 조회 가능 |
| VF-P-003 | 타입/단위 검증 | 잘못된 타입이나 단위의 변경값은 거절; 기존 상태 변화 없음 |
| VF-P-004 | 범위/정밀도 검증 | 범위 밖 및 지원하지 않는 increment는 reject, 조용한 clipping 없음 |
| VF-P-005 | 신규 수준 생성 | 기존 5개 수준에 없던 합법적인 수치값으로 Recipe 신규 등록 및 조회 가능 |
| VF-P-006 | 복수 변수 변경 | 하나의 Step에서 두 개 이상의 파라미터를 바꾼 완전 Recipe 생성/실행 |
| VF-P-007 | Enum/조합 제약 | 합법적인 enum 및 조합은 허용, 불가능한 조합은 근거와 함께 거절 |
| VF-P-008 | 미지정 값 | 변경하지 않은 파라미터는 선택한 고정 base Recipe의 값으로 완전한 effective map에 저장, POR 대비 diff 정확 |
| VF-P-009 | 무부작용 preview | preview 검증 과정에서 Recipe, Lot, 예약, Job 및 물성 데이터가 변경되지 않음. 저장된 초안의 검증 명령은 해당 검증 이력만 갱신 |
| VF-P-010 | 공개 결과 미리보기 차단 | validation/등록 응답에 수율, 결과 예측, 내부 효과/추천 정보 없음 |
| VF-P-011 | Canonical 조건 | 동일 조건의 숫자 표현/정렬 차이를 canonicalize하여 동일 hash 판정 |
| VF-P-012 | 명령 복구 | 동일 actor/id/body 재전송은 같은 효과, 변경 본문은 충돌 처리 |
| VF-P-013 | 동시 Recipe 등록 | 동시 요청 시 중복, 상태 충돌 또는 손실 없음 |
| VF-P-014 | 불변 Recipe 개정 | 등록 후 원본 조건 및 참조 이력 덮어쓰기 불가. 초안 편집과 등록 개정 변경을 구분 |
| VF-P-015 | Run 격리 | 공통 RMS 신규 등록/활성화가 다른 Run의 기존 활성 목록, Master, 승인 및 실행 이력을 자동 변경하지 않음 |
| VF-P-016 | 기존 Recipe 보존 | F08/LINKED@1/LINKED@2의 기존 505개 조건 및 기존 사용 시나리오 정상 |
| VF-P-017 | 신규 모델 직접 물성 차단 | tox_nm 등 결과/모델 변수의 직접 override 또는 효과 preset의 강제 참조가 불가능 |
| VF-P-018 | 신규 Recipe 실제 배정 | 활성화된 exact Recipe 개정을 APPLY_LOT의 기존 rows로 정확한 UID 및 Step에 할당. 임의 파라미터 override 및 자동 생성 차단 |
| VF-P-019 | 실험 승인/발행 | 기존 ENGR/ECO 역할, content hash/rev, 실제 EPS 및 Job 연결을 유지 |
| VF-P-020 | 신규/기존 WIP | 신규 Lot 및 적합한 기존 진행 Lot에 신규 Recipe 실험 신청 성공 |
| VF-P-021 | 공정 조건 충돌 | 동일 UID/Step의 서로 다른 실제 Recipe 조건 충돌을 차단 |
| VF-P-022 | DOE 동일 Step | 동일 Step의 복수 인자 2×2 조합을 네 Recipe로 표현하고 균형 배정 |
| VF-P-023 | DOE 복수 Step | 서로 다른 Step의 신규 Recipe 조건 조합 및 행 생성 정상 |
| VF-P-024 | DOE 용량 초과 | 기존 제한 초과 시 명시적인 need/available 오류, 무단 축소 없음 |
| VF-P-025 | Job 조건 고정 | 발행/착수 시 고정된 실제 Recipe 및 parameter hash 사용 |
| VF-P-026 | 공정 진행 | 합법적인 신규 조건의 Step 수행, 시간 및 장비 사용 이력 정상 |
| VF-P-027 | POR Baseline | 신규 모델 POR의 주요 물성/계측/전기적 특성 비교 결과 및 허용 오차 근거 존재 |
| VF-P-028 | 산화/증착 제어 연계 | 실제 제어값을 변경하면 내부 계산과 관측 막 상태의 연결을 확인 |
| VF-P-029 | PR/노광/현상 연계 | 제어값과 내부 패턴/후속 처리 상태의 연결이 존재 |
| VF-P-030 | 식각/박리 제어 연계 | 실제 제어값에 따른 제거/손상/잔사 변화 및 후속 전달 확인 |
| VF-P-031 | 세정 제어 연계 | removal_pct 직접 지정 없는 조건 변화, Particle/잔류물/후속 상태 반영 |
| VF-P-032 | 주입/열처리 제어 연계 | 선행 상태 및 주입/열처리 설정의 결합 효과 계산과 연결 |
| VF-P-033 | CMP 제어 연계 | 실제 공정 조건에 따른 제거량/잔여 막 계산 |
| VF-P-034 | 계측 제어 | 측정 site 수 등 변화는 관측 범위/시간에 반영, 제조 물성을 임의 변경하지 않음 |
| VF-P-035 | 비선형 응답 | 공개 setting의 여러 수준에서 최소 대표 공정의 일관된 비선형 또는 포화 관계 확인 |
| VF-P-036 | 동일 Step 상호작용 | private 2요인 시험에서 최소 대표 공정의 비가산 상호작용 확인 |
| VF-P-037 | 공정 간 상호작용 | 선행 상태에 따른 후속 조건의 효과 변화 확인 |
| VF-P-038 | 무효/약한 영향 인자 | 의도적으로 효과가 작은 인자의 존재 및 미구현과의 구분 근거 |
| VF-P-039 | 복수 특성 Trade-off | 대표 조건에서 상이한 특성에 상이한 효과가 나타나는지 검증 |
| VF-P-040 | 물성 유효성 | 대표 입력 범위와 경계 시험에서 NaN/물리적으로 정의되지 않은 상태를 성공 처리하지 않음 |
| VF-P-041 | 결과의 ID 독립성 | identical state/seed 및 같은 실제 조건에서 표시 ID나 label 차이로 물성이 달라지지 않음 |
| VF-P-042 | 재현성 | 동일 초기 상태/seed/조건/운영 이력으로 반복 또는 동등 fork 시 재현 가능 |
| VF-P-043 | 실제 산포 | 여러 Lot/Wafer/장비의 사전 정의된 산포를 관측, 반복 시험 기록 |
| VF-P-044 | 중복 효과 방지 | 기존 model response와 신규 Step 전이의 효과가 중복 계산되지 않음 |
| VF-P-045 | 시간/장비 제약 | 공정 시간 설정의 변경이 실제 Job/scheduler/Batch에 일치하게 반영 |
| VF-P-046 | 복수 Lot 및 공유 WIP | 여러 실험에서 신규 Recipe 사용, 공유/교락의 실제 조건 이력 추적 |
| VF-P-047 | 진행 중 Recipe 추가 | WIP가 존재하는 Run에 RMS 신규 등록 개정 활성화 및 미착수 공정 실험 적용 |
| VF-P-048 | 과정 중 조건 개정 | 미착수 대상만 신규 Recipe로 개정, 기존 승인/재발행 및 과거 snapshot 보존 |
| VF-P-049 | 재측정 및 예외 | 기존 QA, Hold, 장비 이상 및 재측정 규칙과 신규 Recipe 연계 |
| VF-P-050 | 순차 공개 | 계측 공개 전 숨은 물성 또는 미래 데이터 조회 불가능, 공개 이후 조회 가능 |
| VF-P-051 | 관측 및 그룹 비교 | 실제 Recipe/파라미터/UID에 따라 Inline, M23, 수율 및 export 정상 |
| VF-P-052 | 정답 API 차단 | 연구 Profile에서 yield-screen/yield-plan/내부 diagnosis 직접 접근 불가 |
| VF-P-053 | 다른 조회 경로 유출 차단 | 연구 Profile의 Master/Run/Job/study/export/log/error 등에서 내부 계수, seed, 미래 정보 미노출 |
| VF-P-054 | 역할 분리 | 제한된 연구자, ENGR/ECO/OP 및 관리 업무의 권한/서명자 제약 준수 |
| VF-P-055 | DB migration 및 재시작 | 과거 Run/결과 보존, 공통 RMS 자산, 초안, 개정 및 Run 활성화 참조 상태 재시작 후 정상 |
| VF-P-056 | CHECKPOINT/FORK/restore | 고정 Recipe snapshot 및 참조/상태 유지, 분기 이후 활성화 및 실행 이력 격리, 공통 자산 참조 유실 없음 |
| VF-P-057 | RMS UI | POR/Split 검색, 복제, 초안 편집, 복수 변경, 검증, 등록/개정/사용 중지, 상세 비교, Run 활성화 및 DOE 연계 실제 동작 |
| VF-P-058 | UI/API 일치 | 동일 명령/입력의 UI 및 API 실행 결과와 저장 상태 일관성 확인 |
| VF-P-059 | End-to-End 통합 | 연구용 API만 사용해 신규 조건 실험의 신청, 승인, 진행, 최종 결과 조회 완료 |
| VF-P-060 | 결과 기반 후속 실험 | 공개된 결과 이후 RMS 기존 Recipe 재사용 및 다른 신규 Recipe 등록/활성화 후 동일 Run에서 다음 실험 실행 |
| VF-P-061 | 기존 전 기능 회귀 | 기존 유지 대상과 신규 기능 regression 결과를 기준 실행과 대조, 신규 회귀 결함 해결 |
| VF-P-062 | 문서 및 지원 범위 | 실제 신규 모델/API/권한 및 각 Step 지원 범위를 정확하게 문서화 |
| VF-P-063 | 기본 Recipe 자산 | RMS의 POR/주요 Split/기존 등록 실험 Recipe를 조회하여 실제 설정 및 호환성 확인, 기존 505개 보존/매핑 및 제한 정보 일치 |
| VF-P-064 | 초안 생애주기 | 초안으로 실험 실행 불가, 변경 시 직전 검증/검토 무효화, 최신 검증된 내용만 등록 가능 |
| VF-P-065 | Run 간 Recipe 재사용 | 동일한 공통 등록 Recipe의 exact ID/hash를 서로 다른 호환 Run 두 개에 활성화하고 각 실험을 실제 실행. 별도 Recipe 생성 불필요 |
| VF-P-066 | 신규 자산 활성화 경계 | 등록만으로 기존 Run의 승인/활성 목록을 변경하지 않음. 권한 있는 명시적 활성화 후 새 실험 적용 가능, 등록 또는 활성화가 실험 승인/발행을 자동 수행하지 않음 |
| VF-P-067 | 호환성 검증 | Device, Step, Schema, model, Master 및 설비 capability가 맞지 않는 개정의 활성화/배정 차단. 다른 Recipe로 자동 치환하지 않음 |
| VF-P-068 | 사용 중지 | RETIRED 개정의 신규 사용/실험 제약 준수, 이미 승인/발행/수행된 이력의 설정 및 참조 보존. 예외 또는 진행 중 영향 처리의 정책 준수 |
| VF-P-069 | 기존 조건 검색 및 재사용 | 동일 실제 값의 Recipe를 condition hash나 값 비교로 찾아 재사용 가능. 중복 생성 제어 및 기존 Recipe와 신규 설정 비교 정상 |
| VF-P-070 | 신규 개정과 과거 이력 | 동일 계열 새 개정 등록 이후에도 이전 승인/Job/결과의 exact ID 및 effective map 유지. latest 포인터를 통해 실행 조건이 바뀌지 않음 |
| VF-P-071 | 등록과 실험 권한 분리 | 허용된 연구용 등록 정책에서는 매 Recipe마다 별도 사람 승인 없이 등록 가능. 등록 권한으로 실험 승인/EPS/장비 운전을 우회하지 못함. 검토 필요 정책의 승인 증거 보존 |
| VF-P-072 | 평가/연구 scope 격리 | 평가용 정답 Recipe 및 다른 비공유 scope의 설정, 검색 결과, 활성화/실행/이력 접근 차단. 공유 scope의 정상 재사용 유지 |
| VF-P-073 | 등록 상태와 공정 적합성 분리 | RELEASED는 설정 유효성 및 사용 가능 상태. 등록 응답/UI에 양산 적합성, 성능 향상 또는 최적 Recipe로 표시하지 않음 |
| VF-P-074 | POR 및 주요 Split 관리 | 연구자가 기존 POR를 직접 변경하거나 임의 신규 Recipe를 POR로 승격하지 못함. 기준 Recipe 관리 권한, 변경 이력, 기존 Run의 POR 고정 준수 |

### 13.1 최초 연동의 권장 시험 시나리오

실제 구현을 확인하여 정상적으로 수행 가능한 Step 및 경로를 선택한다. M15.05의 두 실제 제어 시간 또는 신규 모델에서 구현된 다른 실제 공정 제어 인자를 이용할 수 있다. 2요인 2수준 및 POR 대조군을 사용한다. 원하는 조합이 기존 Recipe에 있으면 재사용하고, 최소 1개 및 최대 3개의 미등록 조건을 RMS에서 새로 생성하여 Lot에 적용한다. 최소 1개 신규 Recipe는 기존 505개 목록에 없던 실제 제어값 또는 조합을 담아야 한다.

최소 수행 절차는 다음과 같다.

1. 신규 연구 모델의 독립 Run A 생성.
2. 연구자용 ENGR token을 사용하여 공개 Process Flow 및 Parameter Catalog 조회.
3. RMS에서 해당 Step의 POR, 주요 Split 및 호환되는 기존 실험 Recipe를 검색. 기준 Recipe와 실제 제어값을 조회하고 목표 조합과 비교.
4. 기존 등록 Recipe가 일치하면 재사용하고, 없는 조건은 POR 또는 호환 가능한 다른 Recipe를 복제/상속한 초안으로 직접 설계. 두 실제 제어 인자를 복합 변경하고 초안 편집 및 검증 수행.
5. 검증된 초안을 허용된 등록 정책에 따라 release하고 공통 exact Recipe 개정 ID, content/condition hash 및 완전한 effective map 확인. Run A에서 필요한 개정 활성화.
6. 활성화된 POR/등록 Recipe를 사용하여 DOE preview 또는 직접 rows 구성. 실험 요청에 임의 파라미터 값을 추가하지 않음.
7. APPLY_LOT, APPROVE, ISSUE, RELEASE_LOT를 기존 역할에 따라 수행.
8. 가상 시간 진행 후 실제 Job/공정 및 측정 공개 이력 확인.
9. 각 그룹의 실제 실행 Recipe, UID, 해당 관측 결과 및 effective parameters 비교.
10. 서로 다른 물성/전기적 특성의 결과를 획득했는지 확인. 통계적 결론이 가능한 반복 수는 별도로 설계한다.
11. 공개 결과를 읽고 기존 조건을 대조군으로 재사용하며 추가 조건을 RMS에서 생성/등록/활성화하여 Run A의 후속 실험 수행.
12. 기존 등록 Recipe를 새로운 계열 또는 개정의 기반으로 사용하여 변경 이력을 검증. Run A에서 이미 승인/발행된 Recipe가 자동 변경되지 않음을 확인.
13. 별도 호환 Run B에서 Run A의 신규 등록 Recipe 하나를 다시 조회하고 동일한 exact ID/hash를 활성화, 별도 실험에 배정 및 실행. 두 Run의 운영/결과 이력이 독립이며 RMS에는 기존 개정이 그대로 재사용되었음을 확인.
14. 사용 중지 및 비호환/비공유 scope, 미등록 초안, 활성화되지 않은 Recipe의 제한, 실험 조건/관측/결과 이력, API 격리 및 기존 Run에 대한 영향 검증.

기본 시험의 목표는 RMS의 공통 Recipe 관리 기능이 실제 Fab 운영 및 물성 계산까지 연결되어 있음을 확인하는 것이다. 4장 정도의 작은 실험으로 유의미한 과학적 인과관계가 입증되었다고 평가하지 않는다.

### 13.2 별도의 private 모델 시험

공개 연구 환경의 실행 시험과 모델 자체의 수치 시험을 구분한다. 아래 시험에서만 내부 모델 계수, hidden state 및 scenario truth를 활용할 수 있다.

- 고정 seed 및 동일 physical initial state에서 POR 및 단독 인자의 응답 curve 확인.
- 한 Step에서 2개 제어 인자의 interaction contrast를 비교. 단순 적합성만 평가하지 말고 조합 처리 실재 확인.
- 다른 선행 조건과 같은 후속 Recipe의 내부 결과 비교.
- 실제 공정 변수의 범위 경계, 비선형 응답, near-null factor 및 결론의 불확실성 확인.
- 기존 물성 모델과 신규 모델의 nominal reference 비교.
- 의도적으로 같은 실제 조건을 다른 label/ID로 해결해 이름 기반 효과가 없는지 검증.
- 측정 오류와 제조 물성 산포의 구분.
- 결과가 유효하지 않은 경우 이를 적절하게 기록하는지 검증.

내부 검증 결과는 개발 및 평가에만 사용한다. 공개 연구 API 문서, ARC 연동용 코드, R&D AI Note에 포함하지 않는다.

## 14. 개발 완료 기준 및 결과 제출 요구사항

개발 완료 보고에는 아래 항목을 포함한다.

### 14.1 최종 변경 내역

- 기존 대비 Recipe 구조 및 RMS 공통 저장, 조회/재사용/초안/검증/등록/개정/사용 중지/활성화 기능 비교.
- 신규 모델 명칭, 기존 모델과의 차이 및 POR 호환성.
- 실제 지원하는 공정 유형 및 Step 수, 파라미터 수와 유형, 연속 변경 가능 여부, 복수 변경 지원 여부.
- 기존 505개 Recipe의 매핑 분류별 개수 및 연구용 신규 모델에서 금지된 직접 물성 입력 목록.
- 실제 API 및 command 추가/변경 목록과 적용 권한.
- 물성 연결, 공정 시간/장비 연결 및 결과 데이터 확인.
- 기존 Run/DB 및 마이그레이션/복구 영향.
- 연구 Agent에 공개하는 정보와 차단하는 정보의 구체적인 경계.

### 14.2 시험 결과 및 남은 제한

- 모든 필수 항목의 PASS/FAIL/BLOCKED/NOT_RUN 및 재현 증거.
- 실제 API와 UI를 사용한 End-to-End 실행 증거. 기존 Recipe 재사용, 신규 등록, 호환 Run 두 개의 동일 개정 실행, 과거 승인/EPS 불변성 확인 포함.
- 기존 regression 결과 및 신규 기능 test.
- 연구 전용 Profile 격리 시험 및 공개 export 검증.
- 전체 Step별 구현 범위 및 의도적 지연/미지원 사유.
- 적용하지 않은 모델링 요소 또는 신규 부작용.
- 실제 정밀 공정 시뮬레이션이 아니라는 제한 및 발행된 새로운 기능의 검증 범위.

별도의 제한이나 미해결 오류가 있으면 명확하게 드러낸다. 설계/테스트가 되어 있지 않은 기능을 완성되었다고 보고하지 않는다.

### 14.3 이후 ARC 개발 프로젝트와의 연계

Virtual Fab의 변경이 완료되면 아래 사항을 실험관리 ARC 개발 AI에 전달한다.

- 최종 연구용 API 및 RMS Recipe 조회, 상세 설정 비교, 등록/개정, 활성화 및 재사용 계약.
- 각 Step의 공개 파라미터 Schema를 얻는 방법.
- 기존 POR/주요 Split 및 등록 Recipe 검색, 초안 복제/편집, validation/release/enable 및 Step별 복합 인자 DOE 생성 방식.
- APPLY_LOT/APPROVE/ISSUE 및 공정 동작에서 실제 Recipe를 추적할 수 있는 방법.
- 공개 관측 데이터 및 Recipe effective parameter map 연결 방식.
- 권한 제한, 실행 가능 범위, 기존 및 신규 Run 선택, 제약 및 오류 코드.
- 외부 연구 Agent가 사용하는 API에서 결과 예측 및 내부 모델을 호출하지 못하도록 하는 제한.
- 실제로 동작하는 API client 예제와 통합 시험 결과. 모델 내부 계수 및 평가의 정답은 전달하지 않음.

ARC 측에서는 N1 실험 계획에서 기존 Recipe 검색 및 적합 조건 재사용을 우선하고, 적합한 조건이 없는 경우 필요한 제어 파라미터를 정의하여 RMS에서 신규 Recipe를 생성/검증/등록하도록 한다. N2에서는 활성화된 exact Recipe 개정 및 설비 capability를 고려하여 WIP 배정을 수행한다. N3에서는 승인 및 발행된 Recipe 개정에 따라 실험을 진행하고, N4/N5에서는 당시 실제 실행된 Recipe 및 제어 파라미터와 공개 결과의 관계를 분석한다. 후속 Cycle의 N1에서는 이 분석 결과를 근거로 기존 Recipe를 재사용하거나 새로운 Recipe를 등록할 수 있다. ARC의 실험 단위와 RMS의 Recipe 단위는 구분하며, 등록 단계가 실험 승인 단계를 대신하지 않는다.

이것은 연동 방향에 대한 설명이며 이번 Virtual Fab 변경 작업 자체에 ARC 개발이 포함되는 것은 아니다.

## 15. 최종 설계 원칙 요약

본 과제의 핵심은 실제 Fab의 Recipe 중심 업무 방식을 유지하면서 연구자가 실험 조건을 스스로 정의하고 공통 자산으로 관리할 수 있는 환경을 만드는 것이다.

기존 가상 Fab에서 AI는 사전에 준비된 Recipe를 선택하여 실험을 진행한다. 개선된 가상 Fab은 기본 POR와 주요 Split을 계속 제공하면서 AI 또는 엔지니어가 전체 공정 흐름과 기본적인 공정 정보, 허용 가능한 설정값을 바탕으로 RMS의 기존 Recipe를 재사용하거나 스스로 변경할 인자와 값을 결정하여 신규 Recipe를 생성/검증/등록할 수 있게 한다. 실험 업무에서는 항상 등록된 Recipe의 확정 개정을 사용하고, 공통 자산으로서 다른 실험 및 호환 Run에서도 재사용한다. Fab은 물성 모델을 통해 실제 가상 공정을 수행하고 정상적인 계측 및 검사 절차를 거친 결과만 공개한다.

AI가 Recipe를 변경한다고 해서 결과가 항상 개선되어야 하는 것은 아니다. 좋지 않은 결과, 중립적인 결과, 새로운 Trade-off, 공정 간 상호작용 및 산포를 발견하는 과정 역시 연구개발의 일부이다. AI가 실험을 통해 이러한 관계를 찾아내고 새로운 지식을 확보할 수 있도록 충분한 탐색 공간을 제공한다.

신규 모델의 정확한 물성 관계나 최적 조건은 연구 Agent에게 사전에 알려주지 않는다. 기존 모델과 데이터를 보존하면서, 외부 연구자가 스스로 실험을 설계하고 실제 실험 결과를 통해 다음 실험을 결정하는 과정을 지원하는 것을 최우선 목표로 한다.

이 문서는 제공된 Virtual Fab 구현 및 API 명세서에 기반한 변경 요구사항이다. 실제 소스 코드나 실행 중인 서버는 본 문서 작성 시 직접 검사하지 않았다. 모델 이름, 신규 API/command 이름, Schema 예시, 파라미터 범위 및 초기 개발 우선순위 등은 구체적인 개발 지침을 위한 제안이며 실제 소스 검토 및 시험을 통해 확정한다. 이들 기술적 선택을 변경하는 경우 업무상 필수 요구와 정보 격리 원칙을 유지하는 것을 전제로 변경 사유를 기록한다.
