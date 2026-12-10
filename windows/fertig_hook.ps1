# Jarvis-Signal "Claude ist fertig" nur nach laengeren Arbeiten (ab 2 Minuten), nie zwischen 22 und 7 Uhr.
# Aufruf: fertig_hook.ps1 start  (beim Absenden einer Nachricht)
#         fertig_hook.ps1 stop   (wenn Claude fertig ist)
param([string]$Modus = 'stop')
$datei = Join-Path $env:TEMP 'claude_turn_start.txt'
$mindestSekunden = 120

if ($Modus -eq 'start') {
    (Get-Date).ToString('o') | Set-Content -Encoding ascii $datei
    exit 0
}

if (-not (Test-Path $datei)) { exit 0 }
$beginn = [datetime]::Parse((Get-Content $datei -Raw).Trim())
Remove-Item $datei -ErrorAction SilentlyContinue
$dauer = ((Get-Date) - $beginn).TotalSeconds
$h = (Get-Date).Hour
if ($dauer -ge $mindestSekunden -and $h -ge 7 -and $h -lt 22) {
    (New-Object Media.SoundPlayer 'C:\Windows\Media\Windows Notify Messaging.wav').PlaySync()
    (New-Object Media.SoundPlayer 'C:\Users\User\jarvis\claude_fertig.wav').PlaySync()
}
exit 0
