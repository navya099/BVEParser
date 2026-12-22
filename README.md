# 🚉 BVEParser

C#로 작성된 오픈BVE(OpenBVE) 루트 파서 엔진을 **Python으로 포팅한 프로젝트**입니다.  
BVE는 일본에서 개발된 열차 시뮬레이터이며, 다양한 사용자 정의 경로(CSV, RW 등)를 지원합니다.

---

## 🎯 프로젝트 개요

- **원본 프로젝트**: [OpenBVE by leezer3](https://github.com/leezer3/OpenBVE)
- **포팅 목적**: 
  - Python 환경에서 BVE 루트 데이터를 분석하거나 자동화된 도구를 개발하고자 함
  - 교육, 시각화, AI 활용 등을 위한 백엔드 구축 기반 제공

---

## 📦 주요 기능

- BVE CSV / RW 파일 파싱
- 표현식(Expression) 분리 및 정렬
- 단위 변환 및 트랙 위치 추적 처리
- 구조화된 객체지향 코드 구성
- 선형·구조물·역 정보 추출 (TXT, CSV, JSON, DXF, LandXML)
- 역방향 루트 생성

## ▶️ 실행

```bash
pip install -r requirements.txt
python main_GUI.py
python main_cui.py route.csv -o 저장폴더              # 추출
python main_cui.py route.csv -o 저장폴더 --reverse    # route_reversed.csv 추가 출력
python main_cui.py route.csv -o 저장폴더 --preview    # 구조물 없이 선형만
```

### 정방향 열차가 달릴 선로 고르기

`--path` 로 선로를 지정하면 그 선로가 0번 레일이 된 정방향 루트 `route_rerouted.csv` 를 저장 폴더에 만듭니다. `.Switch` 를 쓰지 않으므로 분기기 명령 없이 주행할 수 있습니다. 경로를 적는 방법은 아래 `--reverse-path` 와 같습니다.

```
python main_cui.py route.csv -o 저장폴더 --path route      # 루트에 있는 .Switch 경로 그대로
python main_cui.py route.csv -o 저장폴더 --path 경로.txt   # 한 줄에 "측점,레일" 또는 "측점;레일"
```

- 만든 파일을 원본 루트와 같은 폴더에 두고 실행하세요.
- 역, 정차 위치, 안내방송, 신호 등은 원본 명령을 그대로 옮기고 측점만 새 선로의 길이에 맞춥니다.
- 달리는 레일에 `.RailLimit` 이 있으면 `.Limit` 으로 바꾸고, 없으면 원래 0번 레일의 `.Limit` 을 씁니다.
- `.RailBuffer`, `.PatternObj` 처럼 레일 번호에 딸린 일부 명령은 옮기지 않고 경고로 알립니다.

### 역방향 열차가 달릴 선로 고르기

`--reverse-path` 로 역방향 루트의 0번 레일이 될 선로를 정합니다. 측점과 레일 번호는 모두 **정방향 루트 기준**입니다.

```
python main_cui.py route.csv -o 저장폴더 --reverse-path 0:1             # 1번 레일(예: 상선)로 주행
python main_cui.py route.csv -o 저장폴더 --reverse-path "10000:1,43300:2"  # 10000 에서 1번, 43300 에서 2번 레일
python main_cui.py route.csv -o 저장폴더 --reverse-path 경로.txt          # 한 줄에 "측점,레일"(또는 "측점;레일") 이나 "측점,.switch 0;2;..."
python main_cui.py route.csv -o 저장폴더 --reverse-path route            # 루트에 있는 .Switch 를 그대로 사용
```

- 지정한 지점 사이의 분기기(건넘선)는 레일 좌표가 만나는 곳에서 자동으로 찾습니다. 이어지지 않으면 끊긴 측점을 알려 줍니다.
- 새 0번 레일은 `.Curve`/`.Pitch` 로 다시 만들고, 다른 레일과 오브젝트는 제자리에 있도록 새 0번 레일 기준으로 옮깁니다.
- 원래 0번 레일은 그 구간에서 비는 번호(달리는 레일의 번호)를 씁니다.
- 블록이 25m 단위라 레일의 시작·끝과 분기 위치는 최대 반 블록, 분기부의 0번 레일은 좌우로 최대 20cm 정도 달라질 수 있습니다.
- 속도 제한은 정방향 0번 레일의 값입니다. 분기기와 대피선의 제한은 직접 추가하세요.

테스트는 파일별로 실행합니다: `python tests/test_reverse.py`

---

## 📁 디렉토리 구조 예시

+OPENBVE
+BVEPARSER

---

## ⚠️ 라이선스 및 저작권

- 이 프로젝트는 [leezer3](https://github.com/leezer3)님의 OpenBVE 프로젝트의 일부를 **Python으로 포팅한 비공식 프로젝트**입니다.
- **모든 원본 코드에 대한 저작권은 leezer3에게 있으며**, 본 포팅 프로젝트는 학습 및 비상업적 목적에 한해 공개되어 있습니다.
- 상업적 사용, 수정 및 재배포는 반드시 원저작자의 라이선스를 따르세요.

---

## 🙏 Special Thanks

- 오픈 소스 생태계에 기여해주신 **leezer3**님께 감사드립니다.
- 오픈BVE 프로젝트의 놀라운 구조와 확장성에 감탄하며 작업 중입니다.

---

## 📌 향후 계획

- 오브젝트 파서 구현

---

## 🛠 개발 환경

- Python 3.10 이상 권장
- Windows / Linux 호환
- `pydxf`, `pytest` 등 연동 가능

---

## 💬 문의 및 피드백

> 질문, 제안, 피드백은 언제든지 환영합니다.  
> 이슈 또는 PR을 자유롭게 남겨주세요!

---


---

## 🔖 참고

- [OpenBVE 공식 깃허브](https://github.com/leezer3/OpenBVE)
- [BVE Format 설명 (Wiki)](https://wiki.bve-routes.com/)


