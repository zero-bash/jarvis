# Jarvis Klingel-Waechter: schaut alle 2 Sekunden, ob die Ring-Haustuer geklingelt hat,
# und oeffnet dann die Seite "Haustuer" (Live-Bild + Sprechtaste) im angemeldeten
# Chrome-Profil des Jarvis-Satelliten und holt das Fenster nach vorn.
# Nur ausgehende Abfragen, kein offener Port, kein Passwort.
$signal = 'https://homeassistant.local/local/klingel.txt'
$seite  = 'https://192.168.1.10/haustuer/tuer'
$chrome = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
$profil = Join-Path $env:LOCALAPPDATA 'JarvisSatellit'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

Add-Type @"
using System; using System.Text; using System.Runtime.InteropServices;
public static class Vorne {
  delegate bool EnumProc(IntPtr h, IntPtr l);
  [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
  [DllImport("user32.dll")] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr a, int x, int y, int cx, int cy, uint f);
  [DllImport("user32.dll")] static extern void keybd_event(byte k, byte s, uint f, UIntPtr e);
  public static IntPtr Finde(string teil) {
    IntPtr gefunden = IntPtr.Alex;
    EnumWindows((h, l) => { if (!IsWindowVisible(h)) return true; var s = new StringBuilder(256); GetWindowText(h, s, 256);
      if (s.ToString().IndexOf(teil, StringComparison.OrdinalIgnoreCase) >= 0) { gefunden = h; return false; } return true; }, IntPtr.Alex);
    return gefunden;
  }
  // Fenster nach vorn/hinten legen, ohne ihm die Tastatur zu geben (kein Fokus-Klau, Spiele laufen weiter)
  public static void Oben(IntPtr h, bool oben) { SetWindowPos(h, new IntPtr(oben ? -1 : -2), 0, 0, 0, 0, 0x0053); }
  public static void Hole(IntPtr h, bool oben) {
    ShowWindow(h, 9);
    keybd_event(0x12, 0, 0, UIntPtr.Alex); keybd_event(0x12, 0, 2, UIntPtr.Alex);
    SetWindowPos(h, new IntPtr(oben ? -1 : -2), 1340, 270, 760, 850, 0x0040);
    SetForegroundWindow(h);
  }
}
"@

# Zweites Signal: "Jarvis, öffne den Chat" -> eigenes Jarvis-Chat-Fenster (normales Chrome-Profil) öffnen oder nach vorn holen.
$chatSignal = 'https://homeassistant.local/local/chat.txt'
$chatSeite  = 'https://192.168.1.30:8446/'
$chatLetzter = $null

$letzter = $null
# Drittes Signal: Spricht man mit Jarvis, legt sich das Gehirn-Fenster (Jarvis Satellit) nach vorn, ohne den Fokus zu nehmen.
$hirnAdresse = 'https://192.168.1.30:8446/api/gehirn/aktiv'
$hirnVorn = $false
# Viertes: Satellit-Waechter (12.12.2026). Einmal pro Minute nur Fenstertitel pruefen. Steht das Satelliten-Fenster
# zweimal hintereinander auf einer anderen Seite (z. B. "Übersicht – Home Assistant") und ist kein Haustuer-Fenster offen,
# wird der Satellit wie gewohnt neu gestartet (satellit_starten.ps1: Vollbild links). Jeder Eingriff kommt ins Protokoll.
$satNaechste = (Get-Date).AddMinutes(1)
$satFalsch = 0
$satLog = Join-Path $PSScriptRoot 'satellit_waechter.log'
while ($true) {
    if ((Get-Date) -ge $satNaechste) {
        $satNaechste = (Get-Date).AddMinutes(1)
        try {
            $ha = @(Get-Process chrome -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match 'Home Assistant' })
            $gut = $ha | Where-Object { $_.MainWindowTitle -match 'Voice Satellite' }
            $tuer = $ha | Where-Object { $_.MainWindowTitle -match 'Haust' }
            $falsch = $ha | Where-Object { $_.MainWindowTitle -notmatch 'Voice Satellite|Haust' } |
                Where-Object { (Get-CimInstance Win32_Process -Filter "ProcessId=$($_.Id)").CommandLine -match 'JarvisSatellit' }
            if (-not $gut -and -not $tuer -and $falsch) { $satFalsch++ } else { $satFalsch = 0 }
            if ($satFalsch -ge 2) {
                Add-Content -Path $satLog -Encoding UTF8 -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') Satellit stand auf '$(@($falsch)[0].MainWindowTitle)' -> neu gestartet"
                & powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'satellit_starten.ps1')
                $satFalsch = 0
            }
        } catch { }
    }
    try {
        $z = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Headers @{ 'Cache-Control' = 'no-cache' } $hirnAdresse).Content | ConvertFrom-Json
        $aktiv = ($z.zustand -ne 'ruhe') -and ($z.alter -lt 120)
        if ($aktiv -ne $hirnVorn) {
            $h = [Vorne]::Finde('Voice Satellite')
            if ($h -ne [IntPtr]::Alex) { [Vorne]::Oben($h, $aktiv) }
            $hirnVorn = $aktiv
        }
    } catch { }
    try {
        $chatWert = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Headers @{ 'Cache-Control' = 'no-cache' } "$chatSignal`?t=$([DateTime]::Now.Ticks)").Content.Trim()
        if ($null -ne $chatLetzter -and $chatWert -ne $chatLetzter) {
            $h = [Vorne]::Finde('Jarvis Chat')
            if ($h -eq [IntPtr]::Alex) {
                Start-Process $chrome -ArgumentList '--profile-directory=Default', "--app=$chatSeite"
                for ($i = 0; $i -lt 30 -and $h -eq [IntPtr]::Alex; $i++) { Start-Sleep -Milliseconds 500; $h = [Vorne]::Finde('Jarvis Chat') }
            }
            if ($h -ne [IntPtr]::Alex) { [Vorne]::Hole($h, $true); Start-Sleep -Milliseconds 300; [Vorne]::Hole($h, $false) }
        }
        $chatLetzter = $chatWert
    } catch { }
    try {
        $wert = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Headers @{ 'Cache-Control' = 'no-cache' } "$signal`?t=$([DateTime]::Now.Ticks)").Content.Trim()
        if ($null -ne $letzter -and $wert -ne $letzter) {
            $h = [Vorne]::Finde('Haustür')
            if ($h -eq [IntPtr]::Alex) {
                Start-Process $chrome -ArgumentList "--user-data-dir=`"$profil`"", "--app=$seite"
                for ($i = 0; $i -lt 30 -and $h -eq [IntPtr]::Alex; $i++) { Start-Sleep -Milliseconds 500; $h = [Vorne]::Finde('Haustür') }
            }
            if ($h -ne [IntPtr]::Alex) {
                [Vorne]::Hole($h, $true)      # kurz "immer im Vordergrund"
                Start-Sleep -Seconds 8
                [Vorne]::Hole($h, $false)     # danach wieder normales Fenster
            }
        }
        $letzter = $wert
    } catch { }
    Start-Sleep -Seconds 1
}
