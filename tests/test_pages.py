"""Smoke tests: the main pages render and show the seeded data."""
import pytest
from sqlalchemy import text

from tests import seed

ALPHA = "UCaaaaaaaaaaaaaaaaaaaaaa"
BETA = "UCbbbbbbbbbbbbbbbbbbbbbb"


@pytest.mark.parametrize("path", [
    "/", "/new", "/popular", "/newest", "/feed",
    "/channel/", "/channel/deleted", f"/channel/{ALPHA}", f"/channel/{BETA}",
    "/category/", "/about/", "/search?q=deleted",
])
def test_page_renders(client, path):
    assert client.get(path).status_code == 200


def test_home_lists_archived_deleted_videos_only(client):
    html = client.get("/").get_data(as_text=True)
    assert "Deleted, on IA" in html
    assert "Deleted, on our storage" in html
    # live, or deleted but archived nowhere: prod's mv_video excludes both
    assert "Live video" not in html
    assert "Deleted, nowhere" not in html


def test_channel_page_shows_channel(client):
    html = client.get(f"/channel/{ALPHA}").get_data(as_text=True)
    assert "Alpha Channel" in html


def test_search_finds_by_title(client):
    html = client.get("/search?q=storage").get_data(as_text=True)
    assert "Deleted, on our storage" in html
    assert "Deleted, on IA" not in html


def test_watch_page_renders_for_archived_video(client, monkeypatch):
    r = client.get("/watch?v=vid_ia_00002")
    assert r.status_code == 200
    assert "Deleted, on IA" in r.get_data(as_text=True)


@pytest.mark.parametrize("path", [
    "/watch",                       # no id
    "/watch?v=vid_gone_0004",       # not in mv_video
    "/watch?v=does_not_exist",
])
def test_watch_404(client, path):
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/test1", "/test2"])
def test_removed_scratch_routes_stay_gone(client, path):
    """/test1 and /test2 were hardcoded demo players, removed as dead code."""
    assert client.get(path).status_code == 404


def test_old_latest_urls_redirect_to_default(client):
    r = client.get("/latest")
    assert r.status_code == 301 and r.headers["Location"].endswith("/")
    r = client.get("/latest/page/2")
    assert r.status_code == 301 and r.headers["Location"].endswith("/page/2")


def test_sort_nav_order_and_urls(client):
    html = client.get("/").get_data(as_text=True)
    nav = html[html.index("sort-nav-item"):]
    assert nav.index('href="/"') < nav.index('href="/newest"') < nav.index('href="/popular"')


def test_counts_in_an_old_session_are_refreshed(client):
    keys = ("videocount", "channelcount", "delchannelcount", "playlistcount",
            "usercount", "archivechannelcount")
    with client.session_transaction() as s:
        s.update({key: 999999 for key in keys})
    assert client.get("/").status_code == 200
    assert client.get("/playlist/").status_code == 200
    assert client.get("/about/").status_code == 200
    with client.session_transaction() as s:
        assert [key for key in keys if s[key] == 999999] == []


@pytest.mark.writes
def test_video_without_title_renders(client, engine):
    with engine.begin() as con:
        con.execute(text("UPDATE video SET title = NULL WHERE extractor_data = 'vid_ia_00002'"))
    seed.refresh_matviews(engine)
    assert client.get("/").status_code == 200
    assert client.get("/watch?v=vid_ia_00002").status_code == 200


FILES_LINK = f'href="https://pub.altcensored.com/files/#{ALPHA}"'


class FakeIndex:
    def __init__(self, *ids, files=3):
        self.entries = [{"id": i, "files": files} for i in ids]

    def raise_for_status(self):
        pass

    def json(self):
        return self.entries


@pytest.fixture()
def files_index(monkeypatch):
    """files_index(get) puts the real lookup back, with requests.get stubbed."""
    import alt2.channel
    import alt2.util

    def use(get):
        monkeypatch.setattr(alt2.channel, "channel_files_url", alt2.util.channel_files_url)
        monkeypatch.setattr(alt2.util.requests, "get", get)
    return use


@pytest.mark.parametrize("path", [f"/channel/{ALPHA}", f"/channel/{ALPHA}/popular"])
def test_channel_with_files_has_download_icon(client, files_index, path):
    files_index(lambda *a, **k: FakeIndex(ALPHA))
    assert FILES_LINK in client.get(path).get_data(as_text=True)


def test_channel_without_files_has_no_download_icon(client, files_index):
    files_index(lambda *a, **k: FakeIndex(BETA))
    assert "ion-md-download" not in client.get(f"/channel/{ALPHA}").get_data(as_text=True)


def test_channel_with_no_files_has_no_download_icon(client, files_index):
    files_index(lambda *a, **k: FakeIndex(ALPHA, files=0))
    assert "ion-md-download" not in client.get(f"/channel/{ALPHA}").get_data(as_text=True)


def test_channel_page_survives_unreachable_files_index(client, files_index, monkeypatch):
    import requests
    from alt2.cache import cache
    stored = []
    monkeypatch.setattr(cache, "set", lambda key, value, timeout=None: stored.append((key, value, timeout)))

    def down(*a, **k):
        raise requests.ConnectionError("down")
    files_index(down)
    r = client.get(f"/channel/{ALPHA}")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "Alpha Channel" in html
    assert "ion-md-download" not in html
    assert ("channel_files_ids", set(), 300) in stored


@pytest.mark.parametrize("anchor", ["faq", "privacy", "kodi"])
def test_footer_and_kodi_anchors_exist(client, anchor):
    html = client.get("/about/").get_data(as_text=True)
    assert f'id="{anchor}"' in html
    if anchor != "kodi":
        assert f'href="/about/#{anchor}"' in html
