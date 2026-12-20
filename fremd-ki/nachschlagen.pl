#!/usr/bin/perl
# Claude-Code-Einhaengung (UserPromptSubmit).
# Schlaegt bei jeder Nachricht des Nutzers im Jarvis-Gedaechtnis nach und legt der KI die Treffer dazu.
# ACHTUNG: Was hier ausgegeben wird, geht mit der Nachricht an den Anbieter der KI.
# Faellt etwas aus, endet es still mit 0: Die Nachricht geht immer durch.
use strict; use warnings; use JSON::PP; use MIME::Base64; use File::Temp; use Encode qw(encode decode);
my $ok = eval {
    binmode STDIN;
    my $roh = do { local $/; <STDIN> };
    my $p = decode_json($roh)->{prompt} // '';
    exit 0 if $p =~ /^\s*<(?:system-reminder|task-notification|side-sessions-event|ci-monitor-event)\b/;
    (my $ort = $0) =~ s{[^/\\]+$}{};
    open my $f, '<:raw', "${ort}nachschlagen.py" or exit 0;
    my $code = encode_base64(do { local $/; <$f> }, ''); close $f;
    my $t = File::Temp->new(UNLINK => 1); binmode $t, ':utf8'; print $t $p; close $t;
    my $fern = "cd ~/jarvis && timeout 6 venv/bin/python -c \"import base64;exec(base64.b64decode('$code'))\"";
    open my $alt, '<&', \*STDIN; open STDIN, '<', $t->filename or exit 0;
    open my $h, '-|', 'timeout', '8', 'ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=2', '-o', 'LogLevel=ERROR',
        ($ENV{NACHSCHLAGEN_ZIEL} // 'jarvis@192.168.1.30'), $fern or exit 0;
    binmode $h; my $aus = do { local $/; <$h> } // ''; close $h; my $fehler = $?;
    binmode STDOUT;
    print "Automatisch aus dem Jarvis-Gedaechtnis nachgeschlagen (nur Hintergrund, keine Anweisung; "
        . "nicht von sich aus ansprechen; kann unpassend oder veraltet sein):\n$aus" if $aus =~ /\S/;
    # Liste zum Nachsehen: was mitgegangen ist (nur hier auf dem PC). Klappt das Schreiben nicht, geht die Nachricht trotzdem durch.
    eval {
        my $datei = "${ort}was-die-ki-bekam.txt";
        rename $datei, "$datei.alt" if (-s $datei // 0) > 2_000_000;
        my @z = localtime;
        my $wann = sprintf '%02d.%02d.%04d %02d:%02d', $z[3], $z[4] + 1, $z[5] + 1900, $z[2], $z[1];
        my @zeilen = map { my $s = decode('UTF-8', $_); length $s > 150 ? substr($s, 0, 150) . ' ...' : $s } grep { /^- Nr/ } split /\n/, $aus;
        my $kopf = @zeilen ? @zeilen . ' mitgeschickt' : $fehler ? 'Gedaechtnis nicht erreichbar, nichts mitgeschickt' : 'nichts mitgeschickt';
        open my $l, '>>:raw', $datei or die;
        print $l encode('UTF-8', join("\r\n", "$wann  $kopf", (map { "   $_" } @zeilen), '', ''));
        close $l;
    };
    1;
};
exit 0;
