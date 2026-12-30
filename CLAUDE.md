# DDL Abc Exporter

Maya 2025의 Alembic "Export Selection"을 대신해 여러 Item(이름 + Object + Frame Range)을 연달아 export하는 PySide6 앱. Maya 안에서도, Maya 없이 standalone exe로도 실행된다. 사용법은 README.md 참고.

## 명령

```
sh tests/run_all.sh                                  # 전체 검사, 병렬 약 30초 (Git Bash)
.venv/Scripts/python -m unittest tests.test_core     # Maya 없이 도는 빠른 검사
.venv/Scripts/python -m ddl_abc_exporter [json]      # standalone 실행
build_exe.bat                                        # .venv 생성, 의존성 설치, exe 빌드
```

`run_all.sh`는 숨긴 Maya GUI 세션까지 띄워 검사한다. `.venv`가 없으면 `build_exe.bat`을 먼저 실행한다.

## 구조 (`ddl_abc_exporter/`)

| 파일 | 역할 | Maya | Qt |
|---|---|---|---|
| `options.py` | 공통 옵션, AbcExport job 문자열 | - | - |
| `settings.py` | Abc Settings(JSON) 문서, 검증, 출력 경로 | - | - |
| `maya_ops.py` | 실제 export. Local과 worker가 같이 사용 | O | - |
| `worker.py` | mayapy 쪽 진입점. stdout으로 이벤트 전달 | O | - |
| `runs.py` | `LocalRun` / `BackgroundRun`, mayapy 탐색 | - | O |
| `host.py` | 창이 현재 Maya 세션에서 필요한 것 (`MayaHost` / `StandaloneHost`) | O | - |
| `window.py`, `item_table.py`, `options_widget.py`, `hierarchy_dialog.py` | UI | - | O |

export 흐름: `window._export` → Run 객체 → `maya_ops.export_events`가 Item마다 이벤트 dict를 yield → `window._on_event`. Background에서는 같은 이벤트가 `EVENT_PREFIX`가 붙은 JSON 줄로 stdout을 지난다.

## 지켜야 할 것

- `options.py`, `settings.py`, `maya_ops.py`, `worker.py`에 PySide6를 import하지 않는다. mayapy worker가 불러온다.
- 코드는 Maya 2025의 Python 3.11 / PySide6 6.5.3과 standalone의 Python 3.13 / PySide6 6.9.2 양쪽에서 돌아야 한다.
- `-root` 없이 AbcExport를 부르지 않는다. Scene 전체가 export된다.
- abc는 같은 폴더의 임시 파일(`.<pid>_이름.abc`)에 쓰고 성공하면 교체한다. 실패나 중단이 기존 캐시를 망가뜨리면 안 된다.
- 사용자의 Scene을 저장하거나 이름을 바꾸지 않는다. 저장 안 된 변경은 `exportAll` 임시 사본으로 worker에 넘긴다.
- JSON 형식을 호환되지 않게 바꾸면 `settings.VERSION`을 올리고 이전 파일을 읽을 수 있게 한다.

## 겪은 함정

- `mayapy.exe`는 한글이 든 명령줄 인자를 받지 못한다. 경로는 환경 변수로 넘긴다.
- mayapy를 `os._exit`로 끝내면 크래시가 난다. `maya.standalone.uninitialize()`를 쓴다.
- exe 안의 worker 소스는 `_internal/maya_worker/`에 따로 둔다. `_internal` 자체가 `sys.path`에 들어가면 mayapy가 Python 3.13용 모듈을 읽는다.
- PyInstaller가 설정한 DLL 폴더는 자식 프로세스에 상속된다. mayapy 실행 전에 `SetDllDirectoryW(None)`이 필요하다.
- PySide6의 enum은 int가 아니다. `setData(..., Qt.CheckStateRole)`에 enum을 그대로 넣으면 체크 상태로 읽히지 않는다.
- PySide6에는 `QTest.qWaitFor`가 없다.

## 정해진 사항

- 공통 옵션은 전체에 하나, Item별로는 이름, Object, Frame Range 한 구간만 둔다.
- Pre-Roll은 원본의 절대 프레임 대신 "Item 시작 N프레임 전"이다.
- JSON은 기본으로 Export Folder에 저장하고, Export Folder를 바꾸면 따라간다.
- Maya에서는 Scene 경로를 바꿀 수 없다. Standalone에서는 바꿀 수 있다.
- Scene을 새로 읽는 작업은 사용자가 버튼을 눌렀을 때만 하고, 취소할 수 있어야 한다.
- 창 제목: `DDL Abc Exporter v<버전> - <Scene 경로>`. 버전은 `__init__.py`의 `__version__`.
- UI 라벨과 Scene, Item, Object 같은 용어는 영어, 안내 문장과 로그는 한국어. 코드와 주석은 영어.
- Maya에서는 Maya 스타일을 따르고, standalone은 PyQtDarkTheme을 쓴다.
- export 옵션은 Maya 원본(`scripts/others/performAlembicExport.mel`, `doAlembicExportArgList.mel`)과 같은 명령을 만들어야 한다.
