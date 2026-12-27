import sqlite3
import threading
import time
import telebot
from telebot import types

# ================= কনফিগারেশন =================
BOT_TOKEN = "9249440510:AAH7qJQTs5wwPNXg225LCls_oREZgjxu0X4"                   # @BotFather থেকে নতুন টোকেন নিয়ে দিন
OWNER_IDS = [8721067568]                            # মূল মালিকের User ID (এডমিন যোগ/বাদ দিতে পারবেন)
DEFAULT_SUPPORT_URL = "https://t.me/TIGER_AI_HACK"  # ডিফল্ট Support ইনবক্স লিংক

COOLDOWN_SECONDS = 3 * 60 * 60                      # ৩ ঘণ্টা (10800 সেকেন্ড)
DELETE_AFTER_SECONDS = 5 * 60                       # ৫ মিনিট (300 সেকেন্ড)
DB_NAME = "vip_bot.db"
# ==============================================

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
db_lock = threading.Lock()
admin_state = {}

conn = sqlite3.connect(DB_NAME, check_same_thread=False)
with db_lock:
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS vip_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_text TEXT NOT NULL UNIQUE
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS used_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_text TEXT NOT NULL UNIQUE,
            user_id INTEGER NOT NULL,
            claimed_at REAL NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            last_claim_time REAL DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pending_deletes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER NOT NULL,
            message_id INTEGER NOT NULL,
            delete_at REAL NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS admins (
            user_id INTEGER PRIMARY KEY,
            added_by INTEGER NOT NULL,
            added_at REAL NOT NULL
        )
    """)
    conn.commit()


def is_owner(user_id: int) -> bool:
    return user_id in OWNER_IDS


def is_admin(user_id: int) -> bool:
    if is_owner(user_id):
        return True
    with db_lock:
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM admins WHERE user_id = ?", (user_id,))
        return cur.fetchone() is not None


def format_remaining_time(seconds_left: int) -> str:
    hours = seconds_left // 3600
    minutes = (seconds_left % 3600) // 60
    seconds = seconds_left % 60
    return f"{hours} ঘণ্টা {minutes} মিনিট {seconds} সেকেন্ড"


def get_support_url() -> str:
    with db_lock:
        cur = conn.cursor()
        cur.execute("SELECT value FROM settings WHERE key = 'support_url'")
        row = cur.fetchone()
    return row[0] if row and row[0] else DEFAULT_SUPPORT_URL


def normalize_support_url(raw_text: str) -> str:
    text = raw_text.strip()
    if not text or " " in text:
        return ""
    if text.startswith("http://"):
        text = "https://" + text[7:]
    if text.startswith("https://") or text.startswith("tg://"):
        return text
    if text.startswith("@"):
        text = text[1:]
    if not text:
        return ""
    return f"https://t.me/{text}"


def get_admin_dashboard_text() -> str:
    with db_lock:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users")
        total_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM vip_keys")
        total_keys = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM used_keys")
        total_used = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM admins")
        extra_admins = cur.fetchone()[0]

    total_admins = len(OWNER_IDS) + extra_admins
    return (
        "<b>ADMIN CONTROL PANEL</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"• স্টক Key: <b>{total_keys}</b> টি\n"
        f"• ব্যবহৃত Key: <b>{total_used}</b> টি\n"
        f"• মোট ইউজার: <b>{total_users}</b> জন\n"
        f"• মোট এডমিন: <b>{total_admins}</b> জন\n"
        f"• Support: {get_support_url()}\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "নিচের মেনু থেকে একটি অপশন নির্বাচন করুন:"
    )


def main_menu_markup():
    markup = types.InlineKeyboardMarkup(row_width=1)
    vip_btn = types.InlineKeyboardButton(
        text="VIP KEY",
        callback_data="get_vip_key"
    )
    support_btn = types.InlineKeyboardButton(
        text="SUPPORT",
        url=get_support_url()
    )
    markup.add(vip_btn, support_btn)
    return markup


def admin_menu_markup(user_id: int):
    markup = types.InlineKeyboardMarkup(row_width=2)
    btn_add = types.InlineKeyboardButton("Add Keys", callback_data="admin_add")
    btn_view = types.InlineKeyboardButton("View Keys", callback_data="admin_view")
    btn_clear = types.InlineKeyboardButton("Clear Keys", callback_data="admin_clear")
    btn_support = types.InlineKeyboardButton("Set Support", callback_data="admin_support")
    btn_refresh = types.InlineKeyboardButton("Refresh", callback_data="admin_refresh")

    markup.add(btn_add, btn_view, btn_clear, btn_support)
    if is_owner(user_id):
        btn_admins = types.InlineKeyboardButton("Manage Admins", callback_data="admin_manage")
        markup.add(btn_admins, btn_refresh)
    else:
        markup.add(btn_refresh)
    return markup


def manage_admins_markup():
    markup = types.InlineKeyboardMarkup(row_width=2)
    btn_add = types.InlineKeyboardButton("Add Admin", callback_data="admin_add_admin")
    btn_rem = types.InlineKeyboardButton("Remove Admin", callback_data="admin_remove_admin_menu")
    btn_list = types.InlineKeyboardButton("Admin List", callback_data="admin_list_admins")
    btn_back = types.InlineKeyboardButton("Back", callback_data="admin_back")
    markup.add(btn_add, btn_rem, btn_list, btn_back)
    return markup


def delete_worker():
    while True:
        try:
            now = time.time()
            with db_lock:
                cur = conn.cursor()
                cur.execute(
                    "SELECT id, chat_id, message_id FROM pending_deletes WHERE delete_at <= ?",
                    (now,)
                )
                rows = cur.fetchall()

            for row_id, chat_id, message_id in rows:
                try:
                    bot.delete_message(chat_id, message_id)
                except Exception:
                    pass
                with db_lock:
                    conn.execute("DELETE FROM pending_deletes WHERE id = ?", (row_id,))
                    conn.commit()
        except Exception:
            pass
        time.sleep(5)


threading.Thread(target=delete_worker, daemon=True).start()


# ================= ইউজার অংশ =================
@bot.message_handler(commands=["start"])
def handle_start(message):
    user_id = message.from_user.id
    with db_lock:
        conn.execute(
            "INSERT OR IGNORE INTO users (user_id, last_claim_time) VALUES (?, 0)",
            (user_id,)
        )
        conn.commit()

    welcome_text = (
        "<b>VIP ACCESS PORTAL</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"স্বাগতম <b>{message.from_user.first_name}</b>,\n\n"
        "• নিচের <b>VIP KEY</b> বাটনে ক্লিক করে আপনার পাসওয়ার্ড সংগ্রহ করুন।\n"
        "• একটি পাসওয়ার্ড শুধুমাত্র একজন ইউজারের জন্য নির্ধারিত।\n"
        "• পাসওয়ার্ড পাওয়ার <b>৫ মিনিট</b> পর মেসেজটি অটোমেটিক ডিলিট হবে।\n"
        "• পরবর্তী পাসওয়ার্ডের জন্য <b>৩ ঘণ্টা</b> অপেক্ষা করতে হবে।\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "সাহায্যের প্রয়োজন হলে <b>SUPPORT</b> বাটনে ক্লিক করুন।"
    )
    bot.send_message(message.chat.id, welcome_text, reply_markup=main_menu_markup())


@bot.callback_query_handler(func=lambda call: call.data == "get_vip_key")
def handle_vip_key_click(call):
    user_id = call.from_user.id
    now = time.time()

    with db_lock:
        cur = conn.cursor()
        cur.execute("SELECT last_claim_time FROM users WHERE user_id = ?", (user_id,))
        row = cur.fetchone()
        last_claim = row[0] if row else 0

        elapsed = now - last_claim
        if last_claim > 0 and elapsed < COOLDOWN_SECONDS:
            remaining = int(COOLDOWN_SECONDS - elapsed)
            popup_text = (
                "৩ ঘণ্টা পর আপনার VIP Key নিন।\n\n"
                f"বাকি সময়: {format_remaining_time(remaining)}"
            )
            bot.answer_callback_query(call.id, popup_text, show_alert=True)
            return

        cur.execute("SELECT id, key_text FROM vip_keys ORDER BY id ASC LIMIT 1")
        key_row = cur.fetchone()

        if not key_row:
            bot.answer_callback_query(
                call.id,
                "দুঃখিত, এই মুহূর্তে কোনো VIP Key স্টকে নেই। কিছুক্ষণ পর আবার চেষ্টা করুন।",
                show_alert=True
            )
            return

        key_id, key_text = key_row

        cur.execute("DELETE FROM vip_keys WHERE id = ?", (key_id,))
        cur.execute(
            "INSERT OR IGNORE INTO used_keys (key_text, user_id, claimed_at) VALUES (?, ?, ?)",
            (key_text, user_id, now)
        )
        cur.execute(
            "INSERT INTO users (user_id, last_claim_time) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET last_claim_time = excluded.last_claim_time",
            (user_id, now)
        )
        conn.commit()

    bot.answer_callback_query(call.id, "আপনার VIP Key পাঠানো হচ্ছে।")

    sent_msg = bot.send_message(
        call.message.chat.id,
        "<b>VIP KEY GENERATED</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "আপনার পাসওয়ার্ড:\n"
        f"<code>{key_text}</code>\n\n"
        "• অটো-ডিলিট সময়: <b>৫ মিনিট</b>\n"
        "• পরবর্তী রিকোয়েস্ট: <b>৩ ঘণ্টা পর</b>\n\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "সময় শেষ হওয়ার আগেই পাসওয়ার্ডটি কপি করে রাখুন।"
    )

    with db_lock:
        conn.execute(
            "INSERT INTO pending_deletes (chat_id, message_id, delete_at) VALUES (?, ?, ?)",
            (sent_msg.chat.id, sent_msg.message_id, time.time() + DELETE_AFTER_SECONDS)
        )
        conn.commit()


# ================= এডমিন প্যানেল =================
@bot.message_handler(commands=["admin"])
def handle_admin(message):
    user_id = message.from_user.id
    if not is_admin(user_id):
        bot.reply_to(message, "আপনার এডমিন পারমিশন নেই।")
        return

    admin_state.pop(user_id, None)
    bot.send_message(
        message.chat.id,
        get_admin_dashboard_text(),
        reply_markup=admin_menu_markup(user_id),
        disable_web_page_preview=True
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith("admin_"))
def handle_admin_callbacks(call):
    user_id = call.from_user.id
    if not is_admin(user_id):
        bot.answer_callback_query(call.id, "অনুমোদন নেই।", show_alert=True)
        return

    action = call.data

    if action in ("admin_back", "admin_refresh", "admin_cancel"):
        admin_state.pop(user_id, None)
        try:
            bot.edit_message_text(
                get_admin_dashboard_text(),
                call.message.chat.id,
                call.message.message_id,
                reply_markup=admin_menu_markup(user_id),
                disable_web_page_preview=True
            )
        except Exception:
            pass
        bot.answer_callback_query(call.id, "আপডেট করা হয়েছে।" if action == "admin_refresh" else "")

    elif action == "admin_add":
        admin_state[user_id] = "waiting_keys"
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("Cancel", callback_data="admin_cancel"))
        bot.edit_message_text(
            "<b>ADD VIP KEYS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "আপনার পাসওয়ার্ড / VIP Key গুলো পাঠান।\n"
            "একসাথে অনেকগুলো যোগ করতে প্রতি লাইনে একটি করে লিখে পাঠান:\n\n"
            "<code>KEY-1111\nKEY-2222\nKEY-3333</code>",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=markup
        )
        bot.answer_callback_query(call.id)

    elif action == "admin_support":
        admin_state[user_id] = "waiting_support"
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("Cancel", callback_data="admin_cancel"))
        bot.edit_message_text(
            "<b>SUPPORT SETTINGS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"বর্তমান লিংক: {get_support_url()}\n\n"
            "নতুন Support ইনবক্সের Username অথবা লিংক পাঠান:\n"
            "<code>@your_username</code> অথবা <code>https://t.me/your_username</code>",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=markup,
            disable_web_page_preview=True
        )
        bot.answer_callback_query(call.id)

    elif action == "admin_view":
        with db_lock:
            cur = conn.cursor()
            cur.execute("SELECT key_text FROM vip_keys ORDER BY id ASC")
            rows = cur.fetchall()

        if not rows:
            bot.answer_callback_query(call.id, "স্টকে কোনো Key নেই।", show_alert=True)
            return

        keys_list = [f"{i+1}. <code>{r[0]}</code>" for i, r in enumerate(rows[:50])]
        text = (
            f"<b>AVAILABLE KEYS ({len(rows)} টি)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n" + "\n".join(keys_list)
        )
        if len(rows) > 50:
            text += f"\n\n...এবং আরও {len(rows) - 50} টি রয়েছে।"

        bot.send_message(call.message.chat.id, text)
        bot.answer_callback_query(call.id)

    elif action == "admin_clear":
        with db_lock:
            conn.execute("DELETE FROM vip_keys")
            conn.commit()
        try:
            bot.edit_message_text(
                get_admin_dashboard_text(),
                call.message.chat.id,
                call.message.message_id,
                reply_markup=admin_menu_markup(user_id),
                disable_web_page_preview=True
            )
        except Exception:
            pass
        bot.answer_callback_query(call.id, "স্টকের সব অব্যবহৃত Key ডিলিট করা হয়েছে।", show_alert=True)

    # ---------- এডমিন ম্যানেজমেন্ট (শুধুমাত্র Owner এর জন্য) ----------
    elif action == "admin_manage":
        if not is_owner(user_id):
            bot.answer_callback_query(call.id, "শুধুমাত্র মূল মালিক এডমিন পরিবর্তন করতে পারবেন।", show_alert=True)
            return
        admin_state.pop(user_id, None)
        bot.edit_message_text(
            "<b>MANAGE ADMINS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "এখান থেকে নতুন এডমিন যোগ বা পুরনো এডমিন রিমুভ করতে পারবেন:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=manage_admins_markup()
        )
        bot.answer_callback_query(call.id)

    elif action == "admin_add_admin":
        if not is_owner(user_id):
            bot.answer_callback_query(call.id, "অনুমোদন নেই।", show_alert=True)
            return
        admin_state[user_id] = "waiting_new_admin"
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("Cancel", callback_data="admin_manage"))
        bot.edit_message_text(
            "<b>ADD NEW ADMIN</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "যাকে এডমিন বানাতে চান:\n"
            "• তার টেলিগ্রাম <b>User ID</b> লিখুন (যেমন: <code>123456789</code>)\n"
            "• অথবা তার পাঠানো যেকোনো মেসেজ এখানে <b>Forward</b> করুন।",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=markup
        )
        bot.answer_callback_query(call.id)

    elif action == "admin_remove_admin_menu":
        if not is_owner(user_id):
            bot.answer_callback_query(call.id, "অনুমোদন নেই।", show_alert=True)
            return
        with db_lock:
            cur = conn.cursor()
            cur.execute("SELECT user_id FROM admins ORDER BY added_at ASC")
            rows = cur.fetchall()

        if not rows:
            bot.answer_callback_query(call.id, "রিমুভ করার মতো কোনো অতিরিক্ত এডমিন নেই।", show_alert=True)
            return

        markup = types.InlineKeyboardMarkup(row_width=1)
        for (adm_id,) in rows:
            markup.add(types.InlineKeyboardButton(f"Remove ID: {adm_id}", callback_data=f"admin_del_admin_{adm_id}"))
        markup.add(types.InlineKeyboardButton("Back", callback_data="admin_manage"))

        bot.edit_message_text(
            "<b>REMOVE ADMIN</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "যাকে রিমুভ করতে চান তার ID তে ক্লিক করুন:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=markup
        )
        bot.answer_callback_query(call.id)

    elif action.startswith("admin_del_admin_"):
        if not is_owner(user_id):
            bot.answer_callback_query(call.id, "অনুমোদন নেই।", show_alert=True)
            return
        try:
            target_id = int(action.replace("admin_del_admin_", ""))
        except ValueError:
            bot.answer_callback_query(call.id, "ভুল ID।", show_alert=True)
            return

        with db_lock:
            conn.execute("DELETE FROM admins WHERE user_id = ?", (target_id,))
            conn.commit()

        bot.answer_callback_query(call.id, f"এডমিন ({target_id}) রিমুভ করা হয়েছে।", show_alert=True)
        bot.edit_message_text(
            "<b>MANAGE ADMINS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            "এখান থেকে নতুন এডমিন যোগ বা পুরনো এডমিন রিমুভ করতে পারবেন:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=manage_admins_markup()
        )

    elif action == "admin_list_admins":
        if not is_owner(user_id):
            bot.answer_callback_query(call.id, "অনুমোদন নেই।", show_alert=True)
            return
        with db_lock:
            cur = conn.cursor()
            cur.execute("SELECT user_id FROM admins ORDER BY added_at ASC")
            rows = cur.fetchall()

        owner_lines = [f"• <code>{oid}</code> (Owner)" for oid in OWNER_IDS]
        admin_lines = [f"• <code>{r[0]}</code> (Admin)" for r in rows]
        all_lines = "\n".join(owner_lines + admin_lines)

        bot.send_message(
            call.message.chat.id,
            "<b>ADMIN LIST</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n" + all_lines
        )
        bot.answer_callback_query(call.id)


# ================= এডমিন ইনপুট হ্যান্ডলার =================
@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and admin_state.get(m.from_user.id) == "waiting_keys")
def handle_admin_keys_input(message):
    if not message.text:
        bot.reply_to(message, "অনুগ্রহ করে টেক্সট আকারে পাসওয়ার্ড পাঠান।")
        return

    keys = [line.strip() for line in message.text.splitlines() if line.strip()]
    if not keys:
        bot.reply_to(message, "কোনো ভ্যালিড পাসওয়ার্ড পাওয়া যায়নি।")
        return

    added_count = 0
    skipped_count = 0

    with db_lock:
        cur = conn.cursor()
        for k in keys:
            cur.execute("SELECT 1 FROM used_keys WHERE key_text = ?", (k,))
            if cur.fetchone():
                skipped_count += 1
                continue
            cur.execute("INSERT OR IGNORE INTO vip_keys (key_text) VALUES (?)", (k,))
            if cur.rowcount > 0:
                added_count += 1
            else:
                skipped_count += 1
        conn.commit()

    user_id = message.from_user.id
    admin_state.pop(user_id, None)
    bot.reply_to(
        message,
        "<b>KEYS UPDATED</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"• নতুন যোগ হয়েছে: <b>{added_count}</b> টি\n"
        f"• ডুপ্লিকেট বা আগে ব্যবহৃত বাদ গেছে: <b>{skipped_count}</b> টি",
        reply_markup=admin_menu_markup(user_id)
    )


@bot.message_handler(func=lambda m: is_admin(m.from_user.id) and admin_state.get(m.from_user.id) == "waiting_support")
def handle_admin_support_input(message):
    if not message.text:
        bot.reply_to(message, "অনুগ্রহ করে আপনার Username অথবা লিংক টেক্সট আকারে পাঠান।")
        return

    new_url = normalize_support_url(message.text)
    if not new_url:
        bot.reply_to(message, "ভুল ফরম্যাট। যেমন: @your_username অথবা https://t.me/your_username পাঠান।")
        return

    with db_lock:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('support_url', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (new_url,)
        )
        conn.commit()

    user_id = message.from_user.id
    admin_state.pop(user_id, None)
    bot.reply_to(
        message,
        "<b>SUPPORT UPDATED</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"নতুন Support লিংক:\n{new_url}",
        reply_markup=admin_menu_markup(user_id),
        disable_web_page_preview=True
    )


@bot.message_handler(
    content_types=["text", "photo", "video", "document", "sticker", "voice", "audio"],
    func=lambda m: is_owner(m.from_user.id) and admin_state.get(m.from_user.id) == "waiting_new_admin"
)
def handle_owner_add_admin_input(message):
    target_id = None

    if message.forward_from:
        target_id = message.forward_from.id
    elif message.text:
        raw = message.text.strip()
        if raw.isdigit():
            target_id = int(raw)

    if not target_id or target_id <= 0:
        bot.reply_to(
            message,
            "সঠিক User ID পাওয়া যায়নি (প্রাইভেসি সেটিংসের কারণে ফরওয়ার্ডে ID লুকানো থাকতে পারে)।\n"
            "অনুগ্রহ করে সরাসরি ওই ইউজারের সংখ্যাযুক্ত Telegram ID পাঠান (যেমন: <code>123456789</code>)।"
        )
        return

    if is_owner(target_id):
        bot.reply_to(message, "এই ID আগে থেকেই মূল মালিক হিসেবে যুক্ত আছে।", reply_markup=manage_admins_markup())
        admin_state.pop(message.from_user.id, None)
        return

    with db_lock:
        conn.execute(
            "INSERT OR IGNORE INTO admins (user_id, added_by, added_at) VALUES (?, ?, ?)",
            (target_id, message.from_user.id, time.time())
        )
        conn.commit()

    admin_state.pop(message.from_user.id, None)
    bot.reply_to(
        message,
        "<b>ADMIN ADDED</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        f"ইউজার <code>{target_id}</code> কে সফলভাবে এডমিন বানানো হয়েছে।",
        reply_markup=manage_admins_markup()
    )


print("Bot is running...")
bot.infinity_polling(skip_pending=True)