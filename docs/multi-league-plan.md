# One Deployment, Two Leagues: Plan

Dec 1, 2026

Run the cricket auction (Codet Premier League) and the football auction (Codet Football League) from **one deployment and one Supabase database**. Cricket stays in the `public` schema. Football gets its own `football` schema. A new index page at `/` lets people choose a league.

## 1. What the live database looks like today

Checked read-only on the Supabase project the app uses (`aws-1-us-west-2` pooler):

| Fact | Why it matters |
| --- | --- |
| All app tables are in `public` (12 tables, Alembic version `0004`) | Cricket can stay where it is. No data moves |
| The cricket auction is `finished`: 40 players, 27 sold, 45 lots, 112 audit rows | Real results. Every change to `public` must be additive |
| RLS is on for all 12 tables; `anon` and `authenticated` have table grants but no policies | The Data API can't read them. The football schema must be at least as locked down |
| The app connects through the **transaction pooler** (port 6543) as `postgres`, which may create schemas | `SET search_path` isn't safe across pooled transactions (see section 3), but creating the schema from a migration is |
| No raw SQL (`text()`) in `backend/app` | Every app query is built by SQLAlchemy, so the schema can be chosen per query |

## 2. The approach

1. **One codebase that knows two sports.** The `football` branch currently removes cricket fields. Instead, the unified code keeps both: players keep `role`, `batting_style` and `bowling_style` and gain an optional `position_id`. Each league declares its sport, and the API and UI switch on it.
2. **One schema per league.** `cricket` → `public` (unchanged), `football` → `football`. Both schemas have the same tables.
3. **The league is in every URL.** API: `/api/{league}/...`, WebSocket `/ws/{league}`, pages `/{league}/...`, so nothing can reach a league by accident.
4. **One deployment.** The same Vercel backend and frontend, the same database, the same environment variables. No new project.

The football engine already does everything cricket needs. With no position rules, the position checks do nothing. The per-player skip behaves exactly like today's per-category drop. The accelerated-round quota fix and squad fill also help cricket. So both leagues run one engine.

## 3. Database

### League registry

```python
# app/leagues.py
LEAGUES = {
    "cricket":  League(key="cricket",  schema="public",   sport="cricket",  name="Codet Premier League"),
    "football": League(key="football", schema="football", sport="football", name="Codet Football League"),
}
```

### Picking the schema per request

Use one SQLAlchemy engine with a session factory per league. Each factory sets a **schema translate map**:

```python
league_engine = engine.execution_options(schema_translate_map={None: league.schema})
SessionLocal[league.key] = async_sessionmaker(league_engine, expire_on_commit=False)
```

Every statement then names its schema in the SQL itself (`football.players`). This is what makes it safe on the Supabase **transaction pooler**. `SET search_path` is a session setting: pgbouncer hands the server connection to other clients between transactions, so a cricket request could run with football's search path, or the reverse. The models stay schema-free, and connection usage doesn't change (NullPool on Vercel).

### Migrations per schema

- `alembic/env.py` reads `-x league=football`, runs `CREATE SCHEMA IF NOT EXISTS`, and stores the version table inside that schema (`version_table_schema=schema`). It also runs `SET LOCAL search_path TO <schema>` inside the migration transaction. `SET LOCAL` only lasts for that transaction, so it is safe even on the transaction pooler. That covers the plain-SQL statements in old migrations.
- Commands, run from a laptop:
  - `alembic -x league=cricket upgrade head`
  - `alembic -x league=football upgrade head`
  - Vercel never runs migrations.
- **`0002_seed` becomes league-aware.** It seeds only on an empty cricket schema. It has already run on `public`, so production doesn't notice the change.
- **`0003` and `0004`** already skip a database with no data, so they do nothing in a fresh `football` schema.
- **New `0005_multi_league` is additive only.** It replaces the football branch's 0005, which drops cricket columns. It:
  - creates `positions` and `registrations`
  - adds `players.position_id` (nullable), `tiers.color` (with a default, plus colours for the 5 existing keys) and `settings.registration_open` (default false)
  - seeds the football defaults if the schema is empty
- On `public` it changes no existing rows. The cricket code deployed today keeps working after this migration, so **migrate first, deploy second**.

### Locking down the football schema on Supabase

Run once, inside 0005 when the league is football:

```sql
REVOKE ALL ON SCHEMA football FROM anon, authenticated;
ALTER TABLE football.<each table> ENABLE ROW LEVEL SECURITY;
```

Don't add `football` to **Settings → Data API → Exposed schemas**. The app connects as the table owner, so RLS doesn't affect it.

## 4. Backend

| Area | Change |
| --- | --- |
| Routing | All existing routers sit under `APIRouter(prefix="/api/{league}")`. A `league` dependency checks the path against `LEAGUES` (404 otherwise). `get_session` depends on it and opens that league's session. `/api/health` stays global |
| New public endpoint | `GET /api/leagues`: name, sport, auction status and `registration_open` for each league, for the index page |
| Engines | `app.state.engines[league]`: one `AuctionEngine` per league, each with its own lock, lot timers, WebSocket manager and bid rate limits. Created lazily, so Vercel needs no changes. `tick` and `recover` run per league |
| WebSocket | `/ws/{league}?token=…` |
| Logins | Each schema has its own `users`, so each league has its own logins. **The JWT carries the league** (`lg` claim). Every route and the socket reject a token from the other league. Without this, cricket user id 2 could act as football user id 2. Login lockout keys include the league |
| Sport rules | Football requires `position_id` on players; cricket accepts `role`, `batting_style` and `bowling_style`. Registration endpoints return 404 for cricket (a per-league flag, so cricket can switch it on later) |
| Seeds | `seed_cricket()` (today's 41 players and Rs 200M defaults) and `seed_football()` (the `football` branch seed) |
| Snapshot and settings | Include `league`, `sport` and `league_name` so one UI can switch fields |
| Images | Per schema, served at `/api/{league}/images/{id}` |
| Abuse limits | The per-IP API budget stays shared across leagues, which is the right behaviour for one deployment |
| Old URLs | For one release, unprefixed `/api/...` serves cricket, so a browser holding the old frontend keeps working. Remove it after that |

## 5. Frontend

### Routes

| Path | Screen |
| --- | --- |
| `/` | **League picker (new).** Two large cards: "Codet Premier League · Cricket" and "Codet Football League · 5-a-side". Each shows its logo, a live/not started/finished badge from `/api/leagues`, and "Enter". The football card adds "Register to play" while registration is open |
| `/:league/login`, `/:league/room`, `/:league/teams`, … | Today's app, scoped to a league |
| `/football/register` | The public sign-up form |
| `/login`, `/room`, etc. | Redirect to `/cricket/...`, so old links and bookmarks keep working |

### League context

- A `LeagueProvider` reads `:league` from the URL. The API client prefixes `/api/${league}`, and the socket and polling use `/ws/${league}`.
- Sessions are stored per league (`cpl.session.cricket`, `cpl.session.football`), so the admin can be logged into both in two tabs.
- The auction store resets when the league changes.
- The header gets a small league switcher.

### Differences by sport

| Area | Cricket | Football |
| --- | --- | --- |
| Player card and form | Role, bat, bowl | Position badge |
| Positions | Positions table and team GK/DEF chips hidden | Shown |
| Registrations | Nav item hidden | Shown |
| Teams and Results | Grouped by category | Pitch line-up and by position |

Everything else is shared: the room, bidding, categories, squad fill and history.

### Branding

Each league has its own name, logo and page title. "Codet Football League" replaces the "CPL Auction · Football" label, and the football logo is still needed. Vercel needs no changes: `/api/:path*` and the SPA fallback already cover the new paths.

## 6. Tests

- `conftest` creates both schemas in `cpl_test` and runs both migrations. Fixtures take a league.
- **Cricket regression.** Run `main`'s cricket tests against `/api/cricket`: 41-player seed, 7–9 squads, tier drops, CSV.
- **Football.** Run the `football` branch tests against `/api/football`.
- **Isolation tests (new):**
  - a cricket token gets 401 on `/api/football/...`, and the reverse
  - football players and registrations never appear in the cricket snapshot
  - a bid in one league doesn't touch the other's purses
  - both leagues can run a lot at the same time
- **Migration test.** Restore a `pg_dump` of the live `public` schema into a local database, run `alembic -x league=cricket upgrade head`, and check that every row count and result is unchanged.
- **Playwright:**
  - The index page shows both leagues.
  - A football player registers, is approved and is sold.
  - The finished cricket auction's results still load.

## 7. Rollout

1. **Code.** Commit the `football` branch. Branch `multi-league` from it, restore the cricket fields and seed, and add the league routing. When it's tested, merge into `main` and deploy from `main`. The `football` branch is then retired.
2. **Rehearse.** Run both migrations against a local copy of the live `public` schema plus an empty `football` schema. Then run the full test suite.
3. **Back up.** Take a Supabase backup or `pg_dump` of `public`.
4. **Migrate production**, direct from a laptop:
   - `alembic -x league=cricket upgrade head`, which adds the new columns and tables to `public` and leaves cricket data alone
   - `alembic -x league=football upgrade head`, which creates and seeds `football`
   - Check the Data API exposed schemas and RLS on `football`.
5. **Deploy** the unified backend and frontend. No new environment variables are needed, apart from optional football login passwords such as `FOOTBALL_ADMIN_PASSWORD`, used by the football seed.
6. **Smoke test.**
   - `/` shows both leagues.
   - `/cricket/results` still shows the finished auction.
   - Log in to `/football/login` and open registration.
7. **Cleanup.** After a week, remove the unprefixed `/api/...` cricket routes.

## 8. Risks

| Risk | Mitigation |
| --- | --- |
| A route that forgets the league and hits `public` | The league is part of the router prefix, so it can't be missed. There's no default session without a league |
| A token used across leagues | The `lg` claim is checked on every request and socket, and a test covers it |
| A migration mistake on live cricket data | 0005 only adds to `public`. Rehearse on a dump, back up first, and migrate before deploying |
| Search path leaking through the pooler | The app never uses `search_path`, only schema-qualified SQL. Migrations use `SET LOCAL` |
| Merge pain between `main` and `football` | Unify once on `multi-league`, then retire the `football` branch so only one codebase remains |

## 9. Effort

About 3 to 4 days:

| Work | Time |
| --- | --- |
| League registry, session per schema, routing and token claim | 1 day |
| Migrations, league-aware seeds and the rehearsal on a dump | 0.5–1 day |
| Frontend league context, index page and sport switches | 1 day |
| Tests, Playwright and the production rollout | 0.5–1 day |
