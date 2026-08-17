# CKAN maintenance scripts

The standalone scripts take credentials from the process environment. They do
not load `.env` files and do not require `python-dotenv`.

Keep the real environment file outside this repository, restrict its file
permissions, and load it into the shell before running a script:

```bash
set -a
. /etc/ckan/maintenance.env
set +a
python ckan-python-scripts/prod/harvester_run.py
```

The harvester runner requires `CKAN_URL`, `CKAN_API_TOKEN`, and
`CKAN_SOURCE_ID`. Database utilities use standard libpq variables such as
`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `PGPASSWORD`.

Never put real values in `.env.example`. Tokens previously committed to this
repository must be revoked and replaced. Removing them from current files does
not remove them from Git history; history cleanup is a separate, coordinated
operation and is intentionally outside this task.
