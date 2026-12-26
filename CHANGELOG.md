 # 📘 CHANGELOG

> 이 문서는 OPENBVE 파서의 **버전별 변경 이력**을 기록합니다.  
> 본 프로젝트는 OpenBVE의 C# 기반 파서 엔진을 Python으로 포팅한 비공식 프로젝트입니다.


## - 2026-12-26 — 결합할 때 역의 문과 시각 고치기
- 결합 창의 `역` 탭과 결합 파일의 `역` 줄에서 열리는 문, 도착과 출발 시각, 정차 시간을 바꿀 수 있음. 종착이나 방향 전환 표시는 시각을 바꿔도 남음.
- `역` 탭 목록에 문과 시각을 보여 주고, 앞 역보다 이른 시각은 빨갛게 표시함.

## - 2026-12-22 — 루트 결합 창 (OpenBVE 주행 확인)
- GUI 에서 루트를 고르면 만나는 곳을 자동으로 찾아 지도에 보여 주고, 고른 접속점과 선로로 결합함(`JoinWindow.py`, `JoinMap.py`). 결합 파일을 열고 저장할 수 있음.
- 접속점 찾기(`network/joint_finder.py`)는 선로 간격과 방위각을 비교하므로 좌표가 다르거나 방향이 반대인 루트에도 통함. 창의 내용은 화면과 분리되어 있음(`network/join_project.py`).
- 이름이 같은 역 둘레는 선로 간격이 수십 cm 달라도 찾음. 이미 지나온 쪽의 후보는 자동으로 고르지 않음. 선택한 노선만 뒤집을 수 있음.
- 기존의 결합 파일 버튼은 `결합 파일로 바로 결합` 으로 이름을 바꿈.

## - 2026-12-22 — 결합 파일에서 역방향과 역 수정 (OpenBVE 주행 확인)
- 결합 파일의 다섯째 칸에 `역방향` 을 적으면 그 루트를 거꾸로 달리는 구간으로 잇는다(`network/backward_route.py`). 역방향 루트를 먼저 만들고 바뀐 측점을 찾을 필요가 없음.
- 역방향 구간은 떠나는 쪽 접속점부터 블록을 놓아 그쪽 접속점이 어긋나지 않음.
- `역;이름;새 이름;정차 측점;정차` 줄로 역 이름, 정차 위치, 정차/통과를 고침.
- 뒤 루트에서 잘린 역의 정차 위치가 앞 루트의 마지막 역에 붙던 문제 수정.

## - 2026-12-22 — 루트 결합 (OpenBVE 주행 확인)
- 여러 루트를 접속점에서 이어 `route_joined.csv` 를 만듦. `--join`(CUI) 또는 `루트 결합` 버튼(GUI). 형식은 README 참고.
- 각 루트를 접속 레일이 0번이 되도록 다시 적은 뒤 잇는다(`network/route_join.py`). 측점 오프셋, 좌표, 방향을 손으로 맞출 필요가 없음.
- 번호가 겹치는 오브젝트 정의를 새 번호로 바꾸고, 접속점에 걸친 같은 역을 하나로 합침. 앞 루트의 속도 제한과 안개 등이 뒤 루트로 이어지지 않게 함.

## - 2026-12-22 — 정방향 0번 레일 변경 (OpenBVE 주행 확인)
- 정방향 열차가 달릴 선로를 `--path`(CUI) 또는 입력칸(GUI)으로 지정하면 그 선로가 0번 레일인 `route_rerouted.csv` 를 만듦. 결과에는 `.Switch` 가 없음.
- 레일과 구조물은 역방향과 같은 과정(`network/reroute.py`)으로 다시 적고, 나머지 명령은 원문 그대로 두고 측점만 맞춤(`network/forward_route.py`).
- 달리는 레일의 `.RailLimit` 을 `.Limit` 으로 바꿈.
- CSV 루트만 지원하며 `Options.UnitOfLength` 를 쓰는 루트는 지원하지 않음.

## - 2026-12-22 — 역방향 0번 레일 변경 (OpenBVE 주행 확인)
- 역방향 열차가 달릴 선로를 `--reverse-path`(CUI) 또는 입력칸(GUI)으로 지정. 레일 연결을 좌표로 찾아 건넘선을 지나는 경로를 자동으로 만든다. 사용법은 README 참고.
- 구조 변경: 정방향 데이터 → 레일 연결망·경로(`network/rail_network.py`) → 새 0번 레일 선형(`network/geometry.py`) → 재배치(`network/reroute.py`) → 뒤집어 저장(`reverseclass`). 0번 레일을 그대로 쓰는 역방향도 같은 과정을 거친다.
- **역방향 결과가 바뀌는 수정**: 곡선이나 꺾인 옆 레일에 붙은 자유 오브젝트가 월드 좌표에서 어긋나던 문제. 간격을 그대로 옮기지 않고 월드 좌표에서 다시 계산한다.
- RouteViewer 확인 후 수정: 0번 레일의 오브젝트를 원본처럼 블록의 현 방향 기준으로 배치, 역방향 시점의 첫 블록에서 옆 레일이 빠지던 문제, 레일이 없는 구간의 오브젝트·벽·둑·전주가 나타나거나 경고를 내던 문제.
- 레일 변경 시 분기선 끝이 만나던 선로에서 떨어지던 문제 수정.
- 터널, 복선 노반처럼 한쪽에 단면 전체를 매단 `.Wall`/`.Dike` 가 옆으로 밀리거나 사라지던 문제 수정. 좌우 오브젝트가 이름에서 L/R 만 다른 쌍이 아니면 같은 자리의 `.FreeObj` 로 적음.
- 역방향 루트에 `Options.ObjectVisibility 1` 을 적음.
- 전주가 옆으로 밀리거나 앞뒤가 바뀌던 문제 수정. 역방향 루트는 `.Pole` 을 쓰지 않고 모든 전주를 같은 자리의 `.FreeObj` 로 적으며, 같은 파일이 이미 정의되어 있으면 그 번호를 씀.
- 레일 오브젝트로 깐 터널과 교량 단면이 옆으로 밀리던 문제 수정. 180도 돌리면 모양이 달라지는 레일 오브젝트는 같은 자리의 `.FreeObj` 로 적고, 좌우가 같은 궤도는 레일로 둠.
- 높이가 바뀌는 레일에 놓인 비탈면 등이 기울어져 선로를 침범하던 문제 수정. 옮긴 자유 오브젝트의 Yaw, Pitch, Roll 을 정방향과 같은 자세가 되도록 계산함.
- 주행 선로 파일에서 `측점;레일` 형식을 받음. 읽지 못한 줄과 레일이 없는 지점을 모두 알려 줌. 직접 지정한 전환은 1m 까지 떨어져 있어도 잇고, 노선 끝에서 300m 이내로 모자란 레일은 곧게 이어 달림.
- `.Crack` 을 역방향으로 옮김. `.Switch`/`.SwitchT` 를 읽어 경로로 쓸 수 있음(역방향 CSV 에는 적지 않음).

## - 2026-12-21 — 브랜치 통합, 원본 파서와의 차이 수정 (Windows·실제 루트 확인 필요)
- `exporter_module`, `reverse-mode` 브랜치를 통합. 나머지 브랜치는 이미 main에 포함되어 있었음.
- 역방향 루트: `--reverse`(CUI) 또는 체크박스(GUI)로 저장 폴더에 `route_reversed.csv` 출력. 미리보기: `--preview`.
- 역방향에서 변환하지 않는 항목: 신호, 구간(Section), 트랜스폰더, 행선 변경, Brightness, 역 시각표·통과 경보·음향.
- **좌표가 바뀔 수 있는 수정**: `.Turn` 반영, `Options.UnitOfLength`/`BlockLength` 단위 적용, 측선 캔트 단위(mm→m), 다선 전주의 좌우 부호.
- 파서: `Options.CantBehavior`, `.Sta` 인수 위치, `HH.MMSS` 시각, RW의 [Railway] 외 구역 유지, `명령 (인수)` 형식에서 인수 끝 두 글자가 잘리던 문제, RW에서 `EnableBveTsHacks` 사용 시 중단되던 문제.
- `$Include` 경로는 원본과 같이 항상 메인 루트 파일 폴더를 기준으로 찾고, 파일이 없으면 건너뛰고 목록을 경고로 표시.
- 실제 루트 31개로 확인. 대형 루트 로딩·추출 시간이 약 절반으로 감소.
- 미구현: `$Chr`/`$Rnd`/`$Sub`/`$If`, Cycle·Train 네임스페이스.

## - 2026-12-10 — R6-C large-route optimization (Windows validation pending)
- R6-B user validation complete; frozen baseline.
- Bulk DXF vertices, conservative independent state copies, unnecessary transformation elimination, and global route-reference cleanup.
- 72/72 regression tests; 84/84 standard + 28/28 large-route outputs matched. 500km synthetic detailed export: 21.739s → 13.465s. See EXPORTER_REFACTOR_R6_C.md and raw benchmark logs for limitations.

## - 2026-12-10 — Exporter refactor R4 (Windows validation pending)
- R3 user confirmed normal operation; baseline frozen.
- Independent TXT/CSV/JSON/DXF/LandXML snapshot writers with common interface and optional Python API format selection.
- Preserve default output ordering, legacy methods, parser and geometry engines; defer DXF dependency import.
- 39 automated tests passed (32 existing + 7 new); 72/72 R3 output comparisons matched (66 byte-identical, 6 DXF geometry comparisons).
- Windows real-route validation and DXF modernization remain pending.

## - 2026-12-10 — Exporter refactor R3 (Windows validation pending)
- R2 user confirmed normal operation; baseline frozen.
- Correct rail-relative object insertion positions, add shared StructureExtractor and JSON categories for rail-aligned FreeObj, Dike, Pole, Form/Roof edges.
- Register missing structure definitions and preserve Wall/Dike/Pole block state without aliasing.
- 32 automated tests passed in isolated processes; 47 unchanged R2 outputs + 1 verified intentional JSON expansion.
- GroundFreeObj coordinates, center mesh deformation, rotation/mirroring metadata and Windows real-route validation remain open.

## - 2026-12-10 — Exporter refactor R2 (Windows validation pending)
- R1 user confirmed normal operation; frozen baseline for R2.
- New RouteDataExtractor and RouteExportData snapshot: single track/block traversal, shared main-track coordinates, typed legacy records.
- Separate legacy TXT serialization; retain original BVEExporter API and all 12 output formats.
- 23/23 automated tests passed (including Linux/Xvfb GUI); 48/48 R1 output comparisons matched.
- Wall geometry, actual large route performance and Windows R2 validation remain open.

## - 2026-12-10 — Exporter refactor R1 (Windows validation pending)
- Centralized BVE coordinate conversion, horizontal direction and rail basis creation; preserved output order and data schemas.
- Replaced repeated station scans with first-match dictionary indexing and removed read-only deep copy.
- Unified LandXML point writing; removed repeated DXF profile bounds computation.
- 8 adapter + 5 integration + 5 helper tests passed; 48/48 output comparisons across four real parser fixtures.
- Existing wall geometry type mismatch and inactive legacy DXF converter are out of scope.

## - 2026-12-10 — GUI/CUI integration fix (Windows validation pending)
- Shared route loader and exporter contract; Tk-safe GUI; CLI export and load-only modes.
- Corrected progress lifecycle, RW comment scan, and headless DXF import.
- 8 adapter tests and 5 real integration tests passed on Linux/Xvfb.

##  - 2025-09-21
-   인터페이스 분리(GUI,CUI)
- OPENBVE 패키지를 독립 
###

---

##  - 2025-05-09
-   프로그램 완성
###

---


##  - 2025-04-23
- `✨ Added`: 새로운 기능 추가
- 
  parse_riute_for_data 완성
  apply_route_data 구현중
###

---

---

##  - 2025-04-16
- `✨ Added`: 새로운 기능 추가
  PreprocessSortByTrackPosition 구현중
  Preprocessoptions 구현중
###

---




## 📌 참고사항
- 원본 프로젝트: [OpenBVE by leezer3](https://github.com/leezer3/OpenBVE)
- 모든 원저작권은 leezer3에게 있으며, 본 포팅은 학습 및 비상업적 목적으로 공개됩니다.

---

## 형식 안내
- `✨ Added`: 새로운 기능 추가
- `🔧 Changed`: 기능 개선 또는 수정
- `🐞 Fixed`: 버그 수정
- `🧹 Removed`: 삭제된 기능
- `📦 Structure`: 내부 구조 리팩토링/변경


## R5 — DXF modernization
- Optional alignment_detail.dxf and profile.dxf; default 12 outputs preserved.
- Added detail options, GUI checkbox, CLI flag, and R5 regression tests.
- 46 tests passed; 72/72 R4 comparisons matched. See EXPORTER_REFACTOR_R5.md.

## R6-A — R6-1 / R6-2
- Fixed stale rail-object cache across extractions; horizontal LandXML lengths, bearings and arc geometry corrected. UTC header metadata added.
- 54 tests passed; 78 unchanged outputs and 6 validated intentional XML changes across six R5 comparisons. See EXPORTER_REFACTOR_R6_A.md. R6 final release remains pending.

## 2026-12-10 — Exporter refactor R6-B (user validation pending)
- R6-A user validation completed; approved baseline preserved.
- Shared BOM/legacy codec detection, strict root/include decoding, nested include paths, GUI/CUI codec override, RW Station defaults, UTF-16 object detection.
- 54 prior + 11 new tests passed across separate runs; 84/84 R6-A output comparisons matched.
- Ambiguous legacy encodings, Windows real-route and large-route performance testing remain open.

## R6-C-FIX1
- Resolve mixed BVE path separators and uniquely matched filesystem case for Includes and object registrations; reject missing/cyclic Include chains.
- Instantiate independent Fog records; fix initial Fog color and RGB validation.
- 80 automated tests and 84 baseline output comparisons passed. Real 441.7km command parse passed; ApplyRouteData killed before completion (memory limit suspected/observed OOM event). 121 object registration misses remain for FIX2.
