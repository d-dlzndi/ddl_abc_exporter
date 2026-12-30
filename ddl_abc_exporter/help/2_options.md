# Common Options

모든 Item에 똑같이 적용됩니다. Maya의 **Export Selection to Alembic** 창과 같은 옵션입니다.

## 옵션 옮기기

상단 **Options** 메뉴를 사용합니다.

- **Import Options...**: 옵션만 불러옵니다. Abc Settings 파일을 골라도 그 안의 옵션만 가져옵니다.
- **Export Options...**: 옵션만 파일로 저장합니다.
- **Load from Maya**: Maya의 Alembic export 창에서 마지막으로 쓴 옵션을 가져옵니다. Standalone에서는 Maya가 마지막으로 저장한 환경 설정을 읽으므로, 최근 변경은 Maya를 종료한 뒤에 반영됩니다. Pre-Roll은 가져오지 않습니다.
- **Reset to Default**: Maya의 기본값으로 되돌립니다.

## General Options

| 옵션 | 설명 |
|---|---|
| Step | 샘플을 기록하는 프레임 간격 |
| Frame relative sample | 각 프레임 앞뒤(Low, High)에도 샘플을 기록합니다. 모션 블러용입니다. |
| Pre-Roll | Item 시작보다 지정한 프레임만큼 앞에서부터 Scene을 계산합니다. 파일에는 기록하지 않습니다. 시뮬레이션용입니다. |

## Attributes

- **Attribute**: 함께 기록할 attribute 이름
- **Attribute Prefix**: 이 글자로 시작하는 attribute를 모두 기록

## Advanced Options

| 옵션 | 설명 |
|---|---|
| Verbose | 진행 내용을 자세히 출력 |
| No Normals | normal을 기록하지 않음 |
| Renderable Only | 보이지 않거나 template인 계층을 제외 |
| Strip Namespaces | 이름에서 namespace를 제거 |
| UV Write | 현재 UV set을 기록 |
| Write Color Sets | 모든 color set을 기록 |
| Write Face Sets | 모든 face set을 기록 |
| Whole Frame Geo | geometry는 정수 프레임에만 기록 |
| World Space | 최상위 노드를 world space로 기록 |
| Write Visibility | visibility를 기록 |
| Filter Euler Rotations | 회전에 Euler filter를 적용 |
| Write Creases | crease가 있는 mesh를 SubD로 기록 |
| Write UV Sets | 모든 UV set을 기록 |

## Callbacks

프레임마다(Per Frame) 또는 파일 하나가 끝날 때(Post Job) 실행할 MEL / Python 코드입니다. `#FRAME#`은 현재 프레임 번호로 바뀝니다. Post Job은 임시 파일이 최종 이름으로 바뀌기 전에 실행됩니다.
