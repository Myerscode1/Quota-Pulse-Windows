"""On-demand UI Automation sampling of fixed approval controls in ChatGPT."""

import base64
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
from threading import Lock, Thread


_WORKER = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$ae = [System.Windows.Automation.AutomationElement]
$pc = [System.Windows.Automation.PropertyCondition]
$scope = [System.Windows.Automation.TreeScope]
$type = [System.Windows.Automation.ControlType]
$and = [System.Windows.Automation.AndCondition]
$or = [System.Windows.Automation.OrCondition]
function Names($labels) {
    $conditions = foreach ($label in $labels) { $pc::new($ae::NameProperty, $label) }
    $or::new([System.Windows.Automation.Condition[]]$conditions)
}
$document = $pc::new($ae::ControlTypeProperty, $type::Document)
$button = $pc::new($ae::ControlTypeProperty, $type::Button)
$status = $pc::new($ae::ControlTypeProperty, $type::StatusBar)
$marker = $and::new($or::new($button, $status), (Names @(
    '等待审批','等待批准','等待授权','需要审批',
    '等待你的批准','需要你的批准','Waiting for approval','Approval required','Needs approval')))
$allow = $and::new($button, (Names @('Allow once','允许一次','仅允许一次')))
$deny = $and::new($button, (Names @('Deny','Decline','拒绝')))
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$candidate = $or::new($marker, $allow)
$package = Get-AppxPackage -Name OpenAI.Codex | Where-Object PackageFamilyName -eq 'OpenAI.Codex_2p2nqsd0c76g0' | Select-Object -First 1
if (-not $package) { exit }
$prefix = $package.InstallLocation.TrimEnd('\') + '\'
function Sample {
    $foundDocument = $false
    $incomplete = $false
    foreach ($proc in @(Get-Process ChatGPT -ErrorAction SilentlyContinue |
            Where-Object { $_.MainWindowHandle -ne 0 -and $_.Path -like '*\OpenAI.Codex_*\*' })) {
        try {
            if (-not $proc.MainWindowHandle.ToInt64()) { continue }
            if (-not $proc.Path -or -not $proc.Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) { continue }
            $owner = $pc::new($ae::ProcessIdProperty, [int]$proc.Id)
            foreach ($win in $ae::RootElement.FindAll($scope::Children, $owner)) {
                $pattern = $null
                if (-not $win.TryGetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern,[ref]$pattern)) { continue }
                if ($pattern.Current.WindowVisualState -eq 'Minimized') { $incomplete = $true }
                foreach ($doc in $win.FindAll($scope::Descendants, $document)) {
                    $foundDocument = $true
                    foreach ($choice in $doc.FindAll($scope::Descendants, $candidate)) {
                        if ($choice.Current.Name -notin @('Allow once','允许一次','仅允许一次')) { return '1' }
                        $group = $walker.GetParent($choice)
                        if ($group -and $group.FindFirst($scope::Children, $deny)) { return '1' }
                    }
                }
            }
        } catch { $incomplete = $true }
        finally { $proc.Dispose() }
    }
    if ($foundDocument -and -not $incomplete) { return '0' }
    return '?'
}
while (($line = [Console]::In.ReadLine()) -ne $null) {
    if ($line -ne 'sample') { break }
    try { $result = Sample } catch { $result = '?' }
    [Console]::Out.WriteLine($result)
    [Console]::Out.Flush()
}
"""


def _read_responses(stream, responses):
    try:
        with stream:
            for line in stream:
                responses.put(line.rstrip(b"\r\n"))
    except OSError:
        # The host or the worker may disappear in the middle of a read.
        pass
    finally:
        responses.put(None)


class ApprovalProbe:
    """Call sample off the UI thread. False means no matching control was seen."""

    def __init__(self):
        self._lock = Lock()
        self._process = None
        self._reader = None
        self._closed = False

    def _start(self):
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        encoded = base64.b64encode(_WORKER.encode("utf-16le")).decode("ascii")
        self._process = subprocess.Popen(
            [str(exe), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._responses = Queue()
        self._reader = Thread(target=_read_responses,
                              args=(self._process.stdout, self._responses), daemon=True)
        self._reader.start()

    def sample(self) -> bool | None:
        with self._lock:
            if self._closed or os.name != "nt":
                return None
            try:
                if self._process is None:
                    self._start()
                self._process.stdin.write(b"sample\n")
                self._process.stdin.flush()
                reply = self._responses.get(timeout=5)
                if reply in (b"1", b"0", b"?"):
                    return {b"1": True, b"0": False, b"?": None}[reply]
            except (OSError, Empty):
                pass
            self._stop()
            return None

    def _stop(self):
        proc = self._process
        if proc is None:
            return
        try:
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        finally:
            # A subprocess that inherited stdout can outlive the worker.
            # The daemon reader owns its pipe and its generation's queue.
            self._reader.join(timeout=0.3)
            self._process = self._reader = None

    def close(self):
        with self._lock:
            self._closed = True
            self._stop()


_FOCUS_TARGET = r"""
$ErrorActionPreference = 'Stop'
$pkg = Get-AppxPackage -Name OpenAI.Codex | Where-Object PackageFamilyName -eq 'OpenAI.Codex_2p2nqsd0c76g0' | Select-Object -First 1
if (-not $pkg) { exit 1 }
$prefix = $pkg.InstallLocation.TrimEnd('\') + '\'
$targets = @(Get-Process ChatGPT -ErrorAction SilentlyContinue | Where-Object {
    $_.MainWindowHandle -ne 0 -and $_.Path -and
    [IO.Path]::GetFileName($_.Path) -eq 'ChatGPT.exe' -and
    $_.Path.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)
})
if ($targets.Count -ne 1) { exit 1 }
$target = $targets[0]
[void]$target.Handle
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$ae = [System.Windows.Automation.AutomationElement]
$filter = [System.Windows.Automation.PropertyCondition]::new($ae::ProcessIdProperty, [int]$target.Id)
$handles = @(foreach ($win in $ae::RootElement.FindAll([System.Windows.Automation.TreeScope]::Children, $filter)) {
    $pattern = $null
    if ($win.TryGetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern,[ref]$pattern) -and
        $pattern.Current.CanMinimize -and $win.Current.NativeWindowHandle) {
        [IntPtr]$win.Current.NativeWindowHandle
    }
})
if ($handles.Count -ne 1) { exit 1 }
$hwnd = $handles[0]
"""


def focus_desktop() -> bool:
    """Restore and foreground the verified main window if Windows permits it."""
    if os.name != "nt":
        return False
    action = r"""
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class QuotaFocus {
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindowAsync(IntPtr h, int n);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
}
"@
[uint32]$owner = 0
[void][QuotaFocus]::GetWindowThreadProcessId($hwnd, [ref]$owner)
if ($owner -ne $target.Id -or $target.HasExited) { exit 1 }
if ([QuotaFocus]::IsIconic($hwnd)) {
    [void][QuotaFocus]::ShowWindowAsync($hwnd, 9)
    for ($i=0; $i -lt 10 -and [QuotaFocus]::IsIconic($hwnd); $i++) { Start-Sleep -Milliseconds 25 }
}
[void][QuotaFocus]::SetForegroundWindow($hwnd)
if ([QuotaFocus]::GetForegroundWindow() -ne $hwnd -or [QuotaFocus]::IsIconic($hwnd)) { exit 1 }
"""
    exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    encoded = base64.b64encode((_FOCUS_TARGET + action).encode("utf-16le")).decode("ascii")
    try:
        result = subprocess.run(
            [str(exe), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            timeout=5, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
