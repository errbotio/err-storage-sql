import logging
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from errbot.storage.base import StorageBase, StoragePluginBase
from jsonpickle import decode, encode
from sqlalchemy import Column, MetaData, String, Table, Text, create_engine, delete, func, select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.orm import Session, registry, sessionmaker

log = logging.getLogger("errbot.storage.sql")

DATA_URL_ENTRY = "data_url"


class KV:
    """Basic key/value entity serialized as JSON via jsonpickle."""

    def __init__(self, key: str, value: Any) -> None:
        self._key = key
        self._value = encode(value, keys=True)

    @property
    def key(self) -> str:
        return self._key

    @property
    def value(self) -> Any:
        return decode(self._value, keys=True)


class SQLStorage(StorageBase):
    def __init__(self, session: Session, clazz: type[KV]) -> None:
        self.session = session
        self.clazz = clazz

    @contextmanager
    def _session_op(self) -> Iterator[Session]:
        try:
            yield self.session
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise

    def get(self, key: str) -> Any:
        try:
            with self._session_op() as session:
                result = session.execute(select(self.clazz).where(self.clazz._key == key)).scalar_one().value
        except NoResultFound:
            raise KeyError(f"{key} doesn't exist.") from None
        return result

    def remove(self, key: str) -> None:
        with self._session_op() as session:
            result = session.execute(delete(self.clazz).where(self.clazz._key == key))
            if result.rowcount == 0:
                raise KeyError(f"{key} doesn't exist.")

    def set(self, key: str, value: Any) -> None:
        with self._session_op() as session:
            session.merge(self.clazz(key, value))

    def len(self) -> int:
        with self._session_op() as session:
            return session.execute(select(func.count()).select_from(self.clazz)).scalar_one()

    def keys(self) -> Iterable[str]:
        with self._session_op() as session:
            return iter(session.execute(select(self.clazz._key)).scalars().all())

    def close(self) -> None:
        self.session.commit()
        self.session.close()


class SQLPlugin(StoragePluginBase):
    def __init__(self, bot_config: Any) -> None:
        super().__init__(bot_config)
        config = self._storage_config
        if DATA_URL_ENTRY not in config:
            raise ValueError(
                "You need to specify a connection URL for the database in your "
                "config.py. For example:\n"
                "STORAGE_CONFIG = {\n"
                '    "data_url": "postgresql://scott:tiger@localhost/mydatabase",\n'
                "}"
            )

        echo = getattr(bot_config, "BOT_LOG_LEVEL", logging.INFO) == logging.DEBUG
        data_url = config[DATA_URL_ENTRY]

        # Hack around the multithreading issue in memory-only SQLite (useful for testing).
        if data_url.startswith("sqlite://"):
            from sqlalchemy.pool import StaticPool

            self._engine = create_engine(
                data_url,
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
                echo=echo,
            )
        else:
            self._engine = create_engine(
                data_url,
                pool_recycle=config.get("connection_recycle", 1800),
                pool_pre_ping=config.get("connection_ping", True),
                echo=echo,
            )
        self._metadata = MetaData()
        self._sessionmaker = sessionmaker(bind=self._engine)

    def open(self, namespace: str) -> StorageBase:
        # Create a table with the given namespace
        table = Table(
            namespace,
            self._metadata,
            Column("key", String(767), primary_key=True),
            Column("value", Text(32768)),
            extend_existing=True,
        )

        class NewKV(KV):
            pass

        reg = registry()
        reg.map_imperatively(NewKV, table, properties={"_key": table.c.key, "_value": table.c.value})

        # Ensure that the table for this namespace exists
        self._metadata.create_all(self._engine)

        # Create an autonomous session for it
        return SQLStorage(self._sessionmaker(), NewKV)
