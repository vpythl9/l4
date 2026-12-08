# Планирование дня

Лабораторная работа № 4, вариант 18. Telegram-бот создаёт, показывает, редактирует и удаляет события. События и пользовательские настройки сохраняются в SQLite.

## Запуск в Windows

Создайте виртуальное окружение и установите зависимости.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

В том же PowerShell задайте переменную `BOT_TOKEN`, затем запустите программу. Для получения токена используйте команду `/newbot` в чате с BotFather. [Инструкция Telegram](https://core.telegram.org/bots/tutorial#obtain-your-bot-token)

```powershell
$env:BOT_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Токен от BotFather' -AsSecureString)).Password
.\.venv\Scripts\python.exe bot.py
```

Отправьте боту `/start` в Telegram. Для завершения программы нажмите Ctrl+C. При следующем запуске бот загрузит данные из `planner.db`.

## Команды

| Действие | Пример |
|---|---|
| Открыть меню | `/start` или `/help` |
| Создать событие | `/add 2026-12-10 18:30 \| Консультация` |
| Просмотреть | `/list`, `/list сегодня`, `/list все` или `/list 2026-12-10` |
| Изменить дату, время и название | `/edit 1 2026-12-10 19:00 \| Подготовка` |
| Удалить событие | `/delete 1` |
| Посмотреть настройки | `/settings` |
| Сохранить город и часовой пояс | `/city Санкт-Петербург` |
| Сохранить режим просмотра | `/view сегодня` или `/view все` |
| Отменить ввод | `/cancel` |

В командах изменения и удаления используйте номер из `/list`. Кнопки «Добавить», «Изменить» и «Удалить» также принимают ответ на подсказку отдельным сообщением.

![Прототипы меню и операций с событием](docs/dialogues.png)

## Модель и API

- У записи есть номер, ID владельца, дата и время начала и название от 1 до 120 символов. Результаты сортируются по дате, времени и номеру.
- Каждому пользователю доступны свои события и настройки. Город задаёт часовой пояс для фильтра «сегодня». Начальные настройки — Москва и режим «сегодня».
- Через Telegram Bot API бот методом `getUpdates` получает команды и сообщения, а методом `sendMessage` возвращает ответы. [Telegram Bot API](https://core.telegram.org/bots/api#getupdates)
- Обработчики из `bot.py` вызывают методы `Planner` из `planner.py`. При ошибке ввода бот возвращает подсказку. Пробную проверку SQLite запускает команда `python planner.py`.

```mermaid
flowchart LR
    U["Личный чат"] --> T["Telegram Bot API"]
    T --> B["bot.py"]
    B --> P["planner.py"]
    P --> DB[("SQLite, события и настройки")]
```

## Анализ учебного времени

В `analysis` находятся ноутбук `study_time.ipynb` с кодом и результатами и таблица `study_time.csv`. Таблица содержит школу, время на учёбу и итоговую оценку по португальскому языку. Использованы три поля из набора UCI. [Student Performance, CC BY 4.0](https://doi.org/10.24432/C5TG7T)

В Colab откройте ноутбук, через панель «Файлы» загрузите `study_time.csv` и выполните ячейки сверху вниз. Для запуска в локальном Jupyter используйте команды ниже.

```powershell
.\.venv\Scripts\python.exe -m pip install -r analysis/requirements.txt
.\.venv\Scripts\python.exe -m notebook analysis/study_time.ipynb
```
