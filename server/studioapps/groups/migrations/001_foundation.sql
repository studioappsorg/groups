-- One account's community: its groups, the people in them, what they post, and moderation.
-- (Design doc §12.) Customers are in the shared customer sign-in (studioapps.customers): its
-- tables are here on a standalone install; in hub mode the hub keeps them and Groups keeps only
-- a cached profile in `people`.

CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,          -- JSON
    updated_at TEXT NOT NULL
);

CREATE TABLE idempotency_keys (
    api_key_id  TEXT NOT NULL,
    key         TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (api_key_id, key)
);

-- Who on the staff did what, and when.
CREATE TABLE audit_log (
    id          TEXT PRIMARY KEY,
    entity      TEXT NOT NULL,
    entity_id   TEXT NOT NULL,
    action      TEXT NOT NULL,
    changes     TEXT NOT NULL DEFAULT '{}',
    user_id     TEXT,
    user_name   TEXT NOT NULL DEFAULT '',
    at          TEXT NOT NULL
);
CREATE INDEX audit_by_entity ON audit_log (entity, entity_id, at);
CREATE INDEX audit_by_time ON audit_log (at);

-- Business settings shared with StudioHub (studioapps.settings' tables), and its events and actions.
CREATE TABLE shared_settings (
    section    TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT 'app' CHECK (source IN ('app', 'hub')),
    updated_at TEXT NOT NULL
);
CREATE TABLE shared_settings_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE hub_events (
    id              TEXT PRIMARY KEY,
    type            TEXT NOT NULL,
    occurred_at     TEXT NOT NULL,
    data            TEXT NOT NULL,
    link            TEXT NOT NULL DEFAULT '',
    caused_by       TEXT,
    automation      TEXT,
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL
);
CREATE TABLE hub_actions (
    key         TEXT PRIMARY KEY,
    action      TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    reply       TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX hub_actions_by_age ON hub_actions (created_at);

CREATE TABLE throttle (key TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX throttle_by_key ON throttle (key, at);

CREATE TABLE mail_queue (
    id              TEXT PRIMARY KEY,
    message         TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'sent', 'failed')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL,
    last_error      TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    sent_at         TEXT
);
CREATE INDEX mail_queue_due ON mail_queue (status, next_attempt_at);

-- ------------------------------------------------------------------------------------------
-- Groups (design §4)

CREATE TABLE groups (
    id              TEXT PRIMARY KEY,
    slug            TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    about           TEXT NOT NULL DEFAULT '',         -- Markdown
    cover_asset     TEXT NOT NULL DEFAULT '',         -- file storage key, or ''
    access          TEXT NOT NULL DEFAULT 'public' CHECK (access IN ('public', 'private', 'paid')),
    visibility      TEXT NOT NULL DEFAULT 'visible' CHECK (visibility IN ('visible', 'hidden')),
    who_can_post    TEXT NOT NULL DEFAULT 'members' CHECK (who_can_post IN ('members', 'hosts')),
    who_can_comment TEXT NOT NULL DEFAULT 'members' CHECK (who_can_comment IN ('members', 'nobody')),
    join_mode       TEXT NOT NULL DEFAULT 'open' CHECK (join_mode IN ('open', 'approval')),
    hold_new_posts  INTEGER NOT NULL DEFAULT 1,
    hold_count      INTEGER NOT NULL DEFAULT 1,
    adult_only      INTEGER NOT NULL DEFAULT 0,
    default_notify  TEXT NOT NULL DEFAULT 'highlights' CHECK (default_notify IN ('all', 'highlights', 'off')),
    course_url      TEXT NOT NULL DEFAULT '',         -- "Open course" (Members), when linked
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    deleted_at      TEXT,
    CHECK (access != 'public' OR visibility = 'visible')
);

CREATE TABLE group_rules (
    id       TEXT PRIMARY KEY,
    group_id TEXT NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    text     TEXT NOT NULL
);
CREATE INDEX group_rules_by_group ON group_rules (group_id, position);

-- The Members products that unlock a Paid group (any of them; paid or free).
CREATE TABLE group_products (
    group_id   TEXT NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    product_id TEXT NOT NULL,
    name       TEXT NOT NULL DEFAULT '',             -- as Members named it, for the settings screen
    PRIMARY KEY (group_id, product_id)
);

-- Groups' copy of a customer's profile: the name and picture shown on posts. The sign-in itself
-- is studioapps.customers (here standalone, the hub's in hub mode).
CREATE TABLE people (
    id            TEXT PRIMARY KEY,                    -- the customer's id
    email         TEXT NOT NULL,
    name          TEXT NOT NULL DEFAULT '',
    avatar_asset  TEXT NOT NULL DEFAULT '',
    timezone      TEXT NOT NULL DEFAULT '',
    age_confirmed TEXT NOT NULL DEFAULT '' CHECK (age_confirmed IN ('', '16', '18')),
    terms_at      TEXT,
    newsletter_at TEXT,                                 -- explicit opt-in, with its time
    digest        TEXT NOT NULL DEFAULT 'weekly' CHECK (digest IN ('daily', 'weekly', 'off')),
    created_at    TEXT NOT NULL,
    deleted_at    TEXT
);
CREATE UNIQUE INDEX people_by_email ON people (email);

CREATE TABLE memberships (
    group_id          TEXT NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    person_id         TEXT NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    role              TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('host', 'moderator', 'member')),
    status            TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'pending', 'muted', 'banned', 'removed', 'revoked', 'left')),
    source            TEXT NOT NULL DEFAULT 'join' CHECK (source IN ('join', 'post', 'invite', 'members', 'manual', 'request')),
    muted_until       TEXT,
    notify_level      TEXT NOT NULL DEFAULT 'highlights' CHECK (notify_level IN ('all', 'highlights', 'off')),
    posts_approved    INTEGER NOT NULL DEFAULT 0,       -- for the new-member hold
    joined_notice     INTEGER NOT NULL DEFAULT 0,       -- "You've joined" shown
    access_checked_at TEXT,                              -- paid: Members last said yes
    joined_at         TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    PRIMARY KEY (group_id, person_id)
);
CREATE INDEX memberships_by_person ON memberships (person_id);

-- Every moderation action (design §8): who, what, when.
CREATE TABLE mod_actions (
    id          TEXT PRIMARY KEY,
    group_id    TEXT,
    actor_id    TEXT NOT NULL DEFAULT '',
    actor_name  TEXT NOT NULL DEFAULT '',
    actor_kind  TEXT NOT NULL CHECK (actor_kind IN ('staff', 'host', 'studioapps', 'system')),
    action      TEXT NOT NULL,
    target_type TEXT NOT NULL DEFAULT '',
    target_id   TEXT NOT NULL DEFAULT '',
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE INDEX mod_actions_by_group ON mod_actions (group_id, created_at);

-- Pictures and files (media.py): covers, post pictures and files, people's pictures.
CREATE TABLE media (
    id           TEXT PRIMARY KEY,
    kind         TEXT NOT NULL CHECK (kind IN ('image', 'file')),
    filename     TEXT NOT NULL DEFAULT '',
    content_type TEXT NOT NULL,
    size         INTEGER NOT NULL,
    width        INTEGER NOT NULL DEFAULT 0,
    height       INTEGER NOT NULL DEFAULT 0,
    variants     TEXT NOT NULL,                       -- {"large": {"key", "storage", …}, "small": …} or {"file": …}
    owner_type   TEXT NOT NULL CHECK (owner_type IN ('cover', 'post', 'comment', 'person')),
    owner_id     TEXT NOT NULL,
    position     INTEGER NOT NULL DEFAULT 0,
    created_by   TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    deleted_at   TEXT
);
CREATE INDEX media_by_owner ON media (owner_type, owner_id, position);

-- Invitations to a group by email (design §6.4). `auto`: added by staff or an automation; it's
-- applied the first time that email signs in, with no link to press.
CREATE TABLE invites (
    id          TEXT PRIMARY KEY,
    group_id    TEXT NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    email       TEXT NOT NULL,
    token_hash  TEXT NOT NULL DEFAULT '',
    auto        INTEGER NOT NULL DEFAULT 0,
    created_by  TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    accepted_at TEXT,
    accepted_by TEXT
);
CREATE INDEX invites_by_email ON invites (email, accepted_at);
CREATE INDEX invites_by_group ON invites (group_id, created_at);

-- Signing up (design §7): what someone confirmed before their sign-in link was used.
CREATE TABLE signups (
    email      TEXT PRIMARY KEY,
    name       TEXT NOT NULL DEFAULT '',
    age        TEXT NOT NULL CHECK (age IN ('16', '18')),
    newsletter INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- Customers and their sign-in on an install of its own (studioapps.customers.SCHEMA, common 0.6.0).
-- In hub mode the hub keeps them, and these stay empty.
CREATE TABLE customers (
    id              TEXT PRIMARY KEY,
    realm           TEXT NOT NULL DEFAULT '',        -- '' standalone; the account's id in a hub
    email           TEXT NOT NULL,
    name            TEXT NOT NULL DEFAULT '',
    password_hash   TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'blocked')),
    contact_id      TEXT NOT NULL DEFAULT '',        -- Contact's id for them, once known
    created_at      TEXT NOT NULL,
    last_sign_in_at TEXT,
    UNIQUE (realm, email)
);
CREATE TABLE customer_sessions (
    token_hash   TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    csrf_token   TEXT NOT NULL,
    user_agent   TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX customer_sessions_by_customer ON customer_sessions (customer_id);
CREATE TABLE customer_links (
    token_hash TEXT PRIMARY KEY,
    realm      TEXT NOT NULL DEFAULT '',
    email      TEXT NOT NULL,
    name       TEXT NOT NULL DEFAULT '',
    next       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at    TEXT
);
CREATE TABLE customer_factors (
    id            TEXT PRIMARY KEY,
    customer_id   TEXT NOT NULL REFERENCES customers (id) ON DELETE CASCADE,
    name          TEXT NOT NULL DEFAULT '',
    credential_id TEXT NOT NULL UNIQUE,
    public_key    TEXT NOT NULL,
    sign_count    INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    last_used_at  TEXT
);

-- ------------------------------------------------------------------------------------------
-- Posts and comments (design §6.1, §6.2)

CREATE TABLE posts (
    id           TEXT PRIMARY KEY,
    group_id     TEXT NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    author_id    TEXT NOT NULL,                       -- a person
    as_host      INTEGER NOT NULL DEFAULT 0,          -- written by a host: Host badge, announcements
    body         TEXT NOT NULL DEFAULT '',            -- Markdown
    status       TEXT NOT NULL DEFAULT 'published' CHECK (status IN ('published', 'held', 'removed')),
    pinned       INTEGER NOT NULL DEFAULT 0,
    embed        TEXT NOT NULL DEFAULT '',            -- JSON: {provider, id, hash, url, thumbnail, title}
    link_preview TEXT NOT NULL DEFAULT '',            -- JSON: {url, title, description, image, site}
    lesson_ref   TEXT NOT NULL DEFAULT '',            -- JSON: {title, url} (0.10)
    event_id     TEXT,
    comment_count INTEGER NOT NULL DEFAULT 0,
    like_count   INTEGER NOT NULL DEFAULT 0,
    activity_at  TEXT NOT NULL,                       -- the latest comment, for Most active
    created_at   TEXT NOT NULL,
    edited_at    TEXT,
    removed_at   TEXT,
    removed_by   TEXT
);
CREATE INDEX posts_feed ON posts (group_id, status, pinned, created_at);
CREATE INDEX posts_by_author ON posts (author_id);

CREATE TABLE comments (
    id           TEXT PRIMARY KEY,
    post_id      TEXT NOT NULL REFERENCES posts (id) ON DELETE CASCADE,
    parent_id    TEXT REFERENCES comments (id) ON DELETE CASCADE,   -- one level of replies
    author_id    TEXT NOT NULL,
    as_host      INTEGER NOT NULL DEFAULT 0,
    body         TEXT NOT NULL,
    link_preview TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'published' CHECK (status IN ('published', 'held', 'removed')),
    like_count   INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    edited_at    TEXT,
    removed_at   TEXT,
    removed_by   TEXT
);
CREATE INDEX comments_by_post ON comments (post_id, created_at);

CREATE TABLE reactions (
    target_type TEXT NOT NULL CHECK (target_type IN ('post', 'comment')),
    target_id   TEXT NOT NULL,
    person_id   TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'like',
    created_at  TEXT NOT NULL,
    PRIMARY KEY (target_type, target_id, person_id)
);

CREATE TABLE mentions (
    target_type TEXT NOT NULL CHECK (target_type IN ('post', 'comment')),
    target_id   TEXT NOT NULL,
    person_id   TEXT NOT NULL,
    PRIMARY KEY (target_type, target_id, person_id)
);

-- Link previews, fetched once on the server (netguard) and kept a week.
CREATE TABLE link_previews (
    url        TEXT PRIMARY KEY,
    data       TEXT NOT NULL,                         -- JSON, {} when nothing could be read
    fetched_at TEXT NOT NULL
);

-- ------------------------------------------------------------------------------------------
-- Events (design §6.3)

CREATE TABLE group_events (
    id          TEXT PRIMARY KEY,
    group_id    TEXT NOT NULL REFERENCES groups (id) ON DELETE CASCADE,
    source      TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'bookings')),
    external_id TEXT NOT NULL DEFAULT '',
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    starts_at   TEXT NOT NULL,
    ends_at     TEXT NOT NULL,
    timezone    TEXT NOT NULL DEFAULT '',
    location    TEXT NOT NULL DEFAULT '',
    online_url  TEXT NOT NULL DEFAULT '',
    cancelled_at TEXT,
    reminded_24 INTEGER NOT NULL DEFAULT 0,
    reminded_1  INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX group_events_by_group ON group_events (group_id, starts_at);
CREATE UNIQUE INDEX group_events_external ON group_events (group_id, source, external_id) WHERE external_id != '';

CREATE TABLE event_rsvps (
    event_id   TEXT NOT NULL REFERENCES group_events (id) ON DELETE CASCADE,
    person_id  TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'going' CHECK (status IN ('going')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (event_id, person_id)
);

-- ------------------------------------------------------------------------------------------
-- Moderation (design §8)

CREATE TABLE reports (
    id          TEXT PRIMARY KEY,
    group_id    TEXT NOT NULL,
    target_type TEXT NOT NULL CHECK (target_type IN ('post', 'comment')),
    target_id   TEXT NOT NULL,
    reporter_id TEXT NOT NULL,
    reason      TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    escalated   INTEGER NOT NULL DEFAULT 0,           -- reported to Studio Apps (hosted)
    status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'removed', 'dismissed')),
    resolved_by TEXT,
    resolved_at TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX reports_open ON reports (group_id, status, created_at);

CREATE TABLE blocked_words (
    id       TEXT PRIMARY KEY,
    group_id TEXT,                                     -- NULL: every group
    phrase   TEXT NOT NULL
);

-- ------------------------------------------------------------------------------------------
-- Notifications (design §9)

CREATE TABLE notifications (
    id         TEXT PRIMARY KEY,
    person_id  TEXT NOT NULL,
    kind       TEXT NOT NULL,          -- reply, comment_reply, mention, post, announcement, event, request, report, joined
    group_id   TEXT NOT NULL DEFAULT '',
    ref        TEXT NOT NULL DEFAULT '{}',              -- JSON: post_id, comment_id, actor, …
    read_at    TEXT,
    emailed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX notifications_by_person ON notifications (person_id, created_at);
CREATE INDEX notifications_to_email ON notifications (emailed_at, created_at);

-- Unsubscribing with one click from an email: what each person has turned off.
CREATE TABLE email_off (
    person_id TEXT NOT NULL,
    kind      TEXT NOT NULL,           -- replies, mentions, announcements, digest, events
    at        TEXT NOT NULL,
    PRIMARY KEY (person_id, kind)
);

-- Search over posts and comments (FTS5), filtered by access when it's read.
CREATE VIRTUAL TABLE search USING fts5 (body, kind UNINDEXED, ref UNINDEXED, group_id UNINDEXED, tokenize = 'porter unicode61');
