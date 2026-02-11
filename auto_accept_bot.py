import os
import logging
import json
from typing import Set
from flask import Flask, request
from telegram import Update, Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Dispatcher, ChatJoinRequestHandler, CommandHandler, MessageHandler, CallbackQueryHandler, filters
from telegram.error import TelegramError
import redis

app = Flask(name)  # Fix: name with double underscore

logging.basicConfig(format='%(asctime)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(name)  # Fix: name

# Tere values (test ke liye hard-coded – deploy ke baad env se le sakta hai)
BOT_TOKEN = "8404355501:AAFMxOaFgtUKLcgjPtH38hu4EyTISjwCjJM"
OWNER_ID = "8514571255"
REDIS_URL = "rediss://default:AW1rAAIncDJiMDYzYTgyMmI0NjI0MTRhYmM1MjU0NmNkYjA4OTdmOHAyMjgwMTE@oriented-mallard-28011.upstash.io:6379"

logger.info("Starting bot with BOT_TOKEN: " + BOT_TOKEN[:10] + "...")  # Debug log

# Redis connect with try/except (crash avoid)
try:
    db = redis.from_url(REDIS_URL, decode_responses=True)
    db.ping()  # Test connection
    logger.info("Redis connected successfully")
except Exception as e:
    logger.error(f"Redis connection failed: {e}. Using in-memory fallback.")
    class MockRedis:
        def get(self, key): return None
        def set(self, key, value): pass
    db = MockRedis()

CLONES_KEY = 'clones'
STATS_KEY = 'stats'

clones = json.loads(db.get(CLONES_KEY) or '{}')
stats = json.loads(db.get(STATS_KEY) or '{}')

allowed_channels: Set[str] = set()
for data in clones.values():
    allowed_channels.update(data.get('channels', []))

bot = Bot(BOT_TOKEN)
dispatcher = Dispatcher(bot=bot, update_queue=None, use_context=True)

def get_custom_msg() -> str:
    return clones.get(BOT_TOKEN, {}).get('custom_msg', 'Welcome bhai! Tera request approve ho gaya 🔥 Channel enjoy kar!')

def set_custom_msg(msg: str):
    clones[BOT_TOKEN] = clones.get(BOT_TOKEN, {'channels': []})
    clones[BOT_TOKEN]['custom_msg'] = msg
    db.set(CLONES_KEY, json.dumps(clones))

def increment_approve():
    stats[BOT_TOKEN] = stats.get(BOT_TOKEN, {'approves': 0})
    stats[BOT_TOKEN]['approves'] += 1
    db.set(STATS_KEY, json.dumps(stats))

def add_channel(channel_id: str):
    clones[BOT_TOKEN] = clones.get(BOT_TOKEN, {'channels': [], 'custom_msg': 'Welcome!'})
    if channel_id not in clones[BOT_TOKEN]['channels']:
        clones[BOT_TOKEN]['channels'].append(channel_id)
        allowed_channels.add(channel_id)
        db.set(CLONES_KEY, json.dumps(clones))

def register_clone(new_token: str):
    if new_token not in clones:
        clones[new_token] = {'custom_msg': 'Welcome! Request approved.', 'channels': []}
        db.set(CLONES_KEY, json.dumps(clones))
    return len(clones)

def handle_join_request(update: Update, context):
    jr = update.chat_join_request
    chat_id_str = str(jr.chat.id)
    if chat_id_str not in allowed_channels:
        return
    try:
        context.bot.approve_chat_join_request(chat_id=jr.chat.id, user_id=jr.from_user.id)
        context.bot.send_message(chat_id=jr.from_user.id, text=get_custom_msg())
        increment_approve()
    except TelegramError as e:
        if 'PEER_ID_INVALID' not in str(e) and 'USER_ALREADY_PARTICIPANT' not in str(e):
            logger.warning(str(e))

def show_menu(update: Update, context):
    if str(update.effective_user.id) != OWNER_ID:
        return
    keyboard = [
        [InlineKeyboardButton("Set Welcome Msg", callback_data='set_msg')],
        [InlineKeyboardButton("Add Channel", callback_data='add_channel')],
        [InlineKeyboardButton("Add Clone Token", callback_data='add_clone')],
        [InlineKeyboardButton("Clones Count", callback_data='clones_count')],
        [InlineKeyboardButton("My Stats", callback_data='stats')],
    ]
    update.message.reply_text('Bot Control Panel:', reply_markup=InlineKeyboardMarkup(keyboard))

def button_handler(update: Update, context):
    query = update.callback_query
    if str(query.from_user.id) != OWNER_ID:
        query.answer("Only owner!")
        return
    data = query.data
    if data == 'set_msg':
        context.user_data['state'] = 'set_msg'
        query.message.reply_text('Naya welcome message bhej do:')
    elif data == 'add_channel':
        context.user_data['state'] = 'add_channel'
        query.message.reply_text('Channel ID daalo (-100xxxxxxxxxx):')
    elif data == 'add_clone':
        context.user_data['state'] = 'add_clone'
        query.message.reply_text('Naya bot token paste karo:')
    elif data == 'clones_count':
        query.message.reply_text(f'Total clones: {len(clones)}')
    elif data == 'stats':
        approves = stats.get(BOT_TOKEN, {'approves': 0})['approves']
        query.message.reply_text(f'Is bot ne {approves} requests approve kiye.')

    query.answer()

def text_handler(update: Update, context):
    if str(update.effective_user.id) != OWNER_ID:
        return
    state = context.user_data.get('state')
    text = update.message.text.strip()

    if state == 'set_msg':
        set_custom_msg(text)
        update.message.reply_text('Message set ho gaya!')
    elif state == 'add_channel':
        if text.startswith('-100'):
            add_channel(text)
            update.message.reply_text('Channel add ho gaya!')
        else:
            update.message.reply_text('Invalid ID')
    elif state == 'add_clone':
        count = register_clone(text)
        update.message.reply_text(
            f"""Clone registered ({count} total)!

Naya bot banane ke steps:
1. Is repo ko fork kar lo ya code download kar lo.
2. Vercel pe new project banao → Import Git Repository → Forked repo select karo.
3. Environment Variables mein sirf BOT_TOKEN change kar do: {text}
4. Deploy karo.
5. Webhook set karo:
   https://api.telegram.org/bot{text}/setWebhook?url=https://YOUR-NEW-VERCEL-URL.vercel.app/webhook

Naya bot sirf auto accept + welcome msg karega.""")
    context.user_data['state'] = None

# Handlers add
dispatcher.add_handler(ChatJoinRequestHandler(handle_join_request))
dispatcher.add_handler(CommandHandler('menu', show_menu))
dispatcher.add_handler(CallbackQueryHandler(button_handler))
dispatcher.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

@app.route('/webhook', methods=['POST'])
def webhook():
    try:
        update = Update.de_json(request.get_json(force=True), bot)
        if update:
            dispatcher.process_update(update)
        return 'OK', 200
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        return 'Error', 500

@app.route('/')
def index():
    return 'Telegram Auto Accept Bot running! (Fixed version)'

if name == 'main':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))
