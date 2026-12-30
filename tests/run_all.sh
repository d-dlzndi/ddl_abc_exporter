#!/bin/sh
# Runs every check at once (about half a minute). Use from Git Bash.
# The Maya GUI check runs hidden, with its own preferences folder.
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd -W); LOGS=$(cygpath -m "$(mktemp -d)"); PY=.venv/Scripts/python
MAYA="${MAYA_LOCATION:-C:/Program Files/Autodesk/Maya2025}/bin/maya.exe"
$PY -m unittest discover -s tests -p test_core.py > "$LOGS/core" 2>&1 & core=$!
pids=""
for name in test_export_continues_after_failure test_stop_and_kill test_unreadable_scene test_one_scene_for_everything test_worker_crash; do
    $PY -m unittest tests.test_background.BackgroundTest.$name > "$LOGS/$name" 2>&1 &
    pids="$pids $!"
done
QT_QPA_PLATFORM=offscreen MAYA_APP_DIR="$LOGS/prefs" MAYA_DISABLE_CIP=1 MAYA_DISABLE_CER=1 \
DDL_CHECK_ROOT="$ROOT" DDL_CHECK_LOG="$LOGS/gui" timeout 120 "$MAYA" -noAutoloadPlugins -command \
"evalDeferred -lowestPriority \"python(\\\"import os; exec(open(os.environ['DDL_CHECK_ROOT'] + '/tests/maya_gui_check.py', encoding='utf-8').read(), {'__name__': '__main__'})\\\")\"" \
    > "$LOGS/maya" 2>&1 & gui=$!
failed=0
for pid in $core $pids; do wait $pid || failed=1; done
wait $gui
grep -q "MAYA GUI OK" "$LOGS/gui" || failed=1
for log in core test_export_continues_after_failure test_stop_and_kill test_unreadable_scene test_one_scene_for_everything test_worker_crash gui; do
    echo "== $log"; tail -${LINES_SHOWN:-25} "$LOGS/$log"
done
echo "logs: $LOGS"
[ $failed = 0 ] && echo "ALL OK" || { echo "FAILED"; exit 1; }
