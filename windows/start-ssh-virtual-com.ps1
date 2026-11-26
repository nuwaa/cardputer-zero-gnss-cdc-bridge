param(
    [Parameter(Mandatory = $true)] [string] $SshTarget,
    [string] $VirtualComPeer = 'CNCB0',
    [int] $TcpPort = 7000,
    [string] $Com2TcpPath = 'C:\Program Files (x86)\com0com\com2tcp.exe'
)

$ErrorActionPreference = 'Stop'

Write-Warning 'この経路は診断用です。COMボーレート変更の伝達を実証するまでGNSSファームウェア更新には使用しないでください。'

if (-not (Test-Path -LiteralPath $Com2TcpPath)) {
    throw "com2tcp.exe が見つかりません: $Com2TcpPath"
}
if (-not (Get-Command ssh.exe -ErrorAction SilentlyContinue)) {
    throw 'Windows OpenSSH ssh.exe が見つかりません。'
}

Write-Host "SSHトンネルを開始します: localhost:$TcpPort -> $SshTarget`:localhost:$TcpPort"
$ssh = Start-Process -FilePath 'ssh.exe' -ArgumentList @(
    '-N', '-o', 'ExitOnForwardFailure=yes', '-L', "$TcpPort`:127.0.0.1`:$TcpPort", $SshTarget
) -PassThru -WindowStyle Hidden

try {
    Start-Sleep -Milliseconds 800
    if ($ssh.HasExited) {
        throw "SSHトンネルが終了しました (exit=$($ssh.ExitCode))。"
    }
    Write-Host "com2tcpを開始します。GnssToolKit3にはペアの反対側COMを指定してください。"
    & $Com2TcpPath --baud 115200 $VirtualComPeer 127.0.0.1 $TcpPort
}
finally {
    if (-not $ssh.HasExited) {
        Stop-Process -Id $ssh.Id
    }
}
