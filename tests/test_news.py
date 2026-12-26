"""The news banner (widgets/news.html)."""


def test_news_banner_shows_until_switched_off(client, app, monkeypatch):
    monkeypatch.setitem(app.config, "NEWS", '<a href="/about/#kodi">Kodi add-on</a>')
    for path in ("/", "/about/", "/auth/login"):
        html = client.get(path).get_data(as_text=True)
        assert 'id="news"' in html and '<a href="/about/#kodi">Kodi add-on</a>' in html, path
    monkeypatch.setitem(app.config, "NEWS", None)
    assert 'id="news"' not in client.get("/").get_data(as_text=True)
