pragma Singleton
import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root
    property bool active: false
    property string qalcCommand: "qalc -i -t -set \"decimal comma off\" -c 0"
    property string lastResult: ""
    property bool failed: false
    property int _failCount: 0
    property int idleTimeoutMs: 30000
    property bool _wanted: false
    property bool _querySent: false

    signal resultReady(string result)

    onActiveChanged: {
        retryTimer.stop()
        _failCount = 0
        failed = false
        _wanted = false
    }

    on_WantedChanged: qalcProc.running = _wanted

    function splitCommand(cmd) {
        var args = []
        var current = ""
        var inQuotes = false
        for (var i = 0; i < cmd.length; i++) {
            var c = cmd[i]
            if (c === '"') {
                inQuotes = !inQuotes
            } else if (c === ' ' && !inQuotes) {
                if (current.length > 0) {
                    args.push(current)
                    current = ""
                }
            } else {
                current += c
            }
        }
        if (current.length > 0)
            args.push(current)
        return args
    }

    onQalcCommandChanged: {
        retryTimer.stop()
        _failCount = 0
        failed = false
        if (!_wanted)
            return;
        // Let the Process.command binding update before starting it again.
        Qt.callLater(function() {
            if (!root._wanted)
                return
            qalcProc.running = false
            qalcProc.running = true
        })
    }

    Process {
        id: qalcProc
        command: ["stdbuf", "-oL"].concat(root.splitCommand(root.qalcCommand))
        running: false
        stdinEnabled: true

        stdout: SplitParser {
            onRead: (data) => {
                // qalc evaluates the 0 in the default "-c 0" on startup.
                if (!root._querySent)
                    return
                var clean = data.replace(/\x1B\[[0-9;]*[a-zA-Z]/g, "").trim()
                if (clean.length > 0 && clean.indexOf(">") !== 0) {
                    // stdbuf can start even when qalc is missing. Only output
                    // from qalc confirms that the process is working.
                    root._failCount = 0
                    root.failed = false
                    root.lastResult = clean
                    root.resultReady(clean)
                }
            }
        }

        onRunningChanged: {
            root._querySent = false
            if (!running && root._wanted) {
                root._failCount++
                if (root._failCount > 3) {
                    console.warn("Calculator: qalc process failed repeatedly, giving up. Is qalc installed?")
                    root.failed = true
                    return
                }
                console.warn("Calculator: qalc process died, retrying (" + root._failCount + "/3)...")
                retryTimer.interval = root._failCount * 1000
                retryTimer.restart()
            } else if (running && root.pendingExpression) {
                debounceTimer.restart()
            }
        }
    }

    Timer {
        id: retryTimer
        repeat: false
        onTriggered: {
            if (root._wanted && !root.failed && !qalcProc.running)
                qalcProc.running = true
        }
    }

    property string pendingExpression: ""

    Timer {
        id: debounceTimer
        interval: 150
        onTriggered: {
            if (root.pendingExpression && qalcProc.running) {
                root._querySent = true
                qalcProc.write(root.pendingExpression + "\n")
            }
        }
    }

    Timer {
        id: idleTimer
        interval: root.idleTimeoutMs
        onTriggered: {
            if (root.failed)
                return
            retryTimer.stop()
            root._failCount = 0
            root._wanted = false
        }
    }

    function calculate(expression) {
        pendingExpression = expression
        _wanted = active
        idleTimer.restart()
        debounceTimer.restart()
    }
}
