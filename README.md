# DDL Abc Exporter

이름, Object, Frame Range가 서로 다른 여러 abc를 한 번에 연달아 export하는 도구입니다. Maya 2025 안에서, 또는 Maya를 켜지 않고 standalone 앱으로 실행합니다.

## Maya 2025에서 사용

Script Editor의 Python 탭에서 실행합니다. 셸프 버튼으로 등록해도 됩니다.

```python
import sys
path = r"D:\Github\ddl_abc_exporter"
if path not in sys.path:
    sys.path.insert(0, path)
import ddl_abc_exporter
ddl_abc_exporter.show()
```

창을 새로 열 때마다 디스크의 최신 코드를 다시 불러오므로, 업데이트한 뒤 Maya를 다시 시작하지 않아도 됩니다. 이미 열린 창이 있으면 그 창을 앞으로 가져오기만 합니다.

1. Export Folder와 Prefix/Suffix를 정합니다.
2. Maya에서 Object를 선택하고 `+ Add Item from Selection`을 누른 뒤 Name과 Frame Range를 정합니다. Item마다 반복합니다.
3. Export Mode를 고르고 `Export Checked` 또는 `Export All`을 누릅니다.

| Export Mode | 특징 |
|---|---|
| Background | 별도 mayapy가 Scene을 새로 열어 export합니다. 그동안 Maya를 계속 쓸 수 있습니다. 저장하지 않은 변경도 임시 사본으로 포함됩니다. |
| Local | 현재 Maya에서 바로 export합니다. 끝날 때까지 Maya를 쓸 수 없습니다. |

export할 때 설정이 Export Folder의 `abc_export.json`에 저장됩니다.

## Standalone으로 다시 export

Maya 2025가 설치된 PC에서 `DDL_Abc_Exporter.exe`를 실행하고 `abc_export.json`을 엽니다. 필요하면 Scene File이나 Prefix/Suffix를 바꾸고 export합니다. Scene에서 이름이 바뀐 Object는 `Load Scene Hierarchy...`로 다시 지정합니다.

새 Item은 `+ Add Item`으로 추가하고, `Load Scene Hierarchy...`에서 Object를 고릅니다.

Scene은 한 번만 열고 Hierarchy와 export가 이어서 씁니다. Scene File 옆에서 열린 상태를 확인하고, 미리 열거나(Load) 닫을(Unload) 수 있습니다. 연 뒤에 Scene이나 Reference 파일이 바뀌면 다음 작업 때 자동으로 다시 엽니다.

mayapy를 찾지 못하면 환경 변수 `DDL_MAYAPY`에 `mayapy.exe`의 전체 경로를 지정합니다.

## 메뉴

- **Options**: Common Options만 따로 불러오기/저장하기, Maya의 Alembic export 옵션 가져오기, 기본값으로 되돌리기
- **Help**: 사용법, 옵션 설명, AbcExport 플러그인 문제 해결
- 오른쪽 위에 AbcExport 플러그인을 쓸 수 있는지 표시됩니다.

## 동작 참고

- Item 하나가 실패해도 나머지는 계속합니다. 실패하거나 중단된 Item의 기존 abc는 그대로 남습니다.
- `Stop`은 진행 중인 Item이 끝난 뒤 멈춥니다. Background에서는 한 번 더 누르면 바로 멈춥니다.
- Time Slider, Render settings, Current frame은 export할 때 Scene에서 읽습니다. Standalone에서 Scene을 바꾸면 새 Scene의 값을 씁니다.

## 개발

```
build_exe.bat          exe 빌드 (dist\DDL_Abc_Exporter, 폴더째 배포)
sh tests/run_all.sh    전체 검사 (Git Bash, .venv 필요)
```
