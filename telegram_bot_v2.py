"""
Telegram-бот для СПО "Рашен Стайл" v2.0
Механика с кодовыми словами
"""

import os
import django
import logging
from dotenv import load_dotenv

load_dotenv()

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'rso_project.settings')
django.setup()

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters, ConversationHandler
)
from core.models import User, Event, Participation, Achievement, SocialPost
from django.utils import timezone
from datetime import timedelta
from asgiref.sync import sync_to_async


logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

WAITING_CODE = 1
WAITING_EVENT_DETAILS = 2
WAITING_POST_URL = 3
WAITING_POST_PLATFORM = 4
WAITING_POST_CONFIRMATION = 5

@sync_to_async
def get_user_by_telegram(telegram_id):
    """Получить пользователя по Telegram ID"""
    try:
        return User.objects.get(telegram_id=telegram_id)
    except User.DoesNotExist:
        return None


@sync_to_async
def format_profile(user):
    """Форматировать профиль пользователя"""
    achievements = list(user.user_achievements.all()[:5])
    achievements_text = "\n".join([f"🏆 {ua.achievement.title}" for ua in achievements])

    if not achievements_text:
        achievements_text = "Пока нет достижений"

    profile_text = f"""
👤 <b>{user.get_full_name()}</b>
📊 Статус: {user.get_role_display()}

⭐ Уровень: <b>{user.level}</b>
💰 Баллы: <b>{user.points}</b>

🏆 <b>Достижения:</b>
{achievements_text}

📈 Мероприятий посещено: {user.participations.count()}
"""
    return profile_text


@sync_to_async
def format_rating(limit=10):
    """Форматировать таблицу лидеров"""
    top_users = list(User.objects.exclude(
        is_superuser=True
    ).order_by('-points')[:limit])

    rating_text = "🏆 <b>ТОП-10 УЧАСТНИКОВ РСО</b>\n\n"

    medals = ['🥇', '🥈', '🥉']
    for i, user in enumerate(top_users, 1):
        medal = medals[i-1] if i <= 3 else f"{i}."
        rating_text += f"{medal} {user.get_full_name()} — {user.points} баллов (ур. {user.level})\n"

    return rating_text


@sync_to_async
def format_active_events():
    """Список активных мероприятий с кнопками"""
    recent_time = timezone.now() - timedelta(hours=12)

    events = list(Event.objects.filter(
        is_active=True,
        date__gte=recent_time
    ).order_by('date')[:10])

    if not events:
        return "📅 Сейчас нет активных мероприятий", None

    text = "📅 <b>Активные мероприятия:</b>\n\nВыбери своё мероприятие, чтобы ввести кодовое слово:\n"

    keyboard = []
    now = timezone.now()
    for event in events:
        if event.date > now:
            emoji = "🔜"
        else:
            emoji = "▶️"

        button_text = f"{emoji} {event.title}"
        keyboard.append([InlineKeyboardButton(button_text, callback_data=f"event_{event.id}")])

    return text, InlineKeyboardMarkup(keyboard)


def is_staff(user):
    """Проверка, является ли пользователь штабом"""
    return user.role in ['commander', 'commissar', 'methodist']


@sync_to_async
def get_event_by_id(event_id):
    """Получить мероприятие по ID"""
    try:
        return Event.objects.get(id=event_id, is_active=True)
    except Event.DoesNotExist:
        return None


@sync_to_async
def check_participation_exists(user, event):
    """Проверить, есть ли уже участие"""
    return Participation.objects.filter(user=user, event=event).exists()


@sync_to_async
def create_participation(user, event):
    """Создать участие"""
    return Participation.objects.create(
        user=user,
        event=event,
        points_awarded=event.points
    )


@sync_to_async
def check_and_award_achievements(user):
    """Проверить и выдать достижения"""
    new_achievements = []
    all_achievements = Achievement.objects.all()
    for achievement in all_achievements:
        if not user.user_achievements.filter(achievement=achievement).exists():
            if achievement.check_condition(user):
                from core.models import UserAchievement
                UserAchievement.objects.create(user=user, achievement=achievement)
                new_achievements.append(achievement.title)
    return new_achievements


@sync_to_async
def create_user(username, first_name, last_name, telegram_id, role='candidate'):
    """Создать нового пользователя"""
    return User.objects.create(
        username=username,
        first_name=first_name,
        last_name=last_name,
        telegram_id=telegram_id,
        role=role
    )


@sync_to_async
def create_event_db(title, event_type, date, points, code_word, created_by):
    """Создать мероприятие"""
    return Event.objects.create(
        title=title,
        event_type=event_type,
        date=date,
        points=points,
        code_word=code_word,
        created_by=created_by,
        is_active=True
    )


@sync_to_async
def get_stats():
    """Получить статистику"""
    total_users = User.objects.exclude(is_superuser=True).count()
    total_events = Event.objects.filter(is_active=True).count()
    total_participations = Participation.objects.count()

    recent_time = timezone.now() - timedelta(hours=24)
    recent_events_qs = Event.objects.filter(
        date__gte=recent_time,
        is_active=True
    )[:5]

    recent_events = []
    for event in recent_events_qs:
        recent_events.append({
            'title': event.title,
            'participants_count': event.participants.count()
        })

    return {
        'total_users': total_users,
        'total_events': total_events,
        'total_participations': total_participations,
        'recent_events': recent_events
    }


@sync_to_async
def refresh_user(user):
    """Обновить данные пользователя из БД"""
    user.refresh_from_db()
    return user


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /start"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if user:
        await update.message.reply_text(
            f"С возвращением, {user.get_full_name()}! 🎉\n\n"
            f"Используй /help для списка команд.",
            parse_mode='HTML'
        )
    else:
        keyboard = [
            [InlineKeyboardButton("✅ Зарегистрироваться", callback_data='register')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await update.message.reply_text(
            "👋 Добро пожаловать в СПО <b>\"Рашен Стайл\"</b>!\n\n"
            "🎮 <b>Как это работает:</b>\n"
            "1. Приходишь на мероприятие\n"
            "2. Выбираешь его в боте\n"
            "3. Вводишь кодовое слово, которое назовёт комиссар\n"
            "4. Получаешь баллы! 🎉\n\n"
            "💰 Копи баллы, повышай уровень, получай достижения!\n\n"
            "Для начала зарегистрируйся 👇",
            reply_markup=reply_markup,
            parse_mode='HTML'
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /help"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)
    
    help_text = """
🤖 <b>Команды бота:</b>

<b>Для всех:</b>
/start - Начало работы
/checkin - Отметиться на мероприятии 📍
/share_post - Поделиться постом о мероприятии 📱
/profile - Мой профиль
/rating - Таблица лидеров
/help - Эта справка

<b>💡 Как отметиться:</b>
1. Нажми /checkin
2. Выбери своё мероприятие
3. Введи кодовое слово от комиссара
4. Получи баллы! 🎉

<b>📱 Как получить баллы за пост:</b>
1. Опубликуй пост о мероприятии в соцсетях
2. Нажми /share_post
3. Отправь ссылку на пост
4. Дождись проверки штаба
5. Получи баллы! 🎉
"""

    if user and is_staff(user):
        help_text += """
<b>Для штаба:</b>
/create_event - Создать мероприятие
/moderate - Проверить посты на модерации
/stats - Статистика
"""
    
    await update.message.reply_text(help_text, parse_mode='HTML')


async def profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /profile"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user:
        await update.message.reply_text(
            "❌ Ты не зарегистрирован! Используй /start"
        )
        return

    profile_text = await format_profile(user)
    await update.message.reply_text(profile_text, parse_mode='HTML')


async def rating(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /rating"""
    rating_text = await format_rating()
    await update.message.reply_text(rating_text, parse_mode='HTML')


async def checkin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /checkin - выбор мероприятия"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user:
        await update.message.reply_text(
            "❌ Сначала зарегистрируйся через /start"
        )
        return

    text, keyboard = await format_active_events()
    
    if keyboard:
        await update.message.reply_text(text, reply_markup=keyboard, parse_mode='HTML')
    else:
        await update.message.reply_text(text, parse_mode='HTML')


async def event_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка выбора мероприятия"""
    query = update.callback_query
    await query.answer()

    telegram_id = query.from_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user:
        await query.edit_message_text("❌ Ошибка: пользователь не найден")
        return

    event_id = int(query.data.split('_')[1])

    event = await get_event_by_id(event_id)
    if not event:
        await query.edit_message_text("❌ Мероприятие не найдено или завершено")
        return

    if await check_participation_exists(user, event):
        await query.edit_message_text(
            f"⚠️ Ты уже отмечен на <b>\"{event.title}\"</b>!",
            parse_mode='HTML'
        )
        return

    context.user_data['selected_event_id'] = event_id

    await query.edit_message_text(
        f"📌 <b>{event.title}</b>\n"
        f"📆 {event.date.strftime('%d.%m.%Y %H:%M')}\n"
        f"💰 Баллов: {event.points}\n\n"
        f"🔑 Введи кодовое слово, которое объявит комиссар:",
        parse_mode='HTML'
    )

    return WAITING_CODE


async def code_entered(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка введённого кодового слова"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user:
        await update.message.reply_text("❌ Ошибка: пользователь не найден")
        return ConversationHandler.END

    entered_code = update.message.text.strip().lower()
    event_id = context.user_data.get('selected_event_id')

    if not event_id:
        await update.message.reply_text("❌ Ошибка: мероприятие не выбрано. Используй /checkin")
        return ConversationHandler.END

    event = await get_event_by_id(event_id)
    if not event:
        await update.message.reply_text("❌ Мероприятие не найдено")
        return ConversationHandler.END

    if not event.code_word or event.code_word.lower() != entered_code:
        await update.message.reply_text(
            "❌ <b>Неверное кодовое слово!</b>\n\n"
            "Попробуй ещё раз: /checkin",
            parse_mode='HTML'
        )
        return ConversationHandler.END

    if await check_participation_exists(user, event):
        await update.message.reply_text(
            f"⚠️ Ты уже отмечен на этом мероприятии!",
            parse_mode='HTML'
        )
        return ConversationHandler.END

    await create_participation(user, event)

    new_achievements = await check_and_award_achievements(user)

    user = await refresh_user(user)

    response = f"""
✅ <b>Отлично! Ты отмечен!</b>

📌 Мероприятие: <b>{event.title}</b>
💰 Получено баллов: <b>+{event.points}</b>

⭐ Твой уровень: <b>{user.level}</b>
💰 Всего баллов: <b>{user.points}</b>
"""

    if new_achievements:
        response += f"\n🎉 <b>Новые достижения:</b>\n"
        for ach in new_achievements:
            response += f"🏆 {ach}\n"

    await update.message.reply_text(response, parse_mode='HTML')

    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена операции"""
    await update.message.reply_text("❌ Отменено. Используй /checkin чтобы начать заново.")
    return ConversationHandler.END

async def create_event(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Создание мероприятия (для штаба)"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user or not is_staff(user):
        await update.message.reply_text(
            "❌ Эта команда доступна только ком. составу (командир/комиссар/методист)"
        )
        return ConversationHandler.END
    
    await update.message.reply_text(
        "📝 <b>Создание мероприятия</b>\n\n"
        "Отправь данные в формате:\n"
        "<code>Название | Тип | Баллы | Кодовое слово</code>\n\n"
        "<b>Типы:</b> evening, training, meeting, camp, other\n\n"
        "<b>Пример:</b>\n"
        "<code>Вечёрка Знакомство | evening | 10 | привет2024</code>\n\n"
        "Или /cancel для отмены",
        parse_mode='HTML'
    )
    
    return WAITING_EVENT_DETAILS


async def event_details_received(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка данных нового мероприятия"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user or not is_staff(user):
        await update.message.reply_text("❌ Нет прав")
        return ConversationHandler.END

    try:
        parts = [p.strip() for p in update.message.text.split('|')]

        if len(parts) != 4:
            await update.message.reply_text(
                "❌ Неверный формат! Нужно 4 части через |"
            )
            return WAITING_EVENT_DETAILS

        title, event_type, points_str, code_word = parts
        points = int(points_str)

        valid_types = ['evening', 'training', 'meeting', 'camp', 'other']
        if event_type not in valid_types:
            await update.message.reply_text(
                f"❌ Неверный тип! Доступны: {', '.join(valid_types)}"
            )
            return WAITING_EVENT_DETAILS

        event = await create_event_db(
            title=title,
            event_type=event_type,
            date=timezone.now(),
            points=points,
            code_word=code_word,
            created_by=user
        )

        await update.message.reply_text(
            f"✅ <b>Мероприятие создано!</b>\n\n"
            f"📌 {event.title}\n"
            f"🏷️ {event.get_event_type_display()}\n"
            f"💰 {event.points} баллов\n"
            f"🔑 Кодовое слово: <code>{event.code_word}</code>\n\n"
            f"Объяви кодовое слово на мероприятии!",
            parse_mode='HTML'
        )

    except ValueError:
        await update.message.reply_text(
            "❌ Ошибка в формате! Баллы должны быть числом."
        )
        return WAITING_EVENT_DETAILS
    except Exception as e:
        logger.error(f"Ошибка создания мероприятия: {e}")
        await update.message.reply_text(
            "❌ Произошла ошибка. Попробуй ещё раз."
        )
    
    return ConversationHandler.END


async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Статистика (для штаба)"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user or not is_staff(user):
        await update.message.reply_text(
            "❌ Эта команда доступна только штабу"
        )
        return

    stats_data = await get_stats()

    stats_text = f"""
📊 <b>Статистика отряда:</b>

👥 Всего бойцов: {stats_data['total_users']}
📅 Активных мероприятий: {stats_data['total_events']}
✅ Всего отметок: {stats_data['total_participations']}

<b>За последние 24 часа:</b>
📌 Мероприятий: {len(stats_data['recent_events'])}
"""

    if stats_data['recent_events']:
        stats_text += "\n<b>Последние мероприятия:</b>\n"
        for event_data in stats_data['recent_events']:
            stats_text += f"• {event_data['title']} — {event_data['participants_count']} чел.\n"

    await update.message.reply_text(stats_text, parse_mode='HTML')


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка кнопок (регистрация и выбор мероприятий)"""
    query = update.callback_query
    await query.answer()

    if query.data == 'register':
        telegram_user = query.from_user
        telegram_id = telegram_user.id

        if await get_user_by_telegram(telegram_id):
            await query.edit_message_text(
                "✅ Ты уже зарегистрирован! Используй /help"
            )
            return

        username = telegram_user.username or f"user_{telegram_id}"
        first_name = telegram_user.first_name or "Боец"
        last_name = telegram_user.last_name or ""

        user = await create_user(
            username=username,
            first_name=first_name,
            last_name=last_name,
            telegram_id=telegram_id,
            role='candidate'
        )

        await query.edit_message_text(
            f"✅ <b>Регистрация успешна!</b>\n\n"
            f"Добро пожаловать, {user.get_full_name()}!\n"
            f"Статус: {user.get_role_display()}\n\n"
            f"📍 Используй /checkin чтобы отметиться на мероприятии\n"
            f"💡 Используй /help для списка команд",
            parse_mode='HTML'
        )

    elif query.data.startswith('event_'):
        await event_selected(update, context)


@sync_to_async
def create_social_post(user, post_url, platform):
    """Создать пост на модерации"""
    return SocialPost.objects.create(
        user=user,
        post_url=post_url,
        platform=platform,
        status='pending'
    )

@sync_to_async
def get_pending_posts():
    """Получить посты на модерации"""
    return list(SocialPost.objects.filter(status='pending').select_related('user').order_by('-submitted_at')[:10])

@sync_to_async
def get_post_by_id(post_id):
    """Получить пост по ID"""
    try:
        return SocialPost.objects.select_related('user').get(id=post_id)
    except SocialPost.DoesNotExist:
        return None

@sync_to_async
def approve_post(post, moderator):
    """Одобрить пост"""
    return post.approve(moderator)

@sync_to_async
def reject_post(post, moderator, reason=''):
    """Отклонить пост"""
    return post.reject(moderator, reason)


async def share_post_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало отправки поста - выбор платформы"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user:
        await update.message.reply_text(
            "❌ Ты не зарегистрирован! Используй /start"
        )
        return ConversationHandler.END

    keyboard = [
        [InlineKeyboardButton("ВКонтакте", callback_data='platform_vk')],
        [InlineKeyboardButton("Telegram", callback_data='platform_telegram')],
        [InlineKeyboardButton("Другое", callback_data='platform_other')],
        [InlineKeyboardButton("❌ Отмена", callback_data='cancel_share')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "📱 <b>Поделись постом о мероприятии!</b>\n\n"
        "Выбери платформу, на которой ты опубликовал пост:",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    return WAITING_POST_PLATFORM


async def share_post_platform(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка выбора платформы"""
    query = update.callback_query
    await query.answer()

    if query.data == 'cancel_share':
        await query.edit_message_text("❌ Отменено")
        return ConversationHandler.END

    platform = query.data.split('_')[1]
    context.user_data['platform'] = platform

    platform_names = {
        'vk': 'ВКонтакте',
        'telegram': 'Telegram',
        'other': 'другой платформе'
    }

    await query.edit_message_text(
        f"📱 Платформа: <b>{platform_names[platform]}</b>\n\n"
        f"Теперь отправь ссылку на свой пост:",
        parse_mode='HTML'
    )

    return WAITING_POST_URL


async def share_post_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Получение ссылки на пост"""
    post_url = update.message.text.strip()

    if not post_url.startswith('http'):
        await update.message.reply_text(
            "❌ Это не похоже на ссылку. Пожалуйста, отправь полную ссылку на пост, начинающуюся с http или https"
        )
        return WAITING_POST_URL

    context.user_data['post_url'] = post_url

    keyboard = [
        [InlineKeyboardButton("✅ Да, отправить", callback_data='confirm_share_yes')],
        [InlineKeyboardButton("❌ Отмена", callback_data='confirm_share_no')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "🔗 <b>Проверь данные перед отправкой:</b>\n\n"
        f"Платформа: {context.user_data['platform']}\n"
        f"Ссылка: {post_url}\n\n"
        f"Пост будет отправлен на модерацию. После проверки штабом тебе начислятся баллы!\n\n"
        f"<b>Ты уверен?</b>",
        reply_markup=reply_markup,
        parse_mode='HTML'
    )

    return WAITING_POST_CONFIRMATION


async def share_post_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Подтверждение отправки поста"""
    query = update.callback_query
    await query.answer()

    if query.data == 'confirm_share_no':
        await query.edit_message_text("❌ Отменено")
        return ConversationHandler.END

    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    post_url = context.user_data['post_url']
    platform = context.user_data['platform']

    await create_social_post(user, post_url, platform)

    await query.edit_message_text(
        "✅ <b>Пост отправлен на модерацию!</b>\n\n"
        "Штаб проверит твой пост и начислит баллы.\n"
        "Мы пришлем уведомление, когда пост будет проверен!",
        parse_mode='HTML'
    )

    return ConversationHandler.END


async def moderate_posts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Просмотр постов на модерации (для штаба)"""
    telegram_id = update.effective_user.id
    user = await get_user_by_telegram(telegram_id)

    if not user or not is_staff(user):
        await update.message.reply_text(
            "❌ Эта команда доступна только штабу"
        )
        return

    pending_posts = await get_pending_posts()

    if not pending_posts:
        await update.message.reply_text(
            "📭 Постов на модерации нет"
        )
        return

    for post in pending_posts:
        keyboard = [
            [
                InlineKeyboardButton("✅ Одобрить", callback_data=f'approve_post_{post.id}'),
                InlineKeyboardButton("❌ Отклонить", callback_data=f'reject_post_{post.id}')
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)

        await update.message.reply_text(
            f"📱 <b>Новый пост на модерации</b>\n\n"
            f"От: {post.user.get_full_name()}\n"
            f"Платформа: {post.get_platform_display()}\n"
            f"Ссылка: {post.post_url}\n"
            f"Баллов за одобрение: {post.points_awarded}\n\n"
            f"<a href='{post.post_url}'>🔗 Открыть пост</a>",
            reply_markup=reply_markup,
            parse_mode='HTML'
        )


async def moderate_post_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка одобрения/отклонения поста"""
    query = update.callback_query
    await query.answer()

    telegram_id = update.effective_user.id
    moderator = await get_user_by_telegram(telegram_id)

    if not moderator or not is_staff(moderator):
        await query.edit_message_text("❌ Недостаточно прав")
        return

    action, _, post_id = query.data.partition('_post_')
    post_id = int(post_id)

    post = await get_post_by_id(post_id)
    if not post:
        await query.edit_message_text("❌ Пост не найден")
        return

    if action == 'approve':
        success = await approve_post(post, moderator)
        if success:
            await query.edit_message_text(
                f"✅ <b>Пост одобрен!</b>\n\n"
                f"Пользователю {post.user.get_full_name()} начислено {post.points_awarded} баллов",
                parse_mode='HTML'
            )

            try:
                await context.bot.send_message(
                    chat_id=post.user.telegram_id,
                    text=f"🎉 <b>Твой пост одобрен!</b>\n\n"
                         f"Тебе начислено <b>+{post.points_awarded} баллов</b>!\n\n"
                         f"Продолжай делиться впечатлениями о мероприятиях!",
                    parse_mode='HTML'
                )
            except Exception as e:
                logger.error(f"Не удалось отправить уведомление пользователю: {e}")

    elif action == 'reject':
        success = await reject_post(post, moderator, reason='Не соответствует требованиям')
        if success:
            await query.edit_message_text(
                f"❌ <b>Пост отклонен</b>\n\n"
                f"Пользователь: {post.user.get_full_name()}",
                parse_mode='HTML'
            )

            try:
                await context.bot.send_message(
                    chat_id=post.user.telegram_id,
                    text=f"❌ <b>Твой пост отклонен</b>\n\n"
                         f"Причина: не соответствует требованиям.\n\n"
                         f"Попробуй опубликовать другой пост!",
                    parse_mode='HTML'
                )
            except Exception as e:
                logger.error(f"Не удалось отправить уведомление пользователю: {e}")


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена диалога"""
    await update.message.reply_text("❌ Отменено")
    return ConversationHandler.END


async def post_init(application: Application):
    """Устанавливаем команды бота после инициализации"""
    from telegram import BotCommand

    commands = [
        BotCommand("start", "Начать работу с ботом"),
        BotCommand("checkin", "Отметиться на мероприятии"),
        BotCommand("share_post", "Поделиться постом о мероприятии"),
        BotCommand("moderate", "Проверить посты (штаб)"),
        BotCommand("stats", "Статистика отряда (штаб)"),
        BotCommand("profile", "Мой профиль"),
        BotCommand("rating", "Таблица лидеров"),
        BotCommand("help", "Справка по командам"),
    ]

    await application.bot.set_my_commands(commands)
    logger.info("✅ Команды бота зарегистрированы")


def main():
    """Запуск бота"""
    TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
    if not TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN не найден в переменных окружения! Создай файл .env")

    application = Application.builder().token(TOKEN).post_init(post_init).build()

    checkin_handler = ConversationHandler(
        entry_points=[
            CommandHandler('checkin', checkin),
            CallbackQueryHandler(event_selected, pattern='^event_')
        ],
        states={
            WAITING_CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, code_entered)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    create_event_handler = ConversationHandler(
        entry_points=[CommandHandler('create_event', create_event)],
        states={
            WAITING_EVENT_DETAILS: [MessageHandler(filters.TEXT & ~filters.COMMAND, event_details_received)],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    share_post_handler = ConversationHandler(
        entry_points=[CommandHandler('share_post', share_post_start)],
        states={
            WAITING_POST_PLATFORM: [CallbackQueryHandler(share_post_platform, pattern='^platform_|^cancel_share$')],
            WAITING_POST_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, share_post_url)],
            WAITING_POST_CONFIRMATION: [CallbackQueryHandler(share_post_confirm, pattern='^confirm_share_')],
        },
        fallbacks=[CommandHandler('cancel', cancel)],
    )

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("profile", profile))
    application.add_handler(CommandHandler("rating", rating))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CommandHandler("moderate", moderate_posts))
    application.add_handler(checkin_handler)
    application.add_handler(create_event_handler)
    application.add_handler(share_post_handler)
    application.add_handler(CallbackQueryHandler(moderate_post_callback, pattern='^approve_post_|^reject_post_'))
    application.add_handler(CallbackQueryHandler(button_callback, pattern='^register$'))
    
    logger.info("🤖 Бот запущен с механикой кодовых слов!")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()
