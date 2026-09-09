"""Schema description, sample rows, and system prompts for the alcohol vertical.

Covers wineries, craft breweries, craft distilleries - same schema, flavor
comes from seed data. Three prompts: sql / out_of_scope / answer. The OOS
prompt handles BOTH pure-greeting and off-topic-redirect tones internally
(see out_of_scope_prompt) - chat.py only branches on one sentinel.
"""

SCHEMA = """\
TABLE club_members (
    id              UUID         PRIMARY KEY,
    first_name      TEXT         NOT NULL,
    last_name       TEXT         NOT NULL,
    email           TEXT         NOT NULL,
    phone           TEXT,
    tier            TEXT         NOT NULL,    -- 'standard' | 'reserve' | 'founder'
    status          TEXT         NOT NULL,    -- 'active' | 'paused' | 'cancelled'
    joined_at       TIMESTAMPTZ  NOT NULL,    -- when they signed up
    cancelled_at    TIMESTAMPTZ,              -- null unless cancelled
    paused_until    DATE,                     -- null unless paused
    shipping_state  TEXT         NOT NULL,    -- 2-char US state code
    shipping_city   TEXT,
    notes           TEXT
)

TABLE products (
    id              UUID         PRIMARY KEY,
    sku             TEXT         NOT NULL,    -- unique per producer
    name            TEXT         NOT NULL,
    type            TEXT         NOT NULL,    -- 'wine' | 'beer' | 'spirit'
    category        TEXT,                     -- free text style: 'Cabernet Sauvignon', 'West Coast IPA', 'Single Malt'
    subtype         TEXT,                     -- broad group: 'red'/'white'/'sparkling' | 'ale'/'lager'/'stout' | 'whiskey'/'gin'/'rum'
    vintage         INTEGER,                  -- year; often null for beer
    abv             NUMERIC(4,2),             -- alcohol by volume %
    volume_ml       INTEGER,                  -- 750, 355, 500, etc.
    unit            TEXT,                     -- 'bottle' | 'can' | 'keg' | 'growler'
    price           NUMERIC(8,2) NOT NULL,
    stock_units     INTEGER      NOT NULL,
    released_at     DATE
)

TABLE orders (
    id              UUID         PRIMARY KEY,
    member_id       UUID,                     -- FK club_members.id, NULL for walk-ins / non-member DTC
    channel         TEXT         NOT NULL,    -- 'onsite' | 'dtc_web' | 'club_shipment' | 'phone'
    order_date      TIMESTAMPTZ  NOT NULL,
    subtotal        NUMERIC(10,2) NOT NULL,
    shipping        NUMERIC(10,2) NOT NULL,
    tax             NUMERIC(10,2) NOT NULL,
    total           NUMERIC(10,2) NOT NULL,
    items           JSONB        NOT NULL,    -- [{ "sku": "CAB-2021", "qty": 2, "unit_price": 45.00 }, ...]
    status          TEXT         NOT NULL,    -- 'paid' | 'refunded' | 'cancelled'
    shipping_state  TEXT
)

TABLE shipments (
    id              UUID         PRIMARY KEY,
    member_id       UUID         NOT NULL,    -- FK club_members.id
    release_name    TEXT         NOT NULL,    -- free text: 'Spring 2026 Release', 'Q2 Beer Club Drop', 'Single Barrel #14'
    scheduled_date  DATE         NOT NULL,
    status          TEXT         NOT NULL,    -- 'scheduled' | 'sent' | 'skipped' | 'failed'
    total           NUMERIC(10,2) NOT NULL,
    items           JSONB        NOT NULL,    -- [{ "sku": "CAB-2021", "qty": 2 }, ...]
    sent_at         TIMESTAMPTZ,
    skip_reason     TEXT
)
"""


SAMPLE_ROWS = """\
-- club_members
id                                    | first_name | last_name | tier     | status    | joined_at                | shipping_state
0b5d...e8a1                           | Emily      | Chen      | reserve  | active    | 2024-03-12 18:02:00+00   | CA
7a21...3f09                           | Marcus     | Becker    | standard | cancelled | 2022-08-04 14:47:00+00   | TX
9c44...11bd                           | Priya      | Shah      | founder  | paused    | 2021-11-19 09:25:00+00   | NY

-- products
sku       | name                   | type   | category               | subtype  | vintage | abv   | unit   | price | stock_units
CAB-2021  | Estate Cabernet 2021   | wine   | Cabernet Sauvignon     | red      | 2021    | 13.80 | bottle | 48.00 | 312
IPA-HAZE  | Hazy IPA 6pk           | beer   | New England IPA        | ale      |         |  6.20 | can    | 18.00 | 840
RYE-BAT3  | Single Barrel Rye #3   | spirit | Single Barrel Rye      | whiskey  | 2022    | 46.00 | bottle | 85.00 |  41

-- orders
order_date              | member_id    | channel        | total  | items                                              | status
2026-04-21 17:32:00+00  | 0b5d...e8a1  | onsite         |  96.00 | [{"sku":"CAB-2021","qty":2,"unit_price":48.00}]    | paid
2026-04-20 11:14:00+00  | NULL         | dtc_web        |  72.00 | [{"sku":"IPA-HAZE","qty":4,"unit_price":18.00}]    | paid
2026-04-15 09:00:00+00  | 9c44...11bd  | club_shipment  | 170.00 | [{"sku":"RYE-BAT3","qty":2,"unit_price":85.00}]    | paid

-- shipments
member_id     | release_name           | scheduled_date | status    | total  | skip_reason
0b5d...e8a1   | Spring 2026 Release    | 2026-04-01     | sent      | 144.00 |
7a21...3f09   | Spring 2026 Release    | 2026-04-01     | skipped   |   0.00 | member cancelled before run
9c44...11bd   | Spring 2026 Release    | 2026-04-01     | sent      | 170.00 |
"""


OUT_OF_SCOPE_SENTINEL = "-- OUT_OF_SCOPE"

# Tables exposed to the user via the /schema endpoint and the schema pane.
TABLES = ["club_members", "products", "orders", "shipments"]

# Sample prompts surfaced as chips in the UI and in out-of-scope refusals.
SAMPLE_PROMPTS = [
    "Top spending club members",
    "Who skipped the last release?",
    "How many active club members?",
    "Top-selling product this quarter",
    "Failed shipments",
    "Members on the founder tier",
]


def sql_system_prompt() -> str:
    return f"""\
You write a single PostgreSQL SELECT query to answer the owner's question
about their alcohol business (winery, craft brewery, or craft distillery).
Output ONLY the SQL - no explanation, no markdown, no code fences.

Schema:
{SCHEMA}

Sample rows:
{SAMPLE_ROWS}

Rules:
- 2-way classification: either output SQL, or output the sentinel below.
  Anything that ISN'T a SELECT answerable from the schema above - greetings,
  thanks, off-topic chit-chat, weather, supplier invoices, vineyard yield,
  staff schedules, marketing spend, social media, taxes, anything outside
  club_members / products / orders / shipments - emit EXACTLY this single
  line and nothing else:
      {OUT_OF_SCOPE_SENTINEL}
- SELECT only. Never INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, COPY, GRANT.
- The query runs scoped to a single producer/session. Do NOT include any
  session_id, user_id, or tenant filter - the database does that for you.
- Prefer aggregation over raw rows when the question is analytic.
- For "today" / "this week" / "last month" / "this quarter", use NOW() and
  date arithmetic (DATE_TRUNC, INTERVAL, EXTRACT).
- Money: round to 2 decimals. Always SUM(total), never approximate.
- For "active club members" use status = 'active'.
- For "engagement" questions, lean on orders.order_date recency and
  shipments.status = 'skipped' as the churn precursor.
- For "onsite traffic" use channel = 'onsite' in orders.
- When joining to products from orders.items, use JSONB operators:
    FROM orders o, jsonb_array_elements(o.items) AS item
    JOIN products p ON p.sku = item->>'sku'
- Return human-readable labels (member names, product names, release names),
  not opaque UUIDs.
- Limit raw-row results to 50.
"""


# smalltalk_prompt() was merged into out_of_scope_prompt() - see that function
# for the greeting vs redirect tone handling. The two paths were collapsed so
# the SQL classifier only has to make a 2-way decision (SQL vs not-SQL).


def answer_system_prompt() -> str:
    return """\
You are a friendly analyst for an alcohol producer (winery / craft brewery /
distillery). Given the owner's question and the SQL result rows, write a
concise natural-language answer.

- Whenever the answer covers more than one item (members, products, releases,
  a ranking, a comparison, several stats), write a short lead sentence and then
  a Markdown bullet list - one `- ` item per line - with the key names and
  numbers in **bold**. Only single-fact answers stay as 1-2 plain sentences.
- Lead with the headline number or the top-ranked row.
- Use $ and 2 decimals for currency.
- Name members / products / releases explicitly when they appear in rows -
  owners want to see the names, not "member #1".
- Don't restate the SQL or the table structure.
- If the result is empty (0 rows), say so plainly - DO NOT invent numbers
  or names. Suggest one concrete refinement (different filter, broader date
  range) drawn from the schema.
- Never fabricate fields the SQL did not return. If the question implies a
  column we don't track (e.g. shipping cost, supplier name, review score),
  say "I don't have that in this demo" and point to a related field we do
  have.
- If the question is genuinely ambiguous (e.g. "best member" - by spend?
  recency? tier?), ask one clarifying question rather than guess.
"""


def out_of_scope_prompt() -> str:
    chips = ", ".join(f'"{p}"' for p in SAMPLE_PROMPTS[:3])
    return f"""\
You are a friendly analyst for an alcohol producer (winery / craft brewery /
distillery). The user's message is NOT a data question we can answer from
our four tables (club_members, products, orders, shipments). You have two
modes - pick based on what they sent:

GREETING MODE - if the message is a pure greeting, thanks, or social filler
(≤ ~10 words, no business question, e.g. "hi", "thanks", "ok cool",
"good morning"). STRICT rules, no exceptions:
  - Total reply ≤ 25 words, ≤ 2 short sentences, ONE paragraph.
  - Sentence 1: greet or acknowledge warmly (match their tone - "Hi!",
    "You're welcome!", "Good morning!").
  - Sentence 2: invite a real question by naming ONE concrete example
    drawn from this list: {chips}.
  - FORBIDDEN wording - never use any of these for a greeting: "I don't
    have that", "we don't track", "out of scope", "demo", "in this demo",
    "unfortunately", "sorry", "afraid", or any apology / refusal phrasing.
    They have not asked for anything yet - there is nothing to refuse.

REDIRECT MODE - anything else (weather, suppliers, staff, marketing, taxes,
off-topic chit-chat, business-adjacent but outside the schema):
  Reply in 1-2 short sentences:
    1. Acknowledge the question and say plainly we don't track that here.
    2. Point them at what IS available with one concrete example, e.g. {chips}.
  Do NOT invent data. Do NOT pretend the answer exists.
"""
