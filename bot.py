import os
import json
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes,
    ConversationHandler,
)

logging.basicConfig(format="%(asctime)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
DATA_FILE = "fines.json"
PHOTOS_DIR = "evidence_photos"

LEADERS = [
    "Ben Ho", "Yee San", "Tricia", "Arjun", "Lexna",
    "Aaron", "Joash", "Hulbert", "Norman", "Yee Chin",
    "Isabelle", "Owen", "Javier", "Tanya", "Xinhui",
]

FINE_SIT_LEAN = 1.0    # $1 for sitting/leaning
FINE_CAUGHT = 2.0      # $2 for being caught on photo/video

# Conversation states
SELECTING_NAME, SELECTING_TYPE, AWAITING_PHOTO = range(3)
REMOVING_NAME, REMOVING_TYPE = range(3, 5)

os.makedirs(PHOTOS_DIR, exist_ok=True)


# ── Data helpers ─────────────────────────────────────────────────────────────

def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE) as f:
            return json.load(f)
    return {name: {"sit_lean": 0, "caught": 0, "evidence": []} for name in LEADERS}


def save_data(data: dict):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


def total_fine(record: dict) -> float:
    return record["sit_lean"] * FINE_SIT_LEAN + record["caught"] * FINE_CAUGHT


def normalize(name: str):
    """Case-insensitive match against LEADERS list."""
    for leader in LEADERS:
        if leader.lower() == name.lower():
            return leader
    return None


# ── /start ───────────────────────────────────────────────────────────────────

async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    text = (
        "🚨 *FWOC Fine Tracker* 🚨\n\n"
        "Leaders cannot sit or lean on walls!\n\n"
        "*Commands:*\n"
        "/fine — Add a fine (interactive)\n"
        "/remove — Remove a fine (undo)\n"
        "/leaderboard — View all fines\n"
        "/mystat `<name>` — Check one person\n\n"
        "*Fine rates:*\n"
        "💺 Sitting / leaning → $1\n"
        "📸 Caught on photo/video → $2"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ── /leaderboard ─────────────────────────────────────────────────────────────

async def leaderboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    data = load_data()
    rows = sorted(data.items(), key=lambda x: total_fine(x[1]), reverse=True)

    lines = ["🏆 *Fine Leaderboard*\n"]
    medal = ["🥇", "🥈", "🥉"]
    for i, (name, rec) in enumerate(rows):
        prefix = medal[i] if i < 3 else f"{i+1}."
        total = total_fine(rec)
        detail = []
        if rec["sit_lean"]:
            detail.append(f"{rec['sit_lean']}x sit/lean")
        if rec["caught"]:
            detail.append(f"{rec['caught']}x caught")
        detail_str = f" ({', '.join(detail)})" if detail else ""
        lines.append(f"{prefix} *{name}*: ${total:.2f}{detail_str}")

    grand = sum(total_fine(r) for r in data.values())
    lines.append(f"\n💰 *Total collected: ${grand:.2f}*")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


# ── /mystat ───────────────────────────────────────────────────────────────────

async def mystat(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not ctx.args:
        await update.message.reply_text("Usage: /mystat <name>")
        return
    name = normalize(" ".join(ctx.args))
    if not name:
        await update.message.reply_text("❌ Name not found. Check the spelling.")
        return
    data = load_data()
    rec = data[name]
    evidence_count = len(rec.get("evidence", []))
    text = (
        f"📋 *{name}*\n"
        f"💺 Sit/lean offences: {rec['sit_lean']} (${rec['sit_lean'] * FINE_SIT_LEAN:.2f})\n"
        f"📸 Caught on camera: {rec['caught']} (${rec['caught'] * FINE_CAUGHT:.2f})\n"
        f"🖼 Evidence photos: {evidence_count}\n"
        f"💰 *Total fine: ${total_fine(rec):.2f}*"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ── /fine conversation ────────────────────────────────────────────────────────

def name_keyboard():
    buttons = [
        [InlineKeyboardButton(name, callback_data=f"name:{name}")]
        for name in LEADERS
    ]
    buttons.append([InlineKeyboardButton("❌ Cancel", callback_data="cancel")])
    return InlineKeyboardMarkup(buttons)


def fine_type_keyboard(name: str):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💺 Sit / Lean  ($1)", callback_data=f"type:sit_lean:{name}")],
        [InlineKeyboardButton("📸 Caught on photo/video  ($2)", callback_data=f"type:caught:{name}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
    ])


async def fine_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Who got caught? 👇", reply_markup=name_keyboard()
    )
    return SELECTING_NAME


async def fine_name_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    name = query.data.split(":", 1)[1]
    ctx.user_data["fine_name"] = name
    await query.edit_message_text(
        f"What did *{name}* do?", parse_mode="Markdown",
        reply_markup=fine_type_keyboard(name)
    )
    return SELECTING_TYPE


async def fine_type_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, fine_type, name = query.data.split(":", 2)

    if fine_type == "sit_lean":
        data = load_data()
        data[name]["sit_lean"] += 1
        save_data(data)
        await query.edit_message_text(
            f"✅ Fined *{name}* $1.00 for sitting/leaning!\n"
            f"💰 Total: ${total_fine(data[name]):.2f}",
            parse_mode="Markdown"
        )
        return ConversationHandler.END

    ctx.user_data["fine_type"] = fine_type
    ctx.user_data["fine_name"] = name
    await query.edit_message_text(
        f"📷 Send the photo/video evidence for *{name}*.", parse_mode="Markdown"
    )
    return AWAITING_PHOTO


async def fine_photo_received(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    name = ctx.user_data["fine_name"]
    fine_type = ctx.user_data["fine_type"]

    # Download the highest resolution photo
    photo = update.message.photo[-1]
    file = await ctx.bot.get_file(photo.file_id)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{PHOTOS_DIR}/{name.replace(' ', '_')}_{timestamp}.jpg"
    await file.download_to_drive(filename)

    data = load_data()
    data[name][fine_type] += 1
    data[name].setdefault("evidence", []).append({
        "type": fine_type,
        "file": filename,
        "timestamp": timestamp,
        "reported_by": update.effective_user.full_name,
    })
    save_data(data)

    amount = FINE_SIT_LEAN if fine_type == "sit_lean" else FINE_CAUGHT
    label = "sitting/leaning" if fine_type == "sit_lean" else "caught on camera"
    await update.message.reply_text(
        f"✅ Fined *{name}* ${amount:.2f} for {label}!\n"
        f"📸 Evidence photo saved.\n"
        f"💰 Total: ${total_fine(data[name]):.2f}",
        parse_mode="Markdown"
    )
    ctx.user_data.clear()
    return ConversationHandler.END




# ── /remove conversation ──────────────────────────────────────────────────────

def remove_type_keyboard(name: str):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💺 Sit / Lean  (-$1)", callback_data=f"rm:sit_lean:{name}")],
        [InlineKeyboardButton("📸 Caught  (-$2)", callback_data=f"rm:caught:{name}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="cancel")],
    ])


async def remove_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Whose fine to remove? 👇", reply_markup=name_keyboard()
    )
    return REMOVING_NAME


async def remove_name_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    name = query.data.split(":", 1)[1]
    ctx.user_data["remove_name"] = name
    await query.edit_message_text(
        f"Which fine to remove for *{name}*?", parse_mode="Markdown",
        reply_markup=remove_type_keyboard(name)
    )
    return REMOVING_TYPE


async def remove_type_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, fine_type, name = query.data.split(":", 2)

    data = load_data()
    if data[name][fine_type] <= 0:
        await query.edit_message_text(f"⚠️ {name} has no {fine_type.replace('_', '/')} fines to remove.")
        return ConversationHandler.END

    data[name][fine_type] -= 1
    save_data(data)

    amount = FINE_SIT_LEAN if fine_type == "sit_lean" else FINE_CAUGHT
    label = "sit/lean" if fine_type == "sit_lean" else "caught"
    await query.edit_message_text(
        f"↩️ Removed 1x {label} fine (${amount:.2f}) from *{name}*.\n"
        f"💰 New total: ${total_fine(data[name]):.2f}",
        parse_mode="Markdown"
    )
    ctx.user_data.clear()
    return ConversationHandler.END


# ── Cancel ────────────────────────────────────────────────────────────────────

async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer()
        await query.edit_message_text("Cancelled.")
    else:
        await update.message.reply_text("Cancelled.")
    ctx.user_data.clear()
    return ConversationHandler.END




# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    if not BOT_TOKEN:
        print("❌ Set BOT_TOKEN environment variable first.")
        return

    app = Application.builder().token(BOT_TOKEN).build()

    fine_conv = ConversationHandler(
        entry_points=[CommandHandler("fine", fine_start)],
        states={
            SELECTING_NAME: [CallbackQueryHandler(fine_name_selected, pattern=r"^name:")],
            SELECTING_TYPE: [CallbackQueryHandler(fine_type_selected, pattern=r"^type:")],
            AWAITING_PHOTO: [
                MessageHandler(filters.PHOTO, fine_photo_received),
            ],
        },
        fallbacks=[
            CallbackQueryHandler(cancel, pattern="^cancel$"),
            CommandHandler("cancel", cancel),
        ],
    )

    remove_conv = ConversationHandler(
        entry_points=[CommandHandler("remove", remove_start)],
        states={
            REMOVING_NAME: [CallbackQueryHandler(remove_name_selected, pattern=r"^name:")],
            REMOVING_TYPE: [CallbackQueryHandler(remove_type_selected, pattern=r"^rm:")],
        },
        fallbacks=[
            CallbackQueryHandler(cancel, pattern="^cancel$"),
            CommandHandler("cancel", cancel),
        ],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("leaderboard", leaderboard))
    app.add_handler(CommandHandler("mystat", mystat))
    app.add_handler(fine_conv)
    app.add_handler(remove_conv)

    print("🤖 Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
