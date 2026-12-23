"""Test harness: real app, real PostgreSQL, small seeded dataset.

Set ALTC_TEST_DATABASE_URL to a *dedicated* database whose name contains
``test``. The suite drops and recreates every table in it, so it refuses
anything else. Use the explicit ``postgresql+psycopg2://`` form.

Redis is not used: the cache is a NullCache and the limiter is in memory,
so a run never touches the Redis DB 1 that a deployed app on the same host
uses.
"""
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

TEST_URL = os.environ.get("ALTC_TEST_DATABASE_URL")


def pytest_configure(config):
    if not TEST_URL:
        raise pytest.UsageError("ALTC_TEST_DATABASE_URL is not set")
    name = make_url(TEST_URL).database or ""
    if "test" not in name:
        raise pytest.UsageError(
            f"refusing to run: database {name!r} does not contain 'test'")
    # config.py reads these at import time, so set them before alt2 loads
    os.environ["ALTC_DATABASE_URL"] = TEST_URL
    os.environ["ALTC_SECRET_KEY"] = "test-secret-key"
    os.environ["ALTC_LOGGEDIN_SECRET"] = "test-loggedin-secret"
    os.environ["RANDOM_VALUE"] = "testvalue"
    os.environ["CACHE_REDIS_HOST"] = "localhost"
    os.environ["VIDEOSERVER_URL"] = "https://videos.test/"


def pytest_collection_modifyitems(config, items):
    """One run covers one schema: skip tests marked for the other backend."""
    from tests.seed import BACKEND
    other = "ytac" if BACKEND == "legacy" else "legacy"
    skip = pytest.mark.skip(reason=f"{other}-only test, backend is {BACKEND}")
    for item in items:
        if other in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def engine():
    from alt2 import models  # noqa: F401  registers every table on Base
    eng = create_engine(TEST_URL)
    from tests import seed
    seed.setup(eng)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def app(engine):
    from alt2 import create_app
    from alt2.cache import cache
    cache.config["CACHE_TYPE"] = "NullCache"
    return create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "RATELIMIT_ENABLED": False,
        "RATELIMIT_STORAGE_URI": "memory://",
        "SERVER_NAME": None,
    })


@pytest.fixture()
def client(app):
    # the app redirects to https unless told the request already was
    c = app.test_client()
    c.environ_base["HTTP_X_FORWARDED_PROTO"] = "https"
    c.environ_base["HTTP_HOST"] = "altcensored.com"
    return c


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """The player logic calls S3. Fail loudly instead of going out; a test that
    needs it stubs it (monkeypatch.setattr again)."""
    def boom(*a, **k):
        raise AssertionError("unexpected network call in test")
    import alt2.video
    monkeypatch.setattr(alt2.video, "check_ac_object_exists", boom)
    # the channel page reads the published files index; no channel has files here
    import alt2.channel
    monkeypatch.setattr(alt2.channel, "channel_files_url", lambda channel_id: None)


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    """Capture outgoing mail instead of sending it. Tests read it as a list of
    (args, kwargs) calls to send_email."""
    sent = []
    import alt2.auth.email
    monkeypatch.setattr(alt2.auth.email, "send_email",
                        lambda *a, **k: sent.append((a, k)))
    return sent


@pytest.fixture(autouse=True)
def _reseed_after_writes(request):
    """Tests marked ``writes`` get a pristine database again afterwards. A
    re-seed costs about a second, which is cheaper than being clever."""
    yield
    if request.node.get_closest_marker("writes"):
        from tests import seed
        seed.setup(request.getfixturevalue("engine"))


def login(client, username="alice", password=None, **extra):
    """Log in through the real /auth/login form, so the session is built by the
    app's own code on either schema. The GET comes first because
    login_user_altcen needs the session['navtabs'] a rendered page creates; a
    cold POST raises KeyError (browsers never send one)."""
    from tests.seed import PASSWORD
    client.get("/auth/login")
    return client.post("/auth/login",
                       data=dict(username=username,
                                 password=password or PASSWORD, **extra))


@pytest.fixture()
def user_client(client):
    assert login(client, "alice").status_code == 302
    return client


@pytest.fixture()
def admin_client(client):
    assert login(client, "admin").status_code == 302
    return client


@pytest.fixture(autouse=True)
def shell(monkeypatch):
    """The admin views shell out (local_command, ssh_command). Record the
    commands instead of running them, on every test, so nothing here can touch
    the host."""
    ran = []
    import alt2.admin
    import alt2.util
    for mod in (alt2.admin, alt2.util):
        monkeypatch.setattr(mod, "local_command",
                            lambda cmds, timeout=30: ran.extend(cmds))
        monkeypatch.setattr(mod, "ssh_command",
                            lambda host, cmds, user="root": ran.extend(cmds))
    return ran


@pytest.fixture()
def sql(engine):
    """sql("select ...", k=v) -> list of row tuples, for asserting DB state."""
    from sqlalchemy import text

    def run(query, **params):
        with engine.connect() as c:
            return [tuple(r) for r in c.execute(text(query), params)]
    return run


def flashes(client):
    """Flash messages queued in the session as (category, message) pairs."""
    with client.session_transaction() as s:
        return [tuple(f) for f in s.get("_flashes", [])]
