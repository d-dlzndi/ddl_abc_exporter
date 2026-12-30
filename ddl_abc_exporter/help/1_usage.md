# 사용법

이름, Object, Frame Range가 서로 다른 여러 abc를 한 번에 연달아 export합니다.

## Maya에서

1. **Export Folder**와 **Prefix / Suffix**를 정합니다. 파일명은 `Prefix + Name + Suffix.abc`입니다.
2. Maya에서 Object를 선택하고 **+ Add Item from Selection**을 누릅니다. Item마다 Name과 Frame Range를 정합니다.
3. **Export Mode**를 고르고 **Export Checked** 또는 **Export All**을 누릅니다.

- **Background**: 별도 프로세스가 Scene을 새로 열어 export합니다. Maya를 계속 쓸 수 있고, 저장하지 않은 변경도 포함됩니다.
- **Local**: 현재 Maya에서 바로 export합니다. 끝날 때까지 Maya를 쓸 수 없습니다.

## Standalone에서

1. **Open...** 으로 `abc_export.json`을 엽니다. Scene File, Export Folder, Items, Common Options가 채워집니다.
2. 필요하면 Scene File이나 Prefix / Suffix를 바꿉니다.
3. **Export Checked** 또는 **Export All**을 누릅니다.

새 Item은 **+ Add Item**으로 추가하고 **Load Scene Hierarchy...** 에서 Object를 고릅니다.

### Scene 상태

Scene은 한 번만 열고, Hierarchy와 export가 같은 Scene을 이어서 씁니다. Scene File 오른쪽에서 상태를 확인합니다.

- **Not loaded**: 아직 열지 않았습니다. **Load**로 미리 열어두거나, export나 Hierarchy를 누르면 자동으로 엽니다.
- **Loading**: 여는 중입니다. **Cancel**로 취소할 수 있습니다.
- **Loaded**: 열려 있어 바로 쓸 수 있습니다. **Unload**를 누르면 닫고 메모리를 비웁니다.
- **Changed on disk**: 연 뒤에 Scene이나 Reference 파일이 바뀌었습니다. 다음 작업 때 자동으로 다시 엽니다.

## 멈추기

**Stop**은 진행 중인 Item이 끝난 뒤 멈춥니다. Background에서 한 번 더 누르면 바로 멈추고 Scene도 닫힙니다. 멈추거나 실패한 Item의 기존 abc는 그대로 남습니다.
