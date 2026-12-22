import importlib.metadata
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from errbot.backend_plugin_manager import BackendPluginManager
from errbot.bootstrap import CORE_STORAGE
from errbot.storage import StoreMixin
from errbot.storage.base import StoragePluginBase
from errbot.utils import entry_point_plugins, find_roots
from sqlalchemy.exc import ArgumentError

from err_storage_sql import SQLPlugin, SQLStorage


class MockBotConfig:
    def __init__(self, data_url=None, log_level=logging.WARNING, **extra_storage_config):
        self.STORAGE_CONFIG = dict(extra_storage_config)
        if data_url is not None:
            self.STORAGE_CONFIG["data_url"] = data_url
        if log_level is not None:
            self.BOT_LOG_LEVEL = log_level


class TestPackaging:
    def test_entry_point_registered(self):
        eps = importlib.metadata.entry_points(group="errbot.backend_plugins")
        names = [ep.name for ep in eps]
        assert "sql" in names

        ep = next(ep for ep in eps if ep.name == "sql")
        plugin_cls = ep.load()
        assert plugin_cls is SQLPlugin
        assert plugin_cls.__name__ == "SQLPlugin"

    def test_entry_point_discovers_plug_file(self):
        paths = entry_point_plugins("errbot.backend_plugins")
        plug_files = [Path(p) / "sql.plug" for p in paths if (Path(p) / "sql.plug").exists()]
        assert plug_files, "Expected sql.plug to be discoverable via errbot.backend_plugins entry point"

    def test_repo_root_discovers_plug_file(self):
        repo_root = Path(__file__).resolve().parent.parent
        roots = find_roots(str(repo_root))
        expected = str(repo_root / "src" / "err_storage_sql")
        assert expected in roots

    def test_backend_plugin_manager_loads_via_entry_point(self):
        config = MockBotConfig(data_url="sqlite:///:memory:")
        manager = BackendPluginManager(
            config,
            "errbot.storage",
            "SQL",
            StoragePluginBase,
            CORE_STORAGE,
        )
        assert manager.plugin_info is not None
        assert manager.plugin_info.name == "SQL"

        plugin = manager.load_plugin()
        assert isinstance(plugin, StoragePluginBase)
        assert plugin.__class__.__name__ == "SQLPlugin"

        storage = plugin.open("ep_namespace")
        storage.set("greeting", "hello")
        assert storage.get("greeting") == "hello"
        storage.close()


class TestSQLPluginConfig:
    def test_plugin_init_missing_config(self):
        config = MockBotConfig()
        with pytest.raises(ValueError, match="You need to specify a connection URL"):
            SQLPlugin(config)

    def test_plugin_init_invalid_url(self):
        config = MockBotConfig(data_url="invalid_url://")
        with pytest.raises((ArgumentError, Exception)):
            plugin = SQLPlugin(config)
            plugin.open("test")

    def test_plugin_init_without_log_level_attribute(self):
        config = MockBotConfig(data_url="sqlite:///:memory:", log_level=None)
        plugin = SQLPlugin(config)
        assert plugin._engine.echo is False

    def test_plugin_init_debug_log_level_enables_echo(self):
        config = MockBotConfig(data_url="sqlite:///:memory:", log_level=logging.DEBUG)
        plugin = SQLPlugin(config)
        assert plugin._engine.echo is True

    def test_plugin_init_non_sqlite_pool_defaults_and_overrides(self):
        with patch("err_storage_sql.sql.create_engine") as mock_engine:
            config = MockBotConfig(data_url="postgresql://user:pass@localhost/db")
            SQLPlugin(config)
            mock_engine.assert_called_once_with(
                "postgresql://user:pass@localhost/db",
                pool_recycle=1800,
                pool_pre_ping=True,
                echo=False,
            )

        with patch("err_storage_sql.sql.create_engine") as mock_engine:
            config = MockBotConfig(
                data_url="postgresql://user:pass@localhost/db",
                log_level=logging.DEBUG,
                connection_recycle=900,
                connection_ping=False,
            )
            SQLPlugin(config)
            mock_engine.assert_called_once_with(
                "postgresql://user:pass@localhost/db",
                pool_recycle=900,
                pool_pre_ping=False,
                echo=True,
            )


class TestSQLStorageOperations:
    def test_storage_operations(self):
        config = MockBotConfig(data_url="sqlite:///:memory:")
        plugin = SQLPlugin(config)
        storage = plugin.open("test_namespace")
        assert isinstance(storage, SQLStorage)

        # Initial state
        assert storage.len() == 0
        assert list(storage.keys()) == []

        # Get non-existent
        with pytest.raises(KeyError):
            storage.get("key1")

        # Set and get basic values
        storage.set("key1", "value1")
        assert storage.len() == 1
        assert storage.get("key1") == "value1"
        assert list(storage.keys()) == ["key1"]

        # Set and get complex objects (list, dict, int, tuple, set, None, bool)
        complex_val = {"a": 1, "b": [2, 3], "c": (4, 5), "d": {6, 7}, "e": None, "f": True}
        storage.set("key2", complex_val)
        assert storage.len() == 2
        assert storage.get("key2") == complex_val
        assert set(storage.keys()) == {"key1", "key2"}

        # Overwrite value
        storage.set("key1", "new_value1")
        assert storage.get("key1") == "new_value1"
        assert storage.len() == 2

        # Remove non-existent key
        with pytest.raises(KeyError):
            storage.remove("nonexistent")

        # Remove existing key
        storage.remove("key1")
        assert storage.len() == 1
        with pytest.raises(KeyError):
            storage.get("key1")
        assert list(storage.keys()) == ["key2"]

        # Re-insert previously removed key
        storage.set("key1", "reborn")
        assert storage.get("key1") == "reborn"
        assert storage.len() == 2

        storage.close()

    def test_multiple_namespaces(self):
        config = MockBotConfig(data_url="sqlite:///:memory:")
        plugin = SQLPlugin(config)

        storage_a = plugin.open("namespace_a")
        storage_b = plugin.open("namespace_b")

        storage_a.set("shared_key", "value_a")
        storage_b.set("shared_key", "value_b")

        assert storage_a.get("shared_key") == "value_a"
        assert storage_b.get("shared_key") == "value_b"
        assert storage_a.len() == 1
        assert storage_b.len() == 1

        storage_a.close()
        storage_b.close()

    def test_sqlite_file_persistence(self, tmp_path):
        db_file = tmp_path / "errbot.db"
        data_url = f"sqlite:///{db_file}"

        plugin1 = SQLPlugin(MockBotConfig(data_url=data_url))
        storage1 = plugin1.open("persistent_ns")
        storage1.set("persisted_key", {"count": 42})
        storage1.close()

        plugin2 = SQLPlugin(MockBotConfig(data_url=data_url))
        storage2 = plugin2.open("persistent_ns")
        assert storage2.get("persisted_key") == {"count": 42}
        assert storage2.len() == 1
        storage2.close()

    def test_reopen_same_namespace(self):
        config = MockBotConfig(data_url="sqlite:///:memory:")
        plugin = SQLPlugin(config)

        storage1 = plugin.open("reopen_ns")
        storage1.set("k", "v1")
        storage1.close()

        storage2 = plugin.open("reopen_ns")
        assert storage2.get("k") == "v1"
        storage2.close()

    def test_session_op_rolls_back_on_error(self):
        mock_session = MagicMock()
        storage = SQLStorage(mock_session, MagicMock())

        with pytest.raises(RuntimeError, match="boom"):
            with storage._session_op():
                raise RuntimeError("boom")

        mock_session.rollback.assert_called_once()
        mock_session.commit.assert_not_called()


class TestStoreMixinIntegration:
    def test_simple_store_retrieve(self):
        config = MockBotConfig(data_url="sqlite:///:memory:")
        plugin = SQLPlugin(config)
        sm = StoreMixin()
        sm.open_storage(plugin, "ns")
        sm["toto"] = "titui"
        assert sm["toto"] == "titui"
        assert "toto" in sm
        assert len(sm) == 1
        del sm["toto"]
        assert "toto" not in sm
        sm.close_storage()

    def test_mutable(self):
        config = MockBotConfig(data_url="sqlite:///:memory:")
        plugin = SQLPlugin(config)
        sm = StoreMixin()
        sm.open_storage(plugin, "ns")
        sm["toto"] = [1, 3]

        with sm.mutable("toto") as titi:
            titi[1] = 5

        assert sm["toto"] == [1, 5]
        sm.close_storage()


class TestErrbotIntegration:
    def test_testbot_runs_with_sql_storage(self, tmp_path):
        from errbot.backends.test import TestBot

        db_file = tmp_path / "testbot.db"
        bot = TestBot(
            loglevel=logging.WARNING,
            extra_config={
                "STORAGE": "SQL",
                "STORAGE_CONFIG": {"data_url": f"sqlite:///{db_file}"},
            },
        )
        bot.start()
        try:
            bot.push_message("!echo sql-storage-ok")
            assert bot.pop_message() == "sql-storage-ok"
            assert db_file.exists()
        finally:
            bot.stop()
