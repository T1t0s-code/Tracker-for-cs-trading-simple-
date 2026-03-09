import os
import sqlite3
from datetime import datetime
from typing import Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.environ.get("ADMIN_ID", "").strip()
DB_PATH = os.environ.get("DB_PATH", "/data/bot.db").strip()

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is missing")
if not ADMIN_ID_RAW.isdigit():
    raise RuntimeError("ADMIN_ID is missing or invalid")

ADMIN_ID = int(ADMIN_ID_RAW)

# ---------- STATES ----------
(
    ADD_ITEM,
    ADD_FLOAT,
    ADD_WEAR,
    ADD_BUY_PRICE,
    ADD_BUY_DATE_CHOICE,
    ADD_BUY_DATE_MANUAL,
    ADD_BUY_PLATFORM,
    SELL_SELECT,
    SELL_PRICE,
    SELL_DATE_CHOICE,
    SELL_DATE_MANUAL,
    SELL_PLATFORM,
    EDIT_SELECT,
    EDIT_FIELD,
    EDIT_VALUE,
    DELETE_SELECT,
    DELETE_CONFIRM,
) = range(17)


# ---------- DB ----------
def db():
    return sqlite3.connect(DB_PATH)


def init_db():
    con = db()
    cur = con.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item TEXT NOT NULL,
            float TEXT NOT NULL,
            wear TEXT NOT NULL,
            buy_price REAL NOT NULL,
            buy_date TEXT NOT NULL,
            buy_platform TEXT NOT NULL,
            sell_price REAL,
            sell_date TEXT,
            sell_platform TEXT
        )
        """
    )

    con.commit()
    con.close()


# ---------- HELPERS ----------
def is_admin(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id == ADMIN_ID)


async def reject_if_not_admin(update: Update) -> bool:
    if is_admin(update):
        return False

    if update.message:
        await update.message.reply_text("Not allowed.")
    elif update.callback_query:
        await update.callback_query.answer("Not allowed.", show_alert=True)
    return True


def cancel_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Cancel", callback_data="global_cancel")]]
    )


def with_cancel_rows(markup: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    rows = [list(row) for row in markup.inline_keyboard]
    rows.append([InlineKeyboardButton("Cancel", callback_data="global_cancel")])
    return InlineKeyboardMarkup(rows)


def main_menu_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Add Trade", callback_data="menu_add")],
            [InlineKeyboardButton("Sell Trade", callback_data="menu_sell")],
            [InlineKeyboardButton("Inventory", callback_data="menu_inventory")],
            [InlineKeyboardButton("Profit", callback_data="menu_profit")],
            [InlineKeyboardButton("History", callback_data="menu_history")],
            [InlineKeyboardButton("Edit Trade", callback_data="menu_edit")],
            [InlineKeyboardButton("Delete Trade", callback_data="menu_delete")],
        ]
    )


def wear_markup() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("FN", callback_data="wear_FN"),
                InlineKeyboardButton("MW", callback_data="wear_MW"),
            ],
            [
                InlineKeyboardButton("FT", callback_data="wear_FT"),
                InlineKeyboardButton("WW", callback_data="wear_WW"),
            ],
            [InlineKeyboardButton("BS", callback_data="wear_BS")],
        ]
    )


def platform_markup(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("CSFloat", callback_data=f"{prefix}_csfloat"),
                InlineKeyboardButton("Skinport", callback_data=f"{prefix}_skinport"),
            ]
        ]
    )


def date_choice_markup(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Use today", callback_data=f"{prefix}_today")],
            [InlineKeyboardButton("Add manually", callback_data=f"{prefix}_manual")],
        ]
    )


def parse_float_price(text: str) -> Optional[float]:
    try:
        return float(text.replace(",", ".").strip())
    except Exception:
        return None


def is_valid_date(text: str) -> bool:
    try:
        datetime.strptime(text.strip(), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def get_open_trades():
    con = db()
    cur = con.cursor()
    rows = cur.execute(
        """
        SELECT id, item, float, wear, buy_price, buy_date, buy_platform
        FROM trades
        WHERE sell_price IS NULL
        ORDER BY id DESC
        """
    ).fetchall()
    con.close()
    return rows


def get_all_trades():
    con = db()
    cur = con.cursor()
    rows = cur.execute(
        """
        SELECT id, item, float, wear, buy_price, buy_date, buy_platform,
               sell_price, sell_date, sell_platform
        FROM trades
        ORDER BY id DESC
        """
    ).fetchall()
    con.close()
    return rows


def get_trade_by_id(trade_id: int):
    con = db()
    cur = con.cursor()
    row = cur.execute(
        """
        SELECT id, item, float, wear, buy_price, buy_date, buy_platform,
               sell_price, sell_date, sell_platform
        FROM trades
        WHERE id = ?
        """,
        (trade_id,),
    ).fetchone()
    con.close()
    return row


def format_trade_short(row, number: Optional[int] = None) -> str:
    trade_id, item, flt, wear, buy_price, buy_date, buy_platform, sell_price, sell_date, sell_platform = row
    prefix = f"{number}. " if number is not None else ""
    status = "OPEN" if sell_price is None else "SOLD"
    return (
        f"{prefix}#{trade_id} | {item} | {flt} | {wear} | "
        f"buy {buy_price:.2f}€ on {buy_date} ({buy_platform}) | {status}"
    )


def format_trade_open_short(row, number: Optional[int] = None) -> str:
    trade_id, item, flt, wear, buy_price, buy_date, buy_platform = row
    prefix = f"{number}. " if number is not None else ""
    return (
        f"{prefix}#{trade_id} | {item} | {flt} | {wear} | "
        f"buy {buy_price:.2f}€ on {buy_date} ({buy_platform})"
    )


def open_trade_select_markup(rows, prefix: str) -> InlineKeyboardMarkup:
    buttons = []
    for i, row in enumerate(rows, start=1):
        trade_id = row[0]
        item = row[1]
        buttons.append(
            [InlineKeyboardButton(f"{i}. #{trade_id} {item[:30]}", callback_data=f"{prefix}_{trade_id}")]
        )
    return InlineKeyboardMarkup(buttons)


def all_trade_select_markup(rows, prefix: str) -> InlineKeyboardMarkup:
    buttons = []
    for i, row in enumerate(rows, start=1):
        trade_id = row[0]
        item = row[1]
        buttons.append(
            [InlineKeyboardButton(f"{i}. #{trade_id} {item[:30]}", callback_data=f"{prefix}_{trade_id}")]
        )
    return InlineKeyboardMarkup(buttons)


async def send_inventory_text(target_message):
    rows = get_open_trades()
    if not rows:
        await target_message.reply_text("No open trades.")
        return

    lines = ["Open trades:\n"]
    for i, row in enumerate(rows, start=1):
        lines.append(format_trade_open_short(row, i))
    await target_message.reply_text("\n".join(lines))


async def send_history_text(target_message):
    rows = get_all_trades()
    if not rows:
        await target_message.reply_text("No trades yet.")
        return

    lines = ["Trade history:\n"]
    for i, row in enumerate(rows, start=1):
        text = format_trade_short(row, i)
        if row[7] is not None:
            profit = row[7] - row[4]
            text += f" | profit {profit:.2f}€"
        lines.append(text)

    chunk = []
    current_len = 0
    for line in lines:
        if current_len + len(line) + 1 > 3500:
            await target_message.reply_text("\n".join(chunk))
            chunk = [line]
            current_len = len(line)
        else:
            chunk.append(line)
            current_len += len(line) + 1
    if chunk:
        await target_message.reply_text("\n".join(chunk))


async def send_profit_text(target_message):
    con = db()
    cur = con.cursor()
    rows = cur.execute(
        """
        SELECT id, item, buy_price, sell_price, sell_date
        FROM trades
        WHERE sell_price IS NOT NULL AND sell_date IS NOT NULL
        ORDER BY sell_date DESC, id DESC
        """
    ).fetchall()
    con.close()

    if not rows:
        await target_message.reply_text("No sold trades yet.")
        return

    total = 0.0
    monthly = {}
    per_item_lines = []

    for trade_id, item, buy_price, sell_price, sell_date in rows:
        p = float(sell_price) - float(buy_price)
        total += p
        month = sell_date[:7]
        monthly[month] = monthly.get(month, 0.0) + p
        per_item_lines.append(f"#{trade_id} {item} -> {p:.2f}€")

    lines = [f"Total profit: {total:.2f}€", "", "Monthly profit:"]
    for month, amount in sorted(monthly.items(), reverse=True):
        lines.append(f"{month}: {amount:.2f}€")

    lines.append("")
    lines.append("Profit per sold item:")
    lines.extend(per_item_lines[:50])

    await target_message.reply_text("\n".join(lines))


async def ask_buy_platform(target):
    await target.reply_text(
        "Buy platform?",
        reply_markup=with_cancel_rows(platform_markup("buyplatform"))
    )
    return ADD_BUY_PLATFORM


async def start_add_from_message(message, context):
    context.user_data.clear()
    await message.reply_text("Skin name?", reply_markup=cancel_markup())
    return ADD_ITEM


async def start_sell_from_message(message, context):
    context.user_data.pop("sell_trade_id", None)
    rows = get_open_trades()
    if not rows:
        await message.reply_text("No open trades to sell.")
        return ConversationHandler.END

    lines = ["Select which open trade you sold.\n"]
    for i, row in enumerate(rows, start=1):
        lines.append(format_trade_open_short(row, i))

    await message.reply_text(
        "\n".join(lines),
        reply_markup=with_cancel_rows(open_trade_select_markup(rows, "sellpick"))
    )
    await message.reply_text(
        "Click a button or type the trade number, for example: 1",
        reply_markup=cancel_markup()
    )
    context.user_data["sell_options"] = [row[0] for row in rows]
    return SELL_SELECT


async def start_edit_from_message(message, context):
    rows = get_all_trades()
    if not rows:
        await message.reply_text("No trades to edit.")
        return ConversationHandler.END

    lines = ["Select which trade to edit.\n"]
    for i, row in enumerate(rows, start=1):
        lines.append(format_trade_short(row, i))

    await message.reply_text(
        "\n".join(lines),
        reply_markup=with_cancel_rows(all_trade_select_markup(rows, "editpick"))
    )
    await message.reply_text(
        "Click a button or type the trade number, for example: 1",
        reply_markup=cancel_markup()
    )
    context.user_data["edit_options"] = [row[0] for row in rows]
    return EDIT_SELECT


async def start_delete_from_message(message, context):
    rows = get_all_trades()
    if not rows:
        await message.reply_text("No trades to delete.")
        return ConversationHandler.END

    lines = ["Select which trade to delete.\n"]
    for i, row in enumerate(rows, start=1):
        lines.append(format_trade_short(row, i))

    await message.reply_text(
        "\n".join(lines),
        reply_markup=with_cancel_rows(all_trade_select_markup(rows, "deletepick"))
    )
    await message.reply_text(
        "Click a button or type the trade number, for example: 1",
        reply_markup=cancel_markup()
    )
    context.user_data["delete_options"] = [row[0] for row in rows]
    return DELETE_SELECT


# ---------- BASIC COMMANDS ----------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return
    await update.message.reply_text("CSGO Trading Bot", reply_markup=main_menu_markup())


async def commands(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return
    await update.message.reply_text(
        "/start\n"
        "/commands\n"
        "/addtrade\n"
        "/sell\n"
        "/inventory\n"
        "/profit\n"
        "/history\n"
        "/edit\n"
        "/delete\n"
        "/cancel"
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return
    context.user_data.clear()
    await update.message.reply_text("Cancelled.")
    return ConversationHandler.END


async def global_cancel_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if await reject_if_not_admin(update):
        return ConversationHandler.END

    context.user_data.clear()
    await query.message.reply_text("Cancelled.")
    return ConversationHandler.END


# ---------- MENU BUTTONS ----------
async def menu_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return

    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "menu_add":
        return await start_add_from_message(query.message, context)

    if data == "menu_sell":
        return await start_sell_from_message(query.message, context)

    if data == "menu_inventory":
        await send_inventory_text(query.message)
        return

    if data == "menu_profit":
        await send_profit_text(query.message)
        return

    if data == "menu_history":
        await send_history_text(query.message)
        return

    if data == "menu_edit":
        return await start_edit_from_message(query.message, context)

    if data == "menu_delete":
        return await start_delete_from_message(query.message, context)


# ---------- ADD TRADE ----------
async def addtrade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return ConversationHandler.END
    return await start_add_from_message(update.message, context)


async def add_item(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["item"] = update.message.text.strip()
    await update.message.reply_text("Float?", reply_markup=cancel_markup())
    return ADD_FLOAT


async def add_float(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["float"] = update.message.text.strip()
    await update.message.reply_text("Wear?", reply_markup=with_cancel_rows(wear_markup()))
    return ADD_WEAR


async def add_wear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["wear"] = query.data.replace("wear_", "")
    await query.message.reply_text("Buy price € ?", reply_markup=cancel_markup())
    return ADD_BUY_PRICE


async def add_buy_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = parse_float_price(update.message.text)
    if value is None:
        await update.message.reply_text(
            "Invalid price. Type a number like 45 or 45.50",
            reply_markup=cancel_markup()
        )
        return ADD_BUY_PRICE

    context.user_data["buy_price"] = value
    await update.message.reply_text(
        "Buy date?",
        reply_markup=with_cancel_rows(date_choice_markup("buydate"))
    )
    return ADD_BUY_DATE_CHOICE


async def add_buy_date_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    data = query.data
    if data == "buydate_today":
        context.user_data["buy_date"] = datetime.today().strftime("%Y-%m-%d")
        return await ask_buy_platform(query.message)

    await query.message.reply_text("Type buy date as YYYY-MM-DD", reply_markup=cancel_markup())
    return ADD_BUY_DATE_MANUAL


async def add_buy_date_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not is_valid_date(text):
        await update.message.reply_text(
            "Invalid date. Type it as YYYY-MM-DD",
            reply_markup=cancel_markup()
        )
        return ADD_BUY_DATE_MANUAL

    context.user_data["buy_date"] = text
    return await ask_buy_platform(update.message)


async def add_buy_platform(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    platform = query.data.replace("buyplatform_", "")
    context.user_data["buy_platform"] = platform

    con = db()
    cur = con.cursor()
    cur.execute(
        """
        INSERT INTO trades (item, float, wear, buy_price, buy_date, buy_platform)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            context.user_data["item"],
            context.user_data["float"],
            context.user_data["wear"],
            context.user_data["buy_price"],
            context.user_data["buy_date"],
            context.user_data["buy_platform"],
        ),
    )
    trade_id = cur.lastrowid
    con.commit()
    con.close()

    await query.message.reply_text(f"Trade saved as #{trade_id}.")
    return ConversationHandler.END


# ---------- INVENTORY / HISTORY / PROFIT ----------
async def inventory(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return
    await send_inventory_text(update.message)


async def history(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return
    await send_history_text(update.message)


async def profit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return
    await send_profit_text(update.message)


# ---------- SELL ----------
async def sell(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return ConversationHandler.END
    return await start_sell_from_message(update.message, context)


async def sell_select_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text(
            "Type the trade number shown in the list, for example: 1",
            reply_markup=cancel_markup()
        )
        return SELL_SELECT

    number = int(text)
    options = context.user_data.get("sell_options", [])
    if number < 1 or number > len(options):
        await update.message.reply_text(
            "Invalid number. Type one of the shown numbers.",
            reply_markup=cancel_markup()
        )
        return SELL_SELECT

    trade_id = options[number - 1]
    context.user_data["sell_trade_id"] = trade_id

    row = get_trade_by_id(trade_id)
    await update.message.reply_text(f"Selected:\n{format_trade_short(row)}")
    await update.message.reply_text("Sale price € ?", reply_markup=cancel_markup())
    return SELL_PRICE


async def sell_select_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    trade_id = int(query.data.split("_")[1])
    context.user_data["sell_trade_id"] = trade_id

    row = get_trade_by_id(trade_id)
    await query.message.reply_text(f"Selected:\n{format_trade_short(row)}")
    await query.message.reply_text("Sale price € ?", reply_markup=cancel_markup())
    return SELL_PRICE


async def sell_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = parse_float_price(update.message.text)
    if value is None:
        await update.message.reply_text(
            "Invalid price. Type a number like 60 or 60.50",
            reply_markup=cancel_markup()
        )
        return SELL_PRICE

    context.user_data["sell_price"] = value
    await update.message.reply_text(
        "Sale date?",
        reply_markup=with_cancel_rows(date_choice_markup("selldate"))
    )
    return SELL_DATE_CHOICE


async def sell_date_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "selldate_today":
        context.user_data["sell_date"] = datetime.today().strftime("%Y-%m-%d")
        await query.message.reply_text(
            "Sale platform?",
            reply_markup=with_cancel_rows(platform_markup("sellplatform"))
        )
        return SELL_PLATFORM

    await query.message.reply_text("Type sale date as YYYY-MM-DD", reply_markup=cancel_markup())
    return SELL_DATE_MANUAL


async def sell_date_manual(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not is_valid_date(text):
        await update.message.reply_text(
            "Invalid date. Type it as YYYY-MM-DD",
            reply_markup=cancel_markup()
        )
        return SELL_DATE_MANUAL

    context.user_data["sell_date"] = text
    await update.message.reply_text(
        "Sale platform?",
        reply_markup=with_cancel_rows(platform_markup("sellplatform"))
    )
    return SELL_PLATFORM


async def sell_platform(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    trade_id = context.user_data.get("sell_trade_id")
    if not trade_id:
        await query.message.reply_text("Trade selection expired. Start /sell again.")
        return ConversationHandler.END

    sell_platform_value = query.data.replace("sellplatform_", "")

    con = db()
    cur = con.cursor()
    cur.execute(
        """
        UPDATE trades
        SET sell_price = ?, sell_date = ?, sell_platform = ?
        WHERE id = ? AND sell_price IS NULL
        """,
        (
            context.user_data["sell_price"],
            context.user_data["sell_date"],
            sell_platform_value,
            trade_id,
        ),
    )
    con.commit()
    con.close()

    row = get_trade_by_id(trade_id)
    profit_value = row[7] - row[4]
    await query.message.reply_text(
        f"Trade #{trade_id} marked as sold.\nProfit: {profit_value:.2f}€"
    )
    return ConversationHandler.END


# ---------- EDIT ----------
async def edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return ConversationHandler.END
    return await start_edit_from_message(update.message, context)


async def edit_select_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text(
            "Type the trade number shown in the list, for example: 1",
            reply_markup=cancel_markup()
        )
        return EDIT_SELECT

    number = int(text)
    options = context.user_data.get("edit_options", [])
    if number < 1 or number > len(options):
        await update.message.reply_text("Invalid number.", reply_markup=cancel_markup())
        return EDIT_SELECT

    trade_id = options[number - 1]
    context.user_data["edit_trade_id"] = trade_id
    return await ask_edit_field(update.message)


async def edit_select_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    trade_id = int(query.data.split("_")[1])
    context.user_data["edit_trade_id"] = trade_id
    return await ask_edit_field(query.message)


async def ask_edit_field(message):
    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("Item", callback_data="editfield_item")],
            [InlineKeyboardButton("Float", callback_data="editfield_float")],
            [InlineKeyboardButton("Wear", callback_data="editfield_wear")],
            [InlineKeyboardButton("Buy Price", callback_data="editfield_buy_price")],
            [InlineKeyboardButton("Buy Date", callback_data="editfield_buy_date")],
            [InlineKeyboardButton("Buy Platform", callback_data="editfield_buy_platform")],
            [InlineKeyboardButton("Sell Price", callback_data="editfield_sell_price")],
            [InlineKeyboardButton("Sell Date", callback_data="editfield_sell_date")],
            [InlineKeyboardButton("Sell Platform", callback_data="editfield_sell_platform")],
            [InlineKeyboardButton("Cancel", callback_data="global_cancel")],
        ]
    )
    await message.reply_text("Which field do you want to edit?", reply_markup=keyboard)
    return EDIT_FIELD


async def edit_field(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    field = query.data.replace("editfield_", "")
    context.user_data["edit_field"] = field

    if field == "wear":
        await query.message.reply_text(
            "Choose new wear:",
            reply_markup=with_cancel_rows(wear_markup())
        )
        return EDIT_VALUE

    if field in ("buy_platform", "sell_platform"):
        prefix = "editplatformbuy" if field == "buy_platform" else "editplatformsell"
        await query.message.reply_text(
            "Choose new platform:",
            reply_markup=with_cancel_rows(platform_markup(prefix))
        )
        return EDIT_VALUE

    await query.message.reply_text(
        f"Type new value for {field}:",
        reply_markup=cancel_markup()
    )
    return EDIT_VALUE


async def edit_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    trade_id = context.user_data.get("edit_trade_id")
    field = context.user_data.get("edit_field")

    if not trade_id or not field:
        await update.message.reply_text("Edit expired. Start /edit again.")
        return ConversationHandler.END

    value = update.message.text.strip()

    if field in ("buy_price", "sell_price"):
        parsed = parse_float_price(value)
        if parsed is None:
            await update.message.reply_text("Invalid price. Type a number.", reply_markup=cancel_markup())
            return EDIT_VALUE
        value = parsed

    if field in ("buy_date", "sell_date"):
        if not is_valid_date(value):
            await update.message.reply_text("Invalid date. Type as YYYY-MM-DD", reply_markup=cancel_markup())
            return EDIT_VALUE

    con = db()
    cur = con.cursor()
    cur.execute(f"UPDATE trades SET {field} = ? WHERE id = ?", (value, trade_id))
    con.commit()
    con.close()

    await update.message.reply_text(f"Trade #{trade_id} updated.")
    return ConversationHandler.END


async def edit_value_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    trade_id = context.user_data.get("edit_trade_id")
    field = context.user_data.get("edit_field")

    if not trade_id or not field:
        await query.message.reply_text("Edit expired. Start /edit again.")
        return ConversationHandler.END

    value = None

    if query.data.startswith("wear_"):
        value = query.data.replace("wear_", "")
    elif query.data.startswith("editplatformbuy_"):
        value = query.data.replace("editplatformbuy_", "")
    elif query.data.startswith("editplatformsell_"):
        value = query.data.replace("editplatformsell_", "")

    if value is None:
        await query.message.reply_text("Invalid choice.")
        return EDIT_VALUE

    con = db()
    cur = con.cursor()
    cur.execute(f"UPDATE trades SET {field} = ? WHERE id = ?", (value, trade_id))
    con.commit()
    con.close()

    await query.message.reply_text(f"Trade #{trade_id} updated.")
    return ConversationHandler.END


# ---------- DELETE ----------
async def delete(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await reject_if_not_admin(update):
        return ConversationHandler.END
    return await start_delete_from_message(update.message, context)


async def delete_select_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    if not text.isdigit():
        await update.message.reply_text(
            "Type the trade number shown in the list, for example: 1",
            reply_markup=cancel_markup()
        )
        return DELETE_SELECT

    number = int(text)
    options = context.user_data.get("delete_options", [])
    if number < 1 or number > len(options):
        await update.message.reply_text("Invalid number.", reply_markup=cancel_markup())
        return DELETE_SELECT

    trade_id = options[number - 1]
    context.user_data["delete_trade_id"] = trade_id
    row = get_trade_by_id(trade_id)
    await update.message.reply_text(
        f"Delete this trade?\n{format_trade_short(row)}",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Yes, delete", callback_data="delete_yes")],
                [InlineKeyboardButton("No, cancel", callback_data="delete_no")],
                [InlineKeyboardButton("Cancel", callback_data="global_cancel")],
            ]
        ),
    )
    return DELETE_CONFIRM


async def delete_select_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    trade_id = int(query.data.split("_")[1])
    context.user_data["delete_trade_id"] = trade_id
    row = get_trade_by_id(trade_id)
    await query.message.reply_text(
        f"Delete this trade?\n{format_trade_short(row)}",
        reply_markup=InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Yes, delete", callback_data="delete_yes")],
                [InlineKeyboardButton("No, cancel", callback_data="delete_no")],
                [InlineKeyboardButton("Cancel", callback_data="global_cancel")],
            ]
        ),
    )
    return DELETE_CONFIRM


async def delete_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "delete_no":
        await query.message.reply_text("Delete cancelled.")
        return ConversationHandler.END

    trade_id = context.user_data.get("delete_trade_id")
    if not trade_id:
        await query.message.reply_text("Delete expired. Start /delete again.")
        return ConversationHandler.END

    con = db()
    cur = con.cursor()
    cur.execute("DELETE FROM trades WHERE id = ?", (trade_id,))
    con.commit()
    con.close()

    await query.message.reply_text(f"Trade #{trade_id} deleted.")
    return ConversationHandler.END


# ---------- MAIN ----------
def main():
    init_db()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    add_conv = ConversationHandler(
        entry_points=[
            CommandHandler("addtrade", addtrade),
            CallbackQueryHandler(menu_buttons, pattern="^menu_add$"),
        ],
        states={
            ADD_ITEM: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_item)],
            ADD_FLOAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_float)],
            ADD_WEAR: [CallbackQueryHandler(add_wear, pattern=r"^wear_(FN|MW|FT|WW|BS)$")],
            ADD_BUY_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_buy_price)],
            ADD_BUY_DATE_CHOICE: [CallbackQueryHandler(add_buy_date_choice, pattern=r"^buydate_(today|manual)$")],
            ADD_BUY_DATE_MANUAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, add_buy_date_manual)],
            ADD_BUY_PLATFORM: [CallbackQueryHandler(add_buy_platform, pattern=r"^buyplatform_(csfloat|skinport)$")],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(global_cancel_button, pattern=r"^global_cancel$"),
        ],
        allow_reentry=True,
    )

    sell_conv = ConversationHandler(
        entry_points=[
            CommandHandler("sell", sell),
            CallbackQueryHandler(menu_buttons, pattern="^menu_sell$"),
        ],
        states={
            SELL_SELECT: [
                CallbackQueryHandler(sell_select_button, pattern=r"^sellpick_\d+$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, sell_select_text),
            ],
            SELL_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_price)],
            SELL_DATE_CHOICE: [CallbackQueryHandler(sell_date_choice, pattern=r"^selldate_(today|manual)$")],
            SELL_DATE_MANUAL: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_date_manual)],
            SELL_PLATFORM: [CallbackQueryHandler(sell_platform, pattern=r"^sellplatform_(csfloat|skinport)$")],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(global_cancel_button, pattern=r"^global_cancel$"),
        ],
        allow_reentry=True,
    )

    edit_conv = ConversationHandler(
        entry_points=[
            CommandHandler("edit", edit),
            CallbackQueryHandler(menu_buttons, pattern="^menu_edit$"),
        ],
        states={
            EDIT_SELECT: [
                CallbackQueryHandler(edit_select_button, pattern=r"^editpick_\d+$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, edit_select_text),
            ],
            EDIT_FIELD: [CallbackQueryHandler(edit_field, pattern=r"^editfield_")],
            EDIT_VALUE: [
                CallbackQueryHandler(
                    edit_value_callbacks,
                    pattern=r"^(wear_(FN|MW|FT|WW|BS)|editplatformbuy_(csfloat|skinport)|editplatformsell_(csfloat|skinport))$"
                ),
                MessageHandler(filters.TEXT & ~filters.COMMAND, edit_value),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(global_cancel_button, pattern=r"^global_cancel$"),
        ],
        allow_reentry=True,
    )

    delete_conv = ConversationHandler(
        entry_points=[
            CommandHandler("delete", delete),
            CallbackQueryHandler(menu_buttons, pattern="^menu_delete$"),
        ],
        states={
            DELETE_SELECT: [
                CallbackQueryHandler(delete_select_button, pattern=r"^deletepick_\d+$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, delete_select_text),
            ],
            DELETE_CONFIRM: [CallbackQueryHandler(delete_confirm, pattern=r"^delete_(yes|no)$")],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(global_cancel_button, pattern=r"^global_cancel$"),
        ],
        allow_reentry=True,
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("commands", commands))
    app.add_handler(CommandHandler("inventory", inventory))
    app.add_handler(CommandHandler("profit", profit))
    app.add_handler(CommandHandler("history", history))
    app.add_handler(add_conv)
    app.add_handler(sell_conv)
    app.add_handler(edit_conv)
    app.add_handler(delete_conv)
    app.add_handler(CallbackQueryHandler(global_cancel_button, pattern=r"^global_cancel$"))
    app.add_handler(
        CallbackQueryHandler(
            menu_buttons,
            pattern=r"^menu_(inventory|profit|history)$",
        )
    )
    app.add_handler(CommandHandler("cancel", cancel))

    app.run_polling()


if __name__ == "__main__":
    main()
