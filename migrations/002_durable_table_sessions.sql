-- Additive durable-session schema for POKERPLAY PREMIUM.
-- This migration intentionally does not alter or delete legacy pokerkit_games
-- or pokerkit_rake_ledger rows. Apply only after reviewing a database backup.

BEGIN;

CREATE TABLE IF NOT EXISTS public.pokerplay_table_sessions (
    table_id text PRIMARY KEY,
    owner_id text NOT NULL,
    variant text NOT NULL CHECK (variant IN ('NLHE', 'PLO4', 'PLO5')),
    table_capacity smallint NOT NULL CHECK (table_capacity BETWEEN 2 AND 10),
    minimum_buy_in bigint NOT NULL CHECK (minimum_buy_in > 0),
    status text NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'complete', 'closed')),
    state_payload bytea NOT NULL,
    state_hmac bytea NOT NULL,
    state_format smallint NOT NULL DEFAULT 1 CHECK (state_format = 1),
    state_version bigint NOT NULL DEFAULT 1 CHECK (state_version > 0),
    hand_number integer NOT NULL DEFAULT 1 CHECK (hand_number > 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    closed_at timestamptz
);

CREATE INDEX IF NOT EXISTS pokerplay_table_sessions_status_updated_idx
    ON public.pokerplay_table_sessions (status, updated_at DESC);

CREATE TABLE IF NOT EXISTS public.pokerplay_seat_credentials (
    table_id text NOT NULL REFERENCES public.pokerplay_table_sessions(table_id),
    seat_index smallint NOT NULL CHECK (seat_index BETWEEN 0 AND 9),
    player_id text NOT NULL,
    token_hash bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    PRIMARY KEY (table_id, seat_index),
    UNIQUE (table_id, token_hash)
);

CREATE INDEX IF NOT EXISTS pokerplay_seat_credentials_player_idx
    ON public.pokerplay_seat_credentials (player_id)
    WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS public.pokerplay_waiting_list (
    request_id uuid PRIMARY KEY,
    table_id text NOT NULL REFERENCES public.pokerplay_table_sessions(table_id),
    seat_index smallint NOT NULL CHECK (seat_index BETWEEN 0 AND 9),
    player_id text NOT NULL,
    player_name text NOT NULL CHECK (length(player_name) BETWEEN 1 AND 32),
    buy_in bigint NOT NULL CHECK (buy_in > 0),
    status text NOT NULL DEFAULT 'waiting_for_next_hand'
        CHECK (status IN ('waiting_for_next_hand', 'approved', 'seated', 'rejected', 'cancelled')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS pokerplay_waiting_list_open_seat_idx
    ON public.pokerplay_waiting_list (table_id, seat_index)
    WHERE status IN ('waiting_for_next_hand', 'approved');

CREATE INDEX IF NOT EXISTS pokerplay_waiting_list_table_status_idx
    ON public.pokerplay_waiting_list (table_id, status, created_at);

CREATE TABLE IF NOT EXISTS public.pokerplay_chat_messages (
    message_id bigserial PRIMARY KEY,
    table_id text NOT NULL REFERENCES public.pokerplay_table_sessions(table_id),
    player_id text NOT NULL,
    seat_index smallint NOT NULL CHECK (seat_index BETWEEN 0 AND 9),
    message_text text NOT NULL CHECK (length(message_text) BETWEEN 1 AND 120),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS pokerplay_chat_messages_table_time_idx
    ON public.pokerplay_chat_messages (table_id, message_id DESC);

CREATE TABLE IF NOT EXISTS public.pokerplay_hand_settlements (
    settlement_id bigserial PRIMARY KEY,
    table_id text NOT NULL REFERENCES public.pokerplay_table_sessions(table_id),
    hand_number integer NOT NULL CHECK (hand_number > 0),
    owner_id text NOT NULL,
    variant text NOT NULL CHECK (variant IN ('NLHE', 'PLO4', 'PLO5')),
    gross_pot bigint NOT NULL CHECK (gross_pot >= 0),
    rake bigint NOT NULL CHECK (rake >= 0 AND rake <= gross_pot),
    completed_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (table_id, hand_number)
);

CREATE INDEX IF NOT EXISTS pokerplay_hand_settlements_owner_time_idx
    ON public.pokerplay_hand_settlements (owner_id, completed_at DESC);

COMMIT;
