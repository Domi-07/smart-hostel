-- Schema-only bootstrap for a new, empty Smart Hostel database.
-- Includes table structure and indexes, but no application rows.
--
-- PostgreSQL database dump
--


-- Dumped from database version 18.6
-- Dumped by pg_dump version 18.6

-- Started on 2026-10-29 14:13:41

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

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- TOC entry 226 (class 1259 OID 16496)
-- Name: bookings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.bookings (
    id integer NOT NULL,
    student_id integer,
    room_id integer,
    check_in date NOT NULL,
    check_out date,
    status character varying(20) DEFAULT 'active'::character varying
);


--
-- TOC entry 225 (class 1259 OID 16495)
-- Name: bookings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.bookings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5162 (class 0 OID 0)
-- Dependencies: 225
-- Name: bookings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.bookings_id_seq OWNED BY public.bookings.id;


--
-- TOC entry 229 (class 1259 OID 16538)
-- Name: email_registration_verifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.email_registration_verifications (
    email character varying(254) NOT NULL,
    full_name character varying(120) NOT NULL,
    phone character varying(24) NOT NULL,
    password_hash text NOT NULL,
    code_hash character(64) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    last_sent_at timestamp with time zone NOT NULL,
    window_started_at timestamp with time zone NOT NULL,
    send_count integer DEFAULT 1 NOT NULL,
    attempts integer DEFAULT 0 NOT NULL
);

CREATE TABLE public.password_reset_verifications (
    email character varying(254) NOT NULL PRIMARY KEY,
    code_hash character(64) NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    last_sent_at timestamp with time zone NOT NULL,
    attempts integer DEFAULT 0 NOT NULL
);


--
-- TOC entry 242 (class 1259 OID 24985)
-- Name: gateway_payment_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gateway_payment_attempts (
    order_id character varying(72) NOT NULL,
    student_id integer NOT NULL,
    booking_id integer NOT NULL,
    amount numeric(12,2) NOT NULL,
    provider_payment_id character varying(64),
    status character varying(20) DEFAULT 'pending'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- TOC entry 232 (class 1259 OID 24607)
-- Name: hostel_announcements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_announcements (
    id bigint NOT NULL,
    title character varying(160) NOT NULL,
    body text NOT NULL,
    importance character varying(16) DEFAULT 'info'::character varying NOT NULL,
    published boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- TOC entry 231 (class 1259 OID 24606)
-- Name: hostel_announcements_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.hostel_announcements_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5163 (class 0 OID 0)
-- Dependencies: 231
-- Name: hostel_announcements_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.hostel_announcements_id_seq OWNED BY public.hostel_announcements.id;


--
-- TOC entry 237 (class 1259 OID 24658)
-- Name: hostel_application_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_application_events (
    id bigint NOT NULL,
    application_id character varying(24) NOT NULL,
    user_id integer,
    status character varying(24) NOT NULL,
    note text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- TOC entry 236 (class 1259 OID 24657)
-- Name: hostel_application_events_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.hostel_application_events_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5164 (class 0 OID 0)
-- Dependencies: 236
-- Name: hostel_application_events_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.hostel_application_events_id_seq OWNED BY public.hostel_application_events.id;


--
-- TOC entry 230 (class 1259 OID 24576)
-- Name: hostel_applications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_applications (
    id character varying(24) NOT NULL,
    user_id integer,
    full_name character varying(120) NOT NULL,
    iin character(12) NOT NULL,
    email character varying(254) NOT NULL,
    phone character varying(24) NOT NULL,
    university character varying(180) NOT NULL,
    program character varying(140) NOT NULL,
    study_year smallint NOT NULL,
    origin_city character varying(100) NOT NULL,
    category_key character varying(32) NOT NULL,
    priority_group smallint NOT NULL,
    documents_json jsonb NOT NULL,
    status character varying(24) DEFAULT 'new'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    guardian_submission character varying(16)
);


--
-- TOC entry 241 (class 1259 OID 24960)
-- Name: hostel_notifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_notifications (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    category character varying(24) NOT NULL,
    title character varying(160) NOT NULL,
    message text NOT NULL,
    link character varying(255) DEFAULT '/student'::character varying NOT NULL,
    is_read boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- TOC entry 240 (class 1259 OID 24959)
-- Name: hostel_notifications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.hostel_notifications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5165 (class 0 OID 0)
-- Dependencies: 240
-- Name: hostel_notifications_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.hostel_notifications_id_seq OWNED BY public.hostel_notifications.id;


--
-- TOC entry 235 (class 1259 OID 24648)
-- Name: hostel_portal_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_portal_settings (
    setting_key character varying(48) NOT NULL,
    setting_value character varying(32) NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- TOC entry 239 (class 1259 OID 24932)
-- Name: hostel_support_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_support_messages (
    id bigint NOT NULL,
    ticket_id bigint NOT NULL,
    sender_role character varying(16) NOT NULL,
    sender_id integer,
    message text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    legacy_key character varying(80)
);


--
-- TOC entry 238 (class 1259 OID 24931)
-- Name: hostel_support_messages_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.hostel_support_messages_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5166 (class 0 OID 0)
-- Dependencies: 238
-- Name: hostel_support_messages_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.hostel_support_messages_id_seq OWNED BY public.hostel_support_messages.id;


--
-- TOC entry 234 (class 1259 OID 24625)
-- Name: hostel_support_tickets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.hostel_support_tickets (
    id bigint NOT NULL,
    user_id integer,
    category character varying(24) NOT NULL,
    message text NOT NULL,
    status character varying(24) DEFAULT 'new'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    admin_reply text,
    replied_at timestamp with time zone
);


--
-- TOC entry 233 (class 1259 OID 24624)
-- Name: hostel_support_tickets_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.hostel_support_tickets_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5167 (class 0 OID 0)
-- Dependencies: 233
-- Name: hostel_support_tickets_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.hostel_support_tickets_id_seq OWNED BY public.hostel_support_tickets.id;


--
-- TOC entry 228 (class 1259 OID 16516)
-- Name: payments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payments (
    id integer NOT NULL,
    student_id integer,
    booking_id integer,
    amount numeric(10,2) NOT NULL,
    payment_date timestamp without time zone DEFAULT CURRENT_TIMESTAMP,
    status character varying(20) DEFAULT 'pending'::character varying,
    provider character varying(32),
    provider_order_id character varying(72),
    provider_payment_id character varying(64),
    is_test boolean DEFAULT false NOT NULL
);


--
-- TOC entry 227 (class 1259 OID 16515)
-- Name: payments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.payments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5168 (class 0 OID 0)
-- Dependencies: 227
-- Name: payments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.payments_id_seq OWNED BY public.payments.id;


--
-- TOC entry 222 (class 1259 OID 16464)
-- Name: rooms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rooms (
    id integer NOT NULL,
    room_number character varying(20) NOT NULL,
    floor integer NOT NULL,
    capacity integer NOT NULL,
    status character varying(20) DEFAULT 'available'::character varying,
    price numeric(10,2) DEFAULT 50000
);


--
-- TOC entry 221 (class 1259 OID 16463)
-- Name: rooms_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.rooms_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5169 (class 0 OID 0)
-- Dependencies: 221
-- Name: rooms_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.rooms_id_seq OWNED BY public.rooms.id;


--
-- TOC entry 224 (class 1259 OID 16478)
-- Name: students; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.students (
    id integer NOT NULL,
    user_id integer,
    phone character varying(20),
    room_id integer
);


--
-- TOC entry 223 (class 1259 OID 16477)
-- Name: students_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.students_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5170 (class 0 OID 0)
-- Dependencies: 223
-- Name: students_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.students_id_seq OWNED BY public.students.id;


--
-- TOC entry 220 (class 1259 OID 16447)
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id integer NOT NULL,
    full_name character varying(100) NOT NULL,
    email character varying(100) NOT NULL,
    password_hash text NOT NULL,
    role character varying(20) DEFAULT 'student'::character varying,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP
);


--
-- TOC entry 219 (class 1259 OID 16446)
-- Name: users_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- TOC entry 5171 (class 0 OID 0)
-- Dependencies: 219
-- Name: users_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.users_id_seq OWNED BY public.users.id;


--
-- TOC entry 4924 (class 2604 OID 16499)
-- Name: bookings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookings ALTER COLUMN id SET DEFAULT nextval('public.bookings_id_seq'::regclass);


--
-- TOC entry 4934 (class 2604 OID 24610)
-- Name: hostel_announcements id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_announcements ALTER COLUMN id SET DEFAULT nextval('public.hostel_announcements_id_seq'::regclass);


--
-- TOC entry 4943 (class 2604 OID 24661)
-- Name: hostel_application_events id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_application_events ALTER COLUMN id SET DEFAULT nextval('public.hostel_application_events_id_seq'::regclass);


--
-- TOC entry 4948 (class 2604 OID 24963)
-- Name: hostel_notifications id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_notifications ALTER COLUMN id SET DEFAULT nextval('public.hostel_notifications_id_seq'::regclass);


--
-- TOC entry 4946 (class 2604 OID 24935)
-- Name: hostel_support_messages id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_messages ALTER COLUMN id SET DEFAULT nextval('public.hostel_support_messages_id_seq'::regclass);


--
-- TOC entry 4938 (class 2604 OID 24628)
-- Name: hostel_support_tickets id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_tickets ALTER COLUMN id SET DEFAULT nextval('public.hostel_support_tickets_id_seq'::regclass);


--
-- TOC entry 4926 (class 2604 OID 16519)
-- Name: payments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments ALTER COLUMN id SET DEFAULT nextval('public.payments_id_seq'::regclass);


--
-- TOC entry 4920 (class 2604 OID 16467)
-- Name: rooms id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms ALTER COLUMN id SET DEFAULT nextval('public.rooms_id_seq'::regclass);


--
-- TOC entry 4923 (class 2604 OID 16481)
-- Name: students id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students ALTER COLUMN id SET DEFAULT nextval('public.students_id_seq'::regclass);


--
-- TOC entry 4917 (class 2604 OID 16450)
-- Name: users id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users ALTER COLUMN id SET DEFAULT nextval('public.users_id_seq'::regclass);


--
-- TOC entry 4966 (class 2606 OID 16504)
-- Name: bookings bookings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookings
    ADD CONSTRAINT bookings_pkey PRIMARY KEY (id);


--
-- TOC entry 4970 (class 2606 OID 16556)
-- Name: email_registration_verifications email_registration_verifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_registration_verifications
    ADD CONSTRAINT email_registration_verifications_pkey PRIMARY KEY (email);


--
-- TOC entry 4994 (class 2606 OID 24999)
-- Name: gateway_payment_attempts gateway_payment_attempts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gateway_payment_attempts
    ADD CONSTRAINT gateway_payment_attempts_pkey PRIMARY KEY (order_id);


--
-- TOC entry 4976 (class 2606 OID 24623)
-- Name: hostel_announcements hostel_announcements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_announcements
    ADD CONSTRAINT hostel_announcements_pkey PRIMARY KEY (id);


--
-- TOC entry 4983 (class 2606 OID 24672)
-- Name: hostel_application_events hostel_application_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_application_events
    ADD CONSTRAINT hostel_application_events_pkey PRIMARY KEY (id);


--
-- TOC entry 4972 (class 2606 OID 24598)
-- Name: hostel_applications hostel_applications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_applications
    ADD CONSTRAINT hostel_applications_pkey PRIMARY KEY (id);


--
-- TOC entry 4991 (class 2606 OID 24978)
-- Name: hostel_notifications hostel_notifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_notifications
    ADD CONSTRAINT hostel_notifications_pkey PRIMARY KEY (id);


--
-- TOC entry 4981 (class 2606 OID 24656)
-- Name: hostel_portal_settings hostel_portal_settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_portal_settings
    ADD CONSTRAINT hostel_portal_settings_pkey PRIMARY KEY (setting_key);


--
-- TOC entry 4986 (class 2606 OID 24947)
-- Name: hostel_support_messages hostel_support_messages_legacy_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_messages
    ADD CONSTRAINT hostel_support_messages_legacy_key_key UNIQUE (legacy_key);


--
-- TOC entry 4988 (class 2606 OID 24945)
-- Name: hostel_support_messages hostel_support_messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_messages
    ADD CONSTRAINT hostel_support_messages_pkey PRIMARY KEY (id);


--
-- TOC entry 4978 (class 2606 OID 24641)
-- Name: hostel_support_tickets hostel_support_tickets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_tickets
    ADD CONSTRAINT hostel_support_tickets_pkey PRIMARY KEY (id);


--
-- TOC entry 4968 (class 2606 OID 16525)
-- Name: payments payments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_pkey PRIMARY KEY (id);


--
-- TOC entry 4960 (class 2606 OID 16474)
-- Name: rooms rooms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_pkey PRIMARY KEY (id);


--
-- TOC entry 4962 (class 2606 OID 16476)
-- Name: rooms rooms_room_number_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_room_number_key UNIQUE (room_number);


--
-- TOC entry 4964 (class 2606 OID 16484)
-- Name: students students_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_pkey PRIMARY KEY (id);


--
-- TOC entry 4956 (class 2606 OID 16462)
-- Name: users users_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_email_key UNIQUE (email);


--
-- TOC entry 4958 (class 2606 OID 16460)
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- TOC entry 4995 (class 1259 OID 25010)
-- Name: ix_gateway_payment_attempts_booking; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_gateway_payment_attempts_booking ON public.gateway_payment_attempts USING btree (booking_id, created_at DESC);


--
-- TOC entry 4984 (class 1259 OID 24678)
-- Name: ix_hostel_application_events_user; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_hostel_application_events_user ON public.hostel_application_events USING btree (user_id, created_at DESC, id DESC);


--
-- TOC entry 4973 (class 1259 OID 24604)
-- Name: ix_hostel_applications_queue; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_hostel_applications_queue ON public.hostel_applications USING btree (priority_group, created_at);


--
-- TOC entry 4992 (class 1259 OID 24984)
-- Name: ix_hostel_notifications_user; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_hostel_notifications_user ON public.hostel_notifications USING btree (user_id, is_read, created_at DESC);


--
-- TOC entry 4989 (class 1259 OID 24958)
-- Name: ix_hostel_support_messages_ticket; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_hostel_support_messages_ticket ON public.hostel_support_messages USING btree (ticket_id, created_at, id);


--
-- TOC entry 4979 (class 1259 OID 24647)
-- Name: ix_hostel_support_tickets_queue; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_hostel_support_tickets_queue ON public.hostel_support_tickets USING btree (status, created_at DESC);


--
-- TOC entry 4974 (class 1259 OID 24605)
-- Name: ux_hostel_applications_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX ux_hostel_applications_user_id ON public.hostel_applications USING btree (user_id) WHERE (user_id IS NOT NULL);


--
-- TOC entry 4998 (class 2606 OID 16510)
-- Name: bookings bookings_room_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookings
    ADD CONSTRAINT bookings_room_id_fkey FOREIGN KEY (room_id) REFERENCES public.rooms(id);


--
-- TOC entry 4999 (class 2606 OID 16505)
-- Name: bookings bookings_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.bookings
    ADD CONSTRAINT bookings_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(id);


--
-- TOC entry 5008 (class 2606 OID 25005)
-- Name: gateway_payment_attempts gateway_payment_attempts_booking_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gateway_payment_attempts
    ADD CONSTRAINT gateway_payment_attempts_booking_id_fkey FOREIGN KEY (booking_id) REFERENCES public.bookings(id) ON DELETE CASCADE;


--
-- TOC entry 5009 (class 2606 OID 25000)
-- Name: gateway_payment_attempts gateway_payment_attempts_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gateway_payment_attempts
    ADD CONSTRAINT gateway_payment_attempts_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(id) ON DELETE CASCADE;


--
-- TOC entry 5004 (class 2606 OID 24673)
-- Name: hostel_application_events hostel_application_events_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_application_events
    ADD CONSTRAINT hostel_application_events_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- TOC entry 5002 (class 2606 OID 24599)
-- Name: hostel_applications hostel_applications_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_applications
    ADD CONSTRAINT hostel_applications_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE SET NULL;


--
-- TOC entry 5007 (class 2606 OID 24979)
-- Name: hostel_notifications hostel_notifications_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_notifications
    ADD CONSTRAINT hostel_notifications_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;


--
-- TOC entry 5005 (class 2606 OID 24953)
-- Name: hostel_support_messages hostel_support_messages_sender_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_messages
    ADD CONSTRAINT hostel_support_messages_sender_id_fkey FOREIGN KEY (sender_id) REFERENCES public.users(id) ON DELETE SET NULL;


--
-- TOC entry 5006 (class 2606 OID 24948)
-- Name: hostel_support_messages hostel_support_messages_ticket_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_messages
    ADD CONSTRAINT hostel_support_messages_ticket_id_fkey FOREIGN KEY (ticket_id) REFERENCES public.hostel_support_tickets(id) ON DELETE CASCADE;


--
-- TOC entry 5003 (class 2606 OID 24642)
-- Name: hostel_support_tickets hostel_support_tickets_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.hostel_support_tickets
    ADD CONSTRAINT hostel_support_tickets_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE SET NULL;


--
-- TOC entry 5000 (class 2606 OID 16531)
-- Name: payments payments_booking_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_booking_id_fkey FOREIGN KEY (booking_id) REFERENCES public.bookings(id);


--
-- TOC entry 5001 (class 2606 OID 16526)
-- Name: payments payments_student_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payments
    ADD CONSTRAINT payments_student_id_fkey FOREIGN KEY (student_id) REFERENCES public.students(id);


--
-- TOC entry 4996 (class 2606 OID 16490)
-- Name: students students_room_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_room_id_fkey FOREIGN KEY (room_id) REFERENCES public.rooms(id);


--
-- TOC entry 4997 (class 2606 OID 16485)
-- Name: students students_user_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.students
    ADD CONSTRAINT students_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id);


-- Completed on 2026-10-29 14:13:42

--
-- PostgreSQL database dump complete
--



-- Smart Hostel application and payment additions (migrations 001 and 002).
CREATE TABLE public.applications (
    id BIGSERIAL PRIMARY KEY,
    student_id INTEGER NOT NULL REFERENCES public.students(id) ON DELETE CASCADE,
    status VARCHAR(16) NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'used')),
    student_note TEXT NOT NULL DEFAULT '',
    admin_comment TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ,
    decided_by INTEGER REFERENCES public.users(id) ON DELETE SET NULL
);
CREATE UNIQUE INDEX ux_applications_one_open_per_student
    ON public.applications (student_id) WHERE status IN ('pending', 'approved');
CREATE INDEX ix_applications_queue ON public.applications (status, created_at DESC);
ALTER TABLE public.payments ADD COLUMN receipt_number VARCHAR(32);
ALTER TABLE public.payments ADD COLUMN card_brand VARCHAR(24);
ALTER TABLE public.payments ADD COLUMN card_last4 CHAR(4);
ALTER TABLE public.payments ADD COLUMN provider_ref VARCHAR(128);
ALTER TABLE public.payments ADD COLUMN failure_reason TEXT;
ALTER TABLE public.payments ADD COLUMN paid_at TIMESTAMPTZ;
ALTER TABLE public.payments ADD COLUMN idempotency_key VARCHAR(96);
CREATE UNIQUE INDEX ux_payments_receipt_number ON public.payments (receipt_number) WHERE receipt_number IS NOT NULL;
CREATE UNIQUE INDEX ux_payments_idempotency_key ON public.payments (idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX ux_payments_one_paid_per_booking ON public.payments (booking_id) WHERE status = 'paid' AND paid_at IS NOT NULL;
CREATE UNIQUE INDEX ux_users_email_lower ON public.users (lower(email));

-- Restore the schema for subsequent migrations in the same Query Tool session.
SET search_path TO public;
