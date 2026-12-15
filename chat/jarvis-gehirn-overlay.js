// Jarvis-Gehirn statt bunter Leiste (Version 2): legt sich nur während eines Gesprächs über die Home-Assistant-Seite.
// Reines Hör-Fenster: Text und Leiste des Satelliten werden ausgeblendet, solange das Gehirn zu sehen ist.
// Fängt NIE Klicks ab (pointer-events: none), damit Startknopf und Satellit immer bedienbar bleiben.
// Liest nur die Zustands-Klassen der Leiste (#voice-satellite-ui .vs-rainbow-bar), ändert nichts am Satelliten selbst.
(() => {
  if (window.__jarvisGehirn7) return;
  window.__jarvisGehirn7 = true;
  const melden = was => { try { fetch("https://192.168.1.30:8446/gesund?gehirn=" + was, { mode: "no-cors", cache: "no-store" }).catch(() => {}); } catch (e) {} };
  melden("geladen-v12" + (location.pathname.startsWith("/voice-satellite") ? "-satellit" : "-andere-seite"));
  const ADRESSE = "https://192.168.1.30:8446/gehirn";
  if (location.pathname.startsWith("/voice-satellite")) melden("ruhe");   // 15.12.2026: nach F5 ist der Satellit ruhig, sonst bleibt "denken" beim Waechter haengen
    const ZUSTAND = { listening: "zuhoeren", processing: "denken", speaking: "sprechen" };   // "connecting" bewusst nicht
  let huelle = null, rahmen = null, bereit = false, ausblenden = null, letzter = "ruhe", pegelUhr = null;

  const stil = document.createElement("style");
  stil.textContent = `
    #jarvis-hirn-huelle { position: fixed; inset: 0; z-index: 10000; background: #020304; opacity: 0; visibility: hidden;
      pointer-events: none !important; transition: opacity .45s ease, visibility 0s linear .45s; }
    #jarvis-hirn-huelle.an { opacity: 1; visibility: visible; transition: opacity .45s ease, visibility 0s; }
    #jarvis-hirn-huelle iframe { width: 100%; height: 100%; border: 0; display: block; pointer-events: none !important; }
    body.jarvis-hirn-an #voice-satellite-ui .vs-rainbow-bar { opacity: 0 !important; }
    html:has(body.jarvis-hirn-an), body.jarvis-hirn-an { overflow: hidden !important; scrollbar-width: none !important; }
    html:has(body.jarvis-hirn-an)::-webkit-scrollbar, body.jarvis-hirn-an::-webkit-scrollbar, body.jarvis-hirn-an #voice-satellite-ui *::-webkit-scrollbar { display: none !important; width: 0 !important; }
    body.jarvis-hirn-an #voice-satellite-ui :is(.vs-chat-container, .vs-thinking-dots, .vs-blur-overlay) { visibility: hidden !important; }
    #voice-satellite-ui .vs-start-btn { z-index: 10005 !important; }
    /* alte, im Browser zwischengespeicherte Gehirn-Versionen unsichtbar machen */
    #jarvis-gehirn-huelle, #jarvis-gehirn-chat { display: none !important; }
    body.jarvis-gehirn-an #voice-satellite-ui > .vs-start-btn, body.jarvis-gehirn-an #voice-satellite-ui .vs-start-btn { visibility: visible !important; }`;
  document.head.appendChild(stil);

  function bauen() {
    if (huelle) return;
    huelle = document.createElement("div");
    huelle.id = "jarvis-hirn-huelle";
    rahmen = document.createElement("iframe");
    rahmen.src = ADRESSE;
    rahmen.title = "Jarvis Gehirn";
    rahmen.tabIndex = -1;
    rahmen.onload = () => { bereit = true; senden({ zustand: letzter }); };
    huelle.appendChild(rahmen);
    document.body.append(huelle);
  }

  function senden(d) {
    try { if (bereit && rahmen && rahmen.contentWindow) rahmen.contentWindow.postMessage({ jarvisGehirn: 1, ...d }, new URL(ADRESSE).origin); } catch (e) {}
  }

  const leiste = () => document.querySelector("#voice-satellite-ui .vs-rainbow-bar");

  function zeigen(an) {
    if (!huelle) return;
    if (an && !bereit) an = false;   // Gehirn-Seite (.52) nicht geladen: nichts verdecken, Satellit bleibt wie immer
    huelle.classList.toggle("an", an);
    document.body.classList.toggle("jarvis-hirn-an", an);
    if (an && !pegelUhr) pegelUhr = setInterval(() => {
      const l = leiste();
      senden({ pegel: l ? parseFloat(getComputedStyle(l).getPropertyValue("--vs-audio-level")) || 0 : 0 });
    }, 80);
    if (!an) { clearInterval(pegelUhr); pegelUhr = null; }
  }

  // Gesprochene Begruessung ("Ja?" in der Stimme des Assistenten), zufaellig eine von vier, direkt beim Weckwort
  const GRUESSE = ["jp_3.mp3", "jp_4.mp3", "jp_5.mp3", "jp_6.mp3"];
  let letzteAktiv = 0;
  function gruessen() {
    try {
      const a = new Audio("/voice_satellite/sounds/" + GRUESSE[Math.floor(Math.random() * GRUESSE.length)]);
      a.play().then(() => melden("gruss")).catch(e => melden("gruss-fehler-" + (e && e.name)));
    } catch (e) { melden("gruss-fehler"); }
  }

  function pruefen() {
    try {
      const l = leiste();
      if (!l) return;
      // Startknopf, Fehler oder Verbindungsaufbau des Satelliten haben immer Vorrang: dann kein Gehirn.
      const start = document.querySelector("#voice-satellite-ui .vs-start-btn");
      const startSichtbar = start && start.offsetParent !== null && getComputedStyle(start).display !== "none" && getComputedStyle(start).visibility !== "hidden";
      const stoerung = startSichtbar || l.classList.contains("error-mode") || l.classList.contains("connecting");
      const art = !stoerung && l.classList.contains("visible") ? Object.keys(ZUSTAND).find(k => l.classList.contains(k)) : null;
      const z = art ? ZUSTAND[art] : "ruhe";
      clearTimeout(ausblenden);
      if (z === "denken" || z === "sprechen") { bauen(); zeigen(true); }
      else if (z === "zuhoeren") {   // Zuhören zeigt das Gehirn; hört der Satellit nur still weiter (Dauer-Sitzung), nach 10 s ausblenden
        bauen(); zeigen(true);
        ausblenden = setTimeout(() => zeigen(false), 10000);
      }
      else ausblenden = setTimeout(() => zeigen(false), 1500);
      if (z === "denken" || z === "sprechen") letzteAktiv = Date.now();
      if (z !== letzter) {
        // Begruessung nach dem Weckwort: nur wenn vorher Ruhe war, nicht beim Weiterhoeren nach einer Antwort
        if (z === "zuhoeren" && letzter === "ruhe" && Date.now() - letzteAktiv > 4000) gruessen();
        letzter = z; senden({ zustand: z }); melden(z);
      }
    } catch (e) { console.warn("Jarvis-Gehirn:", e); }
  }

  // Das " ?" am Antwortende ist nur das Weiterhör-Signal für Home Assistant: in der Anzeige ausblenden.
  const textPutzer = new MutationObserver(liste => {
    for (const m of liste) {
      const knoten = m.type === "characterData" ? [m.target] : [...m.addedNodes];
      for (const k of knoten) {
        const w = document.createTreeWalker(k, NodeFilter.SHOW_TEXT);
        for (let t = k.nodeType === 3 ? k : w.nextNode(); t; t = w.nextNode()) {
          if (/[.!…]\s+\?\s*$/.test(t.nodeValue)) t.nodeValue = t.nodeValue.replace(/\s+\?\s*$/, "");
        }
      }
    }
  });
  const ui = setInterval(() => {
    const u = document.getElementById("voice-satellite-ui");
    if (u) { clearInterval(ui); textPutzer.observe(u, { childList: true, subtree: true, characterData: true }); }
  }, 1000);

  const beobachter = new MutationObserver(pruefen);
  let beobachtet = null;
  setInterval(pruefen, 2000);   // Startknopf und Fehler auch ohne Klassenwechsel der Leiste bemerken
  setInterval(() => {   // Leiste kann neu entstehen (Seitenwechsel): immer die aktuelle beobachten
    const l = leiste();
    if (l && l !== beobachtet) { beobachter.disconnect(); beobachter.observe(l, { attributes: true, attributeFilter: ["class"] }); beobachtet = l; pruefen(); }
  }, 1000);
  document.addEventListener("keydown", e => { if (e.key === "Escape") zeigen(false); });
})();

// Claude-Fenster (14.12.2026, Wunsch des Nutzers): Geht eine Sprachfrage an Claude, oeffnet sich sofort ein Chatfenster
// ueber der Home-Assistant-Seite, direkt im richtigen Gespraech (Code gegenlesen, Ja/Nein nur per Knopf im Fenster).
// Fragt nur eine Nummer und eine Gespraechs-Nummer ab; schliessen mit dem X oder der Esc-Taste.
(() => {
  if (window.__jarvisFenster1) return;
  window.__jarvisFenster1 = true;
  const BASIS = "https://192.168.1.30:8446";
  let gesehen = null, fenster = null;
  const stil = document.createElement("style");
  stil.textContent = `
    #jarvis-claude-fenster { position: fixed; inset: 4vh 4vw; z-index: 10020; display: flex; flex-direction: column;
      background: #14161b; border: 1px solid #c9a227; border-radius: 12px; box-shadow: 0 10px 50px rgba(0,0,0,.7); overflow: hidden; }
    #jarvis-claude-fenster .kopf { display: flex; align-items: center; gap: 10px; padding: 8px 14px; background: #1d1a10;
      color: #e0c35a; font: 600 14px system-ui, sans-serif; }
    #jarvis-claude-fenster .kopf button { margin-left: auto; background: none; border: 0; color: #e0c35a; font-size: 22px; cursor: pointer; }
    #jarvis-claude-fenster iframe { flex: 1; width: 100%; border: 0; background: #14161b; }`;
  document.head.appendChild(stil);
  function zu() { if (fenster) { fenster.remove(); fenster = null; } }
  function auf(gid, zeit) {
    zu();
    fenster = document.createElement("div");
    fenster.id = "jarvis-claude-fenster";
    const kopf = document.createElement("div");
    kopf.className = "kopf";
    kopf.textContent = "Claude über Jarvis";
    const x = document.createElement("button");
    x.textContent = "✕"; x.title = "Schließen"; x.onclick = zu;
    kopf.appendChild(x);
    const f = document.createElement("iframe");
    f.src = BASIS + "/?gespraech=" + gid + "&warten=1&seit=" + zeit;
    f.title = "Claude über Jarvis";
    fenster.append(kopf, f);
    document.body.append(fenster);
  }
  async function fragen() {
    try {
      const r = await fetch(BASIS + "/api/fenster", { cache: "no-store" });
      const d = await r.json();
      if (gesehen === null) { gesehen = d.nr; return; }   // beim Laden alte Signale nicht erneut oeffnen
      if (d.nr > gesehen) {
        gesehen = d.nr;
        if (d.gid && Date.now() / 1000 - d.zeit < 180) auf(d.gid, d.zeit);
      }
    } catch (e) {}
  }
  fragen();
  setInterval(fragen, 1500);
  document.addEventListener("keydown", e => { if (e.key === "Escape") zu(); });
})();

// Zeitmessung je Station (14.12.2026, Vorschlag aus einem Zweitgutachten): misst nur mit, aendert nichts am Ablauf.
// Die Satelliten-Karte meldet jedes Ereignis an window.__jzeit; der Start der Tonausgabe wird ueber play() erfasst.
(() => {
  if (window.__jarvisZeit1) return;
  window.__jarvisZeit1 = true;
  const ZIEL = "https://192.168.1.30:8446/api/zeitmessung";
  let lauf = null;
  const jetzt = () => performance.now();
  function senden() {
    if (!lauf || lauf.gesendet || !lauf["stt-vad-end"]) return;
    lauf.gesendet = true;
    const t = lauf, d = (a, b) => (t[a] != null && t[b] != null) ? Math.round(t[b] - t[a]) : null;
    const werte = {
      whisper_ms: d("stt-vad-end", "stt-end"),
      denken_bis_erstes_wort_ms: d("stt-end", "intent-progress"),
      denken_gesamt_ms: d("stt-end", "intent-end"),
      stimme_ms: d("intent-end", "tts-end"),
      bis_ton_ms: d("stt-vad-end", "ton"),
      text: (t.text || "").slice(0, 80)
    };
    try { navigator.sendBeacon(ZIEL, JSON.stringify(werte)); } catch (e) {}
  }
  window.__jzeit = (art, daten) => {
    try {
      if (art === "run-start") { lauf = { start: jetzt() }; return; }
      if (!lauf) return;
      if (lauf[art] == null) lauf[art] = jetzt();
      if (art === "stt-end" && daten && daten.stt_output) lauf.text = daten.stt_output.text || "";
      if (art === "run-end") setTimeout(senden, 15000);   // falls kein Ton kommt
    } catch (e) {}
  };
  const altPlay = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...args) {
    try {
      if (lauf && lauf["tts-start"] != null && lauf.ton == null) {
        lauf.ton = jetzt();
        setTimeout(senden, 50);
      }
    } catch (e) {}
    return altPlay.apply(this, args);
  };
})();
