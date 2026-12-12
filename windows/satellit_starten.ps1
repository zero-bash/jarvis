# Startet das Fenster "Jarvis Satellit" (Chrome-App mit eigenem Profil) im Vollbild auf dem gewünschten Monitor.
# Welcher Monitor: in satellit.json neben diesem Skript, z. B. {"monitor": "links"}
#   "links" | "mitte" | "rechts" | "haupt" | Nummer (1 = linkester Monitor, 2 = nächster usw.)
# Läuft das Fenster schon, wird es zuerst geschlossen, damit Position und Vollbild greifen.
$ErrorActionPreference = 'Stop'
$ordner = Split-Path -Parent $MyInvocation.MyCommand.Path
$chrome = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$profil = Join-Path $env:LOCALAPPDATA 'JarvisSatellit'
$seite  = 'https://192.168.1.10/voice-satellite'

$wahl = 'links'
$datei = Join-Path $ordner 'satellit.json'
if (Test-Path $datei) {
    try { $wahl = [string]((Get-Content $datei -Raw -Encoding UTF8 | ConvertFrom-Json).monitor) } catch { }
}

Add-Type -AssemblyName System.Windows.Forms
$monitore = @([System.Windows.Forms.Screen]::AllScreens | Sort-Object { $_.Bounds.X })
switch -Regex ($wahl.Trim().ToLower()) {
    '^links$'  { $m = $monitore[0] }
    '^rechts$' { $m = $monitore[-1] }
    '^mitte$'  { $m = $monitore[[int][Math]::Floor(($monitore.Count - 1) / 2)] }
    '^haupt$'  { $m = $monitore | Where-Object Primary | Select-Object -First 1 }
    '^\d+$'    { $i = [int]$wahl - 1; $m = if ($i -ge 0 -and $i -lt $monitore.Count) { $monitore[$i] } else { $monitore[0] } }
    default    { $m = $monitore[0] }
}
$b = $m.Bounds

# Laufendes Satelliten-Fenster (nur dieses Chrome-Profil) schließen
Get-CimInstance Win32_Process -Filter "name='chrome.exe'" | Where-Object { $_.CommandLine -match 'JarvisSatellit' } |
    ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch { } }
Start-Sleep -Seconds 2

Start-Process $chrome -ArgumentList @(
    "--user-data-dir=`"$profil`"", "--app=$seite",
    "--window-position=$($b.X),$($b.Y)", "--window-size=$($b.Width),$($b.Height)", '--start-fullscreen',
    '--disable-features=CalculateNativeWinOcclusion', '--disable-backgrounding-occluded-windows',
    '--disable-renderer-backgrounding', '--disable-background-timer-throttling', '--autoplay-policy=no-user-gesture-required')

# Jarvis-Symbol für Fenster und Taskleiste setzen (Chrome nimmt sonst sein eigenes)
$icon = Join-Path $profil 'jarvis.ico'
if (Test-Path $icon) {
    Add-Type @"
using System; using System.Runtime.InteropServices;
public static class SatIcon {
  [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr LoadImage(IntPtr h, string n, uint t, int cx, int cy, uint f);
  [DllImport("user32.dll")] public static extern IntPtr SendMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
}
"@
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 500
        $fenster = Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -match 'Voice Satellite|Home Assistant' -and $_.MainWindowHandle -ne 0 } |
            Where-Object { (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine -match 'JarvisSatellit' } | Select-Object -First 1
        if ($fenster) {
            $klein = [SatIcon]::LoadImage([IntPtr]::Alex, $icon, 1, 16, 16, 0x10)
            $gross = [SatIcon]::LoadImage([IntPtr]::Alex, $icon, 1, 32, 32, 0x10)
            [void][SatIcon]::SendMessage($fenster.MainWindowHandle, 0x80, [IntPtr]0, $klein)
            [void][SatIcon]::SendMessage($fenster.MainWindowHandle, 0x80, [IntPtr]1, $gross)
            break
        }
    }
}
