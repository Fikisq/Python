"""SQLite-хранилище с PonyORM, заменяющее файловую базу этапа 2."""

from pathlib import Path

from pony.orm import (
    Database, Optional, PrimaryKey, Required, Set, db_session, select,
)


def define_entities(database: Database) -> dict:
    """Поля и связи в точности соответствуют рисунку 13."""
    class Agent(database.Entity):
        key = PrimaryKey(int)
        timestamp = Required(int)
        commands = Set("Command", cascade_delete=False)

    class Command(database.Entity):
        key = PrimaryKey(int)
        timestamp = Required(int)
        argument = Optional(str, autostrip=False, max_len=0)
        agent = Required(Agent, column="agent")
        description = Optional(str, autostrip=False, max_len=0)
        tags = Optional(str, autostrip=False, max_len=0)
        processing = Required(int)
        results = Set("Result", cascade_delete=True)

    class Result(database.Entity):
        key = PrimaryKey(int)
        timestamp = Required(int)
        output = Optional(str, autostrip=False, max_len=0)
        state = Optional(str, autostrip=False, max_len=0)
        failure = Optional(str, autostrip=False, max_len=0)
        command = Required(Command, column="command")
        cache_hit = Required(int)
        duration = Required(int)

    return {"agent": Agent, "command": Command, "result": Result}


class SQLiteStore:
    """Тот же интерфейс all/put/delete, но записи хранятся в SQLite."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.database = Database()
        self.entities = define_entities(self.database)
        self.database.bind(
            provider="sqlite", filename=str(path.resolve()), create_db=True,
        )
        self.database.generate_mapping(create_tables=True)
        self.database.disconnect()

    def all(self, table: str) -> list[dict]:
        try:
            with db_session:
                entities = self.entities[table].select()
                rows = [entity.to_dict() for entity in entities]
                return sorted(rows, key=lambda row: row["key"])
        finally:
            self.database.disconnect()

    def put(self, table: str, row: dict) -> None:
        try:
            with db_session:
                values = dict(row)
                if table == "command":
                    values["agent"] = self.entities["agent"][row["agent"]]
                if table == "result":
                    command_type = self.entities["command"]
                    values["command"] = command_type[row["command"]]
                entity_type = self.entities[table]
                entity = entity_type.get(key=row["key"])
                if entity is None:
                    entity_type(**values)
                else:
                    del values["key"]
                    entity.set(**values)
        finally:
            self.database.disconnect()

    def delete(self, table: str, key: int) -> None:
        try:
            with db_session:
                self.entities[table][key].delete()
        finally:
            self.database.disconnect()

    def finish_pending(self, key: int, values: dict) -> None:
        """Сохранить результат и снять флаг в одной транзакции."""
        try:
            with db_session(immediate=True):
                command = self.entities["command"][key]
                result_type = self.entities["result"]
                last_key = select(row.key for row in result_type).max() or 0
                result_type(key=last_key + 1, command=command, **values)
                command.processing = 0
        finally:
            self.database.disconnect()

    def close(self) -> None:
        self.database.disconnect()
