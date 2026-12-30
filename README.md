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

mayapy를 찾지 못하면 환경 변수 `DDL_MAYAPY`에 `mayapy.exe`의 전체 경로를 지정합니다.

## 동작 참고

- Item 하나가 실패해도 나머지는 계속합니다. 실패하거나 중단된 Item의 기존 abc는 그대로 남습니다.
- `Stop`은 진행 중인 Item이 끝난 뒤 멈춥니다. Background에서는 한 번 더 누르면 바로 멈춥니다.
- Time Slider, Render settings, Current frame은 export할 때 Scene에서 읽습니다. Standalone에서 Scene을 바꾸면 새 Scene의 값을 씁니다.

## 개발

```
build_exe.bat          exe 빌드 (dist\DDL_Abc_Exporter, 폴더째 배포)
sh tests/run_all.sh    전체 검사 (Git Bash, .venv 필요)
```
