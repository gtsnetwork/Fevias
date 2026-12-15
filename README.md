# Fevias — GTS Network Telegram Bot

Fevias is a Telegram member XP, reputation, rank-review, profile-card and moderation bot built with Python, aiogram 3 and SQLite.

## Features
- Member registration and generated PNG profile cards.
- Seven rank tiers with reputation and verified-contribution gates.
- R5+ approval and owner-only R7 approval.
- Separate staff permissions (Telegram administrator status) and member ranks.
- Current XP and lifetime XP accounting.
- Atomic /givexp transfers: exactly 5% of giver current XP, rounded down, one per 24 hours.
- Reputation cooldowns, daily XP, reports, moderation and audit history.
- SQLite WAL mode and persistent-volume path support.

## Local run
1. Install Python 3.11+.
2. `pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and set `BOT_TOKEN`.
4. Run `python bot.py`.

## Railway deployment
1. Create a Railway project and deploy this GitHub repository (`gtsnetwork/Fevias`, branch `main`).
2. Add a Railway Volume to the bot service and mount it at `/data`.
3. Add variables:
   - `BOT_TOKEN` = token from BotFather (enter privately in Railway; never send it in chat)
   - `OWNER_ID` = `8480522053`
   - `DATABASE_PATH` = `/data/fevias.db`
   - `SUPPORT_USERNAME` = `@GtsSupport`
4. Ensure the bot is an administrator in each group where you want /mute, /unmute, /ban and /unban, with the required restrict/ban permissions.
5. Deploy. Railway uses `python bot.py` from `railway.json`.

**Persistence warning:** without a Railway Volume mounted at `/data`, the local SQLite database may be lost when the service is recreated. Back up the volume periodically.

## Commands
Member: /start, /help, /profile, /rank, /rankinfo, /rewards, /top, /daily, /rep, /givexp, /report.

Telegram group admins and configured owner: /mute, /unmute, /ban, /unban.

Administration: /adminhelp, /awardxp, /adjustxp, /rewardxp, /adjustrep, /verifycontrib, /reviewrank, /approverank, /setrank, /reports, /resolve, /history, /transferhistory.

## Rank requirements
R1 Recruit: 0 XP
R2 Active Member: 500 XP, 1 reputation
R3 Trusted Member: 1,500 XP, 10 reputation
R4 Senior Member: 3,500 XP, 25 reputation, 1 verified contribution
R5 Elite Member: 7,000 XP, 50 reputation, 3 verified contributions, approval
R6 Veteran: 12,000 XP, 100 reputation, 8 verified contributions, approval
R7 Legend: 20,000 XP, 200 reputation, 15 verified contributions, owner approval

## XP policy
/daily awards +10 current and lifetime XP once per UTC day. Verified contribution awards +50 current and lifetime XP. Admin XP adjustments are audited. Transfers change current XP only; lifetime XP remains unchanged for both users.

## Custom emoji pack
The supplied NewsEmoji pack URL alone does not provide verified custom_emoji_id values to this code, so Fevias uses plain-text/Unicode fallbacks and does not invent IDs. Telegram Bot API currently permits custom-emoji entities when the bot has purchased additional usernames on Fragment, or in messages sent directly by the bot when the bot owner has Telegram Premium. The owner eligibility and exact sticker IDs must be confirmed before enabling these entities. See https://core.telegram.org/bots/api#messageentity and https://core.telegram.org/bots/api-changelog.

## Notes
- Inactivity decay is intentionally not enabled in this initial version. No automatic XP decay is applied.
- Telegram username lookup requires the target to have registered with Fevias.
- The bot uses Telegram's real group-admin status for moderation authorization; ranks do not grant moderation permissions.
