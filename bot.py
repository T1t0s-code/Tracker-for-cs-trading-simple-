import os
import sqlite3
from datetime import datetime
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup
)
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    filters
)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID"))
DB_PATH = os.environ.get("DB_PATH", "/data/bot.db")


(
    ITEM,
    FLOAT,
    WEAR,
    BUY_PRICE,
    BUY_DATE_CHOICE,
    BUY_DATE_MANUAL,
    BUY_PLATFORM,
    SELL_SELECT,
    SELL_PRICE,
    SELL_DATE_CHOICE,
    SELL_DATE_MANUAL,
    SELL_PLATFORM
) = range(12)


def db():
    return sqlite3.connect(DB_PATH)


def init_db():
    con = db()
    cur = con.cursor()

    cur.execute("""
    CREATE TABLE IF NOT EXISTS trades(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        item TEXT,
        float TEXT,
        wear TEXT,
        buy_price REAL,
        buy_date TEXT,
        buy_platform TEXT,
        sell_price REAL,
        sell_date TEXT,
        sell_platform TEXT
    )
    """)

    con.commit()
    con.close()


def menu():
    keyboard = [
        [InlineKeyboardButton("Add Trade", callback_data="add")],
        [InlineKeyboardButton("Sell Trade", callback_data="sell")],
        [InlineKeyboardButton("Inventory", callback_data="inventory")],
        [InlineKeyboardButton("Profit", callback_data="profit")],
        [InlineKeyboardButton("History", callback_data="history")],
    ]

    return InlineKeyboardMarkup(keyboard)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    await update.message.reply_text(
        "CSGO Trading Bot",
        reply_markup=menu()
    )


async def addtrade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Skin name?")
    return ITEM


async def item(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["item"] = update.message.text
    await update.message.reply_text("Float?")
    return FLOAT


async def float_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["float"] = update.message.text

    keyboard = [
        [
            InlineKeyboardButton("FN", callback_data="FN"),
            InlineKeyboardButton("MW", callback_data="MW"),
        ],
        [
            InlineKeyboardButton("FT", callback_data="FT"),
            InlineKeyboardButton("WW", callback_data="WW"),
        ],
        [
            InlineKeyboardButton("BS", callback_data="BS"),
        ]
    ]

    await update.message.reply_text(
        "Wear?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

    return WEAR


async def wear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    context.user_data["wear"] = query.data

    await query.message.reply_text("Buy price € ?")

    return BUY_PRICE


async def buy_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["buy_price"] = float(update.message.text)

    keyboard = [
        [InlineKeyboardButton("Use today", callback_data="today")],
        [InlineKeyboardButton("Add manually", callback_data="manual")]
    ]

    await update.message.reply_text(
        "Buy date?",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

    return BUY_DATE_CHOICE


async def buy_date_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "today":
        context.user_data["buy_date"] = str(datetime.today().date())
        return await ask_platform(query)

    await query.message.reply_text("Type date YYYY-MM-DD")
    return BUY_DATE_MANUAL


async def buy_date_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["buy_date"] = update.message.text
    return await ask_platform(update)


async def ask_platform(obj):
    keyboard = [
        [
            InlineKeyboardButton("CSFloat", callback_data="csfloat"),
            InlineKeyboardButton("Skinport", callback_data="skinport")
        ]
    ]

    if hasattr(obj, "message"):
        await obj.message.reply_text(
            "Buy platform?",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        await obj.reply_text(
            "Buy platform?",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    return BUY_PLATFORM


async def buy_platform(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    context.user_data["buy_platform"] = query.data

    con = db()
    cur = con.cursor()

    cur.execute("""
    INSERT INTO trades(item,float,wear,buy_price,buy_date,buy_platform)
    VALUES(?,?,?,?,?,?)
    """, (
        context.user_data["item"],
        context.user_data["float"],
        context.user_data["wear"],
        context.user_data["buy_price"],
        context.user_data["buy_date"],
        context.user_data["buy_platform"]
    ))

    con.commit()
    con.close()

    await query.message.reply_text("Trade saved.")

    return ConversationHandler.END


async def inventory(update: Update, context: ContextTypes.DEFAULT_TYPE):
    con = db()
    cur = con.cursor()

    rows = cur.execute(
        "SELECT id,item,float,wear,buy_price FROM trades WHERE sell_price IS NULL"
    ).fetchall()

    con.close()

    if not rows:
        await update.message.reply_text("No open trades.")
        return

    msg = "Open trades:\n\n"

    for r in rows:
        msg += f"{r[0]}. {r[1]} {r[2]} {r[3]} | {r[4]}€\n"

    await update.message.reply_text(msg)


async def profit(update: Update, context: ContextTypes.DEFAULT_TYPE):

    con = db()
    cur = con.cursor()

    rows = cur.execute("""
    SELECT buy_price,sell_price,sell_date
    FROM trades
    WHERE sell_price IS NOT NULL
    """).fetchall()

    con.close()

    total = 0
    monthly = {}

    for b, s, d in rows:

        p = s - b
        total += p

        month = d[:7]

        monthly[month] = monthly.get(month, 0) + p

    msg = f"Total profit: {round(total,2)}€\n\n"

    for m in monthly:
        msg += f"{m}: {round(monthly[m],2)}€\n"

    await update.message.reply_text(msg)


def main():

    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    add_conv = ConversationHandler(

        entry_points=[CommandHandler("addtrade", addtrade)],

        states={
            ITEM: [MessageHandler(filters.TEXT, item)],
            FLOAT: [MessageHandler(filters.TEXT, float_value)],
            WEAR: [CallbackQueryHandler(wear)],
            BUY_PRICE: [MessageHandler(filters.TEXT, buy_price)],
            BUY_DATE_CHOICE: [CallbackQueryHandler(buy_date_choice)],
            BUY_DATE_MANUAL: [MessageHandler(filters.TEXT, buy_date_manual)],
            BUY_PLATFORM: [CallbackQueryHandler(buy_platform)],
        },

        fallbacks=[]
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(add_conv)
    app.add_handler(CommandHandler("inventory", inventory))
    app.add_handler(CommandHandler("profit", profit))

    app.run_polling()


if __name__ == "__main__":
    main()