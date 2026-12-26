# Virtual Fab 화면별 구현 범위

[프로젝트 안내](../README.md) · [시험 결과와 예제](../results/README.md)

[개발 명세](../Virtual_Fab_Spec_v1.0.md)의 UI01~UI26을 상단 제어와 기본 업무 메뉴 7개에서 찾는 방법이다. ENGR은 [내 업무와 실험 이력 안내](ENGINEER.md)의 **내 업무** 메뉴도 사용할 수 있다. 화면명은 ZIP의 screens 계약표를 따랐다. 괄호 안은 [화면 코드](../virfab/index.html)의 대표 요소 ID다. 각 행은 구현된 사용 경로와 현재 경계를 설명한다. 판정 근거는 [인수시험 보고서](../results/tests/acceptance.csv), [브라우저 시나리오](../tests/browser.py), [설계 회귀 시험](../tests/test_design.py), [공정·편성 회귀 시험](../tests/test_planning.py), [가동률·계측·분기 시험](../tests/test_monitoring.py), [Lot별 실험 시험](../tests/test_lot_trials.py)에서 따로 확인한다.

| 번호 | 화면 | 위치와 확인 방법 | 적용 범위와 남은 작업 |
|---|---|---|---|
| UI01 | 운전 선택 | 상단 운전 생성과 선택 (`runForm`) | 발행 개정, seed와 Lot 배정 정책을 선택한다. 운영 관리의 운전 복구 지점과 분기에서 정지한 Run의 시점을 저장하고 독립 분기 또는 종료할 수 있다. |
| UI02 | Fab 현황 | 현황의 장비 및 생산 지표 (`floor`) | [생산 추이·병목 분석](FAB.md)에서 일별 생산량, CT, 장비별 대기 Lot과 Stocker를 조회한다. 장비 상태, Port, 대기 원인과 교착을 확인한다. 장비별 가동률과 점유율을 기간별로 조회하고 장비 ID를 눌러 Unit 상세로 이동한다. |
| UI03 | 시계 제어 | 상단 시계와 재생 (`controls`) | 한 시점 진행, 정지와 배속을 지원한다. 운영 관리에서 목표 시각까지 진행할 수 있다. |
| UI04 | Lot 목록 | 현황의 Lot 진행 현황 (`queue`) | 보류와 실험 대기를 우선해 최대 6건을 표시한다. [Lot 실험](WORKSPACE.md)에서 전체 목록을 검색하고 **내 업무**에서 담당 실험을 찾는다. [배정·납기 관리](DISPATCH.md)에서 준비 순위, HOT, 납기, Q 여유, 보류와 점유 Lot을 확인한다. OP가 우선순위와 납기를 변경하고 이력을 조회한다. |
| UI05 | Lot 상세 | MES 대상 Lot과 작업표 (`jobs`) | 이 Lot의 실험 신청·조회에서 ECO로 이동한다. 신청별 진행 상황과 작업별 회차, 실제 대상 UID, Recipe 및 EPS를 확인한다. **Lot 실험**의 공정 경로(`journeyCard`)에서 현재 위치, 다음 실험 공정, 병목 후보와 예상 완료를 확인한다. 시작과 종료는 시뮬레이션 엔진이 처리한다. |
| UI06 | Wafer 이력 | MES 계보 (`waferList`) | 원본, 현재 소속, Slot과 위치를 추적한다. **Wafer 이력**(`waferHistory`)에서 공정, Chamber, Recipe, 실험 변경, 보류·재작업과 공개 관측을 검색하고 CSV로 받는다. |
| UI07 | 장비 상세 | 운영 관리 장비 선택 (`tool`) | [장비별 편차·Drift·확률 고장과 공정 이상](REALISM.md), 고장·정비와 자격 이력, PVD 내부 동작을 확인한다. Unit별 가동률과 내부 동작에서 실제 작업 구간과 중단 이력을 확인한다. MET·FGA·PSV·Track 등은 시간 모델로 단계를 재구성한다. |
| UI08 | 물류 | 운영 관리 반송 지도 (`railMap`) | OHT, 현재 구간과 Stocker를 확인한다. 수동 보관과 취소는 MES에서 처리한다. |
| UI09 | 입고와 모듈 시작 | MES 입고 경로 (`routeTable`) | 필요 장비와 구간, 선행 물성을 확인한다. [자동 투입 관리](INTAKE.md)에서 정기 투입과 기존 Lot 예약, 재공 상한, EPS 대기와 이력을 확인한다. 외부 Snapshot 파일은 받지 않는다. |
| UI10 | 재편 | MES 재편과 스캔 (`sortPanel`) | 기본 FULL의 지정 지점에서 분할·병합한다. 발행된 실험의 진행 중 재편은 미지원이다. |
| UI11 | 보류 및 처분 | MES 보류와 폐기 검토 (`lotDetail`, `scrapPanel`) | 원인별 해제, M07 재작업과 지정 지점 폐기를 지원한다. [QA 승인 후 재세정과 일반 Inline 재측정](REALISM.md)을 지원한다. |
| UI12 | 실험 현황 | Lot 실험과 ECO (`lotBoard`, `trialPanel`, `expDetail`) | 기존 또는 신규 Lot에 신청한다. **내 업무**에서 개인 초안, 승인·발행 대기와 공개 관측을 조회한다. 한 Lot의 여러 신청과 승인 상태 및 Wafer별 통합 조건표를 확인한다. 데이터 메뉴에서 발행한 실험별로 계측 계획과 수신 건수를 대조한다. |
| UI13 | Plan Editor | ECO 공통 Plan과 발행 후 개정 (`design`, `revisionEditor`) | 운영 관리에서 공정 구간을 발행하고 ECO에서 계측 순서·반복, 선택 방문 생략, 지정 세정 추가와 QA 보류를 편집한다. 물성 변환 순서와 필수 검사는 고정한다. |
| UI14 | Split 및 계측 계획 | ECO 대상 Lot과 조건 (`targets`) | 신청 전 전체 Wafer 검토, 템플릿과 같은 Slot 기준의 여러 Lot 신청을 지원한다. Lot별 신청은 `trialStep`에서 공정을 선택하고 `trialRecipe`에서 변경 전후 값과 단위, 물성·시간·계측 영향을 확인한다. Slot 범위와 개별 UID로 [Step별 조건](../results/examples/conditions.csv)을 지정한다. [Wafer 조건표](WORKSPACE.md)에서 여러 공정의 조건을 편집하고 다른 UID로 복사한다. [DOE](OPTIMIZATION.md)에서 반복·무작위 배정을 미리 보고 신청 초안에 반영한다. 공통 Plan의 Wafer 편성은 원본을 2~3그룹으로 나눠 UID별로 배정한다. 그룹마다 Recipe, 허용 장비, Lot과 FOUP을 지정한다. 예비 그룹은 발행에서 제외한다. 발행 당시의 대상과 미도착·제외·재측정 대기는 데이터의 EPS 계측 계획에서 확인한다. |
| UI15 | WIP 배정 | ECO 신청 시 자동 예약·배정 (`approval`) | Lot별 신청은 선택한 UID와 공정만 예약한다. 공통 Plan의 Split은 원본 전체를 예약하고 발행 시 Slot을 대조해 분할한다. 대기 순위 예측은 미지원이다. |
| UI16 | 검토와 승인 | ECO 검토와 공동 발행 (`sharing`, `approval`) | ENGR 권한, 참여자 승인과 충돌을 확인한다. 모든 변경의 납기 영향 예측은 미지원이다. |
| UI17 | EPS 상세 | ECO 작업별 권리와 변경 검토 (`jobRights`) | Lot별 신청은 진행 중인 Lot의 미착수 공정에 추가할 수 있다. 발행 후에는 Lot별 신청의 `trialEdit`에서 UID 추가, 조건 변경, 철회와 승인 이력을 확인한다. 공통 Plan의 작업 권리는 `jobRights`에서 편집한다. 시작한 작업의 적용본은 고정한다. |
| UI18 | 데이터 탐색 | 데이터 공개 시각과 실험·Lot·UID (`sample`) | 조회 조건은 교집합으로 적용한다. 세부 필터 중 장비·Step·Recipe·EPS는 API로도 조회한다. [Inline 계측](INLINE.md)에서 복수 Lot, 선행 공정과 계측 장비를 지정하고 위치별 기록을 확인한다. |
| UI19 | 관측 상세 | 데이터 원시 행 및 실행 근거 (`trace`, `reading`) | M23 상세 복귀와 P2 정정·재측정을 지원한다. 일반 계측의 정정은 미지원이다. |
| UI20 | Map | 데이터 Wafer Map과 P2 위치 (`map`, `p2Map`) | Die 좌표와 측정 위치를 선택한다. Inline 계측의 Wafer Map에서 공통 위치의 차이와 Lot별 전체 지도를 확인한다. Particle Map의 동적 공정 연동은 미지원이다. |
| UI21 | 통계와 Split 비교 | 데이터 P2 비교와 M23 수율 (`p2Stats`, `yieldPanel`, `yiPanel`) | [개선 실험과 실행 검증](IMPROVEMENT.md)에서 모의 조합과 배정표를 검토하고 ECO 초안 및 M23 실적으로 연결한다. [수율·특성 분석](INSIGHTS.md)에서 추이·손실·계측 출처·장비·정비 주기 및 실험 효과를 비교한다. Inline 계측에서 방문별 평균, I-MR 관리도, 공정 능력과 장비별 분포를 비교한다. 실험군과 실제 Recipe별 수율, 판정 사유와 JSON 내보내기를 제공한다. [공정 조건별 비교](RESEARCH.md)에서 REF/EXP와 차이 지도, 상자 그림, 공정 계측 상관, Excel·CSV를 확인한다. M23의 전기 지표 5종에서 두 지표를 골라 추세, 분포와 산점도를 본다. ENGR·QA는 버전별로 분석을 저장한다. [운전·Lot 통합 비교](OPTIMIZATION.md)에서 동일 UID 대조, I-MR, 공정 능력, 불량 위치와 수율 후보를 확인한다. |
| UI22 | 전기 특성 | 데이터 Die별 전류 곡선 (`curve`) | 전기적 특성, Bin, 실패 사유를 확인한다. 추출 구간 직접 편집과 재접촉은 미지원이다. |
| UI23 | 출고와 인수 | MES 인계 문서 (`shipping`) | 자동 인수와 수동 스캔, 불일치 격리 및 재대조를 지원한다. 외부 스캐너 연동은 미지원이다. |
| UI24 | 기준 정보 | 운영 관리 Fab 기준 정보 개정 (`masterEditor`) | 장비·Stocker·선로·구간과 Recipe를 검증하고 발행한다. 효력은 새 Run 생성 시점부터다. |
| UI25 | 계정과 복구 | [로컬 CLI](../main.py) | 계정과 별도 DB 파일 백업·복원은 CLI를 사용한다. ADMIN은 운영 관리의 복구 지점에서 저장한 시점을 조회하고 분기한다. |
| UI26 | 사건과 감사 | 운영 관리 사건·감사 (`events`, `audit`) | 사건 순서와 명령 기록을 확인한다. 저장한 복구 지점에서는 당시 Lot·장비 상태를 조회한다. 임의 과거 시점의 전체 화면 동기화는 미지원이다. |

## 다음 개발에서 우선 확인할 작업

1. UI13~UI17에서 공통 Plan과 Lot별 신청의 동일 Lot 공동 발행 및 물리 재편을 검토한다. 현재는 다른 Lot에서 발행한 공통 Plan의 변경 Recipe를 새 신청에 복사한다.
2. UI07에서 PVD 이외의 장비에 대해 각 단계별 독립 고장과 자격 복구를 확장한다.
3. UI18~UI22에서 외부 관측의 좌표 대조와 결측 처리를 확장한다.
4. UI01·UI25·UI26에서 복구 지점 간 변경 내용 비교와 관리 기능을 보완한다. AT-055의 수치 기준은 명세와 참조 데이터를 함께 검토한다.
