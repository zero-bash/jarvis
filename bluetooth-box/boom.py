"""Musik und Jarvis' Stimme per Bluetooth an eine Box, ohne Cloud-Dienst (19.12.2026).
Befehle nimmt der Dienst nur vom Gedaechtnis-Server mit Schluessel an; dort werden auch die Lieder geholt. Der Ton laeuft
als ein durchgehender Strom (Stille zwischen den Liedern), sonst knackt es beim Wechsel."""
import array, collections, hmac, json, os, random, re, subprocess, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ORDNER = os.path.expanduser("~/boom/")
EINST = json.load(open(ORDNER + "einstellungen.json"))   # {"quelle", "darf", "schluessel", "box"}, Rechte 600
LIEDER = ORDNER + "lieder/"
RATE, BLOCK = 48000, 3840                                # 20 ms Stereo, 16 Bit
STILLE = bytes(BLOCK)
NACHLAUF = 60                                            # so lange bleibt der Strom in einer Pause offen
PROBE = "--probe" in sys.argv                            # ohne Bluetooth: Ton geht ins Leere


def log(t):
    print(f"{time.strftime('%H:%M:%S')} {t}", flush=True)


def ruf(*a, frist=10):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=frist).stdout
    except Exception:
        return ""


class Box:
    """Verbindung zur Box: alle paar Sekunden nachsehen, bei Bedarf neu verbinden (Box war stromlos)."""
    def __init__(self):
        self.da, self.sofort = PROBE, threading.Event()
        if not PROBE:
            threading.Thread(target=self.wache, daemon=True).start()

    def wache(self):
        warte = 5
        while True:
            vorher, self.da = self.da, EINST["box"] in ruf("bluetoothctl", "devices", "Connected")
            if not self.da:
                ruf("timeout", "12", "bluetoothctl", "connect", EINST["box"], frist=15)
                self.da = EINST["box"] in ruf("bluetoothctl", "devices", "Connected")
            if self.da and not vorher:
                time.sleep(1)
                pcm = next((z for z in ruf("bluealsa-cli", "list-pcms").split() if EINST["box"].replace(":", "_") in z), "")
                if pcm:
                    ruf("bluealsa-cli", "volume", pcm, "90", "90")
            if self.da != vorher:
                log("Box verbunden" if self.da else "Box nicht verbunden")
            warte = 5 if self.da else min(warte + 5, 20)
            self.sofort.wait(warte)
            self.sofort.clear()


class Spieler:
    def __init__(self, box):
        self.box, self.k = box, threading.Condition(threading.RLock())
        self.titel, self.stelle, self.schleife, self.nr = [], 0, "", 0
        self.spielt = self.unterbrochen = False
        self.zeit = self.seit = self.getrennt = 0.0
        self.wahl = 0                 # aendert sich mit jedem neuen Lied, damit der Tonfaden umschaltet
        self.hoerbar = -1             # nr der Liste, von der wirklich Ton hinausging
        self.fehler = 0
        self.sprache, self.rede = collections.deque(), 0
        self.mehr_bis = 0.0           # Jarvis spricht: fertige Tonstuecke haben Vorrang vor der Musik
        threading.Thread(target=self.ton, daemon=True).start()

    # ---- Befehle ----
    def lage(self):
        with self.k:
            laeuft = self.spielt and self.hoerbar == self.nr
            return {"nr": self.nr, "laeuft": laeuft, "aktiv": bool(self.titel) and (self.spielt or self.unterbrochen or time.time() - self.zeit < 1800),
                    "anzahl": len(self.titel), "verbunden": self.box.da, "lied": self.titel[self.stelle]["name"] if self.titel else ""}

    def _an(self, an):
        self.spielt, self.zeit, self.getrennt = an, time.time(), 0.0
        if an and not self.box.da:
            self.box.sofort.set()
        self.k.notify_all()

    def _zu(self, i):
        self.stelle, self.wahl = i, self.wahl + 1

    def spielen(self, titel, nr):
        with self.k:
            self.titel, self.nr, self.schleife, self.unterbrochen, self.fehler = titel, nr, "", False, 0
            self._zu(0)
            self._an(True)

    def danach(self, i):
        if self.schleife == "lied":
            return i
        return i + 1 if i + 1 < len(self.titel) else (0 if self.schleife == "alles" else None)

    def sprechen(self, pcm, rate, kanaele, mehr=False):
        """Ein Satz von Jarvis: auf das Format der Box bringen, gleichmaessig laut, dann vor der Musik abspielen."""
        with self.k:
            rede = self.rede
        p = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", str(kanaele), "-i", "-", "-ar", str(RATE), "-ac", "2", "-f", "s16le", "-"],
                           input=pcm, stdout=subprocess.PIPE, timeout=20)
        a = array.array("h", p.stdout)
        if not a:
            return
        f = min(4.0, 29000 / max(1, max(a), -min(a)))
        roh = array.array("h", (int(x * f) for x in a)).tobytes()
        with self.k:
            if rede == self.rede and self.box.da:
                self.sprache.extend(roh[i:i + BLOCK].ljust(BLOCK, b"\0") for i in range(0, len(roh), BLOCK))
                self.sprache.extend([STILLE] * 8)
                self.mehr_bis = time.time() + len(self.sprache) * 0.02 + 6 if mehr else 0.0    # naechster Satz kommt gleich, Musik noch nicht
                self.k.notify_all()

    def still(self):
        self.rede += 1
        self.mehr_bis = 0.0
        self.sprache.clear()

    def befehl(self, was):
        with self.k:
            if was in ("hoert", "stopp", "anhalten"):
                self.still()
            if not self.lage()["aktiv"]:
                return {**self.lage(), "ok": False}
            if was == "hoert":                      # der Wuerfel hoert zu: sofort still
                if self.spielt:
                    self.unterbrochen, self.seit = True, time.time()
                    self._an(False)
            elif was == "fertig":
                if self.unterbrochen:
                    self.unterbrochen = False
                    self._an(True)
            elif was in ("stopp", "anhalten", "ende"):
                self.unterbrochen = False
                if self.spielt:
                    self._an(False)
                if was == "ende":
                    self.zeit = 0.0
            elif was in ("weiter", "zurueck"):
                if self.spielt or self.unterbrochen or was == "zurueck":    # nach "Stopp" heisst "weiter": weiterspielen
                    i = self.stelle + (1 if was == "weiter" else -1)
                    if i >= len(self.titel) and self.schleife != "alles":
                        self.unterbrochen = False
                        self._an(False)
                        return {**self.lage(), "ok": True}
                    self._zu(max(0, i) % len(self.titel))
                self.unterbrochen = False
                self._an(True)
            elif was.startswith("schleife_"):
                self.schleife = {"schleife_lied": "lied", "schleife_alles": "alles"}.get(was, "")
            elif was == "mischen":
                rest = self.titel[self.stelle + 1:]
                random.shuffle(rest)
                self.titel[self.stelle + 1:] = rest
            return {**self.lage(), "ok": True}

    # ---- Lieder holen und entschluesseln ----
    def holen(self, kennung):
        ziel = LIEDER + kennung
        if not os.path.exists(ziel):
            neu = f"{ziel}.{threading.get_ident()}"
            r = urllib.request.Request(EINST["quelle"] + "/lied/" + kennung, headers={"X-Schluessel": EINST["schluessel"]})
            with urllib.request.urlopen(r, timeout=20) as ein, open(neu, "wb") as aus:
                while st := ein.read(262144):
                    aus.write(st)
            os.replace(neu, ziel)
        return ziel

    def aufraeumen(self):
        with self.k:
            n = len(self.titel)
            bleibt = {self.titel[i]["id"] for i in (self.stelle - 1, self.stelle, self.stelle + 1, self.danach(self.stelle)) if i is not None and 0 <= i < n}
        for f in os.listdir(LIEDER):
            if f[:32] not in bleibt and time.time() - os.path.getmtime(LIEDER + f) > 60:
                os.remove(LIEDER + f)

    def oeffnen(self, kennung, erg):
        try:
            p = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", self.holen(kennung), "-vn", "-ar", str(RATE), "-ac", "2", "-f", "s16le", "-"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            erg["p"] = p
            erg["erster"] = p.stdout.read(BLOCK)
        except Exception as f:
            log(f"Lied nicht zu holen: {f!r}")
            erg["erster"] = b""
        if erg.get("weg"):
            self.schliessen(erg)

    @staticmethod
    def schliessen(dec):
        dec["weg"] = True
        if p := dec.pop("p", None):
            p.kill()
            p.stdout.close()
            p.wait()

    def vorholen(self, kennung):
        try:
            self.holen(kennung)
            self.aufraeumen()
        except Exception as f:
            log(f"Naechstes Lied noch nicht geholt: {f!r}")

    # ---- Ton ----
    def aus_oeffnen(self):
        if PROBE:
            return subprocess.Popen(["sh", "-c", "exec cat >/dev/null"], stdin=subprocess.PIPE, bufsize=0)
        p = subprocess.Popen(["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(RATE), "-c", "2", "--buffer-time=300000", "-D",
                              f"bluealsa:DEV={EINST['box']},PROFILE=a2dp"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        import fcntl
        fcntl.fcntl(p.stdin, 1031, 16384)            # kleiner Puffer, damit "Stopp" sofort wirkt
        return p

    @staticmethod
    def blende(b, auf):
        a = array.array("h", b)
        n = len(a) // 2
        for i in range(n):
            f = (i if auf else n - i) / n
            a[2 * i], a[2 * i + 1] = int(a[2 * i] * f), int(a[2 * i + 1] * f)
        return a.tobytes()

    def ton(self):
        aus = dec = None
        wahl, offen, vorher_laut, still_seit = -1, 0, False, 0.0
        while True:
            with self.k:
                if self.unterbrochen and time.time() - self.seit > 180:    # "fertig" kam nie an
                    self.unterbrochen = False
                    self._an(True)
                spielt, neu, kennung = self.spielt and bool(self.titel), self.wahl, self.titel[self.stelle]["id"] if self.titel else ""
                redet = bool(self.sprache) or time.time() < self.mehr_bis
                if not spielt and not redet and (aus is None or time.time() - still_seit > NACHLAUF) and not vorher_laut:
                    if aus:
                        self._zu_machen(aus)
                        aus = None
                    self.k.wait(1)
                    continue
            if redet and not self.box.da:
                with self.k:
                    self.still()
                continue
            if redet:
                spielt = False
            if spielt and not self.box.da:
                with self.k:
                    self.getrennt = self.getrennt or time.time()
                    if time.time() - self.getrennt > 20:    # laenger weg: nicht spaeter ueberraschend loslegen
                        log("Box zu lange weg, Musik angehalten")
                        self._an(False)
                time.sleep(0.2)
                continue
            self.getrennt = 0.0
            if spielt and neu != wahl:
                if dec is not None:          # auch ein noch leeres: das Lied wird gerade erst geholt
                    self.schliessen(dec)
                dec, wahl = {}, neu
                threading.Thread(target=self.oeffnen, args=(kennung, dec), daemon=True).start()
            block, laut = STILLE, False
            if spielt and dec and "erster" in dec:
                roh = dec["erster"] if dec["erster"] is not None else dec["p"].stdout.read(BLOCK)
                beginn, dec["erster"] = dec["erster"] is not None, None
                if beginn and len(roh) < BLOCK:
                    self.weiter_nach(wahl, True)
                elif len(roh) < BLOCK:
                    block = roh + bytes(BLOCK - len(roh))
                    laut = True
                    self.weiter_nach(wahl, False)
                else:
                    block, laut = roh, True
                    if beginn:
                        with self.k:
                            self.hoerbar, self.fehler = self.nr, 0
                            n = self.danach(self.stelle)
                            log(f"Lied {self.stelle + 1} von {len(self.titel)}")
                            if n is not None:
                                threading.Thread(target=self.vorholen, args=(self.titel[n]["id"],), daemon=True).start()
                    if not vorher_laut:
                        block = self.blende(block, True)
            elif vorher_laut and not spielt and dec and dec.get("p"):      # Pause: kurz ausblenden statt abreissen
                roh = dec["p"].stdout.read(BLOCK)
                block = self.blende(roh, False) if len(roh) == BLOCK else STILLE
            elif redet:
                if aus is None:                        # Box wacht erst auf, sonst fehlt der Anfang
                    with self.k:
                        self.sprache.extendleft([STILLE] * 25)
                with self.k:
                    block = self.sprache.popleft() if self.sprache else STILLE
                still_seit = time.time()
            if vorher_laut and not laut:
                still_seit = time.time()
            vorher_laut = laut
            try:
                if aus is None:
                    aus, still_seit = self.aus_oeffnen(), time.time()
                sicht = memoryview(block)
                while sicht:
                    sicht = sicht[aus.stdin.write(sicht):]
                if PROBE:
                    time.sleep(0.02)
            except (BrokenPipeError, OSError):
                self._zu_machen(aus)
                aus, self.box.da = None, PROBE
                self.box.sofort.set()
                log("Tonstrom abgerissen")
                time.sleep(0.5)

    @staticmethod
    def _zu_machen(aus):
        try:
            aus.stdin.close()
        except OSError:
            pass
        try:
            aus.wait(2)
        except subprocess.TimeoutExpired:
            aus.kill()
            aus.wait()

    def weiter_nach(self, wahl, kaputt):
        with self.k:
            if wahl != self.wahl:
                return
            self.fehler += kaputt
            n = self.danach(self.stelle)
            if kaputt and n == self.stelle:
                n = None
            if n is None or self.fehler > 3:
                self._zu(0)                  # Liste ist durch; "weiter" faengt sie von vorn an
                self._an(False)
                log("Liste zu Ende")
            else:
                self._zu(n)


BEFEHLE = ("ende", "anhalten", "nachhalten", "hoert", "fertig", "stopp", "weiter", "zurueck", "schleife_lied", "schleife_alles", "schleife_aus", "mischen")


class Seite(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, f, *a):
        pass

    def darf(self):
        return self.client_address[0] in EINST["darf"] and hmac.compare_digest((self.headers.get("X-Schluessel") or "").encode(), EINST["schluessel"].encode())

    def _json(self, d):
        roh = json.dumps(d, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(roh)))
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self):
        if not self.darf() or self.path != "/lage":
            return self.send_error(404)
        self._json(SP.lage())

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        if not self.darf() or n > (12000000 if self.path == "/sprechen" else 200000):
            return self.send_error(404)
        if self.path == "/sprechen":
            rate, kanaele = int(self.headers.get("X-Rate", 24000)), int(self.headers.get("X-Kanaele", 1))
            if not 8000 <= rate <= 48000 or kanaele not in (1, 2):
                return self.send_error(400)
            if not n:                              # Ankuendigung: gleich spricht Jarvis
                with SP.k:
                    SP.mehr_bis = time.time() + 8
                    SP.k.notify_all()
                return self._json({"ok": True})
            SP.sprechen(self.rfile.read(n), rate, kanaele, self.headers.get("X-Mehr") == "1")
            log("Jarvis spricht")
            return self._json({"ok": True})
        d = json.loads(self.rfile.read(n))
        if self.path == "/spielen":
            titel = [{"id": t["id"], "name": str(t.get("name", ""))[:100]} for t in d["titel"] if re.fullmatch(r"[0-9a-f]{32}", t["id"])]
            if not titel:
                return self.send_error(400)
            SP.spielen(titel, int(d["nr"]))
            log(f"Neue Liste, {len(titel)} Lieder")
            return self._json(SP.lage())
        if self.path == "/befehl" and d.get("befehl") in BEFEHLE:
            erg = SP.befehl(d["befehl"])
            log(f"{d['befehl']}: laeuft={erg['laeuft']} aktiv={erg['aktiv']}")
            return self._json(erg)
        self.send_error(400)


if __name__ == "__main__":
    os.makedirs(LIEDER, exist_ok=True)
    for f in os.listdir(LIEDER):
        os.remove(LIEDER + f)
    SP = Spieler(Box())
    log("bereit")
    ThreadingHTTPServer(("0.0.0.0", EINST.get("port", 8098)), Seite).serve_forever()
