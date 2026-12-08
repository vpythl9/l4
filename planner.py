"""Модель планировщика и хранение данных в SQLite."""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory


VIEW_LABELS = {"today": "сегодня", "all": "все"}
DATABASE_PATH = Path(__file__).with_name("planner.db")
DATE_PATTERN = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
DATETIME_PATTERN = DATE_PATTERN + r" [0-9]{2}:[0-9]{2}"


@dataclass(frozen=True)
class Event:
    id: int
    starts_at: str
    title: str


@dataclass(frozen=True)
class Settings:
    view_mode: str = "today"


DEFAULT_SETTINGS = Settings()


def parse_date(text: str) -> date:
    """Проверяет формат и существование календарной даты."""
    text = text.strip()
    try:
        if re.fullmatch(DATE_PATTERN, text):
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise ValueError("Укажи существующую дату в формате ГГГГ-ММ-ДД.")


def validate_event(starts_at: str, title: str) -> tuple[str, str]:
    """Проверяет границы полей и возвращает единый формат хранения."""
    starts_at = " ".join(starts_at.split())
    try:
        if not re.fullmatch(DATETIME_PATTERN, starts_at):
            raise ValueError
        datetime.fromisoformat(starts_at)
    except ValueError:
        raise ValueError(
            "Укажи существующие дату и время в формате ГГГГ-ММ-ДД ЧЧ:ММ."
        ) from None

    title = " ".join(title.split())
    if not 1 <= len(title) <= 120:
        raise ValueError("Длина названия должна быть от 1 до 120 символов.")
    return starts_at, title


class Planner:
    """Хранит события и настройки отдельно для каждого пользователя."""

    def __init__(self, path: str | Path = DATABASE_PATH):
        self.path = path
        with self._connection() as db:
            db.executescript(
                """
                BEGIN IMMEDIATE;

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    starts_at TEXT NOT NULL,
                    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 120)
                );

                CREATE INDEX IF NOT EXISTS events_by_user_and_time
                    ON events (user_id, starts_at);

                CREATE TABLE IF NOT EXISTS settings (
                    user_id INTEGER PRIMARY KEY,
                    view_mode TEXT NOT NULL
                        CHECK (view_mode IN ('today', 'all'))
                );
                """
            )
            # В старой базе колонка city есть, а режим просмотра надо сохранить.
            columns = {
                row["name"] for row in db.execute("PRAGMA table_info(settings)")
            }
            if "city" in columns:
                db.execute("ALTER TABLE settings DROP COLUMN city")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        # Контекст завершает транзакцию, затем соединение закрывается.
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def add_event(self, user_id: int, starts_at: str, title: str) -> Event:
        starts_at, title = validate_event(starts_at, title)
        with self._connection() as db:
            cursor = db.execute(
                "INSERT INTO events (user_id, starts_at, title) "
                "VALUES (?, ?, ?)",
                (user_id, starts_at, title),
            )
            return Event(cursor.lastrowid, starts_at, title)

    def list_events(
        self, user_id: int, day: date | None = None
    ) -> list[Event]:
        query = "SELECT id, starts_at, title FROM events WHERE user_id = ?"
        params: list[int | str] = [user_id]
        if day is not None:
            # Строки в формате ISO сортируются в хронологическом порядке.
            query += " AND starts_at BETWEEN ? AND ?"
            day_text = day.isoformat()
            params.extend((f"{day_text} 00:00", f"{day_text} 23:59"))
        query += " ORDER BY starts_at, id"
        with self._connection() as db:
            return [
                Event(row["id"], row["starts_at"], row["title"])
                for row in db.execute(query, params)
            ]

    def edit_event(
        self, user_id: int, event_id: int, starts_at: str, title: str
    ) -> Event | None:
        starts_at, title = validate_event(starts_at, title)
        with self._connection() as db:
            cursor = db.execute(
                "UPDATE events SET starts_at = ?, title = ? "
                "WHERE user_id = ? AND id = ?",
                (starts_at, title, user_id, event_id),
            )
            if cursor.rowcount == 1:
                return Event(event_id, starts_at, title)
        return None

    def delete_event(self, user_id: int, event_id: int) -> bool:
        with self._connection() as db:
            cursor = db.execute(
                "DELETE FROM events WHERE user_id = ? AND id = ?",
                (user_id, event_id),
            )
            return cursor.rowcount == 1

    def get_settings(self, user_id: int) -> Settings:
        with self._connection() as db:
            row = db.execute(
                "SELECT view_mode FROM settings WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        if row is None:
            return DEFAULT_SETTINGS
        return Settings(row["view_mode"])

    def set_view(self, user_id: int, mode: str) -> None:
        if mode not in VIEW_LABELS:
            raise ValueError("Выбери «сегодня» или «все».")
        with self._connection() as db:
            db.execute(
                """
                INSERT INTO settings (user_id, view_mode)
                VALUES (?, ?)
                ON CONFLICT (user_id) DO UPDATE
                    SET view_mode = excluded.view_mode
                """,
                (user_id, mode),
            )


def demo() -> None:
    """Проверка первого этапа на временной базе."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "demo.db"
        planner = Planner(path)
        event = planner.add_event(1, "2026-12-10 18:30", "Консультация")
        assert planner.list_events(1, date(2026, 12, 10)) == [event]
        assert planner.list_events(2) == []

        edited = planner.edit_event(
            1, event.id, "2026-12-10 19:00", "Подготовка"
        )
        assert edited == Event(event.id, "2026-12-10 19:00", "Подготовка")
        assert planner.list_events(1) == [edited]

        planner.set_view(1, "all")
        restarted = Planner(path)
        assert restarted.get_settings(1) == Settings("all")
        assert restarted.list_events(1) == [edited]

        assert not restarted.delete_event(2, event.id)
        assert restarted.delete_event(1, event.id)
        assert restarted.list_events(1) == []

    print("Проверка прошла — события и настройки работают.")


if __name__ == "__main__":
    demo()
