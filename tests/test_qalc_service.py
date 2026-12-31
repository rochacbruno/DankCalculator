#!/usr/bin/env python3
"""Run the real QML service headlessly; requires quickshell and GNU stdbuf."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


SHELL = '''
import QtQuick
import Quickshell
import "."

ShellRoot {
    id: test
    property int stage: 0

    function check(condition, message) {
        if (!condition) {
            console.error("FAIL: " + message)
            Qt.exit(1)
        }
    }

    Component.onCompleted: {
        QalcService.qalcCommand = Quickshell.env("TEST_FAIL_COMMAND")
        QalcService.active = true
        QalcService.calculate("1+1")
    }

    Timer {
        interval: 8000
        running: true
        onTriggered: {
            test.check(QalcService.failed, "must give up after three retries")
            test.check(QalcService._failCount === 4, "must retain consecutive failures")
            quietPeriod.start()
        }
    }

    Timer {
        id: quietPeriod
        interval: 1500
        onTriggered: {
            test.check(QalcService.failed && QalcService._failCount === 4,
                       "must stay stopped after exhausting retries")
            test.stage = 1
            QalcService.qalcCommand = "sh " + Quickshell.env("TEST_SUCCESS_SCRIPT")
            QalcService.calculate("2+2")
        }
    }

    Connections {
        target: QalcService
        function onResultReady(result) {
            if (test.stage !== 1)
                return
            test.check(result === "4", "must evaluate after correcting the command")
            test.check(!QalcService.failed && QalcService._failCount === 0,
                       "result must reset the failure state")
            QalcService.active = false
            shutdown.start()
        }
    }

    Timer {
        id: shutdown
        interval: 1500
        onTriggered: {
            test.check(!QalcService.failed && QalcService._failCount === 0,
                       "deactivation must not count as a failure")
            console.log("PASS: qalc retry limit and recovery")
            Qt.quit()
        }
    }

    Timer {
        interval: 15000
        running: true
        onTriggered: {
            console.error("FAIL: timed out waiting for recovery")
            Qt.exit(1)
        }
    }
}
'''


with tempfile.TemporaryDirectory(prefix="calculator-qalc-test-") as directory:
    work = Path(directory)
    shutil.copy(Path(__file__).resolve().parents[1] / "QalcService.qml", work)
    (work / "qmldir").write_text("singleton QalcService QalcService.qml\n")
    (work / "shell.qml").write_text(SHELL)
    (work / "success.sh").write_text("while read -r expression; do printf '4\\n'; done\n")
    # Empty lines, ANSI escapes and prompts are not successful calculations.
    (work / "failure.sh").write_text("printf '\\n\\033[0m> \\n'\nexit 1\n")
    for command in [str(work / "missing-qalc"), "sh " + str(work / "failure.sh")]:
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                   XDG_RUNTIME_DIR=directory, XDG_CACHE_HOME=directory,
                   XDG_STATE_HOME=directory, TEST_FAIL_COMMAND=command,
                   TEST_SUCCESS_SCRIPT=str(work / "success.sh"))
        env.pop("WAYLAND_DISPLAY", None)
        result = subprocess.run(
            ["quickshell", "--no-color", "--path", str(work / "shell.qml")],
            env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=20,
        )
        print(result.stdout)
        assert result.returncode == 0, "QML service test failed"
        assert "PASS: qalc retry limit and recovery" in result.stdout
        assert re.findall(r"retrying \((\d)/3\)", result.stdout) == ["1", "2", "3"]
        assert result.stdout.count("giving up") == 1
