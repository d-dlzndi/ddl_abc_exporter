# DDL Alembic Exporter

Maya 2025의 **Cache > Alembic Cache > Export Selection to Alembic** 옵션 창을 PySide6로 옮긴 앱입니다.

## Maya 2025에서 실행

Script Editor의 Python 탭에서 실행합니다. 셸프 버튼으로 등록해도 됩니다.

```python
import sys
path = r"D:\Github\ddl_abc_exporter"
if path not in sys.path:
    sys.path.insert(0, path)
import ddl_abc_exporter
ddl_abc_exporter.show()
```

## Standalone으로 실행

PySide6가 설치된 Python에서 실행합니다. 지금은 옵션 편집과 저장만 되고 export는 Maya 안에서만 됩니다.

```
cd /d D:\Github\ddl_abc_exporter
python -m ddl_abc_exporter
```

## 설정

- 옵션과 폴더는 창을 닫거나 export할 때 `~/.ddl_abc_exporter/settings.json`에 저장됩니다.
- Maya에서 처음 실행하면 기존 Alembic export 창에서 쓰던 옵션을 가져옵니다.

## 테스트

```
python -m unittest discover tests
"C:\Program Files\Autodesk\Maya2025\bin\mayapy.exe" tests\maya_export_check.py
```
