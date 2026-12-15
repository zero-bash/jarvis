-- Ergaenzung zum Schema (Stand 15.12.2026). Nach schema.sql einspielen, auch auf bestehenden Installationen.
-- Mehrfach ausfuehrbar, loescht nichts.
--   docker exec -i jarvis-postgres psql -U jarvis -d jarvis < ergaenzung.sql

-- Lebensbuch: Jahr und Lebensabschnitt je Erinnerung
ALTER TABLE public.erinnerungen ADD COLUMN IF NOT EXISTS jahr integer;
ALTER TABLE public.erinnerungen ADD COLUMN IF NOT EXISTS lebensabschnitt text;

-- Faeden zwischen Erinnerungen. Gueltig wird eine Vermutung erst, wenn der Mensch sie bestaetigt.
CREATE TABLE IF NOT EXISTS public.verbindungen (
    id serial PRIMARY KEY,
    von_nr integer NOT NULL REFERENCES public.erinnerungen(id),
    nach_nr integer REFERENCES public.erinnerungen(id),
    art text NOT NULL,
    notiz text,
    status text NOT NULL DEFAULT 'vermutung' CHECK (status IN ('vermutung', 'bestaetigt')),
    datum timestamptz NOT NULL DEFAULT now(),
    still boolean NOT NULL DEFAULT false
);

-- Traumphase: moegliche Widersprueche und Protokoll der Laeufe
CREATE TABLE IF NOT EXISTS public.widersprueche (
    id serial PRIMARY KEY,
    alt_nr integer NOT NULL,
    neu_nr integer NOT NULL,
    grund text,
    aehnlichkeit real,
    status text NOT NULL DEFAULT 'offen'
        CHECK (status IN ('offen', 'neu gilt', 'alt gilt', 'beide stimmen', 'beide falsch', 'kein widerspruch')),
    gefunden timestamptz NOT NULL DEFAULT now(),
    entschieden timestamptz,
    ersatz_nr integer,
    UNIQUE (alt_nr, neu_nr)
);
-- Nachruesten auf bestehenden Installationen: vierter Knopf "Beides falsch" mit eigenem Satz
ALTER TABLE public.widersprueche ADD COLUMN IF NOT EXISTS ersatz_nr integer;
ALTER TABLE public.widersprueche DROP CONSTRAINT IF EXISTS widersprueche_status_check;
ALTER TABLE public.widersprueche ADD CONSTRAINT widersprueche_status_check
    CHECK (status IN ('offen', 'neu gilt', 'alt gilt', 'beide stimmen', 'beide falsch', 'kein widerspruch'));
CREATE TABLE IF NOT EXISTS public.traumphase_laeufe (
    id serial PRIMARY KEY,
    start timestamptz NOT NULL DEFAULT now(),
    ende timestamptz,
    geprueft integer,
    gefunden integer,
    bis_nr integer
);

-- Werkliste des Projekts. "erledigt" setzt nur der Mensch, die KI hoechstens "zur Abnahme".
CREATE TABLE IF NOT EXISTS public.agenda (
    id serial PRIMARY KEY,
    projekt text NOT NULL DEFAULT 'Jarvis',
    punkt text NOT NULL,
    status text NOT NULL DEFAULT 'offen' CHECK (status IN ('offen', 'zur Abnahme', 'erledigt', 'verworfen')),
    reihenfolge integer NOT NULL DEFAULT 100,
    angelegt timestamptz DEFAULT now(),
    erledigt_am timestamptz,
    geaendert_von text NOT NULL DEFAULT 'Claude',
    gemeldet_am timestamptz,
    nutzer_wort text
);

-- Sprach-Tagebuch: Fragen und Antworten fuer den Rueckblick
CREATE TABLE IF NOT EXISTS public.sprach_tagebuch (
    id serial PRIMARY KEY,
    zeit timestamptz NOT NULL DEFAULT now(),
    wer text NOT NULL,
    frage text NOT NULL,
    antwort text NOT NULL,
    bedeutung public.vector(1024),
    archiviert boolean NOT NULL DEFAULT false
);

-- Unterbrechungsbericht: was beim Neuladen gerade lief
CREATE TABLE IF NOT EXISTS public.unterbrechungen (
    id serial PRIMARY KEY,
    zeit timestamptz NOT NULL DEFAULT now(),
    quelle text,
    zustand text,
    grund text,
    verlauf text,
    antwort text,
    erinnerungen text
);

-- Formulierungen, die in jeder Antwort ersetzt werden (falsch -> richtig)
CREATE TABLE IF NOT EXISTS public.formulierungen (
    id serial PRIMARY KEY,
    falsch text NOT NULL UNIQUE,
    richtig text NOT NULL,
    aktiv boolean NOT NULL DEFAULT true,
    datum date NOT NULL DEFAULT CURRENT_DATE,
    notiz text
);
