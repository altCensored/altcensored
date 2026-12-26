"""Public API v1: keys, monthly credits, video / channel / availability endpoints."""
import re

import pytest
from sqlalchemy import select, text

from tests.conftest import login

KEY_RE = re.compile(r"ac_\d+_\d+_[0-9a-f]{32}")
CHAN_A = "UCaaaaaaaaaaaaaaaaaaaaaa"
CHAN_B = "UCbbbbbbbbbbbbbbbbbbbbbb"


class FakeRedis:
    """Just the calls alt2.api makes, in memory."""
    def __init__(self):
        self.data = {}
        self.expires = {}

    def incrby(self, key, n):
        self.data[key] = self.data.get(key, 0) + n
        return self.data[key]

    def decrby(self, key, n):
        return self.incrby(key, -n)

    def incr(self, key):
        return self.incrby(key, 1)

    def expire(self, key, secs):
        self.expires[key] = secs

    def get(self, key):
        return self.data.get(key)

    def expireat(self, key, when):
        self.expires[key] = when


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    import alt2.api
    r = FakeRedis()
    monkeypatch.setattr(alt2.api, "_redis", lambda: r)
    return r


def _credits(r):
    return [v for k, v in r.data.items() if k.startswith("apicred:")]


def _reqs(r):
    return {k.split(":")[1]: v for k, v in r.data.items() if k.startswith("apireq:")}


def _user_id(sql, name):
    return sql("select id from altcen_user where username=:n", n=name)[0][0]


def _key_for(app, sql, name="alice", version=1):
    """A key for a seeded user, with the matching version stored in settings."""
    from alt2 import api
    from alt2.database import db_session
    from alt2.models import User
    uid = _user_id(sql, name)
    with app.app_context():
        user = db_session.get(User, uid)
        user.settings = {**user.settings, "api_key_version": version}
        db_session.commit()
        db_session.remove()
        return api.make_key(uid, version)


@pytest.fixture()
def key(app, sql, request):
    request.node.add_marker(pytest.mark.writes)
    return _key_for(app, sql)


def get(client, path, key=None, **kw):
    headers = {"X-API-Key": key} if key else {}
    return client.get(path, headers=headers, **kw)


# --- key format ---------------------------------------------------------------

def test_credits_use_their_own_redis_db(app):
    assert app.config["API_REDIS_DB"] == 0 != app.config["CACHE_REDIS_DB"]


def test_key_roundtrip_and_tamper(app):
    from alt2 import api
    with app.app_context():
        k = api.make_key(7, 3)
        assert KEY_RE.fullmatch(k)
        assert api.parse_key(k) == (7, 3)
        assert api.parse_key(k[:-1] + ("0" if k[-1] != "0" else "1")) is None
        assert api.parse_key(k.replace("ac_7_", "ac_8_")) is None
        assert api.parse_key(k.replace("_3_", "_4_")) is None
        for bad in ("", "x", "ac_", "ac_1_1_", "ac_a_b_c", None):
            assert api.parse_key(bad) is None


# --- authentication -----------------------------------------------------------

def test_no_key_is_401(client):
    r = get(client, "/api/v1/videos?id=vid_ia_00002")
    assert r.status_code == 401
    assert r.get_json()["message"]


def test_garbage_key_is_401_without_touching_db(client, monkeypatch):
    import alt2.api
    monkeypatch.setattr(alt2.api, "db_session", None)  # any DB access would raise
    r = get(client, "/api/v1/videos?id=vid_ia_00002", key="ac_1_1_" + "0" * 32)
    assert r.status_code == 401


def test_valid_key_works(client, key):
    assert get(client, "/api/v1/videos?id=vid_ia_00002", key).status_code == 200


@pytest.mark.writes
def test_unverified_user_key_is_refused(client, app, sql):
    k = _key_for(app, sql, "newbie")
    assert get(client, "/api/v1/videos?id=vid_ia_00002", k).status_code == 401


@pytest.mark.writes
def test_regenerated_key_kills_the_old_one(client, app, sql):
    old = _key_for(app, sql, version=1)
    new = _key_for(app, sql, version=2)
    assert get(client, "/api/v1/videos?id=vid_ia_00002", old).status_code == 401
    assert get(client, "/api/v1/videos?id=vid_ia_00002", new).status_code == 200


# --- credits ------------------------------------------------------------------

def test_credit_headers_and_decrement(client, key, app):
    limit = app.config["API_MONTHLY_CREDITS"]
    assert limit == 1000
    r1 = get(client, "/api/v1/videos?id=vid_ia_00002", key)
    r2 = get(client, "/api/v1/videos?id=vid_ia_00002", key)
    assert r1.headers["X-API-Credit-Cost"] == "1"
    assert r1.headers["X-API-Credits-Remaining"] == str(limit - 1)
    assert r2.headers["X-API-Credits-Remaining"] == str(limit - 2)
    assert re.fullmatch(r"\d{4}-\d{2}-01T00:00:00Z", r1.headers["X-API-Credits-Reset"])


def test_429_at_quota_and_not_charged(client, key, app, fake_redis, monkeypatch):
    monkeypatch.setitem(app.config, "API_MONTHLY_CREDITS", 2)
    assert get(client, "/api/v1/videos?id=vid_ia_00002", key).status_code == 200
    assert get(client, "/api/v1/videos?id=vid_ia_00002", key).status_code == 200
    r = get(client, "/api/v1/videos?id=vid_ia_00002", key)
    assert r.status_code == 429
    body = r.get_json()
    assert (body["cost"], body["used"], body["limit"], body["remaining"]) == (1, 2, 2, 0)
    assert body["reset_at"].endswith("Z")
    assert _credits(fake_redis) == [2]  # the refused call was given back


def test_redis_down_is_503(client, key, monkeypatch):
    import alt2.api

    class Down:
        def incrby(self, *a):
            raise ConnectionError("redis is down")
    monkeypatch.setattr(alt2.api, "_redis", lambda: Down())
    assert get(client, "/api/v1/videos?id=vid_ia_00002", key).status_code == 503


def test_bad_request_costs_nothing(client, key, fake_redis):
    ids = ",".join(f"v{i}" for i in range(51))
    assert get(client, f"/api/v1/videos?id={ids}", key).status_code == 400
    assert get(client, "/api/v1/videos", key).status_code == 400
    assert fake_redis.data == {}


# --- videos -------------------------------------------------------------------

def test_videos_fields_and_availability(client, key):
    r = get(client, "/api/v1/videos?id=vid_ac_00003,vid_ia_00002", key)
    assert r.status_code == 200
    vids = r.get_json()
    assert [v["id"] for v in vids] == ["vid_ac_00003", "vid_ia_00002"]  # request order
    ac, ia = vids
    for v in vids:
        assert {"id", "title", "uploaddate", "duration", "channelid", "channelname",
                "deleted", "deleteddate", "limited", "ac", "ia", "watch"} <= set(v)
        assert v["watch"].endswith("/watch?v=" + v["id"])
        assert v["channelid"] == CHAN_A
    assert ia["ia"] == {"available": True} and ia["ac"] == {"available": False}
    assert ac["ac"] == {"available": True}


def test_videos_unknown_and_hidden_are_omitted(client, key):
    # vid_live_0001 and vid_gone_0004 never reach mv_video, so the site does not show them either
    r = get(client, "/api/v1/videos?id=nope,vid_live_0001,vid_gone_0004,vid_ia_00002,vid_ia_00002", key)
    assert [v["id"] for v in r.get_json()] == ["vid_ia_00002"]


def test_videos_optional_columns(client, key):
    base = get(client, "/api/v1/videos?id=vid_ia_00002", key).get_json()[0]
    for c in ("description", "category", "viewcount", "tags"):
        assert c not in base
    r = get(client, "/api/v1/videos?id=vid_ia_00002&columns=description,category,viewcount,tags", key)
    v = r.get_json()[0]
    assert {"description", "category", "viewcount", "tags"} <= set(v)
    assert get(client, "/api/v1/videos?id=vid_ia_00002&columns=videofile", key).status_code == 400


def test_videos_cap_is_50(client, key):
    ids = ",".join(f"v{i}" for i in range(50))
    assert get(client, f"/api/v1/videos?id={ids}", key).status_code == 200


# --- play ---------------------------------------------------------------------

def test_play_returns_the_player_address(client, key, app, fake_redis, monkeypatch):
    import alt2.video
    monkeypatch.setattr(alt2.video, "check_ac_object_exists", lambda vid: True)
    ia = get(client, "/api/v1/videos/vid_ia_00002/play", key)
    ac = get(client, "/api/v1/videos/vid_ac_00003/play", key)
    assert ia.status_code == ac.status_code == 200
    assert ia.get_json() == {"id": "vid_ia_00002",
                             "url": app.config["IARCHIVEURL"] + "vid_ia_00002/vid_ia_00002"}
    assert ac.get_json() == {"id": "vid_ac_00003",
                             "url": app.config["VIDEOSERVER_URL"] + "vid_ac_00003/vid_ac_00003"}
    assert ia.headers["X-API-Credit-Cost"] == "1"
    assert _credits(fake_redis) == [2] and _reqs(fake_redis) == {"play": 2}


def test_play_unavailable_or_unknown_is_404_and_free(client, key, fake_redis, monkeypatch):
    import alt2.video
    monkeypatch.setattr(alt2.video, "check_ac_object_exists", lambda vid: False)
    # vid_ac_00003 is flagged as ours but not in storage, and has no IA file
    for vid in ("vid_ac_00003", "vid_gone_0004", "nope"):
        assert get(client, f"/api/v1/videos/{vid}/play", key).status_code == 404, vid
    assert fake_redis.data == {}


def test_play_needs_a_key(client):
    assert client.get("/api/v1/videos/vid_ia_00002/play").status_code == 401


# --- channels -----------------------------------------------------------------

def test_channels_include_removed(client, key):
    r = get(client, f"/api/v1/channels?id={CHAN_B},{CHAN_A},UCnope", key)
    assert r.status_code == 200
    chans = r.get_json()
    assert [c["id"] for c in chans] == [CHAN_B, CHAN_A]
    b, a = chans
    assert b["name"] == "Beta Channel" and b["deleted"] is True
    assert a["name"] == "Alpha Channel" and a["deleted"] is False
    for c in chans:
        assert {"id", "name", "handle", "joindate", "subcount", "totalviewcount",
                "videocount", "lastvideodate", "deleted", "deleteddate",
                "deletedreason", "limited"} <= set(c)
        for hidden in ("total", "archived", "archive_full", "archive_part", "delta", "url"):
            assert hidden not in c


def test_channel_videocount_is_what_we_serve(client, key):
    chans = {c["id"]: c for c in get(client, f"/api/v1/channels?id={CHAN_A},{CHAN_B}", key).get_json()}
    for cid in (CHAN_A, CHAN_B):
        pages = get(client, f"/api/v1/channels/{cid}/videos", key).get_json()
        assert chans[cid]["videocount"] == len(pages)
    assert chans[CHAN_A]["videocount"] == 2 and chans[CHAN_B]["videocount"] == 0


def test_channels_cap_is_20(client, key):
    ids = ",".join(f"UC{i}" for i in range(21))
    assert get(client, f"/api/v1/channels?id={ids}", key).status_code == 400
    assert get(client, "/api/v1/channels", key).status_code == 400


def test_channels_optional_description(client, key):
    c = get(client, f"/api/v1/channels?id={CHAN_A}&columns=description", key).get_json()[0]
    assert "description" in c
    assert get(client, f"/api/v1/channels?id={CHAN_A}&columns=nope", key).status_code == 400


def test_channel_videos_and_pages(client, key, fake_redis):
    r = get(client, f"/api/v1/channels/{CHAN_A}/videos", key)
    assert r.status_code == 200
    assert r.headers["X-API-Credit-Cost"] == "1"
    ids = {v["id"] for v in r.get_json()}
    assert ids == {"vid_ia_00002", "vid_ac_00003"}
    assert all("ac" in v and "ia" in v for v in r.get_json())
    # past the end: empty list, still a page (and charged)
    r2 = get(client, f"/api/v1/channels/{CHAN_A}/videos?page=2", key)
    assert r2.status_code == 200 and r2.get_json() == []
    assert _credits(fake_redis) == [2]


def test_keyed_calls_are_counted_only_when_charged(client, key, app, fake_redis, monkeypatch):
    monkeypatch.setitem(app.config, "API_MONTHLY_CREDITS", 3)
    assert get(client, "/api/v1/videos?id=vid_ia_00002", key).status_code == 200
    assert get(client, "/api/v1/channels?id=" + CHAN_A, key).status_code == 200
    assert get(client, f"/api/v1/channels/{CHAN_A}/videos", key).status_code == 200
    assert _reqs(fake_redis) == {"videos": 1, "channels": 1, "channel_videos": 1}
    assert get(client, "/api/v1/videos?id=vid_ia_00002", key).status_code == 429  # refused: not counted
    assert get(client, "/api/v1/videos", key).status_code == 400  # bad request: not counted
    assert _reqs(fake_redis) == {"videos": 1, "channels": 1, "channel_videos": 1}
    assert _credits(fake_redis) == [3]


def test_channel_videos_unknown_channel_404(client, key, fake_redis):
    assert get(client, "/api/v1/channels/UCnope/videos", key).status_code == 404
    assert fake_redis.data == {}


def test_channel_videos_bad_page_is_400(client, key):
    for p in ("0", "-1", "x"):
        assert get(client, f"/api/v1/channels/{CHAN_A}/videos?page={p}", key).status_code == 400


# --- lists --------------------------------------------------------------------

def _listed(client, key, path):
    r = get(client, path, key)
    assert r.status_code == 200, (path, r.get_json())
    return [x["id"] for x in r.get_json()]


def test_video_lists_match_the_site_order(client, key, app):
    from alt2 import util
    with app.app_context():
        newest = [v.extractor_data for v in util.videos_newest(50, 0)]
        popular = [v.extractor_data for v in util.videos_popular(50, 0)]
        latest = [v.extractor_data for v in util.videos_latest(50, 0)]
        trending = [v.extractor_data for v in util.videos_trending(50, 0)]
    assert newest and popular
    assert _listed(client, key, "/api/v1/videos/list") == newest
    assert _listed(client, key, "/api/v1/videos/list?sort=newest") == newest
    assert _listed(client, key, "/api/v1/videos/list?sort=popular") == popular
    assert _listed(client, key, "/api/v1/videos/list?sort=latest") == latest
    assert _listed(client, key, "/api/v1/videos/list?sort=trending") == trending


def test_channel_list_leaves_out_channels_without_videos(client, key):
    # CHAN_B holds no video the site shows
    for sort in ("latest", "newest", "popular"):
        assert _listed(client, key, f"/api/v1/channels/list?sort={sort}") == [CHAN_A]
    assert get(client, "/api/v1/channels/list", key).get_json()[0]["videocount"] == 2


def test_channel_list_deleted(client, key, engine):
    from tests import seed

    def set_deleted(value):
        with engine.begin() as con:
            con.execute(text("UPDATE source SET deleted = :v WHERE extractor_data = :id"),
                        {"v": value, "id": CHAN_A})
        seed.refresh_matviews(engine)

    # CHAN_B is deleted but holds no video the site shows
    assert _listed(client, key, "/api/v1/channels/list?deleted=1") == []
    set_deleted(True)
    try:
        for sort in ("latest", "newest", "popular"):
            assert _listed(client, key, f"/api/v1/channels/list?sort={sort}&deleted=1") == [CHAN_A]
    finally:
        set_deleted(False)
    assert get(client, "/api/v1/channels/list?deleted=yes", key).status_code == 400


def test_channel_videos_sort(client, key):
    for sort in ("newest", "popular"):
        assert set(_listed(client, key, f"/api/v1/channels/{CHAN_A}/videos?sort={sort}")) == {"vid_ia_00002", "vid_ac_00003"}


def test_lists_page_and_bad_parameters(client, key, fake_redis):
    for p in ("/api/v1/videos/list", "/api/v1/channels/list", f"/api/v1/channels/{CHAN_A}/videos"):
        for bad in ("sort=oldest", "page=0", "page=x"):
            assert get(client, f"{p}?{bad}", key).status_code == 400, (p, bad)
    assert get(client, "/api/v1/channels/list?sort=trending", key).status_code == 400
    assert fake_redis.data == {}
    assert _listed(client, key, "/api/v1/videos/list?page=2") == []
    assert _listed(client, key, "/api/v1/channels/list?page=2") == []
    assert _credits(fake_redis) == [2]
    assert _reqs(fake_redis) == {"videos_list": 1, "channels_list": 1}


# --- playlists ----------------------------------------------------------------

def test_playlist_lists_and_videos(client, key):
    for path in ("/api/v1/playlists/list", "/api/v1/playlists/list?sort=popular", "/api/v1/playlists/mine"):
        rows = get(client, path, key).get_json()
        assert [(p["id"], p["videocount"], p["public"]) for p in rows] == [("plAliceOne01", 2, True)], path
    # stored as ia, ac: the site shows the last added first
    assert _listed(client, key, "/api/v1/playlists/plAliceOne01/videos") == ["vid_ac_00003", "vid_ia_00002"]
    assert _listed(client, key, "/api/v1/playlists/plAliceOne01/videos?page=2") == []


@pytest.mark.writes
def test_private_playlist_is_for_its_owner_only(client, app, sql, key, engine, fake_redis):
    from sqlalchemy import text
    with engine.begin() as c:
        c.execute(text("update playlist set public = false where hashid = 'plAliceOne01'"))
    other = _key_for(app, sql, "admin")
    path = "/api/v1/playlists/plAliceOne01/videos"
    assert get(client, path, other).status_code == 404
    assert get(client, "/api/v1/playlists/nope/videos", other).status_code == 404
    assert fake_redis.data == {}
    for p in ("/api/v1/playlists/list", "/api/v1/playlists/mine"):
        assert _listed(client, other, p) == []
    assert len(_listed(client, key, path)) == 2
    assert _listed(client, key, "/api/v1/playlists/mine") == ["plAliceOne01"]
    assert _listed(client, key, "/api/v1/playlists/list") == []


# --- thumbnails ---------------------------------------------------------------

def test_listings_give_thumbnails_only_when_asked(client, key):
    for path in ("/api/v1/videos/list", "/api/v1/channels/list", f"/api/v1/channels/{CHAN_A}/videos",
                 "/api/v1/playlists/plAliceOne01/videos"):
        assert "thumbnail" not in get(client, path, key).get_json()[0], path
        rows = get(client, path + "?columns=thumbnail,description", key).get_json()
        assert all(r["thumbnail"] and " " not in r["thumbnail"] and "description" in r for r in rows), path
        assert get(client, path + "?columns=videofile", key).status_code == 400, path
    playlist = get(client, "/api/v1/playlists/list", key).get_json()[0]
    assert playlist["thumbnail"]


# --- search -------------------------------------------------------------------

def test_search_counts_then_results(client, key):
    body = get(client, "/api/v1/search?q=deleted", key).get_json()
    assert (body["videos"], "results" in body) == (2, False)
    body = get(client, "/api/v1/search?q=deleted&type=videos", key).get_json()
    assert {v["id"] for v in body["results"]} == {"vid_ia_00002", "vid_ac_00003"}
    assert get(client, "/api/v1/search?q=deleted&type=videos&page=2", key).get_json()["results"] == []


def test_search_channels_and_playlists(client, key):
    body = get(client, "/api/v1/search?q=Alpha&type=channels", key).get_json()
    assert body["channels"] == 1 and [c["id"] for c in body["results"]] == [CHAN_A]
    # Beta holds no video the site shows
    assert get(client, "/api/v1/search?q=Beta&type=channels", key).get_json()["results"] == []
    body = get(client, "/api/v1/search?q=Alice&type=playlists", key).get_json()
    assert body["playlists"] == 1 and [p["id"] for p in body["results"]] == ["plAliceOne01"]


def test_search_bad_requests_cost_nothing(client, key, fake_redis):
    for bad in ("", "?q=", "?q=%20", "?q=x&type=users", "?q=x&page=0", "?q=" + "x" * 201):
        assert get(client, "/api/v1/search" + bad, key).status_code == 400, bad
    assert fake_redis.data == {}


# --- availability (no key) ----------------------------------------------------

def test_availability_needs_no_key_and_costs_nothing(client, fake_redis):
    r = client.get("/api/v1/availability/vid_ia_00002")
    assert r.status_code == 200
    body = r.get_json()
    assert set(body) == {"id", "ac", "ia", "watch"}
    assert body["ia"] == {"available": True}
    assert "X-API-Credit-Cost" not in r.headers
    assert not [k for k in fake_redis.data if k.startswith("apicred:")]


def test_availability_calls_are_counted_per_day(client, fake_redis):
    from datetime import datetime, timezone
    key = f"apireq:availability:{datetime.now(timezone.utc):%Y%m%d}"
    assert client.get("/api/v1/availability/vid_ia_00002").status_code == 200
    assert fake_redis.data == {key: 1}
    assert fake_redis.expires[key] == 40 * 86400
    assert client.get("/api/v1/availability/nope").status_code == 404
    assert fake_redis.data == {key: 2}


def test_availability_answers_when_redis_is_down(client, monkeypatch):
    import alt2.api

    class Down:
        def incr(self, *a):
            raise ConnectionError("redis is down")
    monkeypatch.setattr(alt2.api, "_redis", lambda: Down())
    assert client.get("/api/v1/availability/vid_ia_00002").status_code == 200
    assert client.get("/api/v1/availability/nope").status_code == 404


def test_availability_unknown_and_hidden_are_404(client):
    assert client.get("/api/v1/availability/nope").status_code == 404
    assert client.get("/api/v1/availability/vid_gone_0004").status_code == 404


def test_availability_matches_what_the_player_plays(client, app, monkeypatch):
    """Every video the site can show: the API's ac/ia answer must agree with the
    URL the player would pick (S3 check stubbed true)."""
    import alt2.video
    from alt2.database import db_session
    from alt2.models import MvVideo
    monkeypatch.setattr(alt2.video, "check_ac_object_exists", lambda vid: True)
    with app.app_context():
        rows = db_session.execute(select(MvVideo)).scalars().all()
        assert rows
        for v in rows:
            url = alt2.video._resolve_video_url(v, v.extractor_data)
            body = client.get(f"/api/v1/availability/{v.extractor_data}").get_json()
            if body["ac"]["available"]:
                assert url.startswith(app.config["VIDEOSERVER_URL"]), v.extractor_data
            elif body["ia"]["available"]:
                assert url.startswith(app.config["IARCHIVEURL"]), v.extractor_data
            else:
                assert url.endswith("unavailable/unavailable"), v.extractor_data
        db_session.remove()


@pytest.mark.parametrize("flag,reason", [("ia_dark", "dark"), ("ia_restricted", "restricted"),
                                         ("ia_loggedin", "loggedin"), ("ia_novideo", "novideo")])
def test_ia_problem_flags_give_a_reason(app, flag, reason):
    from alt2 import api
    from types import SimpleNamespace
    v = SimpleNamespace(ac_exists=False, ia_dark=False, ia_restricted=False, ia_loggedin=False,
                        ia_novideo=False, videofile="x.mp4", thumbnail_ytdlp=None)
    setattr(v, flag, True)
    assert api.availability(v)["ia"] == {"available": False, "reason": reason}
    v2 = SimpleNamespace(ac_exists=False, ia_dark=False, ia_restricted=False, ia_loggedin=False,
                         ia_novideo=False, videofile=None, thumbnail_ytdlp=None)
    assert api.availability(v2)["ia"] == {"available": False, "reason": "unknown"}
    v3 = SimpleNamespace(ac_exists=None, ia_dark=None, ia_restricted=None, ia_loggedin=None,
                         ia_novideo=None, videofile=None, thumbnail_ytdlp="abc.jpg")
    assert api.availability(v3) == {"ac": {"available": False}, "ia": {"available": True}}


@pytest.mark.parametrize("channel_id,deleted", [(CHAN_A, False), (CHAN_B, True)])
def test_channel_availability_needs_no_key(client, fake_redis, channel_id, deleted):
    r = client.get(f"/api/v1/availability/channel/{channel_id}")
    assert r.status_code == 200
    body = r.get_json()
    assert set(body) == {"id", "url", "deleted"}
    assert (body["id"], body["deleted"]) == (channel_id, deleted)
    assert body["url"].endswith("/channel/" + channel_id)
    assert _reqs(fake_redis) == {"availability_channel": 1}
    assert not _credits(fake_redis)


def test_channel_availability_matches_the_channel_page(client):
    for channel_id in (CHAN_A, CHAN_B, CHAN_A.lower(), "UC" + "z" * 22):
        r = client.get(f"/api/v1/availability/channel/{channel_id}")
        assert r.status_code == client.get(f"/channel/{channel_id}").status_code, channel_id
        assert r.is_json


# --- no file names or URLs leak -----------------------------------------------

def test_no_file_urls_or_names_in_any_response(client, key):
    paths = ["/api/v1/videos?id=vid_ia_00002,vid_ac_00003&columns=description,category,viewcount,tags",
             f"/api/v1/channels?id={CHAN_A},{CHAN_B}&columns=description",
             f"/api/v1/channels/{CHAN_A}/videos",
             "/api/v1/availability/vid_ia_00002", "/api/v1/availability/vid_ac_00003"]
    for p in paths:
        text = get(client, p, key).get_data(as_text=True)
        for bad in ("videofile", "archive.org", "videos.test", "download", ".mp4", ".webm", ".mkv"):
            assert bad not in text, (p, bad)


# --- key page (settings/update_user) -------------------------------------------

@pytest.mark.writes
def test_create_key_shows_it_once(client):
    login(client, "alice")
    r = client.get("/settings/update_user")
    assert r.status_code == 200 and KEY_RE.search(r.get_data(as_text=True)) is None
    assert "API-Keys" in r.get_data(as_text=True)
    r = client.post("/settings/api_key", follow_redirects=True)
    found = KEY_RE.findall(r.get_data(as_text=True))
    assert len(found) == 1
    # shown once: the next visit has no key
    assert KEY_RE.search(client.get("/settings/update_user").get_data(as_text=True)) is None
    # and it works
    assert get(client, "/api/v1/videos?id=vid_ia_00002", found[0]).status_code == 200


@pytest.mark.writes
def test_regenerate_gives_a_new_key_and_kills_the_old(client):
    login(client, "alice")
    k1 = KEY_RE.search(client.post("/settings/api_key", follow_redirects=True).get_data(as_text=True)).group()
    k2 = KEY_RE.search(client.post("/settings/api_key", follow_redirects=True).get_data(as_text=True)).group()
    assert k1 != k2
    assert get(client, "/api/v1/videos?id=vid_ia_00002", k1).status_code == 401
    assert get(client, "/api/v1/videos?id=vid_ia_00002", k2).status_code == 200


@pytest.mark.writes
def test_unverified_user_cannot_create_a_key(client, sql):
    login(client, "newbie")
    r = client.post("/settings/api_key", follow_redirects=True)
    assert KEY_RE.search(r.get_data(as_text=True)) is None
    assert sql("select settings ? 'api_key_version' from altcen_user where username='newbie'") == [(False,)]


def test_key_creation_needs_login(client):
    r = client.post("/settings/api_key")
    assert r.status_code == 302 and r.headers["Location"] == "/"


@pytest.mark.writes
def test_page_shows_usage(client, fake_redis):
    login(client, "alice")
    k = KEY_RE.search(client.post("/settings/api_key", follow_redirects=True).get_data(as_text=True)).group()
    get(client, "/api/v1/videos?id=vid_ia_00002", k)
    get(client, "/api/v1/videos?id=vid_ia_00002", k)
    page = client.get("/settings/update_user").get_data(as_text=True)
    assert "2 / 1000" in page


@pytest.mark.writes
def test_logout_and_site_settings_keep_the_key_version(client, sql):
    login(client, "alice")
    client.post("/settings/api_key")
    assert sql("select settings->>'api_key_version' from altcen_user where username='alice'") == [("1",)]
    client.get("/auth/logout")
    assert sql("select settings->>'api_key_version' from altcen_user where username='alice'") == [("1",)]
    login(client, "alice")
    client.get("/settings/update_site")
    from tests.test_settings import site_form
    assert client.post("/settings/update_site", data=site_form()).status_code == 302
    assert sql("select settings->>'api_key_version' from altcen_user where username='alice'") == [("1",)]


def test_about_has_accounts_and_api_sections(client):
    html = client.get("/about/").get_data(as_text=True)
    for text in ('id="accounts"', 'id="api"', "X-API-Key", "What you get", 'id="press-kit"', 'id="creator-guide"'):
        assert text in html


@pytest.mark.parametrize("lang,account_text,guide_text", [
    ("de", "Ein Konto ist optional.", "Bitte erwägen Sie"),
    ("es", "Una cuenta es opcional.", "Considera promover"),
    ("fr", "Un compte est facultatif.", "Pensez à promouvoir"),
    ("pt", "Uma conta é opcional.", "Considere divulgar"),
    ("nl", "Een account is optioneel.", "Overweeg om"),
    ("it", "Un account è facoltativo.", "Considera di promuovere"),
    ("sv", "Ett konto är valfritt.", "Överväg att sprida"),
])
def test_about_accounts_and_creator_guide_are_translated(client, lang, account_text, guide_text):
    html = client.get("/about/", headers={"Accept-Language": lang}).get_data(as_text=True)
    assert account_text in html and guide_text in html
    assert "%(" not in html  # every placeholder was filled
    assert 'href="/auth/register"' in html and 'href="/auth/reset_password_request"' in html
    assert "An account is optional" not in html


def test_about_privacy_guides_and_licenses_sit_under_faq(client):
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.depth, self.titles = [], {}, {}
            self.cur = None

        def handle_starttag(self, tag, attrs):
            if tag == "details":
                self.stack.append(dict(attrs).get("id"))
                self.depth[self.stack[-1] or f"n{len(self.depth)}"] = len(self.stack)
                self.cur = len(self.stack)
            if tag == "summary":
                self.cur = "summary"

        def handle_data(self, data):
            if self.cur == "summary" and data.strip():
                self.titles[data.strip()] = len(self.stack)
                self.cur = None

        def handle_endtag(self, tag):
            if tag == "details":
                self.stack.pop()

    p = P()
    p.feed(client.get("/about/").get_data(as_text=True))
    assert p.titles["Frequently Asked Questions"] == 1
    for t in ("Privacy Policy", "Creator Guide", "Press Kit", "JavaScript Licenses"):
        assert p.titles[t] == 2, t
    for t in ("User Accounts", "API"):
        assert p.titles[t] == 1, t
