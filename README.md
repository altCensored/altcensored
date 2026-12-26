# altCensored

Flask and Postgresql based altcensored.com website.

Production runs behind an nginx server with the included gunicorn as the Flask app server, without Docker.


## Try it with Docker

    git clone https://github.com/altCensored/altcensored.git
    cd altcensored
    docker compose up

Wait for `Ready` from the `setup` service, then open http://127.0.0.1:8081. It loads the sample data, and you can log in as `demo` / `demo`. Videos play from archive.org, and thumbnails load through altcensored.com.

This is for trying and developing the site, not for running it publicly: it uses Flask's development server and fixed passwords. Changes to the code show up without a rebuild. After changing `requirements.txt`, run `docker compose up --build`. `docker compose down -v` removes the database.

The rest of this file sets the site up without Docker.

## Requirements

- Python 3.12 or later
- PostgreSQL with the [pg_search](https://github.com/paradedb/paradedb) extension (production runs PostgreSQL 18 and pg_search 0.27.1)
- Redis on localhost, or set `CACHE_REDIS_HOST`

The database layout comes from the [ytac](https://github.com/altCensored/ytac) package, which also adds channels and videos.

## Setup

1. Create an empty database, then add the extension as a PostgreSQL superuser. Do this before step 3: without it no search indexes are built, and search needs them.

        createdb -O youruser ytac
        psql -d ytac -c 'CREATE EXTENSION pg_search CASCADE;'

2. Install the packages. `yt-dlp` is needed by the `ytac` command.

        python3 -m venv venv && . venv/bin/activate
        pip install -r requirements.txt "yt-dlp[default]"

3. Create the tables and views.

        export YTAC_DATABASE_URL=postgresql://user:pass@localhost/ytac
        ytac init --create-views
        psql -d ytac -f translation.sql   # menu labels; the site returns errors without them

4. Run the site at http://127.0.0.1:5000. `--debug` allows plain http, so use it for local development only.

        export ALTC_DATABASE_URL=postgresql+psycopg2://user:pass@localhost/ytac
        export ALTC_SECRET_KEY=change-me
        export ALTC_LOGGEDIN_SECRET=change-me-too
        flask --app alt2 run --debug

5. Optional: load sample data, a few channels and videos as altcensored.com shows them. Run this after step 3, with `YTAC_DATABASE_URL` still set. Videos play from archive.org, and thumbnails load through altcensored.com. It also adds a playlist and an account, `demo` / `demo`, to try the logged-in pages. That password is public, so never load the sample on a site that others can reach.

        psql -d ytac -f sample_data.sql
        ytac refresh

The user named `admin` is the administrator and gets the admin pages. Register that name yourself before you let anyone else reach the site.

To add content, see `ytac channel add` and `ytac sync` in the [ytac README](https://github.com/altCensored/ytac#readme), then run `ytac refresh` to update the views. The admin buttons that run `ytac-archive` need that package, which is private.

admin @ altcensored .com | altcensored @ protonmail .com