# CPL Auction: Football Edition Plan

Dec 1, 2026 · branch `football`

This is the same CPL Auction app, under the same name, for a 5-a-side football league with 3 teams. Each team ends the auction with exactly 8 players: a goalkeeper and 4 outfield players on the pitch, plus 3 substitutes. Every team must have at least one goalkeeper and at least one defender.

Players aren't typed in by the admin any more. Each player signs up on a public registration page, and the admin reviews every sign-up. When the admin approves a player, the admin also puts them in a category, and only then does the player join the auction pool.

Most of the cricket app carries over unchanged: the bid engine, timers, live room, logins, abuse protection, admin controls, history and deployment. The new work is:

- the public registration page and the admin review screen
- categories the admin can fully define
- position rules (goalkeeper and defender minimums)
- the squad maths for a fixed 8-player squad
- the football player profile and the screens that show squads

## 1. Decisions

### Settled

| Question | Answer |
| --- | --- |
| Teams | 3. The existing `owner1`–`owner3` logins and the 3-column layouts stay as they are |
| Squad | Exactly 8 players per team (5-a-side: 5 on the pitch and 3 substitutes) |
| Position minimums | Each team needs at least 1 goalkeeper and at least 1 defender |
| Player pool | Built from registrations. A player joins the pool only once the admin approves them |
| Categories | Set by the admin: the admin assigns each player's category on approval, and defines the categories and their rules |

### Still open (with the answer the plan assumes for now)

| # | Question | Assumed answer |
| --- | --- | --- |
| 1 | Can a team have a second goalkeeper? | No: 1 at most. The admin can change it |
| 2 | Purse and the default categories | Rs 150M; the 5 cricket category names with new quotas (section 4). The admin can change all of it |
| 3 | Does the registration form take a photo? | No. The admin adds photos on the Players screen |
| 4 | Do players get told they've been approved? | Not by the app (there's no email service). The admin tells them, for example in the WhatsApp group |
| 5 | Do owners pick a starting five after the auction? | No: the app shows an automatic line-up |

## 2. Branch and deployment

- **Branch.** `football` was cut from `main` at `995f475`. It is long-lived and is never merged back into `main`.
- **Shared fixes.** Fixes to code both sports use (engine, security, realtime) go into `main` first and are then merged into `football` with `git merge main`. To keep those merges small, the football changes stay in the files listed in section 11, and shared engine code is extended rather than rewritten.
- **Separate deployment.** A second Railway service deploys from the `football` branch, with its own Postgres plugin. It must never point at the cricket database: the schema differs and the seed would clash. On Vercel, create two new projects and change the `/api` rewrite target in [web/vercel.json](../web/vercel.json), which points at the cricket backend today.
- **Deploy registration early.** Registration needs only phases 1 and 2 of the build (section 11). Shipping those first lets players sign up while the auction changes are still being built. From then on the database holds real sign-ups, so every later migration must keep existing data.
- **Same name, clear edition.** The app stays "CPL Auction" and "Codet Premier League". A small "Football" label goes in the header, on the login and registration screens, and in the page title, so nobody bids in the wrong tab while both auctions are open.
- **Logo.** The current logo shows a batter and a cricket ball, so these files need a football version: [web/public/logo.webp](../web/public/logo.webp), `logo-192.webp`, `favicon.png` and `apple-touch-icon.png`.

## 3. Player registration

### Flow

1. The admin opens registration on the Registrations screen and shares the link (`https://<domain>/register`), for example in the league's WhatsApp group.
2. The player fills in the form, without logging in.
3. The sign-up is saved as **Pending**. The player sees "Thanks! The organiser will review your registration."
4. The admin reviews the sign-up and either:
   - **Approves** it and picks a category. The app creates a player in that category, at the back of its queue, and the player is now in the auction pool.
   - **Rejects** it, with an optional reason that only the admin sees. A rejected sign-up can be moved back to Pending.
5. Registration closes when the admin switches it off, and automatically when the auction starts. Once the auction has started, approvals are blocked (409) until a reset, so the pool stays fixed.

### The form (`/register`)

| Field | Rules |
| --- | --- |
| Full name | Required, 2–64 characters |
| Email | Required, a valid address, one sign-up per email (case-insensitive) |
| Position | Required. One of Goalkeeper, Defender, Midfielder or Forward, shown as four cards with a one-line description of the 5-a-side role |
| Description | Required, up to 500 characters. The hint suggests playing style, experience, and whether they can also play another position (e.g. "can keep goal") |

- The page works on a phone first, because most people will open the link from WhatsApp.
- When registration is closed, the page says so instead of showing the form.
- A short note under the email field says "Only the organiser sees your email."
- The login page gets a "Want to play? Register" link.

### Admin review (`/admin/registrations`)

- **Tabs.** Pending, Approved and Rejected, each with a count. A badge on the admin's nav item shows how many are pending.
- **Position counts.** A strip shows approved players per position against what the 3 teams need: at least 3 goalkeepers and 3 defenders. It turns amber when there are too few.
- **Each sign-up.** Name, email, position, description and when it was sent.
- **Before approving.** The admin can fix the name, position or description (for example a typo, or a player who picked the wrong position).
- **Approve.** Needs a category. The admin can tick several sign-ups and approve them into one category at once.
- **Moving players later.** After approval, the player is managed on the Players screen like any other: change category, add a photo, reorder the queue. If the admin removes an approved player before the auction, their sign-up goes back to Pending.
- **Export.** A CSV of all sign-ups (name, email, position, status, category), for the admin only.
- **Adding players directly.** The admin can still add a player directly on the Players screen or by CSV import, for someone who can't use the form.

### Privacy

- Emails are stored only in the `registrations` table. They never appear in the live room data, the WebSocket, the players API, History or the results CSV, so owners and the shared viewer login never see them.
- After the league, the admin can delete all registration data with one button. The players and the auction results stay.

### Abuse protection

The form is the app's first public write endpoint, so it gets its own limits on top of the existing per-IP limit and 2 MB body cap:

- **Per-IP limit.** 5 sign-ups per IP per hour, using the existing `TokenBucket` in [security.py](../backend/app/security.py).
- **Cap on pending sign-ups.** At most 200 pending at once, so a flood can't fill the database.
- **Honeypot field.** A hidden field people never see. When a bot fills it in, the app replies as if the sign-up succeeded but saves nothing.
- **Validation.** Strict length limits, control characters removed, emails lower-cased.
- **No IP addresses stored.**
- **CAPTCHA, only if spam appears.** Cloudflare Turnstile can be added later. It isn't part of this build.

## 4. Auction rules for 5-a-side

### Squad

Every team must finish with exactly 8 players, so `min_squad = max_squad = 8`. With 3 teams that is 24 places. The pool needs at least 24 approved players, and about 30 makes for real bidding.

### Categories (admin-defined)

The auction still runs one category at a time, as in cricket. The admin now controls the categories completely on the Rules screen until the auction starts:

- add, rename, recolour, reorder and remove categories
- set each one's maximum players per team, base price and bid step

The order of the list is the order of the auction, and an unsold player drops to the next category down. Within a category, the admin still puts players on the block in order, at random or by picking one. Two limits apply:

- A category that still has players in it can't be removed.
- The quotas must add up to at least the squad size (8).

**The seeded quotas add up to more than 8.** In cricket the quotas add up to the 9-player maximum. That works only because the minimum is 7, which leaves 2 spare places. With a fixed squad of 8, quotas that add up to exactly 8 would fix every team's category mix. A team that lost every Platinum lot could then never reach 8, because nothing can fill a Platinum slot once that category is over.

Seeded defaults, all editable:

| Category | Max per team | Base price | Slots across 3 teams |
| --- | --- | --- | --- |
| Platinum | 1 | Rs 20M | 3 |
| Diamond | 2 | Rs 10M | 6 |
| Gold | 3 | Rs 5M | 9 |
| Silver | 3 | Rs 2.5M | 9 |
| Emerging | 2 | Rs 1M | 6 |
| **Total** | **11** (squad is 8) |  | **33** |

A typical squad bought at base prices (1 Platinum, 2 Diamond, 2 Gold, 2 Silver, 1 Emerging) costs Rs 56M. A Rs 150M purse leaves about Rs 94M for bidding wars. In cricket, base prices take Rs 76M of a Rs 200M purse, so the competition for players stays about the same. The IPL-style bid steps don't change.

### Positions

Positions get their own rule table on the Rules screen, next to the categories.

| Position | Short | Min per team | Max per team |
| --- | --- | --- | --- |
| Goalkeeper | GK | **1** | 1 |
| Defender | DEF | **1** | 8 |
| Midfielder | MID | 0 | 8 |
| Forward | FWD | 0 | 8 |

Each player has one position, the one picked at registration (the admin can change it). The pool needs at least 3 goalkeepers and 3 defenders. The Registrations and Rules screens warn when it has fewer.

### Rule changes

These add to the cricket rules in [build-plan.md](build-plan.md#how-bidding-works). Any rule not listed here stays the same.

1. **Position cap.** A team that already has the maximum for the player's position can't bid. Reason code `POSITION_FULL` ("You already have a goalkeeper").
2. **Keep places for missing positions.** A team can't buy a player if it would then have too few empty places left for the positions it still needs. For example, a team with 6 players and no goalkeeper or defender can't buy a midfielder: that would leave 1 place for 2 required positions. Reason code `POSITION_NEEDED` ("Keep your last places for a goalkeeper and a defender").
3. **Purse reserve.** The formula doesn't change: the purse minus (players still needed after this one × the cheapest base price among categories where the team has a slot). With a minimum of 8, it now protects all 8 places.
4. **Players no team can buy skip the block.** Today a whole category drops once every team has filled it. This becomes a check on each player. If no team could legally buy a queued player (category full, position full or squad full), the player drops to the first lower category where some team could. If no such category exists, the player goes to the unsold pool. For example, once every team has a goalkeeper, the remaining goalkeepers go to the pool instead of opening lots nobody can bid on.
5. **The accelerated round ignores category quotas.** Nominated players are offered again at the lowest base price. Only the squad cap, the position rules and the purse apply. Section 4.1 explains why.
6. **Squad fill (new).** After the main and accelerated rounds, a team may still be short of 8, for example because nobody nominated the defender it needed. The admin can then allot a player from the unsold pool to that team at the lowest base price. The position rules and the team's purse still apply. Each allotment is saved as a sold lot with round `allotment`, so History, Undo and the CSV export handle it with no extra work.
7. **Auction end.** The auction finishes when every team has 8 players. If the queue and the pool run out first, the room shows which teams are short and what each one needs (for example "Team Two: 1 short, needs DEF").

### 4.1 A gap that also exists on `main`

`start_accelerated` moves every nominated player into the lowest category ([auction.py:641](../backend/app/engine/auction.py#L641)), and that category's quota still applies. A team whose Emerging slots are full therefore can't bid in the accelerated round at all. If every team's Emerging slots are full, `_drop_exhausted` sends the whole accelerated queue to the pool at once and the round ends immediately.

In cricket the 2 spare places usually hide this. In football every team needs exactly 8, so it would leave teams short. Rule 5 fixes it. Because the fix applies to cricket as well, it should go into `main` first and then be merged into `football`.

## 5. Data model

| Table | Change |
| --- | --- |
| `registrations` (new) | id, name, email (unique on `lower(email)`), position_id, description, status (`pending` / `approved` / `rejected`), reject_reason, player_id (FK, `ON DELETE SET NULL`), created_at, reviewed_at, reviewed_by |
| `positions` (new) | id, key (`gk` / `def` / `mid` / `fwd`), name, short, sort, min_per_team, max_per_team. 4 rows seeded |
| `players` | Add `position_id` (required). Drop `role`, `batting_style` and `bowling_style`. The registration description goes into the existing `note` field, which the auction screen already shows |
| `tiers` (categories) | Add `color`, a name from a fixed palette (indigo, sky, amber, zinc, emerald, rose, violet, orange). Rows can now be added, removed and reordered |
| `settings` | Add `registration_open` (bool, default false). Seeded values: `purse` 1500 (Rs 150M), `min_squad` 8, `max_squad` 8 |
| `lots` | `round` gains the value `allotment`. It's a string column, so the schema doesn't change |
| `teams`, `users` | No change: 3 teams, plus `admin`, `owner1`–`owner3` and `viewer` |

**Seed.** The production seed creates the categories, positions, teams, users and settings, but **no players**, because the pool comes from registrations. `SEED_DEMO_PLAYERS=true` adds about 30 made-up players with positions for local development, and the tests use the same set.

### Migrations

The tests run `alembic downgrade base` and then `upgrade head` at the start of every test session, and a football database always starts empty. The chain therefore has to work from an empty database:

- **`0002_seed` does nothing on this branch.** It imports the live `app.seed.seed()`, which will now insert football-only columns. At revision 0002 those columns don't exist yet, so the import would fail. Replace the body with a one-line docstring saying seeding moved to 0005.
- **`0003` and `0004` stay as they are.** Both already skip a database that has no data.
- **New `0005_football.py`.** It creates `positions` and `registrations`, alters `players`, `tiers` and `settings`, and then calls `seed()`. Its downgrade deletes the data and reverses the schema changes.
- **Later migrations keep data.** Once registration is live, every new migration must keep existing sign-ups and players.

### Config

- `SEED_DEMO_PLAYERS` (default false).
- `REGISTRATION_PER_HOUR` (default 5) and `REGISTRATION_MAX_PENDING` (default 200).
- Add `pydantic[email]` to [pyproject.toml](../backend/pyproject.toml) to validate email addresses.

## 6. Engine

### `rules.py` (pure functions, unit-tested first)

```python
@dataclass(frozen=True)
class PositionRule:
    id: int
    min_per_team: int
    max_per_team: int
    name: str = ""

@dataclass(frozen=True)
class TeamPosition:
    id: int
    purse_remaining: int
    tier_counts: Mapping[int, int] = field(default_factory=dict)
    position_counts: Mapping[int, int] = field(default_factory=dict)   # new

POSITION_FULL = "POSITION_FULL"
POSITION_NEEDED = "POSITION_NEEDED"

def unmet_minimums(counts, positions) -> int:
    """Places still owed to position minimums (GK + DEF by default)."""

def position_block(team, position_id, positions, cfg) -> str | None:
    """POSITION_FULL at the cap; POSITION_NEEDED when buying this player would leave
    fewer free places than unmet minimums."""

def bid_block_reason(team, tier, tiers, positions, cfg, amount, high_team_id,
                     position_id, round) -> str | None:
    # own high bid -> squad cap -> category quota (skipped when round != "main")
    # -> position cap / need -> purse reserve

def can_buy(team, tier, tiers, positions, cfg, position_id, round) -> bool:
    """Every rule except price. Decides whether a queued player has any buyer."""

def drop_target_for(player, teams, tiers, positions, cfg) -> TierRule | None:
    """First category at or below the player's current one where some team can_buy; None -> pool."""
```

`can_buy` and `drop_target_for` replace `exhausted_tiers` and `drop_target`. A category with no buyer becomes simply a category where none of the waiting players can be bought.

### `auction.py` and `snapshot.py`

| Function | Change |
| --- | --- |
| `place_bid` | Loads the player's position and the lot's round and passes both to `bid_block_reason` |
| `_drop_exhausted`, renamed `_skip_unsellable` | Checks each player with `drop_target_for`. Still emits `tier_closed` with the list of moves, in the same shape as today, so the live feed keeps working |
| `start` | Also sets `registration_open = false` |
| `start_accelerated` | Unchanged, because the quota skip lives in the rules |
| `allot(user, team_id, player_id)` (new) | Admin only. Needs no open lot, an empty queue and a player in the pool. The team must pass `can_buy` and afford the lowest base price. Creates `Lot(round="allotment", status="sold")`, charges the purse, writes an audit entry, and broadcasts `lot_closed` and `teams_updated` |
| `_should_finish` | Ends the auction once every team has `max_squad` players; otherwise unchanged |
| `undo_sale` | Also undoes allotments. An undone allotment sends the player back to the pool, not the queue |
| `reset` | Restores players to their original category, as today. Registrations are untouched |
| `position_counts()` (new, in snapshot) | Same query as `tier_counts`, grouped by `position_id` |
| `build_teams` | Adds `position_counts`, `needs` (e.g. `{"gk": 1, "def": 1}`) and `short_by` (players still needed) |
| `build_snapshot` | Adds `positions` and `position_supply` (the count of queued and pool players per position). Category data includes `color`. No registration data at all |
| `player_dict` | Returns `position_id` in place of the cricket fields |

## 7. API

### Public (no login)

| Method and path | Purpose |
| --- | --- |
| `GET /register/info` | `{open, positions}`, so the form knows whether to show itself and which positions to offer |
| `POST /register` | Body `{name, email, position_id, description, website}`, where `website` is the honeypot. Returns 201. Errors: 409 for a duplicate email, 403 when registration is closed, 429 over the rate limit, 503 when the pending cap is reached |

### Admin

| Method and path | Purpose |
| --- | --- |
| `GET /registrations?status=` | List sign-ups, with counts per status and per position |
| `GET /registrations/summary` | Pending count, for the nav badge (polled every 30 s on admin screens) |
| `PATCH /registrations/{id}` | Edit name, position or description before approval |
| `POST /registrations/approve` | `{ids, tier_id}`. Approves one or many into a category. 409 once the auction has started |
| `POST /registrations/{id}/reject` | `{reason?}` |
| `POST /registrations/{id}/reopen` | Rejected → Pending |
| `DELETE /registrations/{id}` | Delete one sign-up |
| `DELETE /registrations` | Delete all registration data (asks to type DELETE) |
| `GET /registrations/export.csv` | All sign-ups with emails |
| `PUT /registrations/open` | `{open}`. Opens or closes the form. 409 once the auction has started |

### Changed

| Method and path | Change |
| --- | --- |
| `GET /settings`, `PUT /settings` | Category rows can be added (no `id`), removed (left out of the list; refused if they hold players) and reordered (list order = rank). Each has a `color`. A new `positions` list (min, max). Reject the rules unless each position's minimum is at most its maximum, the minimums add up to at most `max_squad`, and the category quotas add up to at least `min_squad` |
| `POST /players`, `PATCH /players/{id}` | `position_id` replaces `role`, `batting_style` and `bowling_style`. A player on the block or already sold can't change position, just as they can't change category today |
| `DELETE /players/{id}` | If the player came from a registration, that sign-up goes back to Pending |
| `GET /players?position=` | New filter |
| `POST /players/import` | CSV columns: `name, tier, position, note`. The position can be the key, the short form or the full name (`gk`, `GK`, `Goalkeeper`). A row without a valid position is rejected |
| `POST /auction/allot` (new) | Admin only. Body `{team_id, player_id}` |
| `GET /export/results.csv` | Adds a `position` column. Allotted players show the round `allotment` |
| WebSocket `bid_rejected` | New reason codes `POSITION_FULL` and `POSITION_NEEDED` |

## 8. Frontend

| File | Change |
| --- | --- |
| `pages/Register.tsx` (new) | The public form: logo and "Football" label, the four position cards, the description box with a character count, a hidden honeypot field, and the success and closed states |
| `pages/Registrations.tsx` (new) | The admin review screen from section 3: tabs, position counts against needs, edit, single and bulk approve with a category picker, reject and reopen, CSV export, the open/close toggle, and delete-all |
| [routes.tsx](../web/src/routes.tsx) | `/register` sits outside `RequireAuth`, and the catch-all must not redirect it. `/admin/registrations` goes under `RequireAdmin` |
| [components/Layout.tsx](../web/src/components/Layout.tsx) | Admin nav item "Registrations" with the pending badge. "Football" edition label and the new logo |
| [pages/Login.tsx](../web/src/pages/Login.tsx), [index.html](../web/index.html) | "Want to play? Register" link, edition label, logo, title |
| [api/types.ts](../web/src/api/types.ts) | New `Position` and `Registration` types. `color` on `Tier`. New fields on `Player`, `Team`, `Snapshot` and `Settings` |
| [lib/rules.ts](../web/src/lib/rules.ts) | `bidBlockReason` checks in the same order as the server: "Goalkeeper place full", "Keep your last places for a goalkeeper and a defender". It skips the quota check when `lot.round !== "main"`. Add text for the two new reason codes |
| [components/ui.tsx](../web/src/components/ui.tsx) | `TierBadge` takes its colour from `tier.color` instead of the fixed key map. New `PositionBadge`: GK amber, DEF blue, MID green, FWD red |
| [components/OnTheBlock.tsx](../web/src/components/OnTheBlock.tsx) | A position badge replaces the cricket role and the bat and bowl chips. The description shows as today's note |
| [components/TeamCard.tsx](../web/src/components/TeamCard.tsx) | A row under the category slot bars: "GK ✓ DEF ✓", with a missing one shown as "Needs GK" in amber |
| [components/SidePanels.tsx](../web/src/components/SidePanels.tsx) | Position badges in the queue and the pool, and a position filter on the pool. Pool players no team can buy are greyed out for nominations. New admin **Squad fill** panel listing the short teams, what each needs, and an Allot button for each pool player |
| [components/ControlBar.tsx](../web/src/components/ControlBar.tsx) | Shows "Squad fill" when the queue is empty and a team is short |
| [pages/Teams.tsx](../web/src/pages/Teams.tsx) | The squad list groups by position, with a toggle to group by category. The team page adds a pitch view |
| [pages/Results.tsx](../web/src/pages/Results.tsx) | A pitch line-up for each team |
| [pages/Players.tsx](../web/src/pages/Players.tsx) | Position filter and column. The form gets a position select, and "Description" replaces the cricket fields. A small marker for players who came from a registration (no email shown). Update the CSV hint |
| [pages/Rules.tsx](../web/src/pages/Rules.tsx) | The category editor: add, remove (disabled while the category holds players), move up and down, colour swatch, quota, base price, step. A positions table (min, max). Warnings when quotas add up to less than the squad, minimums add up to more than the squad, or the pool has fewer goalkeepers or defenders than teams. Rewrite the accelerated-round text |
| `components/Pitch.tsx` (new) | A 5-a-side pitch in SVG: the goalkeeper, 4 outfield players placed by position, and a 3-player bench. The line-up is automatic: the goalkeeper, the most expensive defender, then the 3 most expensive of the rest |

## 9. Tests

### Update existing

- `conftest.py`: use the football seed with `SEED_DEMO_PLAYERS`.
- `test_auction.py`, `test_api.py` and `test_pool.py`: purse values (1500, not 2000), category quotas, and the cricket roles in the player and CSV tests.
- `test_rules.py`: `TierRule` fixtures with the new quotas, and reserve numbers for an 8-player minimum.

### New

- **Registration:**
  - A sign-up is saved as pending.
  - A duplicate email is refused, whatever its capitalisation.
  - A closed form returns 403, the rate limit returns 429, and the pending cap returns 503.
  - A filled-in honeypot returns 201 but saves nothing.
  - Emails appear nowhere in `/auction/state`, `/players`, the WebSocket `state` event or the results CSV, checked as the viewer login.
- **Approval:**
  - Approving creates a queued player at the back of the chosen category.
  - Bulk approve works.
  - Approval is blocked after the start.
  - Reject, then reopen, works.
  - Removing an approved player sends the sign-up back to Pending.
  - Starting the auction closes registration.
- **Categories:**
  - Categories can be added, removed and reordered.
  - A category that holds players can't be removed.
  - Quotas that add up to less than the minimum squad are refused (422).
  - A reorder changes the auction order and the drop order.
- **Rules:** table-driven tests for `POSITION_FULL`, `POSITION_NEEDED` (goalkeeper and defender both missing), `can_buy` and `drop_target_for`, including a goalkeeper no team can buy going straight to the pool.
- **Accelerated round:** a team with its Emerging slots full can still buy (rule 5).
- **Allotment:**
  - Only from the pool, and only to a short team.
  - The purse is charged.
  - Undo sends the player back to the pool.
  - The CSV export lists it.
- **Full random-bot auction** with 3 teams and 30 demo players. At the end, after squad fill:
  - every team has exactly 8 players, 1 goalkeeper and at least 1 defender
  - no purse is negative
  - no category quota was broken in the main round
- **Playwright:**
  - A player registers, the admin approves them into a category, and the player shows up in the queue.
  - Then one bid-and-sell cycle runs, including one bid refused by the goalkeeper rule.

## 10. Risks

- **Too few goalkeepers or defenders sign up.** The Registrations and Rules screens show the counts against the 3 needed. The admin can chase sign-ups, or change a player's position before approving (for example someone whose description says "can keep goal").
- **Spam sign-ups.** The per-IP limit, the pending cap and the honeypot stop casual abuse. If a real spam wave arrives, add Cloudflare Turnstile.
- **Personal data.** Emails are the only personal data, they're visible only to the admin, and they can be deleted in one action after the league.
- **Merge conflicts with `main`.** Both branches change `rules.py` and `auction.py`. Put the fixes both sports share (rule 5 and the per-player skip) into `main` first, so the football branch only adds positions on top.
- **Two live auctions.** Separate domains and databases keep them apart. Label both clearly and give each owner a different password on each.

## 11. Build order

About 5 to 6 working days. The engine, the live room, logins and deployment already exist. Phases 1 and 2 can go live on their own, so players can register while the rest is built.

| Phase | Work | Time |
| --- | --- | --- |
| 0 | Branch and this plan | Done |
| 1 | **Data:** migration 0005, models, seed (no players, plus a demo set), schemas, `registration_open`. Fix the existing tests this breaks | 0.5–1 day |
| 2 | **Registration:** public endpoints and their limits, admin review endpoints, the Register and Registrations pages, the position select on Players, the edition label and logo. **Deploy, then share the link** | 1–1.5 days |
| 3 | **Categories, rules and engine:** the category editor (API and Rules screen), position rules, the per-player skip, the accelerated quota skip, allotment, new snapshot fields. Rules tests first, then engine tests | 1.5–2 days |
| 4 | **Auction screens:** OnTheBlock, TeamCard, bid reasons, Squad fill panel, Teams and Results with the pitch view | 1 day |
| 5 | **Dry run:** a bot auction on the deployed app, then a mock auction with the 3 real owners, before registration closes | 0.5–1 day |

These files change only on this branch, which keeps merges from `main` small:

- **Backend:** `seed.py`, `schemas.py`, `models.py` (player fields, positions, registrations, category colour), the position parts of `rules.py`, the player and team dicts in `snapshot.py`, the players and settings routers, the new registrations router, and migration 0005.
- **Frontend:** the files in section 8.
