# -*- coding: utf-8 -*-
import os
import smtplib
import threading
from email.mime.text import MIMEText

# Режим отладки: если True, письма выводятся только в консоль сервера.
# По умолчанию False — отправляет реальные письма, если указаны SMTP_USER и SMTP_PASSWORD.
DEBUG_PRINT_CODE = os.environ.get('MAIL_DEBUG', '0').lower() in ('1', 'true', 'yes')

# Настройки SMTP (Яндекс: smtp.yandex.ru:465 | Mail.ru: smtp.mail.ru:465 | Gmail: smtp.gmail.com:465)
SMTP_HOST = os.environ.get('SMTP_HOST', 'smtp.yandex.ru')
SMTP_PORT = int(os.environ.get('SMTP_PORT', 465))
SMTP_USER = os.environ.get('SMTP_USER', 'your_email@yandex.ru')
SMTP_PASSWORD = os.environ.get('SMTP_PASSWORD', 'your_app_password')


def _is_configured() -> bool:
    return (
        bool(SMTP_USER)
        and '@' in SMTP_USER
        and SMTP_USER != 'your_email@yandex.ru'
        and bool(SMTP_PASSWORD)
        and SMTP_PASSWORD != 'your_app_password'
    )


def _send_worker(to_email: str, subject: str, body: str) -> None:
    """Фоновая отправка письма по SMTP (не блокирует работу сайта)."""
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = SMTP_USER
    msg['To'] = to_email

    try:
        if SMTP_PORT == 587:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(msg)
        else:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(msg)
        print(f'[MAIL OK] Письмо успешно отправлено на {to_email}: «{subject}»')
    except Exception as e:
        print(f'[MAIL ERROR] Ошибка отправки письма на {to_email} ({SMTP_HOST}:{SMTP_PORT}): {e}')


def _send_email(to_email: str, subject: str, body: str) -> bool:
    """Ставит отправку письма в фоновый поток и сразу возвращает управление сайту."""
    if not to_email or '@' not in to_email:
        return False

    if DEBUG_PRINT_CODE or not _is_configured():
        mode = 'DEBUG' if DEBUG_PRINT_CODE else 'SMTP НЕ НАСТРОЕН (заполните SMTP_USER и SMTP_PASSWORD)'
        print(f'\n[{mode}] Кому: {to_email} | Тема: {subject}\n{body}\n')
        return True

    t = threading.Thread(target=_send_worker, args=(to_email, subject, body), daemon=True)
    t.start()
    return True


def send_verification_code(to_email: str, code: str) -> bool:
    """Отправляет 6-значный код подтверждения на почту покупателя."""
    subject = 'Код подтверждения регистрации'
    body = (
        f'Здравствуйте!\n\n'
        f'Ваш код для завершения регистрации в магазине: {code}\n'
        f'Код действителен в течение 15 минут.\n\n'
        f'Если вы не регистрировались на нашем сайте, просто проигнорируйте это письмо.'
    )
    return _send_email(to_email, subject, body)


def send_email_change_code(to_email: str, code: str) -> bool:
    """Отправляет 6-значный код для подтверждения смены электронной почты в профиле."""
    subject = 'Код подтверждения смены почты'
    body = (
        f'Здравствуйте!\n\n'
        f'Вы запросили изменение электронной почты в личном кабинете магазина.\n'
        f'Ваш код подтверждения: {code}\n'
        f'Код действителен в течение 15 минут.\n\n'
        f'Если вы не запрашивали смену почты, просто проигнорируйте это письмо.'
    )
    return _send_email(to_email, subject, body)


def send_order_created(to_email: str, order_id: int, customer_name: str,
                       phone: str, address: str, items: list,
                       total_str: str, disc_percent: float = 0) -> bool:
    """Отправляет покупателю письмо с деталями оформленного заказа."""
    subject = f'Заказ №{order_id} оформлен'
    lines = [
        f'Здравствуйте, {customer_name or "покупатель"}!',
        '',
        f'Ваш заказ №{order_id} успешно оформлен и передан в обработку (статус: «Согласование»).',
        '',
        'Состав заказа:',
    ]
    for it in items:
        lines.append(f'• {it["name"]} — {it["qty"]} шт. × {it["price_str"]} ₽ = {it["sum_str"]} ₽')

    lines.append('')
    if disc_percent:
        lines.append(f'Ваша персональная скидка: {disc_percent:g}%')
    lines.append(f'Итого к оплате: {total_str} ₽')
    lines.append('')
    lines.append('Данные доставки / получения:')
    lines.append(f'Получатель: {customer_name}')
    lines.append(f'Телефон: {phone}')
    lines.append(f'Адрес: {address}')
    lines.append('')
    lines.append('Отслеживать статус заказа вы можете в личном кабинете в разделе «Мои заказы».')

    return _send_email(to_email, subject, '\n'.join(lines))


def send_order_admin_notify(admin_email: str, order_id: int, customer_login: str,
                            customer_name: str, phone: str, address: str,
                            items: list, total_str: str, disc_percent: float = 0) -> bool:
    """Отправляет администратору магазина уведомление о новом заказе от покупателя."""
    subject = f'Новый заказ №{order_id} от покупателя'
    lines = [
        f'Покупатель оформил новый заказ №{order_id}.',
        '',
        'Данные покупателя:',
        f'Аккаунт (логин/email): {customer_login or "—"}',
        f'Имя получателя: {customer_name}',
        f'Телефон: {phone}',
        f'Адрес: {address}',
        '',
        'Состав заказа:',
    ]
    for it in items:
        lines.append(f'• {it["name"]} — {it["qty"]} шт. × {it["price_str"]} ₽ = {it["sum_str"]} ₽')

    lines.append('')
    if disc_percent:
        lines.append(f'Скидка клиента: {disc_percent:g}%')
    lines.append(f'Итоговая сумма: {total_str} ₽')
    lines.append('')
    lines.append('Управлять заказом можно в админ-панели во вкладке «Заказы».')

    return _send_email(admin_email, subject, '\n'.join(lines))


def send_order_changes_proposal(to_email: str, order_id: int, customer_name: str,
                                changes: list, total_str: str,
                                disc_percent: float = 0) -> bool:
    """Отправляет покупателю письмо о том, что администратор изменил заказ на согласовании."""
    subject = f'Заказ №{order_id} изменён — требуется подтверждение'
    lines = [
        f'Здравствуйте, {customer_name or "покупатель"}!',
        '',
        f'Администратор внёс изменения в ваш заказ №{order_id} (статус: «Согласование»).',
        'Изменения по позициям:',
    ]
    for ch in changes:
        if ch['new'] == 0:
            lines.append(f'• {ch["name"]}: позиция будет удалена (было {ch["old"]} шт.)')
        else:
            lines.append(f'• {ch["name"]}: было {ch["old"]} шт. — стало {ch["new"]} шт.')

    lines.append('')
    if disc_percent:
        lines.append(f'Скидка клиента: {disc_percent:g}%')
    lines.append(f'Новая итоговая сумма: {total_str} ₽')
    lines.append('')
    lines.append('Пожалуйста, перейдите в личный кабинет в раздел «Мои заказы», чтобы подтвердить или отклонить изменения.')

    return _send_email(to_email, subject, '\n'.join(lines))


def send_order_customer_decision(admin_email: str, order_id: int, customer_login: str,
                                 customer_name: str, accepted: bool,
                                 new_status: str, total_str: str) -> bool:
    """Уведомляет администратора о решении покупателя (подтвердил или отклонил изменения)."""
    decision_text = 'подтвердил изменения' if accepted else 'отклонил изменения (количество возвращено к прежнему)'
    subject = f'Заказ №{order_id}: покупатель {decision_text}'
    lines = [
        f'Покупатель {customer_name or customer_login} ({customer_login}) {decision_text} по заказу №{order_id}.',
        '',
        f'Текущий статус заказа: «{new_status}»',
        f'Актуальная сумма заказа: {total_str} ₽',
        '',
        'Подробности доступны в админ-панели во вкладке «Заказы».',
    ]
    return _send_email(admin_email, subject, '\n'.join(lines))


def send_order_status_changed(to_email: str, order_id: int, customer_name: str,
                              new_status: str) -> bool:
    """Отправляет покупателю короткое уведомление о смене статуса заказа."""
    subject = f'Статус заказа №{order_id} изменён: {new_status}'
    lines = [
        f'Здравствуйте, {customer_name or "покупатель"}!',
        '',
        f'Статус вашего заказа №{order_id} изменён на «{new_status}».',
        '',
        'Подробности вы можете посмотреть в личном кабинете в разделе «Мои заказы».',
    ]
    return _send_email(to_email, subject, '\n'.join(lines))
