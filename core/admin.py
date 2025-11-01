from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.html import format_html
from .models import User, Event, Participation, Achievement, UserAchievement, SocialPost


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Админка для пользователей"""
    list_display = ['username', 'get_full_name', 'role', 'points', 'level', 'join_date']
    list_filter = ['role', 'level', 'join_date']
    search_fields = ['username', 'first_name', 'last_name', 'email']
    
    fieldsets = BaseUserAdmin.fieldsets + (
        ('Информация РСО', {
            'fields': ('role', 'points', 'level', 'avatar', 'join_date', 'bio')
        }),
    )
    
    def get_full_name(self, obj):
        return obj.get_full_name() or obj.username
    get_full_name.short_description = 'ФИО'


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    """Админка для мероприятий"""
    list_display = ['title', 'event_type', 'date', 'points', 'show_code_word', 'is_active', 'show_qr']
    list_filter = ['event_type', 'is_active', 'date']
    search_fields = ['title', 'description', 'code_word']
    readonly_fields = ['qr_token', 'show_qr_large', 'show_code_word_box']

    fieldsets = [
        ('Основная информация', {
            'fields': ('title', 'description', 'event_type', 'date', 'points')
        }),
        ('Кодовое слово для отметки', {
            'fields': ('code_word', 'show_code_word_box'),
            'description': 'Придумайте кодовое слово, которое бойцы будут вводить в боте для получения баллов'
        }),
        ('QR-код (дополнительно)', {
            'fields': ('qr_token', 'show_qr_large', 'is_active'),
            'classes': ('collapse',)
        }),
        ('Метаданные', {
            'fields': ('created_by',),
            'classes': ('collapse',)
        })
    ]

    def show_qr(self, obj):
        """Миниатюра QR-кода в списке"""
        if obj.qr_code:
            return format_html(
                '<img src="{}" width="50" height="50" />',
                obj.qr_code.url
            )
        return '-'
    show_qr.short_description = 'QR'

    def show_code_word(self, obj):
        """Кодовое слово в списке"""
        if obj.code_word:
            return format_html(
                '<span style="background-color: #28a745; color: white; padding: 5px 10px; border-radius: 5px; font-family: monospace; font-weight: bold;">{}</span>',
                obj.code_word
            )
        return format_html('<span style="color: #999;">Не задано</span>')
    show_code_word.short_description = 'Кодовое слово'

    def show_code_word_box(self, obj):
        """Красивое отображение кодового слова с инструкцией"""
        if obj.code_word:
            return format_html(
                '<div style="background-color: #d4edda; border: 2px solid #28a745; border-radius: 10px; padding: 20px; margin: 10px 0;">'
                '<h3 style="color: #155724; margin-top: 0;">🔑 Кодовое слово для этого мероприятия:</h3>'
                '<div style="background-color: white; border: 2px dashed #28a745; border-radius: 5px; padding: 15px; text-align: center; margin: 15px 0;">'
                '<span style="font-size: 32px; font-weight: bold; color: #28a745; font-family: monospace; letter-spacing: 3px;">{}</span>'
                '</div>'
                '<p style="color: #155724; margin-bottom: 0;"><strong>Как использовать:</strong></p>'
                '<ol style="color: #155724;">'
                '<li>Объявите это кодовое слово на мероприятии</li>'
                '<li>Бойцы отправят <code>/checkin</code> боту</li>'
                '<li>Выберут это мероприятие</li>'
                '<li>Введут кодовое слово и получат баллы!</li>'
                '</ol>'
                '</div>',
                obj.code_word
            )
        return format_html(
            '<div style="background-color: #fff3cd; border: 2px solid #ffc107; border-radius: 10px; padding: 20px;">'
            '<p style="color: #856404; margin: 0;"><strong>⚠️ Кодовое слово не задано</strong></p>'
            '<p style="color: #856404; margin: 10px 0 0 0;">Заполните поле "Кодовое слово" выше и сохраните мероприятие.</p>'
            '</div>'
        )
    show_code_word_box.short_description = 'Инструкция'

    def show_qr_large(self, obj):
        """Большой QR-код в форме редактирования"""
        if obj.qr_code:
            return format_html(
                '<div style="background-color: #d1ecf1; border: 2px solid #17a2b8; border-radius: 10px; padding: 20px;">'
                '<p style="color: #0c5460;"><strong>QR-код для сканирования (альтернативный способ):</strong></p>'
                '<div style="text-align: center; background-color: white; padding: 20px; border-radius: 5px;">'
                '<img src="{}" style="width: 300px; height: 300px;" />'
                '</div>'
                '<p style="color: #0c5460; margin-bottom: 0; margin-top: 15px;">Покажите этот QR-код на проекторе, если хотите использовать сканирование вместо кодового слова.</p>'
                '</div>',
                obj.qr_code.url
            )
        return format_html(
            '<div style="background-color: #fff3cd; border: 2px solid #ffc107; border-radius: 10px; padding: 20px;">'
            '<p style="color: #856404; margin: 0;">QR-код будет создан автоматически после сохранения мероприятия.</p>'
            '</div>'
        )
    show_qr_large.short_description = 'QR-код для мероприятия'

    def save_model(self, request, obj, form, change):
        """При создании записываем, кто создал мероприятие"""
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(Participation)
class ParticipationAdmin(admin.ModelAdmin):
    """Админка для участий"""
    list_display = ['user', 'event', 'points_awarded', 'checked_in_at']
    list_filter = ['event__event_type', 'checked_in_at']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'event__title']
    readonly_fields = ['checked_in_at', 'points_awarded']


@admin.register(Achievement)
class AchievementAdmin(admin.ModelAdmin):
    """Админка для достижений"""
    list_display = ['title', 'condition_type', 'condition_value', 'points_reward']
    list_filter = ['condition_type']
    search_fields = ['title', 'description']


@admin.register(UserAchievement)
class UserAchievementAdmin(admin.ModelAdmin):
    """Админка для полученных достижений"""
    list_display = ['user', 'achievement', 'earned_at']
    list_filter = ['achievement', 'earned_at']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'achievement__title']
    readonly_fields = ['earned_at']


@admin.register(SocialPost)
class SocialPostAdmin(admin.ModelAdmin):
    """Админка для постов в соцсетях"""
    list_display = ['user', 'platform', 'event', 'show_status', 'points_awarded', 'submitted_at', 'show_link']
    list_filter = ['status', 'platform', 'submitted_at']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'post_url']
    readonly_fields = ['submitted_at', 'moderated_at', 'show_post_preview']
    exclude = ['_points_awarded_flag']  # Скрываем служебное поле

    fieldsets = [
        ('Информация о посте', {
            'fields': ('user', 'event', 'platform', 'post_url', 'show_post_preview')
        }),
        ('Модерация', {
            'fields': ('status', 'points_awarded', 'moderated_by', 'moderated_at', 'rejection_reason')
        }),
        ('Даты', {
            'fields': ('submitted_at',),
            'classes': ('collapse',)
        })
    ]

    def show_status(self, obj):
        """Цветной статус"""
        colors = {
            'pending': '#ffc107',  # Желтый
            'approved': '#28a745',  # Зеленый
            'rejected': '#dc3545',  # Красный
        }
        return format_html(
            '<span style="background-color: {}; color: white; padding: 5px 10px; border-radius: 5px; font-weight: bold;">{}</span>',
            colors.get(obj.status, '#999'),
            obj.get_status_display()
        )
    show_status.short_description = 'Статус'

    def show_link(self, obj):
        """Ссылка на пост"""
        return format_html(
            '<a href="{}" target="_blank" style="color: #007bff;">🔗 Открыть пост</a>',
            obj.post_url
        )
    show_link.short_description = 'Ссылка'

    def show_post_preview(self, obj):
        """Превью поста со ссылкой"""
        return format_html(
            '<div style="background-color: #e7f3ff; border: 2px solid #007bff; border-radius: 10px; padding: 15px;">'\
            '<p><strong>Платформа:</strong> {}</p>'\
            '<p><strong>Ссылка:</strong> <a href="{}" target="_blank" style="color: #007bff; word-break: break-all;">{}</a></p>'\
            '<a href="{}" target="_blank" class="button" style="background-color: #007bff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; display: inline-block; margin-top: 10px;">📱 Открыть пост в новой вкладке</a>'\
            '</div>',
            obj.get_platform_display(),
            obj.post_url,
            obj.post_url[:80] + '...' if len(obj.post_url) > 80 else obj.post_url,
            obj.post_url
        )
    show_post_preview.short_description = 'Превью поста'

