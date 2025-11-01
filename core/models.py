from django.db import models
from django.contrib.auth.models import AbstractUser
from django.utils import timezone
import qrcode
from io import BytesIO
from django.core.files import File
import uuid
import requests
import logging


class User(AbstractUser):
    """Расширенная модель пользователя для бойцов РСО"""
    
    ROLE_CHOICES = [
        ('candidate', 'Кандидат'),
        ('member', 'Боец'),
        ('veteran', 'Ветеран'),
        ('methodist', 'Методист'),
        ('commissar', 'Комиссар'),
        ('commander', 'Командир'),
    ]
    
    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default='candidate',
        verbose_name='Роль'
    )
    points = models.IntegerField(
        default=0,
        verbose_name='Баллы'
    )
    level = models.IntegerField(
        default=1,
        verbose_name='Уровень'
    )
    avatar = models.ImageField(
        upload_to='avatars/',
        blank=True,
        null=True,
        verbose_name='Аватар'
    )
    join_date = models.DateField(
        default=timezone.now,
        verbose_name='Дата вступления'
    )
    bio = models.TextField(
        blank=True,
        verbose_name='О себе'
    )
    telegram_id = models.BigIntegerField(
        unique=True,
        null=True,
        blank=True,
        verbose_name='Telegram ID'
    )
    
    class Meta:
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'
    
    def __str__(self):
        return f"{self.get_full_name()} ({self.get_role_display()})"
    
    def add_points(self, points):
        """Добавить баллы и пересчитать уровень"""
        self.points += points
        # Простая формула уровня: каждые 100 баллов = 1 уровень
        self.level = (self.points // 100) + 1
        self.save()
        
        # Проверяем достижения
        self.check_achievements()
    
    def check_achievements(self):
        """Проверка и выдача достижений"""
        achievements = Achievement.objects.all()
        for achievement in achievements:
            # Если ачивка еще не получена
            if not self.user_achievements.filter(achievement=achievement).exists():
                # Проверяем условия
                if achievement.check_condition(self):
                    UserAchievement.objects.create(
                        user=self,
                        achievement=achievement
                    )


class Event(models.Model):
    """Мероприятие"""
    
    EVENT_TYPES = [
        ('evening', 'Вечёрка'),
        ('training', 'Обучение'),
        ('meeting', 'Встреча'),
        ('camp', 'Выезд в лагерь'),
        ('other', 'Другое'),
    ]
    
    title = models.CharField(
        max_length=200,
        verbose_name='Название'
    )
    description = models.TextField(
        blank=True,
        verbose_name='Описание'
    )
    event_type = models.CharField(
        max_length=20,
        choices=EVENT_TYPES,
        default='evening',
        verbose_name='Тип мероприятия'
    )
    date = models.DateTimeField(
        verbose_name='Дата и время'
    )
    points = models.IntegerField(
        default=10,
        verbose_name='Баллы за участие'
    )
    qr_code = models.ImageField(
        upload_to='qr_codes/',
        blank=True,
        verbose_name='QR-код'
    )
    qr_token = models.UUIDField(
        default=uuid.uuid4,
        editable=False,
        unique=True,
        verbose_name='Токен для QR'
    )
    created_by = models.ForeignKey(
        'User',
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_events',
        verbose_name='Создал'
    )
    is_active = models.BooleanField(
        default=True,
        verbose_name='Активно'
    )
    code_word = models.CharField(
        max_length=50,
        blank=True,
        verbose_name='Кодовое слово',
        help_text='Кодовое слово для получения баллов на мероприятии'
    )
    
    class Meta:
        verbose_name = 'Мероприятие'
        verbose_name_plural = 'Мероприятия'
        ordering = ['-date']
    
    def __str__(self):
        return f"{self.title} ({self.date.strftime('%d.%m.%Y')})"
    
    def save(self, *args, **kwargs):
        """Генерация QR-кода при сохранении"""
        # Сначала сохраняем, чтобы получить ID
        super().save(*args, **kwargs)
        
        # Если QR-код еще не создан
        if not self.qr_code:
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=10,
                border=4,
            )
            # В QR-коде храним токен мероприятия
            qr.add_data(str(self.qr_token))
            qr.make(fit=True)
            
            img = qr.make_image(fill_color="black", back_color="white")
            
            # Сохраняем в BytesIO
            buffer = BytesIO()
            img.save(buffer, format='PNG')
            buffer.seek(0)
            
            # Сохраняем файл
            filename = f'qr_{self.id}.png'
            self.qr_code.save(filename, File(buffer), save=False)
            super().save(update_fields=['qr_code'])


class Participation(models.Model):
    """Участие бойца в мероприятии"""
    
    user = models.ForeignKey(
        'User',
        on_delete=models.CASCADE,
        related_name='participations',
        verbose_name='Боец'
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name='participants',
        verbose_name='Мероприятие'
    )
    checked_in_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Время отметки'
    )
    points_awarded = models.IntegerField(
        verbose_name='Начислено баллов'
    )
    
    class Meta:
        verbose_name = 'Участие'
        verbose_name_plural = 'Участия'
        unique_together = ['user', 'event']  # Один боец не может отметиться дважды
    
    def __str__(self):
        return f"{self.user.get_full_name()} на {self.event.title}"
    
    def save(self, *args, **kwargs):
        """При сохранении начисляем баллы"""
        if not self.pk:  # Только при создании
            self.points_awarded = self.event.points
            super().save(*args, **kwargs)
            # Начисляем баллы пользователю
            self.user.add_points(self.points_awarded)
        else:
            super().save(*args, **kwargs)


class Achievement(models.Model):
    """Достижение (ачивка)"""
    
    CONDITION_TYPES = [
        ('events_count', 'Количество мероприятий'),
        ('points', 'Количество баллов'),
        ('camps', 'Количество выездов'),
        ('manual', 'Ручная выдача'),
    ]
    
    title = models.CharField(
        max_length=200,
        verbose_name='Название'
    )
    description = models.TextField(
        verbose_name='Описание'
    )
    icon = models.ImageField(
        upload_to='achievements/',
        blank=True,
        verbose_name='Иконка'
    )
    condition_type = models.CharField(
        max_length=20,
        choices=CONDITION_TYPES,
        verbose_name='Тип условия'
    )
    condition_value = models.IntegerField(
        default=0,
        verbose_name='Значение условия'
    )
    points_reward = models.IntegerField(
        default=0,
        verbose_name='Бонусные баллы'
    )
    
    class Meta:
        verbose_name = 'Достижение'
        verbose_name_plural = 'Достижения'
    
    def __str__(self):
        return self.title
    
    def check_condition(self, user):
        """Проверка выполнения условия для пользователя"""
        if self.condition_type == 'events_count':
            count = user.participations.count()
            return count >= self.condition_value
        elif self.condition_type == 'points':
            return user.points >= self.condition_value
        elif self.condition_type == 'camps':
            camps = user.participations.filter(event__event_type='camp').count()
            return camps >= self.condition_value
        elif self.condition_type == 'manual':
            return False  # Ручная выдача
        return False


class UserAchievement(models.Model):
    """Полученные пользователем достижения"""
    
    user = models.ForeignKey(
        'User',
        on_delete=models.CASCADE,
        related_name='user_achievements',
        verbose_name='Пользователь'
    )
    achievement = models.ForeignKey(
        Achievement,
        on_delete=models.CASCADE,
        related_name='achieved_by',
        verbose_name='Достижение'
    )
    earned_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Получено'
    )
    
    class Meta:
        verbose_name = 'Полученное достижение'
        verbose_name_plural = 'Полученные достижения'
        unique_together = ['user', 'achievement']
    
    def __str__(self):
        return f"{self.user.get_full_name()} - {self.achievement.title}"
    
    def save(self, *args, **kwargs):
        """При получении ачивки начисляем бонусные баллы"""
        is_new = not self.pk
        super().save(*args, **kwargs)
        if is_new and self.achievement.points_reward > 0:
            self.user.add_points(self.achievement.points_reward)


class SocialPost(models.Model):
    """Посты в соцсетях о мероприятиях (на модерации)"""

    STATUS_CHOICES = [
        ('pending', 'На модерации'),
        ('approved', 'Одобрено'),
        ('rejected', 'Отклонено'),
    ]

    PLATFORM_CHOICES = [
        ('vk', 'ВКонтакте'),
        ('telegram', 'Telegram'),
        ('other', 'Другое'),
    ]

    user = models.ForeignKey(
        'User',
        on_delete=models.CASCADE,
        related_name='social_posts',
        verbose_name='Пользователь'
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.CASCADE,
        related_name='social_posts',
        verbose_name='Мероприятие',
        null=True,
        blank=True
    )
    platform = models.CharField(
        max_length=20,
        choices=PLATFORM_CHOICES,
        default='vk',
        verbose_name='Платформа'
    )
    post_url = models.URLField(
        verbose_name='Ссылка на пост',
        max_length=500
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pending',
        verbose_name='Статус'
    )
    points_awarded = models.IntegerField(
        default=3,
        verbose_name='Баллов за пост',
        help_text='Количество баллов за одобренный пост'
    )
    submitted_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='Отправлено'
    )
    moderated_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='Модерировано'
    )
    moderated_by = models.ForeignKey(
        'User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='moderated_posts',
        verbose_name='Модератор'
    )
    rejection_reason = models.TextField(
        blank=True,
        verbose_name='Причина отклонения'
    )
    _points_awarded_flag = models.BooleanField(
        default=False,
        verbose_name='Баллы начислены',
        help_text='Флаг, что баллы уже были начислены'
    )

    class Meta:
        verbose_name = 'Пост в соцсети'
        verbose_name_plural = 'Посты в соцсетях'
        ordering = ['-submitted_at']

    def __str__(self):
        return f"{self.user.get_full_name()} - {self.get_platform_display()} ({self.get_status_display()})"

    def send_telegram_notification(self, status):
        """Отправить уведомление пользователю через Telegram"""
        if not self.user.telegram_id:
            return False

        from django.conf import settings
        token = settings.TELEGRAM_BOT_TOKEN
        url = f"https://api.telegram.org/bot{token}/sendMessage"

        if status == 'approved':
            text = (
                f"🎉 <b>Твой пост одобрен!</b>\n\n"
                f"Тебе начислено <b>+{self.points_awarded} баллов</b>!\n\n"
                f"Продолжай делиться впечатлениями о мероприятиях!"
            )
        elif status == 'rejected':
            text = (
                f"❌ <b>Твой пост отклонен</b>\n\n"
                f"Причина: {self.rejection_reason or 'не соответствует требованиям'}.\n\n"
                f"Попробуй опубликовать другой пост!"
            )
        else:
            return False

        payload = {
            'chat_id': self.user.telegram_id,
            'text': text,
            'parse_mode': 'HTML'
        }

        try:
            response = requests.post(url, json=payload, timeout=5)
            if response.status_code == 200:
                logger = logging.getLogger(__name__)
                logger.info(f"Уведомление отправлено пользователю {self.user.username}")
                return True
            else:
                logger = logging.getLogger(__name__)
                logger.error(f"Ошибка отправки уведомления: {response.text}")
                return False
        except Exception as e:
            logger = logging.getLogger(__name__)
            logger.error(f"Не удалось отправить уведомление: {e}")
            return False

    def save(self, *args, **kwargs):
        """Автоматическое начисление баллов при одобрении"""
        # Проверяем, был ли объект уже сохранен
        is_new = not self.pk

        # Если не новый объект, получаем старое значение статуса
        if not is_new:
            try:
                old_post = SocialPost.objects.get(pk=self.pk)
                old_status = old_post.status
            except SocialPost.DoesNotExist:
                old_status = None
        else:
            old_status = None

        # Флаг для отправки уведомления после сохранения
        should_notify_approved = False
        should_notify_rejected = False

        # Если статус изменился на approved и баллы еще не начислены
        if self.status == 'approved' and not self._points_awarded_flag:
            # Проверяем, что это действительно изменение (был pending или это первое одобрение)
            if old_status != 'approved':
                # Начисляем баллы
                self.user.add_points(self.points_awarded)
                self._points_awarded_flag = True
                should_notify_approved = True

                # Устанавливаем время модерации, если не установлено
                if not self.moderated_at:
                    self.moderated_at = timezone.now()

        # Если статус изменился на rejected
        if self.status == 'rejected' and old_status == 'pending':
            should_notify_rejected = True
            if not self.moderated_at:
                self.moderated_at = timezone.now()

        super().save(*args, **kwargs)

        # Отправляем уведомление после сохранения
        if should_notify_approved:
            self.send_telegram_notification('approved')
        elif should_notify_rejected:
            self.send_telegram_notification('rejected')

    def approve(self, moderator, points=None):
        """Одобрить пост и начислить баллы"""
        if self.status == 'pending':
            self.status = 'approved'
            self.moderated_by = moderator
            self.moderated_at = timezone.now()
            if points:
                self.points_awarded = points
            self.save()  # Баллы начислятся автоматически в save()
            return True
        return False

    def reject(self, moderator, reason=''):
        """Отклонить пост"""
        if self.status == 'pending':
            self.status = 'rejected'
            self.moderated_by = moderator
            self.moderated_at = timezone.now()
            self.rejection_reason = reason
            self.save()
            return True
        return False
