--
-- PostgreSQL database dump
--


-- Dumped from database version 17.12 (Debian 17.12-1.pgdg12+1)
-- Dumped by pg_dump version 17.12 (Debian 17.12-1.pgdg12+1)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;


--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: aussprache; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.aussprache (
    wort text NOT NULL,
    sprich text NOT NULL,
    aktiv boolean DEFAULT true,
    datum timestamp with time zone DEFAULT now()
);


--
-- Name: einstellungen; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.einstellungen (
    name text NOT NULL,
    wert text,
    datum timestamp with time zone DEFAULT now()
);


--
-- Name: erinnerungen; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.erinnerungen (
    id bigint NOT NULL,
    inhalt text NOT NULL,
    art text NOT NULL,
    quelle text NOT NULL,
    datum timestamp with time zone DEFAULT now() NOT NULL,
    bedeutung public.vector(1024) NOT NULL,
    aktiv boolean DEFAULT true NOT NULL,
    kern boolean DEFAULT false NOT NULL,
    privat boolean DEFAULT false NOT NULL,
    CONSTRAINT erinnerungen_art_check CHECK ((art = ANY (ARRAY['Tatsache'::text, 'Vermutung'::text, 'Schlussfolgerung'::text])))
);


--
-- Name: erinnerungen_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.erinnerungen_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: erinnerungen_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.erinnerungen_id_seq OWNED BY public.erinnerungen.id;


--
-- Name: gespraeche; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gespraeche (
    id integer NOT NULL,
    zeit timestamp with time zone DEFAULT now() NOT NULL,
    text text NOT NULL,
    aktiv boolean DEFAULT true NOT NULL
);


--
-- Name: gespraeche_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gespraeche_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gespraeche_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gespraeche_id_seq OWNED BY public.gespraeche.id;


--
-- Name: korrekturen; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.korrekturen (
    id bigint NOT NULL,
    falsch text NOT NULL,
    richtig text NOT NULL,
    nur_als_ort boolean DEFAULT false NOT NULL,
    aktiv boolean DEFAULT true NOT NULL,
    datum timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: korrekturen_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.korrekturen_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: korrekturen_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.korrekturen_id_seq OWNED BY public.korrekturen.id;


--
-- Name: erinnerungen id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.erinnerungen ALTER COLUMN id SET DEFAULT nextval('public.erinnerungen_id_seq'::regclass);


--
-- Name: gespraeche id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gespraeche ALTER COLUMN id SET DEFAULT nextval('public.gespraeche_id_seq'::regclass);


--
-- Name: korrekturen id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.korrekturen ALTER COLUMN id SET DEFAULT nextval('public.korrekturen_id_seq'::regclass);


--
-- Name: aussprache aussprache_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.aussprache
    ADD CONSTRAINT aussprache_pkey PRIMARY KEY (wort);


--
-- Name: einstellungen einstellungen_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.einstellungen
    ADD CONSTRAINT einstellungen_pkey PRIMARY KEY (name);


--
-- Name: erinnerungen erinnerungen_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.erinnerungen
    ADD CONSTRAINT erinnerungen_pkey PRIMARY KEY (id);


--
-- Name: gespraeche gespraeche_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gespraeche
    ADD CONSTRAINT gespraeche_pkey PRIMARY KEY (id);


--
-- Name: korrekturen korrekturen_falsch_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.korrekturen
    ADD CONSTRAINT korrekturen_falsch_key UNIQUE (falsch);


--
-- Name: korrekturen korrekturen_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.korrekturen
    ADD CONSTRAINT korrekturen_pkey PRIMARY KEY (id);


--
-- PostgreSQL database dump complete
--


