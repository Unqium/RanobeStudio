"""One-file Windows update. Paths are data, never interpolated into shell code."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from shutil import rmtree

# The one-file PyInstaller bootloader can keep the image locked for a while
# after the Qt process exits. ReplaceFile makes the backup in the same operation.
INSTALL = r"""
$ErrorActionPreference = 'Stop'
$target = $env:RS_TARGET
$stage = $env:RS_STAGE
$file = [IO.Path]::Combine($stage, 'release.exe')
$backup = [IO.Path]::Combine($stage, 'previous.exe')
$ready = [IO.Path]::Combine($stage, 'ready')
$old = Get-Process -Id $env:RS_PARENT -ErrorAction SilentlyContinue
if ($old -and !$old.WaitForExit(90000)) { exit 1 }
function Start-Studio {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $target
    $info.WorkingDirectory = [IO.Path]::GetDirectoryName($target)
    $info.UseShellExecute = $false
    [Diagnostics.Process]::Start($info)
}
function Swap-Studio($source, $save) {
    for ($i=0; $i -lt 100; $i++) {
        try {
            if ([IO.File]::Exists($target)) {
                [IO.File]::Replace($source, $target, $save)
            } else {
                [IO.File]::Move($source, $target)
            }
            return
        } catch {
            if ($i -eq 99) { throw }
            Start-Sleep -Milliseconds 200
        }
    }
}
$child = $null
try {
    $sha = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($file)
    try { $hash = [BitConverter]::ToString($sha.ComputeHash($stream)).Replace('-','') }
    finally { $stream.Dispose(); $sha.Dispose() }
    if ($hash -ne $env:RS_HASH) { throw 'Checksum mismatch' }
    Swap-Studio $file $backup
    $env:RS_READY = $ready
    $child = Start-Studio
    while (![IO.File]::Exists($ready)) {
        if ($child.WaitForExit(200) -and ![IO.File]::Exists($ready)) { throw 'Startup failed' }
    }
    $confirmed = $true
    [IO.File]::Delete($backup)
    [IO.File]::Delete($ready)
    [IO.Directory]::Delete($stage)
} catch {
    if ($confirmed) { exit 0 }
    if ($child -and !$child.HasExited) { exit 2 }
    $env:RS_READY = $null
    if ([IO.File]::Exists($backup)) {
        Swap-Studio $backup ([IO.Path]::Combine($stage,'failed.exe'))
    }
    $env:RS_ROLLBACK = '1'
    Start-Studio | Out-Null
    exit 1
}
"""


def prepare(asset, progress, fetch):
    stage = Path(tempfile.mkdtemp(prefix=".ranobe-", dir=Path(sys.executable).parent))
    try:
        file = fetch(asset, stage / "release.exe", progress)
        return file, asset[2]
    except Exception:
        rmtree(stage, ignore_errors=True)
        raise


def install(target, file, digest, parent):
    shell = (
        Path(os.environ["SystemRoot"])
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    env = dict(
        os.environ,
        RS_TARGET=str(target),
        RS_PARENT=str(parent),
        RS_STAGE=str(file.parent),
        RS_HASH=digest,
        PYINSTALLER_RESET_ENVIRONMENT="1",
    )
    return subprocess.Popen(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", INSTALL],
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def acknowledge():
    name = os.environ.pop("RS_READY", "")
    if name:
        marker = Path(name)
        if (
            marker.name == "ready"
            and marker.parent.name.startswith(".ranobe-")
            and marker.parent.parent == Path(sys.executable).parent
        ):
            marker.touch(exist_ok=True)
