from http.client import HTTPSConnection
from urllib.parse import urlparse

from flask import current_app

from ..cache import cache


def get_video_files(item):
    extensions = ['webm', 'mp4', 'ogv', 'mkv']
    video_files = []
    for ext in extensions:
        for file in item.get_files(glob_pattern=f"*.{ext}"):
            video_files.append(file)
        if video_files:
            break
    return video_files


def check_video_files(ia_item):
    files_list = ia_item.item_metadata.get('files', [])
    extensions = ['.webm', '.mp4', '.ogv', '.mkv']
    filename = None
    for x in files_list:
        if x['source'] == 'original' and any(ext in x['name'] for ext in extensions):
            filename = x.get("name")
    return filename


def ac_object_exist(client, s3_bucket, itemname: str) -> bool:
    objects = client.list_objects(s3_bucket, prefix=itemname + "/")
    return any(True for _ in objects)


@cache.memoize(timeout=3600)
def check_ac_object_exists(video_id: str) -> bool:
    client = current_app.minio_client
    if client is None:
        return False
    return ac_object_exist(client, current_app.config['AC_S3_BUCKET'], video_id)


def site_is_online(url, timeout=1):
    parser = urlparse(url)
    host = parser.netloc or parser.path.split("/")[0]
    for port in (80, 443):
        connection = HTTPSConnection(host=host, port=port, timeout=timeout)
        try:
            connection.request("HEAD", "/")
            return True
        except Exception:
            pass
        finally:
            connection.close()
    return False
