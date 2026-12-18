err-storage-sql
===============

*This is a storage plugin for [Errbot](https://errbot.io/)
allowing you to use SQL databases as persistent storage via [SQLAlchemy](https://www.sqlalchemy.org/).*

It supports SQLAlchemy-compatible databases including PostgreSQL, MySQL, MariaDB, SQLite,
Microsoft SQL Server, Oracle, Firebird, Sybase, IBM DB2, and Amazon Redshift.


Installation
------------

### Using `pip` (entry point package)

```bash
pip install git+https://github.com/errbotio/err-storage-sql.git
```

Errbot will automatically discover the storage plugin via the `errbot.backend_plugins` entry point.

### Using `BOT_EXTRA_STORAGE_PLUGINS_DIR`

Clone this repository and install its runtime dependencies:

```bash
git clone https://github.com/errbotio/err-storage-sql.git /path/to/err-storage-sql
pip install -r /path/to/err-storage-sql/requirements.txt
```

Then point `BOT_EXTRA_STORAGE_PLUGINS_DIR` to the cloned repository in your `config.py`.

### Database Driver

Install the SQLAlchemy dialect/driver for your chosen database (for example, `psycopg` for PostgreSQL
or `pymysql` for MySQL). SQLite works out of the box with Python's standard library.
See the [SQLAlchemy Dialects documentation](https://docs.sqlalchemy.org/en/latest/dialects/) for details.


Configuration & Usage
---------------------

Add the following to your Errbot `config.py`:

```python
STORAGE = "SQL"
STORAGE_CONFIG = {
    "data_url": "postgresql://scott:tiger@localhost/test",
    # Optional connection pool settings for non-SQLite databases:
    # "connection_recycle": 1800,
    # "connection_ping": True,
}

# Only needed if installed from a local checkout instead of via pip:
# BOT_EXTRA_STORAGE_PLUGINS_DIR = "/path/to/err-storage-sql"
```

For quick local testing with SQLite:

```python
STORAGE = "SQL"
STORAGE_CONFIG = {
    "data_url": "sqlite:///errbot.db",
}
```

Start your bot in text mode to verify the configuration:

```bash
errbot -T
```

If you want to migrate from the default local Shelf storage to SQL, back up your data with `STORAGE`
commented out and restore it after enabling `STORAGE = "SQL"`.


Testing & Development
---------------------

Requires Python 3.12 or newer.

1. Create a virtual environment and install the plugin with development dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install ".[dev]"
   ```

2. Run the test suite:

   ```bash
   pytest -v
   ```

3. Run linting, import sorting, and formatting checks (or install the git pre-commit hook):

   ```bash
   ruff check .
   ruff format --check .
   ```

   To run checks automatically before every commit:

   ```bash
   pre-commit install
   pre-commit run --all-files
   ```
