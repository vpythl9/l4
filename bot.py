"""Telegram-интерфейс планировщика."""

import logging
import os
import re
import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

from telegram import ReplyKeyboardMarkup, Update
from telegram.error import InvalidToken, NetworkError
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from planner import CITIES, VIEW_LABELS, Event, Planner, parse_date


LOGGER = logging.getLogger(__name__)
BUTTON_ROWS = (
    (("Добавить", "add"), ("Посмотреть", "list")),
    (("Изменить", "edit"), ("Удалить", "delete")),
    (("Настройки", "settings"), ("Отмена", "cancel")),
)
BUTTON_ACTIONS = {
    label: action for row in BUTTON_ROWS for label, action in row
}
MENU = ReplyKeyboardMarkup(
    [[label for label, _ in row] for row in BUTTON_ROWS],
    resize_keyboard=True,
)
PROMPTS = {
    "add": (
        "Введи дату, время и название.\n"
        "Пример — 2026-12-10 18:30 | Консультация"
    ),
    "edit": (
        "Введи номер, новые дату, время и название.\n"
        "Пример — 1 2026-12-10 19:00 | Подготовка"
    ),
    "delete": "Введи номер события из списка. Пример — 1",
    "city": "Введи название города. Доступны " + ", ".join(CITIES) + ".",
    "view": "Введи «сегодня» или «все».",
}
VIEW_ALIASES = {label: mode for mode, label in VIEW_LABELS.items()}
COMMANDS = (
    "add", "list", "edit", "delete", "settings", "city", "view", "cancel",
)
HELP = (
    "Я помогу спланировать день. Используй кнопки или команды.\n\n"
    "/add 2026-12-10 18:30 | Консультация — добавить событие\n"
    "/list — открыть список по настройкам\n"
    "/list сегодня, /list все или /list 2026-12-10 — выбрать период\n"
    "/edit 1 2026-12-10 19:00 | Подготовка — изменить событие № 1\n"
    "/delete 1 — удалить событие № 1\n"
    "/settings — показать настройки\n"
    "/city Москва — сменить город\n"
    "/view все — сменить период по умолчанию\n"
    "/cancel — отменить ввод"
)
EVENTS_PER_MESSAGE = 12


def today_in(city: str) -> date:
    return datetime.now(ZoneInfo(CITIES[city].timezone)).date()


def event_details(text: str) -> tuple[str, str]:
    starts_at, separator, title = text.partition("|")
    if not separator:
        raise ValueError("Отдели название от времени символом |.")
    return starts_at, title


def event_number(text: str) -> int:
    match = re.fullmatch(r"#?([0-9]{1,19})", text.strip())
    if match:
        number = int(match[1])
        if 1 <= number <= 2**63 - 1:
            return number
    raise ValueError("Введи положительный номер события из списка.")


def event_line(event: Event) -> str:
    return f"#{event.id}  {event.starts_at} — {event.title}"


def list_replies(planner: Planner, user_id: int, text: str) -> list[str]:
    settings = planner.get_settings(user_id)
    requested = text.casefold()
    mode = VIEW_ALIASES.get(requested, requested) or settings.view_mode
    day = None
    if mode == "today":
        day = today_in(settings.city)
    elif mode != "all":
        day = parse_date(text)

    heading = f"События на {day.isoformat()}" if day else "Все события"
    # Длинный список разбивается на сообщения из-за лимита Telegram.
    lines = [event_line(event) for event in planner.list_events(user_id, day)]
    if not lines:
        return [f"{heading}\nПока пусто."]

    replies = []
    for offset in range(0, len(lines), EVENTS_PER_MESSAGE):
        page = lines[offset : offset + EVENTS_PER_MESSAGE]
        replies.append("\n".join([heading, *page]))
    return replies


def planner_replies(
    planner: Planner, user_id: int, action: str, text: str
) -> list[str]:
    if action == "add":
        event = planner.add_event(user_id, *event_details(text))
        return [f"Событие добавлено.\n{event_line(event)}"]
    if action == "list":
        return list_replies(planner, user_id, text)
    if action == "edit":
        number, *details = text.split(maxsplit=1)
        if not details:
            raise ValueError("После номера нужны дата, время и название.")
        event = planner.edit_event(
            user_id, event_number(number), *event_details(details[0])
        )
        if event is None:
            raise ValueError("Событие с таким номером не найдено.")
        return [f"Событие изменено.\n{event_line(event)}"]
    if action == "delete":
        number = event_number(text)
        if not planner.delete_event(user_id, number):
            raise ValueError("Событие с таким номером не найдено.")
        return [f"Событие #{number} удалено."]
    if action == "settings":
        settings = planner.get_settings(user_id)
        return [
            f"Город — {settings.city}\n"
            f"Список по умолчанию — {VIEW_LABELS[settings.view_mode]}\n\n"
            "Для изменения отправь /city или /view."
        ]
    if action == "city":
        city = planner.set_city(user_id, text)
        return [f"Город сохранён — {city}."]
    if action == "view":
        requested = text.casefold()
        mode = VIEW_ALIASES.get(requested, requested)
        planner.set_view(user_id, mode)
        return [f"Период сохранён — {VIEW_LABELS[mode]}."]
    return ["Ввод отменён."]


async def dispatch(
    update: Update, context: ContextTypes.DEFAULT_TYPE, action: str, text: str
) -> None:
    message = update.effective_message
    pending = context.user_data
    # Состояние хранит действие, для которого бот ждёт ввод.
    pending.pop("action", None)
    prompt = PROMPTS.get(action)
    if prompt and not text:
        pending["action"] = action
        await message.reply_text(prompt)
        return

    planner = context.bot_data["planner"]
    user_id = update.effective_user.id
    try:
        replies = planner_replies(planner, user_id, action, text)
    except ValueError as error:
        reply = str(error)
        if prompt:
            pending["action"] = action
            reply += f"\n{prompt}"
        await message.reply_text(reply)
        return
    except sqlite3.Error as error:
        LOGGER.error("Сбой SQLite (%s)", type(error).__name__)
        await message.reply_text(
            "Не удалось обратиться к базе. Попробуй ещё раз позже."
        )
        return

    for reply in replies:
        await message.reply_text(reply)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("action", None)
    await update.effective_message.reply_text(HELP, reply_markup=MENU)


async def on_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    first_word = update.effective_message.text.split(maxsplit=1)[0]
    command = first_word.split("@", maxsplit=1)[0]
    text = " ".join(context.args)
    await dispatch(update, context, command[1:].lower(), text)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.effective_message.text.strip()
    action = BUTTON_ACTIONS.get(text)
    if action:
        await dispatch(update, context, action, "")
    elif context.user_data.get("action"):
        await dispatch(update, context, context.user_data["action"], text)
    else:
        await update.effective_message.reply_text(
            "Выбери действие в меню или отправь /help."
        )


async def on_other_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    await update.effective_message.reply_text(
        "Отправь текст или выбери команду из /help."
    )


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    LOGGER.error("Ошибка Telegram (%s)", type(context.error).__name__)


def build_app(token: str, planner: Planner) -> Application:
    app = Application.builder().token(token).concurrent_updates(False).build()
    app.bot_data["planner"] = planner
    scope = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
    app.add_handler(CommandHandler(("start", "help"), start, filters=scope))
    app.add_handler(CommandHandler(COMMANDS, on_command, filters=scope))
    text_messages = scope & filters.TEXT & ~filters.COMMAND
    app.add_handler(MessageHandler(text_messages, on_text))
    app.add_handler(MessageHandler(scope, on_other_message))
    app.add_error_handler(on_error)
    return app


def main() -> None:
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit(
            "Задай переменную BOT_TOKEN в PowerShell и запусти бота снова."
        )

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        planner = Planner()
    except sqlite3.Error:
        raise SystemExit(
            "Не удалось открыть planner.db. Проверь доступ к папке проекта."
        ) from None

    try:
        build_app(token, planner).run_polling(bootstrap_retries=0)
    except InvalidToken:
        raise SystemExit(
            "Telegram отклонил токен. Проверь токен в BotFather."
        ) from None
    except NetworkError:
        raise SystemExit(
            "Не удалось подключиться к Telegram. Проверь доступность Telegram."
        ) from None


if __name__ == "__main__":
    main()
