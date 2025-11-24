import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatMember
from telegram.ext import (
    Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters, ConversationHandler
)
import sqlite3
import json
import time

# ===============================================
# 1. LOGGING SOZLAMALARI
# ===============================================
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# ===============================================
# 2. KONFIGURATSIYA VA MAXFIY MA'LUMOTLAR
# ===============================================
BOT_TOKEN = "8515303910:AAEDPMfIH69E30CB5naji4p42PrpUZVe_V8"

# MAJBURIY OBUNA KANALLARI
REQUIRED_CHANNELS = [
    "@kinochiuzzb",  # Birinchi majburiy kanal username'i
    "@khollmirzayev7"   # Ikkinchi majburiy kanal username'i
]
# KANAL ID'LARI (Manfiy raqamlar bo'lishi shart)
CHANNEL_IDS = [
    -1003455633129, # @kinochiuzzb uchun ANIQ ID
    -8363461470     # !!! KHOLMIRZAYEV7 uchun ANIQ MANFIY ID'NI TOPIB, BU RAQAMNI ALMASHTIRING !!!
]

# Suhbat holatlari (States)
SEARCH_MOVIE, ENTER_CODE = range(2)

# ===============================================
# 3. DATABASE FUNKSIYALARI
# ===============================================

def init_db():
    """Ma'lumotlar bazasini yaratish va test kinolarini qo'shish"""
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    
    # Userlar jadvali
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            language TEXT DEFAULT 'uz',
            quality TEXT DEFAULT 'hd',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Kinolar jadvali (Admin tomonidan to'ldiriladi)
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS movies (
            id INTEGER PRIMARY KEY,
            title TEXT UNIQUE,
            description TEXT,
            secret_code TEXT UNIQUE,
            file_link TEXT
        )
    ''')

    # Kino namunalari (DEMO uchun)
    test_movies = [
        ('Qasoskorlar: Intiho', 'Marvel olamining yakuni.', 'ENDGAME', 'https://t.me/kino_file_1'),
        ('Yulduzlararo', 'Kosmik sarguzasht, Nolan filmi.', 'INTERSTELLAR77', 'https://t.me/kino_file_2')
    ]
    for title, desc, code, link in test_movies:
        cursor.execute('''
            INSERT OR IGNORE INTO movies (title, description, secret_code, file_link)
            VALUES (?, ?, ?, ?)
        ''', (title, desc, code, link))
    
    conn.commit()
    conn.close()
    logger.info("Database va test kinolari yaratildi.")

def register_user(user_id: int, username: str, first_name: str):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR IGNORE INTO users (user_id, username, first_name)
        VALUES (?, ?, ?)
    ''', (user_id, username or '', first_name))
    conn.commit()
    conn.close()

def update_user_settings(user_id: int, language: str, quality: str):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE users 
        SET language = ?, quality = ?
        WHERE user_id = ?
    ''', (language, quality, user_id))
    conn.commit()
    conn.close()
    logger.info(f"User {user_id} sozlamalari yangilandi: {language}, {quality}")

def get_user_settings(user_id: int):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT language, quality FROM users WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    if result:
        return {'language': result[0], 'quality': result[1]}
    return {'language': 'uz', 'quality': 'hd'}

def get_movie_by_code(code: str):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT title, file_link FROM movies WHERE secret_code = ?', (code.upper(),))
    result = cursor.fetchone()
    conn.close()
    if result:
        return {'title': result[0], 'file_link': result[1]}
    return None

def find_movies_by_title(query: str):
    conn = sqlite3.connect('bot_database.db')
    cursor = conn.cursor()
    cursor.execute('SELECT title, description FROM movies WHERE title LIKE ? LIMIT 5', (f'%{query}%',))
    results = cursor.fetchall()
    conn.close()
    return [{'title': r[0], 'description': r[1]} for r in results]

# ===============================================
# 5. XIZMAT FUNKSIYALARI
# ===============================================

async def check_subscription(user_id, context: ContextTypes.DEFAULT_TYPE):
    """Foydalanuvchining barcha majburiy kanallarga a'zoligini tekshirish"""
    unsubscribed_channels = []
    
    for channel_username, channel_id in zip(REQUIRED_CHANNELS, CHANNEL_IDS):
        try:
            member: ChatMember = await context.bot.get_chat_member(channel_id, user_id)
            if member.status not in [ChatMember.MEMBER, ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
                unsubscribed_channels.append(channel_username)
        except Exception as e:
            logger.error(f"Kanalga a'zolikni tekshirishda xatolik ({channel_username}, ID: {channel_id}): {e}")
            unsubscribed_channels.append(channel_username) 
            
    return unsubscribed_channels

def get_main_menu_keyboard(lang='uz'):
    """Asosiy menyu tugmalarini yaratish"""
    
    if lang == 'ru':
        search_btn = "🎬 Поиск Кино"
        settings_btn = "⚙️ Настройки"
        stats_btn = "📊 Статистика"
        help_btn = "ℹ️ Помощь"
    else: 
        search_btn = "🎬 Kino Qidirish"
        settings_btn = "⚙️ Sozlamalar"
        stats_btn = "📊 Statistika"
        help_btn = "ℹ️ Yordam"

    keyboard = [
        [InlineKeyboardButton(search_btn, callback_data="search_movie")],
        [InlineKeyboardButton(settings_btn, callback_data="settings_menu")],
        [
            InlineKeyboardButton(stats_btn, callback_data="stats"),
            InlineKeyboardButton(help_btn, callback_data="help")
        ]
    ]
    return InlineKeyboardMarkup(keyboard)

# ===============================================
# 6. BOT KOMANDALARI VA HANDLERLAR
# ===============================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Start komandasi - A'zolikni tekshirish bilan boshlanadi"""
    user = update.effective_user
    register_user(user.id, user.username, user.first_name)
    
    unsubscribed = await check_subscription(user.id, context)
    settings = get_user_settings(user.id)
    lang = settings.get('language', 'uz')

    if unsubscribed:
        # A'zolik sharti bajarilmagan (Force Subscribe)
        channel_buttons = []
        message = ""
        if lang == 'uz':
            message = (
                "⚠️ Botdan to'liq foydalanish uchun quyidagi kanallarga obuna bo'lishingiz shart:\n\n"
                "Iltimos, obuna bo'lib, keyin <b>✅ Obunani tekshirish</b> tugmasini bosing."
            )
            check_button_text = "✅ Obunani tekshirish"
        else:
            message = (
                "⚠️ Для полного использования бота вы должны быть подписаны на следующие каналы:\n\n"
                "Пожалуйста, подпишитесь, затем нажмите кнопку <b>✅ Проверить подписку</b>."
            )
            check_button_text = "✅ Проверить подписку"
        
        for channel_username in unsubscribed:
            channel_link = f"https://t.me/{channel_username.strip('@')}"
            channel_buttons.append([InlineKeyboardButton(f"🔗 {channel_username}", url=channel_link)])
            
        final_keyboard = InlineKeyboardMarkup(channel_buttons + [[InlineKeyboardButton(check_button_text, callback_data="check_sub")]])
        
        await update.message.reply_text(message, reply_markup=final_keyboard, parse_mode='HTML')
        return ConversationHandler.END 

    else:
        # A'zolik sharti bajarilgan
        text = ""
        if lang == 'uz':
            text = f"🎉 Assalomu alaykum, {user.first_name}! Siz asosiy kanallarga muvaffaqiyatli obuna bo'lgansiz.\n\n"
        elif lang == 'ru':
            text = f"🎉 Привет, {user.first_name}! Вы успешно подписались на основные каналы.\n\n"

        text += f"Hozirgi sozlamalaringiz:\n🌐 Til: {settings['language'].upper()}\n📺 Sifat: {settings['quality'].upper()}\n"

        await update.message.reply_text(text, reply_markup=get_main_menu_keyboard(lang), parse_mode='HTML')
        return ConversationHandler.END

async def check_sub_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """A'zolikni qayta tekshirish"""
    query = update.callback_query
    await query.answer("Tekshirilmoqda...")
    user_id = query.from_user.id
    
    unsubscribed = await check_subscription(user_id, context)
    settings = get_user_settings(user_id)
    lang = settings.get('language', 'uz')

    if unsubscribed:
        message = "❌ Obuna to'liq bajarilmadi. Iltimos, barcha kanallarga obuna bo'ling." if lang == 'uz' else "❌ Подписка не выполнена полностью. Пожалуйста, подпишитесь на все каналы."
        await query.edit_message_text(message, reply_markup=query.message.reply_markup)
        
    else:
        text = ""
        if lang == 'uz':
            text = f"✅ Tabriklaymiz, siz barcha kanallarga obuna bo'ldingiz! Botning asosiy menyusiga xush kelibsiz."
        elif lang == 'ru':
            text = f"✅ Поздравляем, вы подписались на все каналы! Добро пожаловать в главное меню бота."
            
        text += f"\n\nHozirgi sozlamalaringiz:\n🌐 Til: {settings['language'].upper()}\n📺 Sifat: {settings['quality'].upper()}"
        
        await query.edit_message_text(text, reply_markup=get_main_menu_keyboard(lang))


async def settings_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Yangi Sozlamalar menyusi (Inline Tugmalar bilan)"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    settings = get_user_settings(user_id)
    lang = settings['language']
    
    # Til tugmalari
    lang_uz = '✅ Til: O\'zbekcha' if lang == 'uz' else 'Til: O\'zbekcha'
    lang_ru = '✅ Язык: Русский' if lang == 'ru' else 'Язык: Русский'

    # Sifat tugmalari
    quality_hd = '✅ Sifat: HD' if settings['quality'] == 'hd' else 'Sifat: HD'
    quality_sd = '✅ Sifat: SD' if settings['quality'] == 'sd' else 'Sifat: SD'

    message = "⚙️ **Sozlamalar paneli**\n\nIltimos, kerakli til va sifatni tanlang:" if lang == 'uz' else "⚙️ **Панель Настроек**\n\nПожалуйста, выберите язык и качество:"

    keyboard = [
        [InlineKeyboardButton(lang_uz, callback_data="set_lang_uz"), 
         InlineKeyboardButton(lang_ru, callback_data="set_lang_ru")],
        [InlineKeyboardButton(quality_hd, callback_data="set_quality_hd"),
         InlineKeyboardButton(quality_sd, callback_data="set_quality_sd")],
        [InlineKeyboardButton("🏠 Bosh Menyu / Главное Меню", callback_data="go_to_main_menu")]
    ]
    
    await query.edit_message_text(message, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')


async def save_settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Til yoki sifatni saqlash"""
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data
    
    current_settings = get_user_settings(user_id)
    new_lang = current_settings['language']
    new_quality = current_settings['quality']
    
    if data.startswith("set_lang_"):
        new_lang = data.split('_')[-1]
        update_user_settings(user_id, new_lang, new_quality)
        message = "✅ Til sozlamasi yangilandi!" if new_lang == 'uz' else "✅ Настройки языка обновлены!"
    
    elif data.startswith("set_quality_"):
        new_quality = data.split('_')[-1]
        update_user_settings(user_id, new_lang, new_quality)
        message = "✅ Sifat sozlamasi yangilandi!" if new_lang == 'uz' else "✅ Настройки качества обновлены!"

    await query.answer(message, show_alert=True)
    
    # Sozlamalar menyusini qayta yuklash
    query.data = "settings_menu"
    await settings_menu(update, context) 


async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inline tugmalarni boshqarish (umumiy handler)"""
    query = update.callback_query
    await query.answer()
    
    if query.data == "search_movie":
        prompt_text = "🎬 Kino yoki serial nomini kiriting:" if get_user_settings(query.from_user.id)['language'] == 'uz' else "🎬 Введите название фильма или сериала:"
        await query.edit_message_text(prompt_text)
        return SEARCH_MOVIE
    
    elif query.data == "check_sub":
        await check_sub_callback(update, context)
        return ConversationHandler.END 
        
    elif query.data == "settings_menu":
        await settings_menu(update, context)
        return ConversationHandler.END # Holatni saqlab qolish shart emas
        
    elif query.data.startswith(("set_lang_", "set_quality_")):
        await save_settings_callback(update, context)
        return ConversationHandler.END
        
    elif query.data == "go_to_main_menu":
        text = "❌ Bosh menyu:" if get_user_settings(query.from_user.id)['language'] == 'uz' else "❌ Главное меню:"
        await query.edit_message_text(text, reply_markup=get_main_menu_keyboard(get_user_settings(query.from_user.id)['language']))
        return ConversationHandler.END 
        
    elif query.data.startswith("select_movie_"):
        # Maxfiy kod so'rashga o'tish
        movie_title = query.data.split("_", 2)[2]
        context.user_data['selected_movie'] = movie_title
        lang = get_user_settings(query.from_user.id)['language']
        
        prompt_text = ""
        if lang == 'uz':
            prompt_text = (
                f"🌟 Siz **{movie_title}** filmini tanladingiz.\n\n"
                "Film faylini olish uchun sizdan **maxsus kod** talab qilinadi. Iltimos, kodni kiriting:"
            )
        else:
            prompt_text = (
                f"🌟 Вы выбрали фильм **{movie_title}**.\n\n"
                "Для получения файла фильма требуется **секретный код**. Пожалуйста, введите код:"
            )
        
        keyboard = [[InlineKeyboardButton("❌ Bekor qilish / Отмена", callback_data="cancel_code")]]
        await query.edit_message_text(prompt_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')
        return ENTER_CODE
    
    elif query.data == "stats" or query.data == "help":
        # 'stats' va 'help' handlerlari oldingidek ishlaydi
        user_id = query.from_user.id
        settings = get_user_settings(user_id)
        lang = settings['language']
        
        if query.data == "stats":
            stats_messages = {
                'uz': f"📊 Sizning statistikangiz:\n\n🌐 Til: {settings['language'].upper()}\n📺 Sifat: {settings['quality'].upper()}\n👤 User ID: {user_id}",
                'ru': f"📊 Ваша статистика:\n\n🌐 Язык: {settings['language'].upper()}\n📺 Качество: {settings['quality'].upper()}\n👤 User ID: {user_id}",
            }
            keyboard = [[InlineKeyboardButton("🏠 Bosh Menyu / Главное Меню", callback_data="go_to_main_menu")]]
            await query.edit_message_text(stats_messages.get(lang, stats_messages['uz']), reply_markup=InlineKeyboardMarkup(keyboard))
            
        elif query.data == "help":
            help_messages = {
                'uz': "ℹ️ <b>Yordam</b>\n\nBot ishlatish uchun: 1️⃣ Obuna bo'ling (agar talab qilinsa). 2️⃣ Kino nomini kiriting. 3️⃣ Maxsus kod orqali faylni oling!",
                'ru': "ℹ️ <b>Помощь</b>\n\nДля использования бота: 1️⃣ Подпишитесь (если требуется). 2️⃣ Введите название фильма. 3️⃣ Получите файл через секретный код!",
            }
            keyboard = [[InlineKeyboardButton("🏠 Bosh Menyu / Главное Меню", callback_data="go_to_main_menu")]]
            await query.edit_message_text(help_messages.get(lang, help_messages['uz']), parse_mode='HTML', reply_markup=InlineKeyboardMarkup(keyboard))
            
    return ConversationHandler.END


# ===============================================
# 7. SUHBAT HANDLERLARI (Conversation Handlers)
# ===============================================

async def search_movie_step(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """1-qadam: Foydalanuvchi kino nomini kiritadi"""
    query = update.message.text
    user_id = update.effective_user.id
    settings = get_user_settings(user_id)
    lang = settings['language']
    
    results = find_movies_by_title(query)
    
    if not results:
        no_results = "❌ Afsuski, bu nomdagi kino topilmadi. Boshqa nom bilan urinib ko'ring." if lang == 'uz' else "❌ К сожалению, фильм по этому названию не найден. Попробуйте другое название."
        await update.message.reply_text(no_results)
        return SEARCH_MOVIE 
    
    keyboard = []
    response_text = "🔍 Topilgan filmlar:\n" if lang == 'uz' else "🔍 Найденные фильмы:\n"
    
    for i, movie in enumerate(results):
        response_text += f"\n**{i+1}. {movie['title']}**\n*{movie['description'][:50]}...*\n"
        keyboard.append([InlineKeyboardButton(f"🎬 {movie['title']}", callback_data=f"select_movie_{movie['title']}")])
        
    keyboard.append([InlineKeyboardButton("🏠 Bosh Menyu / Главное Меню", callback_data="go_to_main_menu")])
    
    await update.message.reply_text(response_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')
    return ConversationHandler.END 

async def enter_code_step(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """2-qadam: Foydalanuvchi maxfiy kodni kiritadi"""
    code = update.message.text.strip().upper()
    user_id = update.effective_user.id
    settings = get_user_settings(user_id)
    lang = settings['language']
    
    movie_data = get_movie_by_code(code)
    
    if movie_data:
        success_text = ""
        if lang == 'uz':
            success_text = f"🎉 **Tabriklaymiz!** Kod to'g'ri. Mana sizning **{movie_data['title']}** filmining linki (sifat: {settings['quality'].upper()}):\n\n"
        else:
            success_text = f"🎉 **Поздравляем!** Код верный. Вот ссылка на фильм **{movie_data['title']}** (качество: {settings['quality'].upper()}):\n\n"
            
        success_text += f"🔗 {movie_data['file_link']}"
        
        await update.message.reply_text(success_text, parse_mode='Markdown')
        
        text = "🏠 Bosh menyu:" if lang == 'uz' else "🏠 Главное меню:"
        await update.message.reply_text(text, reply_markup=get_main_menu_keyboard(lang))
        return ConversationHandler.END
        
    else:
        error_text = "❌ Noto'g'ri kod! Qaytadan urinib ko'ring yoki /start orqali bosh menyuga qayting." if lang == 'uz' else "❌ Неверный код! Попробуйте снова или вернитесь в главное меню через /start."
        await update.message.reply_text(error_text)
        return ENTER_CODE 

async def fallback_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Suhbatni bekor qilish"""
    user_id = update.effective_user.id
    settings = get_user_settings(user_id)
    lang = settings['language']

    text = "❌ Bekor qilindi. Bosh menyu:" if lang == 'uz' else "❌ Отменено. Главное меню:"
    
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(text, reply_markup=get_main_menu_keyboard(lang))
    else:
        await update.message.reply_text(text, reply_markup=get_main_menu_keyboard(lang))

    return ConversationHandler.END

# ===============================================
# 8. ASOSIY FUNKSIYA
# ===============================================

def main():
    """Botni ishga tushirish"""
    init_db()
    application = Application.builder().token(BOT_TOKEN).build()
    
    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(callback_handler, pattern="^search_movie$")],
        states={
            SEARCH_MOVIE: [MessageHandler(filters.TEXT & ~filters.COMMAND, search_movie_step)],
            ENTER_CODE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, enter_code_step),
                CallbackQueryHandler(fallback_cancel, pattern="^cancel_code$") 
            ]
        },
        fallbacks=[
            CommandHandler("start", start),
            CallbackQueryHandler(fallback_cancel, pattern="^go_to_main_menu$")
        ]
    )
    
    # Handlerlarni qo'shish
    application.add_handler(CommandHandler("start", start))
    application.add_handler(conv_handler)
    # Sozlama tugmalarini boshqarish uchun yangi handler
    application.add_handler(CallbackQueryHandler(callback_handler, pattern="^(set_lang_|set_quality_|settings_menu|go_to_main_menu|stats|help|check_sub|select_movie_)"))

    logger.info("Bot ishga tushdi!")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()