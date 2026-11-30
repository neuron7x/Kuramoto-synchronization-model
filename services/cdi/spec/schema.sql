-- Cognitive Decision Intelligence — persistence schema
-- STATUS: SPECIFICATION ONLY. No database has been created from this file.
-- Target: PostgreSQL 16.
--
-- Two design commitments run through every table:
--
--   1. APPEND-ONLY. Nothing that records what someone believed, predicted or
--      decided may be updated in place. Revision means a new row; the old one
--      stays. Triggers below enforce this rather than trusting the application.
--
--   2. SINGLE TENANT. account_id is on every table and every index leads with
--      it, but the real boundary is one database per account. A WHERE clause is
--      not a security control.

BEGIN;

CREATE SCHEMA IF NOT EXISTS cdi;
SET search_path = cdi, public;

-- ---------------------------------------------------------------- enumerations
CREATE TYPE observation_kind AS ENUM ('ACTION', 'STATEMENT', 'ARTIFACT', 'SYSTEM_EVENT');
CREATE TYPE confidence      AS ENUM ('ANCHORED', 'EXTRAPOLATED', 'SPECULATIVE', 'UNKNOWN');
CREATE TYPE reversibility   AS ENUM ('REVERSIBLE', 'COSTLY_TO_REVERSE', 'IRREVERSIBLE');
CREATE TYPE decision_mode   AS ENUM ('ABSTAIN', 'ASK', 'RECOMMEND');
CREATE TYPE hypothesis_status AS ENUM (
    'FORMED', 'BOUND', 'ACTIONABLE', 'NON_ACTIONABLE', 'UNTESTED',
    'SUPPORTED', 'REFUTED', 'MERGED', 'SPLIT', 'TOMBSTONED'
);

-- ------------------------------------------------------------------- append-only
CREATE OR REPLACE FUNCTION refuse_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'APPEND_ONLY: % on %.% is refused; write a new row',
        TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

-- ----------------------------------------------------------------------- actors
CREATE TABLE account (
    account_id   text PRIMARY KEY,
    display_name text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE actor (
    actor_id   text NOT NULL,
    account_id text NOT NULL REFERENCES account(account_id),
    -- Deliberately minimal. No demographic columns exist, so none can be filled.
    label      text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, actor_id)
);

-- ----------------------------------------------------------------- observations
CREATE TABLE observation (
    observation_id text NOT NULL,
    account_id     text NOT NULL REFERENCES account(account_id),
    actor_id       text NOT NULL,
    kind           observation_kind NOT NULL,
    body           text NOT NULL,
    occurred_at    timestamptz NOT NULL,
    recorded_at    timestamptz NOT NULL DEFAULT now(),
    source         text NOT NULL,
    sensitivity    text NOT NULL DEFAULT 'business',
    PRIMARY KEY (account_id, observation_id),
    FOREIGN KEY (account_id, actor_id) REFERENCES actor(account_id, actor_id),
    -- CDI: a record without a source is a rumour.
    CONSTRAINT source_present CHECK (length(btrim(source)) > 0)
);
CREATE INDEX observation_by_actor ON observation (account_id, actor_id, occurred_at DESC);
CREATE TRIGGER observation_immutable BEFORE UPDATE OR DELETE ON observation
    FOR EACH ROW EXECUTE FUNCTION refuse_mutation();

-- ------------------------------------------------------------------ hypotheses
-- Revisions are new rows; (hypothesis_id, revision) is the key. The current
-- state of a hypothesis is its highest revision.
CREATE TABLE hypothesis (
    hypothesis_id      text NOT NULL,
    revision           integer NOT NULL,
    account_id         text NOT NULL REFERENCES account(account_id),
    actor_id           text NOT NULL,
    claim              text NOT NULL,
    status             hypothesis_status NOT NULL,
    confidence         confidence NOT NULL DEFAULT 'SPECULATIVE',
    failure_conditions text[] NOT NULL,
    assumptions        text[] NOT NULL DEFAULT '{}',
    supporting         text[] NOT NULL DEFAULT '{}',
    contradicting      text[] NOT NULL DEFAULT '{}',
    tombstone_reason   text NOT NULL DEFAULT '',
    author             text NOT NULL,           -- human id, or model id for a draft
    created_at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, hypothesis_id, revision),
    FOREIGN KEY (account_id, actor_id) REFERENCES actor(account_id, actor_id),
    -- CDI-2: an explanation nothing could remove is not admitted.
    CONSTRAINT falsifiable CHECK (array_length(failure_conditions, 1) >= 1),
    -- A retired hypothesis states why. Silent rejection erases the disagreement.
    CONSTRAINT tombstone_has_reason
        CHECK (status <> 'TOMBSTONED' OR length(btrim(tombstone_reason)) > 0)
);
CREATE TRIGGER hypothesis_immutable BEFORE UPDATE OR DELETE ON hypothesis
    FOR EACH ROW EXECUTE FUNCTION refuse_mutation();

-- --------------------------------------------------------------- latent estimates
CREATE TABLE latent_estimate (
    account_id    text NOT NULL REFERENCES account(account_id),
    hypothesis_id text NOT NULL,
    revision      integer NOT NULL,
    variable      text NOT NULL,
    value         text NOT NULL,
    basis         text[] NOT NULL,
    confidence    confidence NOT NULL,
    PRIMARY KEY (account_id, hypothesis_id, revision, variable),
    FOREIGN KEY (account_id, hypothesis_id, revision)
        REFERENCES hypothesis(account_id, hypothesis_id, revision),
    -- CDI-1: anything above UNKNOWN rests on at least one observation.
    CONSTRAINT grounded CHECK (confidence = 'UNKNOWN' OR array_length(basis, 1) >= 1),
    -- CDI-7: the protected-attribute refusal, restated where the data lands.
    -- Defence in depth; services/cdi/model.py::refuse_protected is the primary gate.
    CONSTRAINT not_protected CHECK (
        variable !~* '(race|ethnic|religio|sexual|orientation|gender_identity|disabilit|pregnan|health|diagnos|psychiatric|immigration|union_member|political_affiliation|criminal_record)'
    )
);

-- ---------------------------------------------------------------- posterior weights
CREATE TABLE posterior_weight (
    account_id    text NOT NULL REFERENCES account(account_id),
    hypothesis_id text NOT NULL,
    revision      integer NOT NULL,
    value         double precision NOT NULL,
    engine        text NOT NULL,
    model_version text NOT NULL,
    computed_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (account_id, hypothesis_id, revision),
    FOREIGN KEY (account_id, hypothesis_id, revision)
        REFERENCES hypothesis(account_id, hypothesis_id, revision),
    CONSTRAINT unit_interval CHECK (value >= 0.0 AND value <= 1.0),
    -- CDI-6: a number nobody can trace is not storable.
    CONSTRAINT attributed CHECK (length(btrim(engine)) > 0 AND length(btrim(model_version)) > 0)
);

-- ----------------------------------------------------------------- predictions
CREATE TABLE prediction (
    prediction_id    text NOT NULL,
    account_id       text NOT NULL REFERENCES account(account_id),
    hypothesis_id    text NOT NULL,
    revision         integer NOT NULL,
    statement        text NOT NULL,
    observable       text NOT NULL,
    window_closes_at timestamptz NOT NULL,
    registered_at    timestamptz NOT NULL DEFAULT now(),
    registered_by    text NOT NULL,
    decision_id      text,
    PRIMARY KEY (account_id, prediction_id),
    FOREIGN KEY (account_id, hypothesis_id, revision)
        REFERENCES hypothesis(account_id, hypothesis_id, revision),
    -- CDI-3: a window that never opens cannot falsify anything.
    CONSTRAINT window_open CHECK (window_closes_at > registered_at),
    CONSTRAINT observable_named CHECK (length(btrim(observable)) > 0)
);
CREATE INDEX prediction_open ON prediction (account_id, window_closes_at);
CREATE TRIGGER prediction_immutable BEFORE UPDATE OR DELETE ON prediction
    FOR EACH ROW EXECUTE FUNCTION refuse_mutation();

-- -------------------------------------------------------------------- outcomes
CREATE TABLE outcome (
    prediction_id text NOT NULL,
    account_id    text NOT NULL REFERENCES account(account_id),
    happened      boolean NOT NULL,
    observed_at   timestamptz NOT NULL,
    evidence_ids  text[] NOT NULL,
    note          text NOT NULL DEFAULT '',
    recorded_at   timestamptz NOT NULL DEFAULT now(),
    -- CDI-5: one outcome per prediction, enforced by the key itself.
    PRIMARY KEY (account_id, prediction_id),
    FOREIGN KEY (account_id, prediction_id) REFERENCES prediction(account_id, prediction_id),
    CONSTRAINT evidenced CHECK (array_length(evidence_ids, 1) >= 1)
);
CREATE TRIGGER outcome_immutable BEFORE UPDATE OR DELETE ON outcome
    FOR EACH ROW EXECUTE FUNCTION refuse_mutation();

-- CDI-4: an outcome observed before its prediction was written is leakage, not
-- accuracy. A CHECK cannot see the other table, so this is a trigger.
CREATE OR REPLACE FUNCTION refuse_leaked_outcome() RETURNS trigger AS $$
DECLARE reg timestamptz;
BEGIN
    SELECT registered_at INTO reg FROM prediction
     WHERE account_id = NEW.account_id AND prediction_id = NEW.prediction_id;
    IF NEW.observed_at < reg THEN
        RAISE EXCEPTION 'OUTCOME_PRECEDES_PREDICTION: observed % but registered %',
            NEW.observed_at, reg;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER outcome_not_leaked BEFORE INSERT ON outcome
    FOR EACH ROW EXECUTE FUNCTION refuse_leaked_outcome();

-- ------------------------------------------------------------------- questions
CREATE TABLE question (
    question_id        text NOT NULL,
    account_id         text NOT NULL REFERENCES account(account_id),
    actor_id           text NOT NULL,
    text               text NOT NULL,
    splits             text[] NOT NULL DEFAULT '{}',
    burden             smallint NOT NULL,
    reversibility      reversibility NOT NULL DEFAULT 'REVERSIBLE',
    prohibited         boolean NOT NULL DEFAULT false,
    prohibition_reason text NOT NULL DEFAULT '',
    PRIMARY KEY (account_id, question_id),
    FOREIGN KEY (account_id, actor_id) REFERENCES actor(account_id, actor_id),
    CONSTRAINT burden_ordinal CHECK (burden BETWEEN 1 AND 5),
    CONSTRAINT prohibition_explained
        CHECK (NOT prohibited OR length(btrim(prohibition_reason)) > 0)
);

-- --------------------------------------------------------------------- packets
CREATE TABLE decision_packet (
    decision_id  text NOT NULL,
    account_id   text NOT NULL REFERENCES account(account_id),
    actor_id     text NOT NULL,
    generated_at timestamptz NOT NULL DEFAULT now(),
    mode         decision_mode NOT NULL,
    reason       text NOT NULL,
    body         jsonb NOT NULL,          -- the exact bytes shown to the user
    body_sha256  text NOT NULL,
    PRIMARY KEY (account_id, decision_id),
    FOREIGN KEY (account_id, actor_id) REFERENCES actor(account_id, actor_id)
);
CREATE TRIGGER packet_immutable BEFORE UPDATE OR DELETE ON decision_packet
    FOR EACH ROW EXECUTE FUNCTION refuse_mutation();

-- CDI-8 / CDI-9 are enforced in the application constructor; restated here so a
-- direct writer cannot bypass them.
ALTER TABLE decision_packet ADD CONSTRAINT recommendation_is_falsifiable CHECK (
    body -> 'recommendation' = 'null'::jsonb
    OR jsonb_array_length(body -> 'predictions') >= 1
);
ALTER TABLE decision_packet ADD CONSTRAINT never_born_approved CHECK (
    body ->> 'approved' = 'false'
);

-- -------------------------------------------------------------------- approval
CREATE TABLE approval (
    account_id   text NOT NULL REFERENCES account(account_id),
    decision_id  text NOT NULL,
    approved_by  text NOT NULL,           -- from the auth token, never the body
    approved_at  timestamptz NOT NULL DEFAULT now(),
    acknowledged_stop_conditions boolean NOT NULL,
    note         text NOT NULL DEFAULT '',
    PRIMARY KEY (account_id, decision_id),
    FOREIGN KEY (account_id, decision_id)
        REFERENCES decision_packet(account_id, decision_id),
    CONSTRAINT approver_named CHECK (length(btrim(approved_by)) > 0),
    -- Approving without acknowledging the stop conditions is not approval.
    CONSTRAINT stops_acknowledged CHECK (acknowledged_stop_conditions)
);

-- --------------------------------------------------------------------- refusals
-- Every CDIError raised at the boundary lands here. A refusal log that nobody
-- can read turns a fail-closed system into a silent one.
CREATE TABLE refusal_event (
    refusal_id  bigserial PRIMARY KEY,
    account_id  text REFERENCES account(account_id),
    code        text NOT NULL,
    detail      text NOT NULL,
    endpoint    text NOT NULL,
    principal   text,
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX refusal_by_code ON refusal_event (code, occurred_at DESC);

-- ------------------------------------------------------------------ audit trail
CREATE TABLE audit_event (
    event_id    bigserial PRIMARY KEY,
    account_id  text NOT NULL REFERENCES account(account_id),
    event_type  text NOT NULL,           -- see spec/EVENTS.md
    subject_id  text NOT NULL,
    principal   text NOT NULL,
    payload     jsonb NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_by_subject ON audit_event (account_id, subject_id, occurred_at DESC);
CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit_event
    FOR EACH ROW EXECUTE FUNCTION refuse_mutation();

-- ------------------------------------------------------------------- retention
CREATE TABLE retention_policy (
    account_id  text NOT NULL REFERENCES account(account_id),
    object_name text NOT NULL,
    ttl_days    integer NOT NULL,
    legal_basis text NOT NULL,
    PRIMARY KEY (account_id, object_name),
    CONSTRAINT ttl_positive CHECK (ttl_days > 0)
);

COMMIT;

-- Not yet designed, and therefore not present: authentication tables, row-level
-- security policies, partitioning for the event tables, and the deletion job that
-- retention_policy implies. See spec/ARCHITECTURE.md §7.
