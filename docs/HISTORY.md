# 개발 단계별 변경 이력

[프로젝트 안내](../README.md) · [시험 결과와 예제](../results/README.md)

5 μm급 Planar NMOS 연구 Fab을 위한 단일 PC용 시뮬레이터다. [명세서](../Virtual_Fab_Spec_v1.0.md) 16장의 권장 순서에 따라 공통 Run, 실험별 EPS, 장비 경합, M20~M22 인계, M15 계측 비교, FULL 운전의 Wafer 계보와 재편, M07 PR 재작업, M14 PVD 내부 동작, Port와 Stocker, OHT 고장 복구를 구현했다. 6단계에서 공동 발행, 공개 관측 공유, EPS 개정과 부분 취소를 추가했다. 7단계에서 관측 상세 복귀, ECO 동시 편집 검토와 가동 장비의 고장 복구를 구현하고 신규 설치와 전체 Fab 30일 운전을 검증했다. 현재 범위와 제한은 [요구사항 표](IMPLEMENTATION.md)와 [90개 인수 항목별 결과](../results/tests/acceptance.csv)에 기록했다.

8단계에서는 25장 Lot의 M19 자동 분할, MET-01 자동 예방 정비, 후공정 혼잡 제어와 교착 진단을 추가했다. [기본 부하](../results/tests/endurance.csv)와 [자동 분할·정비 적용 결과](../results/tests/production.csv)를 별도로 보관한다.

[9~14단계 실습](OPERATIONS.md)에서 장비 한 대로 시작하는 예제와 수율 비교 절차를 설명한다. **Lot별 실험 신청**에서는 원래 Lot을 유지하며 실험을 여러 건 발행한다. **공통 Plan**에서는 여러 Lot을 함께 편성하거나 별도 FOUP으로 나눌 수 있다. [26개 화면별 구현 범위](SCREENS.md)에 메뉴 위치와 미지원 항목을 정리했다.

[17~20단계 실습과 결과](RESEARCH.md)에서 발행 후 Wafer별 변경, 공정 조건과 전기 특성의 연계, REF/EXP 보고서, 기본 수율과 세 공정의 상호작용을 다룬다. [노광 실험 Excel](../results/examples/gate_study.xlsx)과 [SS 실험 결과](../results/examples/ss_study.csv)를 바로 확인할 수 있다.

[21~24단계 DOE·통합 비교·SPC 실습](OPTIMIZATION.md)에서 24장 Lot의 전요인 실험을 설계하고 동일 UID로 후보를 재검증한다. [Wafer별 배정과 실적](../results/examples/doe_assignments.csv), [5개 운전 통합 분석 Excel](../results/examples/doe_quality.xlsx)을 제공한다.

[25~26단계 화면 안내](WORKSPACE.md)에서 **현황 → Lot 실험 → Wafer 조건표**로 이어지는 작업을 설명한다. [Lot 실험 관리](screens/board.png), [조건표 편집](screens/matrix.png), [UID별 완료 실적](screens/wafer.png)을 화면 예시로 확인할 수 있다.

[27~30단계 사용 안내](ENGINEER.md)에서 **내 업무 → 초안 복구 → 여러 Lot 신청 → 공정 경로 → Wafer 이력**을 설명한다. [ENGR 업무 목록](screens/desk.png), [완료 예상과 병목 후보](screens/journey.png), [Wafer 통합 이력](screens/timeline.png)을 예시로 확인할 수 있다.

[31단계 Lot 배정·납기 관리](DISPATCH.md)에서 제약 우선·FIFO·EDD·SPT의 배정 순서와 HOT 지정, 납기 변경 및 Q-Time 여유를 확인한다. [화면 예시](screens/dispatch.png)와 [동일한 네 Lot을 정책별로 비교한 CSV](../results/examples/dispatch_example.csv)를 제공한다.

[32~35단계 Inline 계측 분석](INLINE.md)에서 12개 Step의 계측 기록과 Wafer Map, I-MR 관리도, 공정·계측 장비별 결과를 확인한다. **Lot 실험 → Lot 선택 → Inline 계측**으로 바로 열 수 있다. [두 Lot의 노광 조건 비교 Excel](../results/examples/inline_gate.xlsx)과 [위치별 원시 CSV](../results/examples/inline_gate.csv)를 제공한다.

[36단계 Lot 자동 투입](INTAKE.md)에서 **MES → 자동 투입 관리**로 신규 일반 Lot 정기 생성, 기존 Lot 예약, 실험 승인·EPS 발행 후 투입을 설정한다. [정기 투입 화면](screens/intake.png), [예약 대기 목록](screens/intake-queue.png), [가상 30일 투입 이력 예시](../results/examples/intake_example.csv)를 제공한다.

[37단계 Lot·Wafer 요약표](ELECTRICAL.md)는 데이터 화면에서 M23 수율, 다섯 전기 특성, Die Spec 및 이탈 수를 보여 준다. [38단계 Inline 기간 설정](INLINE.md)은 기존 계측 화면의 조회 조건에 최근 기간과 직접 지정을 추가한다.

[39단계 장비 자동 정비](OPERATIONS.md#장비-자동-정비)는 누적 처리량 기준 정비를 전 장비에 기본 적용한다. 기존 운전의 정비 대기를 재평가하고 M20 세정 전에 후속 검사·열처리 장비의 정비 필요 여부를 확인한다.

[40~43단계 Fab 운영 개선](FAB.md)에서 장비별 정비 주기와 시간 설정, 장비별 병목 순위, Port·Stocker 배정 개선과 일별 생산 대시보드를 추가했다. **현황 → 생산 추이·병목 분석**에서 생산량과 대기 Lot을 확인하고 장비 관리로 이동한다.

[44~48단계 수율·특성 분석](INSIGHTS.md)을 **데이터** 화면에 추가했다. 44단계는 일별·주별·Lot별 수율과 다섯 전기 특성 추이, 45단계는 중복 불량 기여도와 공정 후보, 46단계는 계보를 추적한 Wafer별 Inline·M23 통합표를 제공한다. 47단계는 장비별 결과와 정비 전후를 비교한다. 48단계는 실행 Recipe 또는 기준 Lot 대비 수율 변화와 Wafer 단위 순열 검정을 제공한다.

[49~53단계 시뮬레이터 현실성 향상](REALISM.md)은 **운영 관리**에서 Run별로 선택해 사용한다. 49단계는 동일 종류 장비 간 고유 편차, 50단계는 누적 장수에 따른 Drift와 정비 후 회복, 51단계는 MTBF·MTTR 기반 고장과 자동 수리·재자격, 52단계는 Particle·온도·계측 이상을 추가했다. 53단계는 **MES**에서 일반 Inline 재측정과 QA 승인, Q-Time 초과 후 잔존 두께 검토 및 재세정을 지원한다.

[수율 개선 실험과 실행 검증](IMPROVEMENT.md)을 **데이터 → 수율·특성 분석**에 통합했다. 불량 항목별 공정 후보와 목표 수율을 정하고 최대 8개 조합을 모의 계산한다. 신규·기존 Lot의 Wafer별 배정을 ECO 초안으로 옮길 수 있다. 실행 검증은 M23 공개 결과를 발행 당시 조건과 대조하고, 장비별 편차와 이상·중단·재세정 이력을 함께 표시한다.

2026-12-27에 새 Run의 기본 물성식을 `F08-UID@2`로 변경했다. M16과 M17의 손상, M21의 회복이 SS와 Ig에 함께 반영된다. 이전 Run에는 생성 당시 물성식을 적용한다. [8개 조합의 측정 결과](IMPROVEMENT.md#예제-결과-해석)를 참고한다.
