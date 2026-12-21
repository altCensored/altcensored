"""Helpers for the Internet Archive and own-storage files. Nothing is contacted."""
from types import SimpleNamespace

VID = "vid_live_0001"


def ia_item(files, identifier=f"youtube-{VID}"):
    return SimpleNamespace(item_metadata={"files": files} if files is not None else {},
                           identifier=identifier)


def f(name, source="original", fmt=None):
    d = {"name": name, "source": source}
    if fmt:
        d["format"] = fmt
    return d


# --- pure helpers ----------------------------------------------------------------

def test_check_video_files_prefers_original_with_known_extension():
    from alt2.services.archive import check_video_files
    item = ia_item([f("a.mp4", "derivative"), f("a.webm"), f("a.txt")])
    assert check_video_files(item) == "a.webm"
    assert check_video_files(ia_item([f("a.txt")])) is None


def test_ac_object_exist_lists_only_the_video_folder():
    # objects are <id>/<id>.<ext>; without the '/' S3 reads the whole bucket top level
    from alt2.services.archive import ac_object_exist
    prefixes = []

    def list_objects(bucket, prefix):
        prefixes.append(prefix)
        return iter([object()])

    assert ac_object_exist(SimpleNamespace(list_objects=list_objects), "videos", VID)
    assert prefixes == [f"{VID}/"]
