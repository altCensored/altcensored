"""Public JSON API v1.

Keys are stateless: ac_<user id>_<version>_<hmac>. The HMAC (SECRET_KEY) proves the key was
issued by us without a database read; the version, kept in altcen_user.settings, lets a user
regenerate (a new version kills every older key). Credits are a monthly Redis counter per user.
Only /videos/<id>/play carries a file address (the one the web player uses); every other
response has availability booleans and no file name or download URL.
"""
import hashlib
import hmac
import logging
import re
from datetime import datetime, timezone
from functools import wraps

import redis
from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import func, select

from . import config, util
from .database import db_session
from .models import MvChannel, MvVideo, Playlist, User
from .video import _resolve_video_url, find

logger = logging.getLogger(__name__)

bp = Blueprint('api', __name__, url_prefix='/api/v1')

MAX_VIDEO_IDS = 50
MAX_CHANNEL_IDS = 20
LIST_PER_PAGE = 50
SORTS = ('newest', 'popular')
VIDEO_SORTS = ('latest', 'newest', 'popular', 'trending')  # as on the site
CHANNEL_SORTS = ('latest', 'newest', 'popular')
PLAYLIST_SORTS = ('newest', 'popular')
SEARCH_TYPES = ('videos', 'channels', 'playlists')
MAX_QUERY = 200
KEY_RE = re.compile(r'ac_(\d+)_(\d+)_([0-9a-f]{32})')
VIDEO_COLUMNS = {'description', 'category', 'viewcount', 'tags', 'thumbnail'}
CHANNEL_COLUMNS = {'description', 'thumbnail'}


# --- keys ---------------------------------------------------------------------

def _sig(user_id, version):
    secret = current_app.config['SECRET_KEY'].encode()
    return hmac.new(secret, f'api:{user_id}:{version}'.encode(), hashlib.sha256).hexdigest()[:32]


def make_key(user_id, version):
    return f'ac_{user_id}_{version}_{_sig(user_id, version)}'


def parse_key(key):
    """(user id, version) for a key we issued, else None. No database access."""
    m = KEY_RE.fullmatch(key or '')
    if m is None:
        return None
    user_id, version = int(m.group(1)), int(m.group(2))
    if not hmac.compare_digest(m.group(3), _sig(user_id, version)):
        return None
    return user_id, version


# --- credits ------------------------------------------------------------------

_redis_client = None


def _redis():
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis(host=config.CACHE_REDIS_HOST or 'localhost',
                                    db=config.API_REDIS_DB, decode_responses=True)
    return _redis_client


def _month_start(now):
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month_start(now):
    start = _month_start(now)
    return start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)


def _counter_key(user_id, now):
    return f'apicred:{user_id}:{now:%Y%m}'


def credits_used(user_id):
    """Credits used this month, or None if the counter cannot be read."""
    try:
        return int(_redis().get(_counter_key(user_id, datetime.now(timezone.utc))) or 0)
    except Exception:
        logger.exception('api credit counter unreadable')
        return None


def _error(status, message, **extra):
    return jsonify(message=message, **extra), status


def _charge(cost):
    """Take `cost` credits from this month's allowance. Returns an error response or None."""
    now = datetime.now(timezone.utc)
    reset = _next_month_start(now)
    limit = current_app.config['API_MONTHLY_CREDITS']
    key = _counter_key(g.api_user_id, now)
    try:
        r = _redis()
        used = r.incrby(key, cost)
        if used == cost:  # first call this month: the counter outlives the month by a few days
            r.expireat(key, int(reset.timestamp()) + 3 * 86400)
        if used > limit:
            r.decrby(key, cost)
            return _error(429, 'Monthly credit allowance used up', cost=cost, used=used - cost,
                          limit=limit, remaining=max(limit - (used - cost), 0),
                          reset_at=reset.strftime('%Y-%m-%dT%H:%M:%SZ'))
    except Exception:
        logger.exception('api credit counter failed')
        return _error(503, 'Temporarily unavailable')
    g.api_credits = (cost, max(limit - used, 0), reset.strftime('%Y-%m-%dT%H:%M:%SZ'))
    return None


@bp.after_request
def _credit_headers(response):
    credits = g.pop('api_credits', None)
    if credits:
        response.headers['X-API-Credit-Cost'] = str(credits[0])
        response.headers['X-API-Credits-Remaining'] = str(credits[1])
        response.headers['X-API-Credits-Reset'] = credits[2]
    return response


def api_key_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        parsed = parse_key(request.headers.get('X-API-Key'))
        if parsed is None:
            return _error(401, 'Missing or invalid API key')
        user_id, version = parsed
        user = db_session.get(User, user_id)
        if user is None or not user.email_verified or (user.settings or {}).get('api_key_version') != version:
            return _error(401, 'Missing or invalid API key')
        g.api_user_id = user_id
        return view(*args, **kwargs)
    return wrapped


# --- availability -------------------------------------------------------------

def _has_ia_file(video):
    """Same rule as the player (video._resolve_video_url): a filename on record."""
    if video.videofile:
        return True
    thumb = video.thumbnail_ytdlp
    return bool(thumb and 'maxresdefault' not in thumb and not thumb.startswith(('http://', 'https://')))


def availability(video):
    """{'ac': ..., 'ia': ...} from the flags the player uses. Booleans and a reason only."""
    ac = {'available': bool(video.ac_exists)}
    for flag, reason in (('ia_dark', 'dark'), ('ia_restricted', 'restricted'),
                         ('ia_loggedin', 'loggedin'), ('ia_novideo', 'novideo')):
        if getattr(video, flag):
            return {'ac': ac, 'ia': {'available': False, 'reason': reason}}
    if _has_ia_file(video):
        return {'ac': ac, 'ia': {'available': True}}
    return {'ac': ac, 'ia': {'available': False, 'reason': 'unknown'}}


def _watch_url(video_id):
    host = current_app.config.get('MYSERVER_NAME') or request.host
    return f'https://{host}/watch?v={video_id}'


def _image_url(helper, row):
    """Full address of the picture the site shows for a video or channel."""
    url = current_app.jinja_env.globals[helper](row)
    if url.startswith('/'):
        host = current_app.config.get('MYSERVER_NAME') or request.host
        url = f'https://{host}{url}'
    return url.replace(' ', '%20')


# --- serialisation ------------------------------------------------------------

def _date(value):
    return value.isoformat() if value else None


def _video_json(v, columns=()):
    out = {
        'id': v.extractor_data, 'title': v.title, 'uploaddate': _date(v.published),
        'duration': v.duration, 'channelid': v.source_extractor_data,
        'channelname': v.source_title, 'deleted': bool(v.deleted),
        'deleteddate': _date(v.deleted_date), 'limited': bool(v.limited),
    }
    out.update(availability(v))
    out['watch'] = _watch_url(v.extractor_data)
    if 'description' in columns:
        out['description'] = v.description
    if 'category' in columns:
        out['category'] = v.category
    if 'viewcount' in columns:
        out['viewcount'] = v.view_count
    if 'tags' in columns:
        out['tags'] = list(v.tags) if v.tags else []
    if 'thumbnail' in columns:
        out['thumbnail'] = _image_url('video_thumb_url', v)
    return out


def _channel_json(c, held, columns=()):
    out = {
        'id': c.extractor_data, 'name': c.title, 'handle': c.uploader_id,
        'joindate': _date(c.published_at), 'subcount': c.channel_follower_count,
        'totalviewcount': c.view_count, 'videocount': held,
        'lastvideodate': _date(c.newest_video), 'deleted': bool(c.deleted),
        'deleteddate': _date(c.deleted_date), 'deletedreason': c.deleted_reason,
        'limited': bool(c.limited),
    }
    if 'description' in columns:
        out['description'] = c.description
    if 'thumbnail' in columns:
        out['thumbnail'] = _image_url('channel_thumb_url', c)
    return out


def _playlists_json(playlists):
    shown = util.shown_videos(playlists)
    return [{'id': p.hashid, 'title': p.title, 'description': p.description, 'videocount': shown[p.id][0],
             'updated': _date(p.updated), 'public': bool(p.public),
             'thumbnail': _image_url('video_thumb_url', shown[p.id][1]) if shown[p.id][1] else None}
            for p in playlists]


# --- request parsing ----------------------------------------------------------

def _ids(limit):
    """Unique ids from ?id=a,b,c in request order, or an error response."""
    ids = list(dict.fromkeys(i.strip() for i in request.args.get('id', '').split(',') if i.strip()))
    if not ids:
        return None, _error(400, 'id is required')
    if len(ids) > limit:
        return None, _error(400, f'At most {limit} ids per request')
    return ids, None


def _columns(allowed):
    cols = {c.strip() for c in request.args.get('columns', '').split(',') if c.strip()}
    if cols - allowed:
        return None, _error(400, 'Unknown columns: ' + ','.join(sorted(cols - allowed)))
    return cols, None


def _sort_and_page(sorts=SORTS):
    """(sort, offset) from ?sort=&page=, or an error response."""
    sort = request.args.get('sort', 'newest')
    if sort not in sorts:
        return None, None, _error(400, 'sort must be one of: ' + ', '.join(sorts))
    try:
        page = int(request.args.get('page', '1'))
    except ValueError:
        return None, None, _error(400, 'page must be a whole number')
    if page < 1:
        return None, None, _error(400, 'page starts at 1')
    return sort, (page - 1) * LIST_PER_PAGE, None


def _channels_json(channels, columns=()):
    # videocount is what /channels/<id>/videos serves; mv_channel.video_count is YouTube's own count
    held = dict(db_session.execute(
        select(MvVideo.source_extractor_data, func.count())
        .filter(MvVideo.source_extractor_data.in_([c.extractor_data for c in channels]))
        .group_by(MvVideo.source_extractor_data)).all())
    return [_channel_json(c, held.get(c.extractor_data, 0), columns) for c in channels]


# --- endpoints ----------------------------------------------------------------

@bp.route('/videos')
@api_key_required
def videos():
    ids, err = _ids(MAX_VIDEO_IDS)
    if err:
        return err
    cols, err = _columns(VIDEO_COLUMNS)
    if err:
        return err
    if err := _charge(1):
        return err
    _count_request('videos')
    rows = {v.extractor_data: v for v in db_session.execute(
        select(MvVideo).filter(MvVideo.extractor_data.in_(ids))).scalars()}
    return jsonify([_video_json(rows[i], cols) for i in ids if i in rows])


@bp.route('/videos/<video_id>/play')
@api_key_required
def video_play(video_id):
    """The address the web player would use, URL-encoded, without the file extension."""
    video = db_session.execute(select(MvVideo).filter(MvVideo.extractor_data == video_id)).scalar()
    if video is None:
        return _error(404, 'Unknown video')
    url = _resolve_video_url(video, video_id)
    if url == current_app.config['VIDEOSERVER_URL'] + 'unavailable/unavailable':
        return _error(404, 'Video unavailable')
    if err := _charge(1):
        return err
    _count_request('play')
    return jsonify(id=video.extractor_data, url=url)


@bp.route('/channels')
@api_key_required
def channels():
    ids, err = _ids(MAX_CHANNEL_IDS)
    if err:
        return err
    cols, err = _columns(CHANNEL_COLUMNS)
    if err:
        return err
    if err := _charge(1):
        return err
    _count_request('channels')
    rows = {c.extractor_data: c for c in db_session.execute(
        select(MvChannel).filter(MvChannel.extractor_data.in_(ids))).scalars()}
    return jsonify(_channels_json([rows[i] for i in ids if i in rows], cols))


@bp.route('/videos/list')
@api_key_required
def videos_list():
    sort, offset, err = _sort_and_page(VIDEO_SORTS)
    if err:
        return err
    cols, err = _columns(VIDEO_COLUMNS)
    if err:
        return err
    if err := _charge(1):
        return err
    _count_request('videos_list')
    listing = {'latest': util.videos_latest, 'newest': util.videos_newest,
               'popular': util.videos_popular, 'trending': util.videos_trending}[sort]
    return jsonify([_video_json(v, cols) for v in listing(LIST_PER_PAGE, offset)])


@bp.route('/channels/list')
@api_key_required
def channels_list():
    sort, offset, err = _sort_and_page(CHANNEL_SORTS)
    if err:
        return err
    cols, err = _columns(CHANNEL_COLUMNS)
    if err:
        return err
    deleted = request.args.get('deleted', '0')
    if deleted not in ('0', '1'):
        return _error(400, 'deleted must be 0 or 1')
    if err := _charge(1):
        return err
    _count_request('channels_list')
    rows = util.channels_with_videos(sort, LIST_PER_PAGE, offset, deleted == '1')
    return jsonify(_channels_json(rows, cols))


@bp.route('/channels/<channel_id>/videos')
@api_key_required
def channel_videos(channel_id):
    sort, offset, err = _sort_and_page()
    if err:
        return err
    cols, err = _columns(VIDEO_COLUMNS)
    if err:
        return err
    channel = util.channeli(channel_id)
    if channel is None:
        return _error(404, 'Unknown channel')
    if err := _charge(1):
        return err
    _count_request('channel_videos')
    listing = util.channeli_videos_popular if sort == 'popular' else util.channeli_videos_newest
    return jsonify([_video_json(v, cols) for v in listing(channel.extractor_data, LIST_PER_PAGE, offset)])


@bp.route('/playlists/list')
@api_key_required
def playlists_list():
    """Public playlists with a video to show, ordered as on the site."""
    sort, offset, err = _sort_and_page(PLAYLIST_SORTS)
    if err:
        return err
    if err := _charge(1):
        return err
    _count_request('playlists_list')
    order = Playlist.view_counter if sort == 'popular' else Playlist.updated
    playlists = db_session.execute(
        select(Playlist).filter(Playlist.public, util.has_shown_video(Playlist))
        .order_by(order.desc(), Playlist.id.desc()).limit(LIST_PER_PAGE).offset(offset)).scalars().all()
    return jsonify(_playlists_json(playlists))


@bp.route('/playlists/mine')
@api_key_required
def playlists_mine():
    """The key owner's playlists, private and empty ones included, last updated first."""
    _sort, offset, err = _sort_and_page()
    if err:
        return err
    if err := _charge(1):
        return err
    _count_request('playlists_mine')
    playlists = db_session.execute(
        select(Playlist).filter(Playlist.user_id == g.api_user_id)
        .order_by(Playlist.updated.desc(), Playlist.id.desc()).limit(LIST_PER_PAGE).offset(offset)).scalars().all()
    return jsonify(_playlists_json(playlists))


@bp.route('/playlists/<hashid>/videos')
@api_key_required
def playlist_videos(hashid):
    _sort, offset, err = _sort_and_page()
    if err:
        return err
    cols, err = _columns(VIDEO_COLUMNS)
    if err:
        return err
    playlist = db_session.execute(select(Playlist).filter(Playlist.hashid == hashid)).scalar()
    # someone else's private playlist answers like one that does not exist
    if playlist is None or not (playlist.public or playlist.user_id == g.api_user_id):
        return _error(404, 'Unknown playlist')
    if err := _charge(1):
        return err
    _count_request('playlist_videos')
    ids = list(dict.fromkeys(reversed(playlist.videos or [])))  # the site's order: last added first
    rows = {v.extractor_data: v for v in db_session.execute(
        select(MvVideo).filter(MvVideo.extractor_data.in_(ids))).scalars()}
    held = [rows[i] for i in ids if i in rows]
    return jsonify([_video_json(v, cols) for v in held[offset:offset + LIST_PER_PAGE]])


@bp.route('/search')
@api_key_required
def search():
    """The site's search. Always the three counts; with ?type= also one page of that kind, best match first."""
    q = request.args.get('q', '').strip()
    if not q:
        return _error(400, 'q is required')
    if len(q) > MAX_QUERY:
        return _error(400, f'q is at most {MAX_QUERY} characters')
    kind = request.args.get('type')
    if kind is not None and kind not in SEARCH_TYPES:
        return _error(400, 'type must be one of: ' + ', '.join(SEARCH_TYPES))
    _sort, offset, err = _sort_and_page()
    if err:
        return err
    cols, err = _columns(CHANNEL_COLUMNS if kind == 'channels' else VIDEO_COLUMNS)
    if err:
        return err
    if err := _charge(1):
        return err
    _count_request('search')
    found, corrected, similar = find(q, None, offset, True, LIST_PER_PAGE)
    # as in the channel list, only channels we show a video for
    held = set(db_session.execute(
        select(MvVideo.source_extractor_data)
        .filter(MvVideo.source_extractor_data.in_([c.extractor_data for c in found['channels']]))).scalars())
    channels = [c for c in found['channels'] if c.extractor_data in held]
    out = {'videos': found['videocount'], 'channels': len(channels), 'playlists': found['searchplaylistcount'],
           'corrected': corrected, 'similar': similar}
    if kind == 'videos':
        out['results'] = [_video_json(v, cols) for v in found['videos']]
    elif kind == 'channels':
        out['results'] = _channels_json(channels[offset:offset + LIST_PER_PAGE], cols)
    elif kind == 'playlists':
        out['results'] = _playlists_json(found['searchplaylists'][offset:offset + LIST_PER_PAGE])
    return jsonify(out)


def _count_request(endpoint):
    """Daily call counter read by the ops timer board (key name is a contract). Never fails the request."""
    key = f'apireq:{endpoint}:{datetime.now(timezone.utc):%Y%m%d}'
    try:
        r = _redis()
        if r.incr(key) == 1:
            r.expire(key, 40 * 86400)
    except Exception:
        logger.exception('%s request counter failed', endpoint)


@bp.route('/availability/<video_id>')
def video_availability(video_id):
    """No key and no credits: lets finder tools ask whether we hold a video."""
    _count_request('availability')
    video = db_session.execute(select(MvVideo).filter(MvVideo.extractor_data == video_id)).scalar()
    if video is None:
        return _error(404, 'Unknown video')
    return jsonify(id=video.extractor_data, watch=_watch_url(video.extractor_data), **availability(video))


@bp.route('/availability/channel/<channel_id>')
def channel_availability(channel_id):
    """No key and no credits: whether /channel/<id> has a page, decided as that page does."""
    _count_request('availability_channel')
    channel = util.channeli(channel_id)
    if channel is None:
        return _error(404, 'Unknown channel')
    host = current_app.config.get('MYSERVER_NAME') or request.host
    return jsonify(id=channel.extractor_data, url=f'https://{host}/channel/{channel.extractor_data}',
                   deleted=bool(channel.deleted))
