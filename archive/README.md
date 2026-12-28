# 정리 전 파일 보관소

프로젝트를 정리하거나 문서를 개정할 때 보관한 자료입니다. 실행이나 빌드에 이 폴더가 필요하지 않습니다. 기존 자료를 확인하거나 복원할 때 사용하세요.

| 보관 위치 | 이전 위치와 용도 |
|---|---|
| [2026-12-28 본문 통합 전 명세서](specs/2026-12-28/Virtual_Fab_Spec_v1.0.md) | 공통 RMS와 공정 제어 모델의 변경 사항을 문서 앞쪽에 정리한 판입니다. [최신 명세서](../Virtual_Fab_Spec_v1.0.md)에서는 관련 장과 부록에 세부 동작과 실험 예제를 통합했습니다. |
| [2026-12-20 최초 명세서](specs/2026-12-20/Virtual_Fab_Spec_v1.0.md) | 2026-12-26 개정 전의 루트 MD 원문입니다. 재구현에는 [최신 명세서](../Virtual_Fab_Spec_v1.0.md)와 [원본 ZIP](../Virtual_Fab_Spec_v1.0.zip)을 함께 사용하세요. |
| [github.md](github.md) | 루트의 초기 Git 저장소 설정 메모입니다. 자동으로 실행하지 않습니다. |
| `releases/` | 이전 `dist/`의 빌드별 ZIP 13개와 각 파일의 SHA-256입니다. 필요한 버전만 별도 디렉터리에 풀어 사용하세요. |
| `previous/README-before-cleanup.txt` | 문서 재구성 전 전체 README 원문입니다. |
| `previous/acceptance-5911c94a6bd1d270.csv` | 변경 전 빌드의 인수 시험 결과입니다. |
| `cache/` | 이전 Python 및 Ruff 캐시입니다. 프로젝트 상대 경로를 유지했습니다. 실행하면 필요한 캐시가 다시 생성됩니다. |

`specs/`의 명세서 원본은 Git에서 이력을 관리합니다. `releases/`, `previous/`, `cache/`는 로컬에만 보관하며 Git과 새 배포 ZIP에서 제외합니다. 운전 이력은 [백업과 복원 안내](../docs/ADMIN.md)를 따르세요.
