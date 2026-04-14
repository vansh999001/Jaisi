import sqlite3, qrcode, random, threading, os
from io import BytesIO
from datetime import datetime
from flask import Flask
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes

BOT_TOKEN = "8668891573:AAH9NnMwIhCx0Uth6iBDbQ7gVAxL17e1Yy8"
OWNER_ID = 8530173618
ADMIN_UPI = "vanshx44@airtel"

conn = sqlite3.connect("bot.db", check_same_thread=False)

conn.execute("CREATE TABLE IF NOT EXISTS deals (did TEXT, buyer INT, seller INT, amount REAL, status TEXT)")
conn.execute("CREATE TABLE IF NOT EXISTS wallet (uid INT, balance REAL)")
conn.commit()

app = Application.builder().token(BOT_TOKEN).build()

# ===== WALLET =====
def get_bal(uid):
    r = conn.execute("SELECT balance FROM wallet WHERE uid=?", (uid,)).fetchone()
    return r[0] if r else 0

def add_bal(uid, amt):
    if conn.execute("SELECT * FROM wallet WHERE uid=?", (uid,)).fetchone():
        conn.execute("UPDATE wallet SET balance=balance+? WHERE uid=?", (amt, uid))
    else:
        conn.execute("INSERT INTO wallet VALUES (?,?)", (uid, amt))
    conn.commit()

# ===== QR =====
def make_qr(amt):
    url = f"upi://pay?pa={ADMIN_UPI}&pn=ESCROW&am={amt}&cu=INR"
    qr = qrcode.make(url)
    bio = BytesIO()
    qr.save(bio, 'PNG')
    bio.seek(0)
    return bio

# ===== START =====
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [
        [InlineKeyboardButton("➕ Create Deal", callback_data="create")],
        [InlineKeyboardButton("💰 Wallet", callback_data="wallet")],
        [InlineKeyboardButton("📘 Guide", callback_data="guide")]
    ]

    if update.effective_user.id == OWNER_ID:
        kb.append([InlineKeyboardButton("👑 Owner Panel", callback_data="owner")])

    await update.message.reply_text("🔥 ESCROW BOT", reply_markup=InlineKeyboardMarkup(kb))

# ===== BUTTON =====
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    data = q.data
    uid = q.from_user.id

    # GUIDE
    if data == "guide":
        await q.message.reply_text("""
📘 HOW TO USE:

1. Create Deal
2. Seller Accept
3. Buyer Pay
4. Seller Deliver
5. Buyer Release

Done ✅
""")

    # WALLET
    elif data == "wallet":
        bal = get_bal(uid)
        await q.message.reply_text(f"💰 Balance: ₹{bal}")

    # CREATE DEAL
    elif data == "create":
        context.user_data["deal"] = True
        await q.message.reply_text("Send: seller_id amount")

    # OWNER PANEL
    elif data == "owner":
        kb = [
            [InlineKeyboardButton("➕ Add Balance", callback_data="addbal")],
        ]
        await q.message.reply_text("👑 Owner Panel", reply_markup=InlineKeyboardMarkup(kb))

    elif data == "addbal":
        context.user_data["addbal"] = True
        await q.message.reply_text("Send: user_id amount")

    # ACCEPT DEAL
    elif data.startswith("accept_"):
        did = data.split("_")[1]

        conn.execute("UPDATE deals SET status='waiting_pay' WHERE did=?", (did,))
        conn.commit()

        d = conn.execute("SELECT * FROM deals WHERE did=?", (did,)).fetchone()

        kb = [
            [InlineKeyboardButton("💳 Pay QR", callback_data=f"payqr_{did}")],
            [InlineKeyboardButton("💰 Wallet Pay", callback_data=f"paywallet_{did}")]
        ]

        await context.bot.send_message(d[1], "Choose Payment", reply_markup=InlineKeyboardMarkup(kb))

    # QR PAYMENT
    elif data.startswith("payqr_"):
        did = data.split("_")[1]
        d = conn.execute("SELECT * FROM deals WHERE did=?", (did,)).fetchone()

        qr = make_qr(d[3])

        await q.message.reply_photo(qr, caption=f"Pay ₹{d[3]}")
        context.user_data["paid"] = did

    # WALLET PAY
    elif data.startswith("paywallet_"):
        did = data.split("_")[1]
        d = conn.execute("SELECT * FROM deals WHERE did=?", (did,)).fetchone()

        if get_bal(uid) < d[3]:
            return await q.message.reply_text("❌ Not enough balance")

        conn.execute("UPDATE wallet SET balance=balance-? WHERE uid=?", (d[3], uid))
        conn.execute("UPDATE deals SET status='verified' WHERE did=?", (did,))
        conn.commit()

        await context.bot.send_message(d[2], "💰 Buyer Paid! Deliver")

    # VERIFY
    elif data.startswith("acc_"):
        if uid != OWNER_ID:
            return

        did = data.split("_")[1]
        d = conn.execute("SELECT * FROM deals WHERE did=?", (did,)).fetchone()

        conn.execute("UPDATE deals SET status='verified' WHERE did=?", (did,))
        conn.commit()

        await context.bot.send_message(d[1], "✅ Payment Verified")

        kb = [[InlineKeyboardButton("📦 Delivered", callback_data=f"delivered_{did}")]]
        await context.bot.send_message(d[2], "Deliver now", reply_markup=InlineKeyboardMarkup(kb))

    # DELIVERED
    elif data.startswith("delivered_"):
        did = data.split("_")[1]

        conn.execute("UPDATE deals SET status='delivered' WHERE did=?", (did,))
        conn.commit()

        d = conn.execute("SELECT * FROM deals WHERE did=?", (did,)).fetchone()

        kb = [[InlineKeyboardButton("✅ Release", callback_data=f"release_{did}")]]
        await context.bot.send_message(d[1], "Confirm delivery", reply_markup=InlineKeyboardMarkup(kb))

    # RELEASE
    elif data.startswith("release_"):
        did = data.split("_")[1]

        d = conn.execute("SELECT * FROM deals WHERE did=?", (did,)).fetchone()

        add_bal(d[2], d[3])

        conn.execute("UPDATE deals SET status='done' WHERE did=?", (did,))
        conn.commit()

        await context.bot.send_message(d[2], "💰 Money added to wallet")
        await context.bot.send_message(d[1], "✅ Deal completed")

# ===== MESSAGE =====
async def msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    text = update.message.text

    if context.user_data.get("deal"):
        sid, amt = text.split()

        did = f"D{int(datetime.now().timestamp())}{random.randint(10,99)}"

        conn.execute("INSERT INTO deals VALUES (?,?,?,?,?)",
                     (did, uid, int(sid), float(amt), "pending"))
        conn.commit()

        kb = [[InlineKeyboardButton("Accept", callback_data=f"accept_{did}")]]
        await context.bot.send_message(int(sid), f"Deal {did}", reply_markup=InlineKeyboardMarkup(kb))

        await update.message.reply_text("Deal Created")
        context.user_data["deal"] = False

    elif context.user_data.get("addbal") and uid == OWNER_ID:
        u, amt = text.split()
        add_bal(int(u), float(amt))
        await update.message.reply_text("Balance Added")
        context.user_data["addbal"] = False

# ===== PHOTO =====
async def photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    did = context.user_data.get("paid")
    if not did:
        return

    file = await update.message.photo[-1].get_file()
    img = await file.download_as_bytearray()

    kb = [[InlineKeyboardButton("✅ Accept", callback_data=f"acc_{did}")]]

    await context.bot.send_photo(OWNER_ID, img, caption=f"Deal {did}", reply_markup=InlineKeyboardMarkup(kb))
    await update.message.reply_text("Waiting verification")

# ===== HANDLERS =====
app.add_handler(CommandHandler("start", start))
app.add_handler(CallbackQueryHandler(button))
app.add_handler(MessageHandler(filters.TEXT, msg))
app.add_handler(MessageHandler(filters.PHOTO, photo))

# ===== RENDER KEEP ALIVE =====
flask_app = Flask(__name__)

@flask_app.route("/")
def home():
    return "Running"

def run():
    flask_app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))

threading.Thread(target=run).start()

print("BOT RUNNING...")
app.run_polling()