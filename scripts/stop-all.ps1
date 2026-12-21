# Cierra las consolas que abrió el lanzador. No toca otros procesos ni otras ventanas.

[CmdletBinding()]
param(
    [int]$AppPid = 0,
    [int]$WaitSeconds = 12
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SessionPath = Join-Path $RepoRoot "data\launch_session.json"
$ConsoleTitles = @("LocalCompanion LLM", "LocalCompanion app")

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class LocalCompanionWindows {
    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsWindow(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool PostMessage(IntPtr hWnd, uint Msg, IntPtr wParam, IntPtr lParam);

    public static IntPtr[] FindByTitle(string[] titles) {
        var found = new List<IntPtr>();
        EnumWindows((hWnd, lParam) => {
            if (!IsWindowVisible(hWnd)) {
                return true;
            }
            var text = new StringBuilder(512);
            GetWindowText(hWnd, text, text.Capacity);
            string title = text.ToString();
            foreach (string wanted in titles) {
                if (title == wanted || title.StartsWith(wanted + " ", StringComparison.Ordinal)) {
                    found.Add(hWnd);
                    break;
                }
            }
            return true;
        }, IntPtr.Zero);
        return found.ToArray();
    }

    public static void Close(IntPtr[] handles) {
        foreach (IntPtr hWnd in handles) {
            if (IsWindow(hWnd)) {
                PostMessage(hWnd, 0x0010, IntPtr.Zero, IntPtr.Zero);
            }
        }
    }
}
"@

function Stop-Tree([int]$ProcessId) {
    if ($ProcessId -le 0) {
        return
    }
    $existing = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if ($null -eq $existing) {
        return
    }
    & taskkill.exe /PID $ProcessId /T /F | Out-Null
}

function Close-LauncherConsoles([IntPtr[]]$KnownHandles) {
    [LocalCompanionWindows]::Close($KnownHandles)
    Start-Sleep -Milliseconds 300
    $remaining = [LocalCompanionWindows]::FindByTitle($ConsoleTitles)
    [LocalCompanionWindows]::Close($remaining)
}

if (-not (Test-Path -LiteralPath $SessionPath)) {
    exit 0
}

$session = Get-Content -LiteralPath $SessionPath -Raw | ConvertFrom-Json
$consoleWindows = [LocalCompanionWindows]::FindByTitle($ConsoleTitles)
Stop-Tree ([int]$session.llm_console_pid)

$deadline = (Get-Date).AddSeconds($WaitSeconds)
while ($AppPid -gt 0 -and (Get-Date) -lt $deadline) {
    if ($null -eq (Get-Process -Id $AppPid -ErrorAction SilentlyContinue)) {
        break
    }
    Start-Sleep -Milliseconds 250
}

Stop-Tree ([int]$session.app_console_pid)
Close-LauncherConsoles $consoleWindows
if (Test-Path -LiteralPath $SessionPath) {
    Remove-Item -LiteralPath $SessionPath -Force
}
