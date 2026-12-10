# BVEParser — GUI/CUI 통합 수정본

원본: BVEParser-exporter_module.zip (208e6302cb4aabea6f949cf2d597bd0a0e81637d).
원본 전체 파일을 유지하고 아래 수정사항을 적용했습니다.

## 실행 (Windows PowerShell)

프로젝트 루트에서 실행합니다. 기존 Python 가상환경을 사용해도 됩니다.

```powershell
python -m pip install -r requirements.txt
python main_GUI.py
python main_cui.py
python main_cui.py "D:\BVE\Railway\Route\Test.csv" -o "D:\BVE\Export"
python main_cui.py "D:\BVE\Railway\Route\Test.csv" --load-only
```

GUI는 파일 열기 → 파싱 → 저장 폴더 선택 → 추출 → 완료 순서입니다.
CUI는 Tkinter 설치 없이 파싱/추출 가능합니다. GUI는 Tkinter가 필요합니다.
GUI와 CUI 모두 BVEExporter(output_dir=...) 및 extract_and_save(data, current_route)를 호출합니다.
GUI 작업 도중 종료/중복 실행은 안전을 위해 차단합니다. 저장 취소는 파일을 생성하지 않습니다.
CUI 종료 코드: 0 성공, 1 오류, 2 취소/인수 오류, 130 Ctrl+C/EOF.

## 변경 파일
- RouteLoader.py: 공용 로딩/추출/종료, 실제 exporter 호출 규격, 진행률 스레드 정리, Railway 경로 탐색, 파서 오류 전달.
- LoadingR.py: Queue/after 기반 Tk 메인 스레드 처리, 저장 취소/실패/반복 실행.
- Program.py: 중복 실행 및 작업 중 종료 방지.
- main_cui.py: 추출, 명령행 인수, 파싱 전용 모드, 종료 코드.
- main_GUI.py: 기존 GUI 진입점 유지.
- Plugins/RouteCsvRw/Plugin.py: finally에서 IsLoading 해제, 예외 기록, 취소 시 실패 반환.
- Plugins/RouteCsvRw/ApplyRouteData.py: 진행률 마지막 단계 범위 수정 (66.67~100%). 기하 연산 변경 없음.
- Plugins/RouteCsvRw/Preprocess.py: RW 주석/등호 스캔에서 C#식 반복 인덱스 변경을 Python break로 수정.
- expor_module/dxf_exporter.py: Tkinter를 기존 별도 변환기 GUI 메서드 내부에서만 지연 import.
- loggermodule.py: OS별 임시 경로, 프로세스별 로그 파일, UTF-8, 실패 시 콘솔 로그. Windows 기본 C:\temp\OpenBveforPythonLog-<PID>.csv; BVE_LOG_DIR로 변경 가능.
- requirements.txt, tests/, 검증 로그, 이 설명서 추가.

## 검증
테스트는 각각 별도 Python 프로세스에서 실행합니다. 모의 테스트가 sys.modules를 대체하므로 통합 테스트와 동일 프로세스에서 실행하지 마세요.

```powershell
python tests/test_adapters.py
python tests/test_integration.py
python -m compileall -q .
```

Linux에서 GUI 통합 검증: `xvfb-run -a python tests/test_integration.py`.
검증 환경: Linux, 실제 Tk 위젯 및 이벤트 루프(Xvfb), 실제 파서/익스포터. 파일 및 폴더 대화상자와 메시지박스 응답은 자동으로 대체했습니다.
모의 테스트 8/8, 실제 통합 테스트 5/5 통과. CSV 시험 노선(직선, 곡선 R500, 구배 10‰), RW 시험 노선, Tkinter import 차단 CUI, GUI 반복 실행/취소/실패, 파서 예외/인터럽트 처리 검증.
GUI와 CUI의 12개 출력 중 11개는 바이트 동일, DXF는 모델 공간의 폴리라인 및 측점 텍스트 좌표 일치(메타데이터 비교 제외).
실제 Windows 파일 대화상자, 대규모 상용/실제 노선, 외부 오브젝트, 다양한 인코딩, 복잡한 RW 및 선형/구조물 기하 정확도는 미검증입니다.
파서 내부 Plugin 클래스 전역 상태 때문에 동일 프로세스의 동시 파싱은 지원 범위 밖입니다. GUI/CUI 각각 실행 및 순차 작업만 검증했습니다.
기존 별도 BveDxfConverter 클래스에는 미정의 BVEDataLoader 및 구형 create_dxf 호출이 남아 있습니다. main_GUI/main_cui 경로에는 사용되지 않으며 별도 변환기 복구는 이번 작업 범위에 포함하지 않았습니다.
