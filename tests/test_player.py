"""Which source _resolve_video_url picks for a video. S3 is stubbed."""
from types import SimpleNamespace

import pytest

SERVER = "https://videos.test/"
IAURL = "https://archive.org/download/youtube-"
UNAVAILABLE = SERVER + "unavailable/unavailable"


# legacy attribute -> ytac attribute; kwargs use the legacy names
RENAMED = {"exists_ac": "ac_exists", "exists_ia": "ia_exists", "dark_ia": "ia_dark",
           "restricted_ia": "ia_restricted", "loggedin_ia": "ia_loggedin",
           "novideo_ia": "ia_novideo", "thumbnail": "thumbnail_ytdlp"}


def video(**kw):
    """A fake MvVideo that answers to both schemas' attribute names."""
    base = dict(exists_ac=None, exists_ia=None, dark_ia=None, restricted_ia=None,
                loggedin_ia=None, novideo_ia=None, videofile=None, thumbnail=None,
                extractor_data="abc")
    base.update(kw)
    base.update({new: base[old] for old, new in RENAMED.items()})
    return SimpleNamespace(**base)


@pytest.fixture()
def resolve(app, monkeypatch):
    import alt2.video

    def run(v, s3=False):
        def s3_check(_):
            if isinstance(s3, Exception):
                raise s3
            return s3
        monkeypatch.setattr(alt2.video, "check_ac_object_exists", s3_check)
        with app.app_context():
            return alt2.video._resolve_video_url(v, "abc")
    return run


def test_own_storage_when_object_exists(resolve):
    assert resolve(video(exists_ac=True), s3=True) == SERVER + "abc/abc"


def test_exists_ac_but_object_missing_falls_through(resolve):
    assert resolve(video(exists_ac=True, exists_ia=False), s3=False) == UNAVAILABLE


def test_s3_error_is_treated_as_missing(resolve):
    assert resolve(video(exists_ac=True, exists_ia=False), s3=OSError()) == UNAVAILABLE


@pytest.mark.parametrize("flag", ["dark_ia", "restricted_ia", "loggedin_ia", "novideo_ia"])
def test_ia_restrictions_are_unavailable(resolve, flag):
    assert resolve(video(**{flag: True, "exists_ia": True})) == UNAVAILABLE


def test_videofile_builds_ia_download_url(resolve):
    assert resolve(video(videofile="clip.mp4", exists_ia=True)) == IAURL + "abc/clip"


def test_exists_ia_false_is_unavailable(resolve):
    assert resolve(video(exists_ia=False)) == UNAVAILABLE


@pytest.mark.parametrize("exists_ia", [None, True])
def test_no_filename_and_no_usable_image_is_unavailable(resolve, exists_ia):
    # archive.org is never asked: the IA pass of ytac stores the filename
    assert resolve(video(exists_ia=exists_ia)) == UNAVAILABLE


@pytest.mark.parametrize("thumbnail", ["https://i.ytimg.com/vi/abc/hq.jpg", "maxresdefault.jpg"])
def test_youtube_thumbnail_is_not_a_filename(resolve, thumbnail):
    assert resolve(video(exists_ia=True, thumbnail=thumbnail)) == UNAVAILABLE


def test_image_name_gives_the_ia_file_when_there_is_no_videofile(resolve):
    assert resolve(video(exists_ia=True, thumbnail="abc.webp")) == IAURL + "abc/abc"
