import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import Message, BufferedInputFile
from dotenv import load_dotenv

from database import Database
from cards import render_member_card

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "8480522053"))
DB_PATH = os.getenv("DATABASE_PATH", "/data/fevias.db")
SUPPORT = os.getenv("SUPPORT_USERNAME", "@GtsSupport")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("fevias")

RANKS = [
    (1, "Recruit", 0, 0, 0),
    (2, "Active Member", 500, 1, 0),
    (3, "Trusted Member", 1500, 10, 0),
    (4, "Senior Member", 3500, 25, 1),
    (5, "Elite Member", 7000, 50, 3),
    (6, "Veteran", 12000, 100, 8),
    (7, "Legend", 20000, 200, 15),
]
RANK_BENEFITS = {
    1: "Access to the GTS member community.",
    2: "Recognised active-member status.",
    3: "Trusted-member recognition and priority community consideration.",
    4: "Senior-member recognition and eligibility for selected community initiatives.",
    5: "Elite recognition; promotion requires administrator approval.",
    6: "Veteran recognition; promotion requires administrator approval.",
    7: "Legend status for exceptional contributions; President or Vice President approval required.",
}

db = Database(DB_PATH)
bot = Bot(TOKEN or "123456:TEST_TOKEN")
dp = Dispatcher()


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def rank_for_member(row):
    # R2-R4 require XP plus reputation/contribution gates. R5-R7 also
    # require an explicit approval recorded in approved_rank.
    xp = int(row["current_xp"])
    rep = int(row["reputation"])
    contributions = int(row["verified_contributions"])
    approved = int(row["approved_rank"])
    eligible = 1
    for item in RANKS[1:4]:
        if xp >= item[2] and rep >= item[3] and contributions >= item[4]:
            eligible = item[0]
        else:
            break
    for item in RANKS[4:]:
        if approved >= item[0] and xp >= item[2] and rep >= item[3] and contributions >= item[4]:
            eligible = item[0]
        else:
            break
    return RANKS[eligible - 1]


def rank_line(rank):
    return f"R{rank[0]} — {rank[1]}"


def mention(user):
    name = (user.full_name or "Member").replace("<", "").replace(">", "")
    return f'<a href="tg://user?id={user.id}">{name}</a>'


async def ensure_member(user):
    return db.register(user.id, user.username, user.full_name)


async def is_admin(message: Message):
    if not message.from_user:
        return False
    if message.from_user.id == OWNER_ID:
        return True
    if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return False
    try:
        member = await bot.get_chat_member(message.chat.id, message.from_user.id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


async def is_owner_or_admin(message):
    return await is_admin(message)


async def target_from_message(message: Message, args: str = ""):
    if message.reply_to_message and message.reply_to_message.from_user:
        return message.reply_to_message.from_user
    token = args.split()[0] if args.split() else ""
    if token.startswith("@"):
        return db.member_by_username(token[1:])
    if token.isdigit():
        return db.member_by_id(int(token))
    return None


def parse_duration(value):
    match = re.fullmatch(r"(\d+)(m|h|d)", value.lower())
    if not match:
        return None
    n, unit = int(match.group(1)), match.group(2)
    seconds = n * {"m": 60, "h": 3600, "d": 86400}[unit]
    return seconds if 30 <= seconds <= 2_419_200 else None


def safe_reason(value):
    return (value or "No reason provided").strip()[:400]


async def send_card(message, user_id):
    row = db.profile(user_id)
    if not row:
        await message.answer("This member has not registered yet. Ask them to send /start.")
        return
    rank = rank_for_member(row)
    effective_rank = rank[0]
    image = render_member_card(row, effective_rank, RANKS)
    await message.answer_photo(BufferedInputFile(image, filename="fevias-member-card.png"),
                               caption=f"<b>{row['full_name']}</b> · {rank_line(RANKS[effective_rank-1])}",
                               parse_mode="HTML")


@dp.message(Command("start"))
async def start(message: Message):
    await ensure_member(message.from_user)
    await message.answer(
        "<b>Welcome to Fevias — GTS Network Member System</b>\n\n"
        "Your member profile is now registered. Earn XP through meaningful participation, "
        "build reputation, and contribute to the community. Rank promotions may require "
        "verified contributions and staff approval.\n\nUse /help to see available commands.",
        parse_mode="HTML"
    )


@dp.message(Command("help"))
async def help_cmd(message: Message):
    await ensure_member(message.from_user)
    await message.answer(
        "<b>Fevias commands</b>\n"
        "/start — Register your profile\n"
        "/profile — View your member card\n"
        "/rank — Rank and XP progress\n"
        "/rankinfo — Rank requirements\n"
        "/rewards — Rank benefits\n"
        "/top — XP leaderboard\n"
        "/daily — Claim daily participation XP\n"
        "/rep — Give reputation (reply or /rep @username)\n"
        "/givexp — Transfer 5% of your current XP\n"
        "/report — Privately report a member\n\n"
        "<b>Group moderation</b> (Telegram admins only): /mute, /unmute, /ban, /unban.\n"
        "<b>Administration</b>: /adminhelp\n"
        f"Support: {SUPPORT}",
        parse_mode="HTML"
    )


@dp.message(Command("profile"))
async def profile(message: Message):
    await ensure_member(message.from_user)
    target = message.reply_to_message.from_user if message.reply_to_message and message.reply_to_message.from_user else message.from_user
    if target.id != message.from_user.id and not db.profile(target.id):
        await message.answer("That member has not registered.")
        return
    await send_card(message, target.id)


@dp.message(Command("rank"))
async def rank_cmd(message: Message):
    await ensure_member(message.from_user)
    row = db.profile(message.from_user.id)
    rank = rank_for_member(row)
    effective = rank[0]
    next_rank = RANKS[effective] if effective < 7 else None
    if next_rank:
        progress = max(0, row["current_xp"] - rank[2])
        needed = next_rank[2] - rank[2]
        pct = min(100, int(progress * 100 / max(1, needed)))
        missing = []
        if row["reputation"] < next_rank[3]:
            missing.append(f"{next_rank[3]} reputation")
        if row["verified_contributions"] < next_rank[4]:
            missing.append(f"{next_rank[4]} verified contributions")
        gate_note = ("\\nAlso required: " + ", ".join(missing)) if missing else ""
        if next_rank[0] >= 5:
            gate_note += "\\nPromotion also requires approval."
        text = f"<b>{rank_line(rank)}</b>\\nCurrent XP: <b>{row['current_xp']:,}</b>\\nNext: {rank_line(next_rank)}\\nXP progress: {pct}% ({row['current_xp']:,}/{next_rank[2]:,} XP){gate_note}"
    else:
        text = f"<b>{rank_line(RANKS[6])}</b>\nCurrent XP: <b>{row['current_xp']:,}</b>\nMaximum rank reached; Legend status remains approval-based."
    await message.answer(text + f"\nReputation: {row['reputation']}", parse_mode="HTML")


@dp.message(Command("rankinfo"))
async def rankinfo(message: Message):
    lines = ["<b>GTS Network member ranks</b>"]
    for number, name, xp, rep, contrib in RANKS:
        extra = f"; reputation {rep}+"
        if contrib:
            extra += f"; {contrib}+ verified contributions"
        if number >= 5:
            extra += "; approval required"
        if number == 7:
            extra += "; President/Vice President approval"
        lines.append(f"R{number} — {name}: {xp:,} XP{extra}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("rewards"))
async def rewards(message: Message):
    await message.answer("<b>Rank recognition</b>\n" + "\n".join(
        f"R{i} {name}: {RANK_BENEFITS[i]}" for i, name, *_ in RANKS
    ), parse_mode="HTML")


@dp.message(Command("top"))
async def top(message: Message):
    rows = db.leaderboard(10)
    if not rows:
        await message.answer("No registered members yet.")
        return
    lines = ["<b>GTS Network XP leaderboard</b>"]
    for i, row in enumerate(rows, 1):
        r = rank_for_member(row)
        lines.append(f"{i}. {row['full_name']} — {row['current_xp']:,} XP · R{r[0]}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("daily"))
async def daily(message: Message):
    await ensure_member(message.from_user)
    ok = db.claim_daily(message.from_user.id)
    await message.answer("Daily participation claimed: +10 XP." if ok else "You have already claimed today's participation XP.")


@dp.message(Command("rep"))
async def rep(message: Message, command: CommandObject):
    await ensure_member(message.from_user)
    target = await target_from_message(message, command.args or "")
    if not target:
        await message.answer("Reply to a member or use /rep @username.")
        return
    if target.id == message.from_user.id:
        await message.answer("You cannot give reputation to yourself.")
        return
    if not db.profile(target.id):
        await message.answer("The recipient must register with /start first.")
        return
    ok = db.give_rep(message.from_user.id, target.id)
    await message.answer("Reputation +1 has been recorded." if ok else "You have already given reputation to this member in the last 7 days.")


@dp.message(Command("givexp"))
async def give_xp(message: Message, command: CommandObject):
    await ensure_member(message.from_user)
    target = await target_from_message(message, command.args or "")
    if not target:
        await message.answer("Reply to a member or use /givexp @username.")
        return
    if target.id == message.from_user.id:
        await message.answer("Self-transfers are not allowed.")
        return
    if not db.profile(target.id):
        await message.answer("The recipient must register with /start first.")
        return
    result = db.transfer_xp(message.from_user.id, target.id)
    if result["ok"]:
        await message.answer(f"Transfer complete: <b>{result['amount']} XP</b> sent to {mention(target)}.\nYour new balance: {result['balance']:,} XP.", parse_mode="HTML")
    else:
        messages = {
            "low_balance": "You need at least 20 current XP to use /givexp.",
            "zero": "5% of your current XP rounds down to 0, so no transfer can be made.",
            "cooldown": "You can make one XP transfer every 24 hours.",
            "missing": "Both members must have registered profiles.",
        }
        await message.answer(messages.get(result["error"], "Transfer could not be completed."))


@dp.message(Command("report"))
async def report(message: Message, command: CommandObject):
    await ensure_member(message.from_user)
    if message.chat.type != ChatType.PRIVATE:
        await message.answer("For privacy, send /report @username REASON in a private chat with Fevias.")
        return
    target = await target_from_message(message, command.args or "")
    if not target:
        await message.answer("Reply to a member or use /report @username followed by the reason.")
        return
    reason = " ".join((command.args or "").split()[1:]) if not message.reply_to_message else (command.args or "")
    if target.id == message.from_user.id:
        await message.answer("You cannot report yourself.")
        return
    report_id = db.create_report(message.from_user.id, target.id, safe_reason(reason))
    try:
        await bot.send_message(OWNER_ID, f"<b>New Fevias report #{report_id}</b>\nReporter: {message.from_user.id}\nTarget: {target.id}\nReason: {safe_reason(reason)}", parse_mode="HTML")
    except Exception:
        pass
    await message.answer(f"Your report has been sent privately to GTS Network administration. Reference: #{report_id}.")


@dp.message(Command("adminhelp"))
async def adminhelp(message: Message):
    if not await is_owner_or_admin(message):
        return
    await message.answer(
        "<b>Fevias admin commands</b>\n"
        "/awardxp ID AMOUNT REASON\n/adjustxp ID AMOUNT REASON (positive or negative)\n"
        "/rewardxp ID TYPE REASON (helpful/helping/referral/event/exceptional/verified)\n"
        "/adjustrep ID AMOUNT REASON\n/verifycontrib ID REASON\n"
        "/reviewrank ID RANK (records a review request)\n/approverank ID RANK\n"
        "/setrank ID RANK (R5-R6 admin; R7 owner only)\n"
        "/reports — list open reports\n/resolve REPORT_ID NOTE\n"
        "/history ID — recent audit history\n/transferhistory ID — XP transfers\n"
        "All changes are audited. Staff permissions are separate from member ranks.",
        parse_mode="HTML"
    )


async def admin_guard(message):
    if not await is_owner_or_admin(message):
        await message.answer("This command is restricted to authorized Telegram administrators.")
        return False
    return True


@dp.message(Command("awardxp"))
@dp.message(Command("adjustxp"))
async def admin_xp(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    parts = (command.args or "").split(maxsplit=2)
    if len(parts) < 2 or not parts[0].isdigit() or not re.fullmatch(r"-?\d+", parts[1]):
        await message.answer("Usage: /awardxp ID AMOUNT REASON")
        return
    target_id, amount = int(parts[0]), int(parts[1])
    reason = safe_reason(parts[2] if len(parts) > 2 else "Admin XP adjustment")
    if abs(amount) > 100000 or not db.adjust_xp(message.from_user.id, target_id, amount, reason):
        await message.answer("Member not found or adjustment rejected.")
        return
    await message.answer("XP adjustment saved and audited.")


@dp.message(Command("rewardxp"))
async def reward_xp(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split(maxsplit=2)
    rewards = {
        "helpful": 15,
        "helping": 20,
        "referral": 50,
        "event": 25,
        "exceptional": 100,
    }
    if len(p) < 2 or not p[0].isdigit():
        await message.answer("Usage: /rewardxp ID TYPE REASON\nTypes: helpful, helping, referral, event, exceptional, verified")
        return
    target_id, kind = int(p[0]), p[1].lower()
    reason = safe_reason(p[2] if len(p) > 2 else f"Verified {kind} contribution")
    if kind == "verified":
        ok = db.verify_contribution(message.from_user.id, target_id, reason)
        amount = 50
    elif kind in rewards:
        amount = rewards[kind]
        ok = db.adjust_xp(message.from_user.id, target_id, amount, f"{kind}: {reason}")
    else:
        await message.answer("Unknown reward type.")
        return
    await message.answer(f"Reward recorded: +{amount} XP." if ok else "Member not found; no XP was changed.")


@dp.message(Command("adjustrep"))
async def admin_rep(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split(maxsplit=2)
    if len(p) < 2 or not p[0].isdigit() or not re.fullmatch(r"-?\d+", p[1]):
        await message.answer("Usage: /adjustrep ID AMOUNT REASON")
        return
    ok = db.adjust_rep(message.from_user.id, int(p[0]), int(p[1]), safe_reason(p[2] if len(p)>2 else "Admin adjustment"))
    await message.answer("Reputation adjustment saved." if ok else "Member not found or invalid adjustment.")


@dp.message(Command("verifycontrib"))
async def verify_contrib(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split(maxsplit=1)
    if not p or not p[0].isdigit():
        await message.answer("Usage: /verifycontrib ID REASON")
        return
    ok = db.verify_contribution(message.from_user.id, int(p[0]), safe_reason(p[1] if len(p)>1 else "Verified contribution"))
    await message.answer("Verified contribution recorded (+50 XP)." if ok else "Member not found.")


@dp.message(Command("reviewrank"))
async def review_rank(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split(maxsplit=1)
    if len(p) != 2 or not p[0].isdigit() or not p[1].upper().startswith("R") or not p[1][1:].isdigit():
        await message.answer("Usage: /reviewrank ID RANK")
        return
    n = int(p[1][1:])
    if not 1 <= n <= 7 or not db.profile(int(p[0])):
        await message.answer("Invalid member or rank.")
        return
    db.audit(message.from_user.id, int(p[0]), "rank_review", n, "Rank review requested")
    await message.answer("Rank review logged. Use /approverank after checking requirements and contributions.")


@dp.message(Command("approverank"))
@dp.message(Command("setrank"))
async def approve_rank(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split(maxsplit=1)
    if len(p) != 2 or not p[0].isdigit() or not p[1].upper().startswith("R") or not p[1][1:].isdigit():
        await message.answer("Usage: /approverank ID RANK")
        return
    target_id, n = int(p[0]), int(p[1][1:])
    if not 1 <= n <= 7:
        await message.answer("Rank must be R1-R7.")
        return
    if n == 7 and message.from_user.id != OWNER_ID:
        await message.answer("R7 requires the configured owner acting as President/Vice President.")
        return
    row = db.profile(target_id)
    if not row:
        await message.answer("Member not found.")
        return
    required = RANKS[n-1]
    if row["current_xp"] < required[2] or row["reputation"] < required[3] or row["verified_contributions"] < required[4]:
        await message.answer(f"Requirements not met: need {required[2]} XP, {required[3]} reputation and {required[4]} verified contributions.")
        return
    if n >= 5 and message.from_user.id != OWNER_ID and not await is_admin(message):
        await message.answer("Administrator approval required.")
        return
    db.set_approved_rank(message.from_user.id, target_id, n, f"Approved by {message.from_user.id}")
    await message.answer(f"Member rank approval saved: R{n} — {required[1]}.")


@dp.message(Command("reports"))
async def reports(message: Message):
    if not await admin_guard(message):
        return
    rows = db.open_reports()
    if not rows:
        await message.answer("No open reports.")
        return
    await message.answer("<b>Open reports</b>\n" + "\n".join(
        f"#{r['id']} · reporter {r['reporter_id']} · target {r['target_id']}\n{r['reason']}" for r in rows
    ), parse_mode="HTML")


@dp.message(Command("resolve"))
async def resolve(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split(maxsplit=1)
    if not p or not p[0].isdigit():
        await message.answer("Usage: /resolve REPORT_ID NOTE")
        return
    ok = db.resolve_report(message.from_user.id, int(p[0]), safe_reason(p[1] if len(p)>1 else "Reviewed"))
    await message.answer("Report resolved." if ok else "Report not found.")


@dp.message(Command("history"))
@dp.message(Command("transferhistory"))
async def history(message: Message, command: CommandObject):
    if not await admin_guard(message):
        return
    p = (command.args or "").split()
    if not p or not p[0].isdigit():
        await message.answer("Usage: /history ID")
        return
    rows = db.history(int(p[0]), transfers=message.text.startswith("/transferhistory"))
    if not rows:
        await message.answer("No history found.")
        return
    await message.answer("<b>Recent history</b>\n" + "\n".join(rows), parse_mode="HTML")


async def moderation(message: Message, command: CommandObject, action: str):
    if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        await message.answer("This command can only be used in a group.")
        return
    if not await admin_guard(message):
        return
    target = await target_from_message(message, command.args or "")
    if not target:
        await message.answer(f"Reply to a member or use /{action} @username [duration] [reason].")
        return
    if target.id == OWNER_ID:
        await message.answer("The configured owner cannot be targeted.")
        return
    parts = (command.args or "").split()
    duration = parse_duration(parts[1]) if len(parts) > 1 and parts[0].startswith("@") else (parse_duration(parts[0]) if parts else None)
    reason_start = 2 if len(parts)>1 and parts[0].startswith("@") else (1 if duration else 0)
    reason = safe_reason(" ".join(parts[reason_start:]))
    try:
        if action == "mute":
            until = datetime.now(timezone.utc) + timedelta(seconds=duration or 3600)
            await bot.restrict_chat_member(message.chat.id, target.id, permissions={"can_send_messages": False}, until_date=until)
        elif action == "unmute":
            from aiogram.types import ChatPermissions
            await bot.restrict_chat_member(message.chat.id, target.id, permissions=ChatPermissions(can_send_messages=True, can_send_audios=True, can_send_documents=True, can_send_photos=True, can_send_videos=True, can_send_video_notes=True, can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True, can_add_web_page_previews=True))
        elif action == "ban":
            await bot.ban_chat_member(message.chat.id, target.id, revoke_messages=False)
        elif action == "unban":
            await bot.unban_chat_member(message.chat.id, target.id, only_if_banned=True)
        db.audit(message.from_user.id, target.id, action, duration or 0, reason)
        await message.answer(f"{action.capitalize()} action completed.\nReason: {reason}")
    except Exception as exc:
        log.warning("Moderation failed: %s", exc)
        await message.answer("Telegram rejected this action. Check the bot's group permissions and target status.")


@dp.message(Command("mute"))
async def mute(message: Message, command: CommandObject): await moderation(message, command, "mute")
@dp.message(Command("unmute"))
async def unmute(message: Message, command: CommandObject): await moderation(message, command, "unmute")
@dp.message(Command("ban"))
async def ban(message: Message, command: CommandObject): await moderation(message, command, "ban")
@dp.message(Command("unban"))
async def unban(message: Message, command: CommandObject): await moderation(message, command, "unban")


async def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Configure it in Railway Variables.")
    await db.init()
    log.info("Starting Fevias bot")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
