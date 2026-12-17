# sag.ps1 - liest einen Text mit der Stimme der lokalen KI am PC-Lautsprecher vor.
# Gedacht fuer die Antworten einer Coding-KI (z. B. Claude Code): Augen entlasten, zuhoeren statt lesen.
# Braucht einen Sprachserver mit Wyoming-Protokoll (z. B. Piper oder Qwen3-TTS), sonst nichts.
# Aufruf: powershell -File sag.ps1 -Text "Hallo"   oder   -Datei pfad.txt
# Nicht zwischen 22 und 7 Uhr, nicht im Privatmodus.

param([string]$Text = '', [string]$Datei = '')

# ---- Anpassen ----
$TTS_HOST   = '192.168.1.20'   # Rechner mit dem Wyoming-Sprachserver
$TTS_PORT   = 10200
$PROXY      = 'http://192.168.1.30:11435'   # optional: Gedaechtnis-Server (Privatmodus, Echo-Sperre); leer lassen, wenn nicht vorhanden
# -------------------

if ($Datei) { $Text = Get-Content -Raw -Encoding utf8 $Datei }
if (-not $Text.Trim()) { exit 0 }
$h = (Get-Date).Hour
if ($h -lt 7 -or $h -ge 22) { exit 0 }
if ($PROXY) { try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "$PROXY/privat").Content -eq 'an') { exit 0 } } catch {} }

# Markdown, Links und Emojis entfernen, damit nichts Komisches vorgelesen wird
$t = $Text -replace '\[([^\]]+)\]\([^)]+\)', '$1'
$t = $t -replace '(?m)^#+\s*', '' -replace '\*\*|__|`', '' -replace '(?m)^\s*[-*]\s+', ''
$t = $t -replace "[$([char]0xD800)-$([char]0xDFFF)]", "" -replace "[$([char]0x2600)-$([char]0x27BF)]", ""
$t = ($t -replace '\s+', ' ').Trim()
$t = 'Claude sagt: ' + $t

$utf8 = New-Object Text.UTF8Encoding($false)
$client = New-Object Net.Sockets.TcpClient($TTS_HOST, $TTS_PORT)
$client.ReceiveTimeout = 120000
$s = $client.GetStream()
$daten = $utf8.GetBytes((@{ text = $t } | ConvertTo-Json -Compress))
$kopf = $utf8.GetBytes((@{ type = 'synthesize'; data_length = $daten.Length } | ConvertTo-Json -Compress) + "`n")
$s.Write($kopf, 0, $kopf.Length); $s.Write($daten, 0, $daten.Length)

function Lies-Genau([int]$n) {
    $buf = New-Object byte[] $n; $o = 0
    while ($o -lt $n) { $r = $s.Read($buf, $o, $n - $o); if ($r -le 0) { throw 'Verbindung zu' }; $o += $r }
    return ,$buf
}
function Lies-Zeile {
    $ms = New-Object IO.MemoryStream
    while (($b = $s.ReadByte()) -ne 10) { if ($b -lt 0) { throw 'Verbindung zu' }; $ms.WriteByte($b) }
    return $utf8.GetString($ms.ToArray())
}

$pcm = New-Object IO.MemoryStream
$rate = 22050; $breite = 2; $kanaele = 1
while ($true) {
    $e = Lies-Zeile | ConvertFrom-Json
    $d = $null
    if ($e.data_length) { $d = $utf8.GetString((Lies-Genau $e.data_length)) | ConvertFrom-Json } elseif ($e.data) { $d = $e.data }
    $p = $null
    if ($e.payload_length) { $p = Lies-Genau $e.payload_length }
    if ($e.type -eq 'audio-start' -and $d) { $rate = $d.rate; $breite = $d.width; $kanaele = $d.channels }
    elseif ($e.type -eq 'audio-chunk' -and $p) { $pcm.Write($p, 0, $p.Length) }
    elseif ($e.type -eq 'audio-stop') { break }
}
$client.Close()

# WAV bauen und abspielen
$roh = $pcm.ToArray()
$wav = New-Object IO.MemoryStream
$w = New-Object IO.BinaryWriter($wav)
$w.Write([Text.Encoding]::ASCII.GetBytes('RIFF')); $w.Write([int](36 + $roh.Length)); $w.Write([Text.Encoding]::ASCII.GetBytes('WAVEfmt '))
$w.Write([int]16); $w.Write([int16]1); $w.Write([int16]$kanaele); $w.Write([int]$rate)
$w.Write([int]($rate * $kanaele * $breite)); $w.Write([int16]($kanaele * $breite)); $w.Write([int16]($breite * 8))
$w.Write([Text.Encoding]::ASCII.GetBytes('data')); $w.Write([int]$roh.Length); $w.Write($roh)
$wav.Position = 0
# Nie zwei Vorlesungen gleichzeitig (17.12.2026): warten, bis die vorige fertig ist
$m = New-Object Threading.Mutex($false, 'Global\JarvisSag')
try { [void]$m.WaitOne(180000) } catch [Threading.AbandonedMutexException] {}
# Die Sprach-KI am PC soll das Vorlesen nicht fuer die Stimme des Nutzers halten (17.12.2026)
$sek = [math]::Ceiling($roh.Length / [double]($rate * $kanaele * $breite))
if ($PROXY) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Method Post -ContentType 'application/json' -Body (@{ sekunden = $sek } | ConvertTo-Json -Compress) "$PROXY/claude_spricht" | Out-Null } catch {} }
try { (New-Object Media.SoundPlayer($wav)).PlaySync() } finally { $m.ReleaseMutex() }
