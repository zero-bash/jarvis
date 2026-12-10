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
    IntPtr gefunden = IntPtr.Zero;
    EnumWindows((h, l) => { if (!IsWindowVisible(h)) return true; var s = new StringBuilder(256); GetWindowText(h, s, 256);
      if (s.ToString().IndexOf(teil, StringComparison.OrdinalIgnoreCase) >= 0) { gefunden = h; return false; } return true; }, IntPtr.Zero);
    return gefunden;
  }
  public static void Hole(IntPtr h, bool oben) {
    ShowWindow(h, 9);
    keybd_event(0x12, 0, 0, UIntPtr.Zero); keybd_event(0x12, 0, 2, UIntPtr.Zero);
    SetWindowPos(h, new IntPtr(oben ? -1 : -2), 1340, 270, 760, 850, 0x0040);
    SetForegroundWindow(h);
  }
}
"@

$letzter = $null
while ($true) {
    try {
        $wert = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Headers @{ 'Cache-Control' = 'no-cache' } "$signal`?t=$([DateTime]::Now.Ticks)").Content.Trim()
        if ($null -ne $letzter -and $wert -ne $letzter) {
            $h = [Vorne]::Finde('Haustür')
            if ($h -eq [IntPtr]::Zero) {
                Start-Process $chrome -ArgumentList "--user-data-dir=`"$profil`"", "--app=$seite"
                for ($i = 0; $i -lt 30 -and $h -eq [IntPtr]::Zero; $i++) { Start-Sleep -Milliseconds 500; $h = [Vorne]::Finde('Haustür') }
            }
            if ($h -ne [IntPtr]::Zero) {
                [Vorne]::Hole($h, $true)      # kurz "immer im Vordergrund"
                Start-Sleep -Seconds 8
                [Vorne]::Hole($h, $false)     # danach wieder normales Fenster
            }
        }
        $letzter = $wert
    } catch { }
    Start-Sleep -Seconds 2
}
