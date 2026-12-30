# AbcExport 플러그인

실제 abc 파일은 Maya에 들어 있는 **AbcExport** 플러그인이 만듭니다. 창 오른쪽 위에서 상태를 확인하고, 누르면 다시 확인합니다.

- **Available**: 사용할 수 있습니다. Maya에서 꺼져 있어도 자동으로 불러옵니다.
- **Not found**: 플러그인이나 Maya 2025를 찾지 못했습니다. 이 상태로는 export할 수 없습니다. Item은 Failed로 표시되고 기존 abc는 바뀌지 않습니다.

## Not found일 때

1. Maya 2025가 설치되어 있는지 확인합니다.
2. Maya의 **Windows > Settings/Preferences > Plug-in Manager**에서 `AbcExport.mll`을 찾아봅니다.
3. 목록에 없으면 Maya 설치 폴더의 `bin\plug-ins\AbcExport.mll`이 있는지 확인하고, 없으면 Maya를 복구 설치합니다.
4. Maya를 기본 위치가 아닌 곳에 설치했다면 환경 변수 `DDL_MAYAPY`에 `mayapy.exe`의 전체 경로를 지정합니다.
