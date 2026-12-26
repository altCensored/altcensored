from flask import (Blueprint, render_template, session, make_response, request, jsonify, abort, flash)
from markupsafe import Markup
from sqlalchemy import func, select
from .database import db_session
from .models import MvVideo, MvChannel
from .pagination import Pagination
from datatables import ColumnDT, DataTables
from .util import (channels_latest, channels_deleted, channels_popular, channels_newest, channels_limited, channels_archived,
                   channeli, channeli_videocount, channeli_videos_newest, channeli_videos_popular,
                   channels_filtered, channels_filtered_count,
                   get_channelcount, get_delchannelcount, get_archivechannelcount, get_current_user, channel_files_url
                   )
from . import config

bp = Blueprint('channel', __name__, url_prefix='/channel' )

PER_PAGE = 24
PER_PAGE_FEED = 100
FLASH_MSG = config.FLASH_MSG


def _channel_listing(page, channels_fn, count_fn, session_key, order, show_flash=True, show=None):
    offset = (page - 1) * PER_PAGE
    channels = channels_fn(PER_PAGE, offset)
    if not channels and page != 1:
        abort(404)
    count_fn()
    pagination = Pagination(page, PER_PAGE, session[session_key])
    if show_flash and FLASH_MSG is not None:
        flash(Markup(FLASH_MSG), 'error')
    return render_template('channel/channel_index.html',
                           pagination=pagination, channels=channels,
                           channelcount=session[session_key], order=order, show=show)


@bp.route('/', defaults={'page': 1})
@bp.route('/page/<int:page>')
def index(page):
    return _channel_listing(page, channels_latest, get_channelcount, 'channelcount', 'latest')


@bp.route('/table')
def table():
    data = request.args.get('data', 'data_all')
    return render_template('channel/channel_table.html', data=data)


@bp.route('/data_all')
def data_all():
    columns = [
        ColumnDT(MvChannel.title),
        ColumnDT(MvChannel.extractor_data),
        ColumnDT(MvChannel.channel_follower_count),
        ColumnDT(MvChannel.view_count),
        ColumnDT(MvChannel.total),
        ColumnDT(MvChannel.limited),
        ColumnDT(MvChannel.archive_full),
        ColumnDT(MvChannel.allow),
        ColumnDT(func.to_char(MvChannel.delta,'dd')),
        ColumnDT(func.to_char(MvChannel.published_at,'YYYY-mm-dd')),
        ColumnDT(func.to_char(MvChannel.deleted_date,'YYYY-mm-dd')),
        ColumnDT(func.to_char(MvChannel.added_date, 'YYYY-mm-dd')),
    ]

    query = db_session.query().select_from(MvChannel)
    params = request.args.to_dict()
    rowTable = DataTables(params, query, columns)
    return jsonify(rowTable.output_result())


@bp.route('/data_deleted')
def data_deleted():
    columns = [
        ColumnDT(MvChannel.title),
        ColumnDT(MvChannel.extractor_data),
        ColumnDT(MvChannel.channel_follower_count),
        ColumnDT(MvChannel.view_count),
        ColumnDT(MvChannel.total),
        ColumnDT(MvChannel.limited),
        ColumnDT(MvChannel.archive_full),
        ColumnDT(MvChannel.allow),
        ColumnDT(func.to_char(MvChannel.delta, 'dd')),
        ColumnDT(func.to_char(MvChannel.published_at,'YYYY-mm-dd')),
        ColumnDT(func.to_char(MvChannel.deleted_date,'YYYY-mm-dd')),
        ColumnDT(func.to_char(MvChannel.added_date, 'YYYY-mm-dd')),
    ]

    query = db_session.query().select_from(MvChannel).filter(MvChannel.deleted)
    params = request.args.to_dict()
    rowTable = DataTables(params, query, columns)
    return jsonify(rowTable.output_result())


@bp.route('/new', defaults={'page': 1})
@bp.route('/new/page/<int:page>')
def new(page):
    return _channel_listing(page, channels_newest, get_channelcount, 'channelcount', 'newest')


@bp.route('/popular', defaults={'page': 1})
@bp.route('/popular/page/<int:page>')
def popular(page):
    return _channel_listing(page, channels_popular, get_channelcount, 'channelcount', 'popular')


@bp.route('/deleted', defaults={'page': 1})
@bp.route('/deleted/page/<int:page>')
def deleted(page):
    return _channel_listing(page, channels_deleted, get_delchannelcount, 'delchannelcount', 'latest', show_flash=False, show='deleted')

@bp.route('/deleted/feed', defaults={'page': 1})
@bp.route('/deleted/feed/page/<int:page>')
def deleted_feed(page):
    offset = ((int(page)-1) * PER_PAGE)
    order = 'deleted'
    channels = channels_deleted(PER_PAGE, offset)
    if not channels and page != 1:
        abort(404)
    get_delchannelcount()
    pagination = Pagination(page, PER_PAGE_FEED, session['delchannelcount'])

    template = render_template('channel/channel_index.xml', pagination=pagination, channels=channels, channelcount=session['delchannelcount'], order=order)
    response = make_response(template)
    response.headers['Content-Type'] = 'application/xml'
    return response


@bp.route('/limited', defaults={'page': 1})
@bp.route('/limited/page/<int:page>')
def limited(page):
    # no sort picked: the channels with the most limited videos first
    return _channel_listing(page, channels_limited, get_channelcount, 'channelcount', None, show='limited')


def _filtered_listing(page, show, sort):
    channels = channels_filtered(show, sort, PER_PAGE, (page - 1) * PER_PAGE)
    if not channels and page != 1:
        abort(404)
    count = channels_filtered_count(show)
    if FLASH_MSG is not None and show != 'deleted':
        flash(Markup(FLASH_MSG), 'error')
    return render_template('channel/channel_index.html', pagination=Pagination(page, PER_PAGE, count),
                           channels=channels, channelcount=count, order=sort, show=show)


@bp.route('/deleted/<any(newest, popular):sort>', defaults={'page': 1})
@bp.route('/deleted/<any(newest, popular):sort>/page/<int:page>')
def deleted_sorted(sort, page):
    return _filtered_listing(page, 'deleted', sort)


@bp.route('/limited/<any(latest, newest, popular):sort>', defaults={'page': 1})
@bp.route('/limited/<any(latest, newest, popular):sort>/page/<int:page>')
def limited_sorted(sort, page):
    return _filtered_listing(page, 'limited', sort)


@bp.route('/archived', defaults={'page': 1})
@bp.route('/archived/page/<int:page>')
def archived(page):
    return _channel_listing(page, channels_archived, get_archivechannelcount, 'archivechannelcount', 'archived')


@bp.route('/feed', defaults={'page': 1})
@bp.route('/feed/page/<int:page>')
def feed(page):
    offset = ((int(page)-1) * PER_PAGE)
    order = 'latest'
    channels = MvChannel.query.limit(PER_PAGE_FEED).offset(offset)
    if not channels and page != 1:
        abort(404)
    get_channelcount()
    pagination = Pagination(page, PER_PAGE, session['channelcount'])

    template = render_template('channel/channel_index.xml', pagination=pagination, channels=channels, order=order)
    response = make_response(template)
    response.headers['Content-Type'] = 'application/xml'
    return response


@bp.route('/<ytc_id>', defaults={'page': 1})
@bp.route('/<ytc_id>/page/<int:page>')
def item(ytc_id,page):
    offset = ((int(page)-1) * PER_PAGE)
    order = 'newest'
    channel = channeli(ytc_id)
    if channel is None:
        abort(404)
    videocount = channeli_videocount(ytc_id)
    videos = channeli_videos_newest(ytc_id, PER_PAGE, offset)
    if not videos and page != 1:
        abort(404)
    pagination = Pagination(page, PER_PAGE, videocount)
    watchlater = get_current_user().watchlater if get_current_user() else None
    if FLASH_MSG is not None:
        flash(Markup(FLASH_MSG), 'error')

    return render_template('channel/channel_item.html', pagination=pagination, channel=channel, videos=videos, videocount=videocount, order=order, watchlater=watchlater,
                           files_url=channel_files_url(channel.extractor_data))


@bp.route('/<ytc_id>/popular', defaults={'page': 1})
@bp.route('/<ytc_id>/popular/page/<int:page>')
def item_popular(ytc_id,page):
    offset = ((int(page)-1) * PER_PAGE)
    order = 'popular'
    channel = channeli(ytc_id)
    if channel is None:
        abort(404)
    videocount = channeli_videocount(ytc_id)
    videos = channeli_videos_popular(ytc_id, PER_PAGE, offset)
    if not videos and page != 1:
        abort(404)
    pagination = Pagination(page, PER_PAGE, videocount)
    watchlater = get_current_user().watchlater if get_current_user() else None
    return render_template('channel/channel_item.html', pagination=pagination, channel=channel, videos=videos, videocount=videocount, order=order, watchlater=watchlater,
                           files_url=channel_files_url(channel.extractor_data))


@bp.route('/<ytc_id>/feed', defaults={'page': 1})
@bp.route('/<ytc_id>/feed/page/<int:page>')
def item_feed(ytc_id,page):
    offset = ((int(page)-1) * PER_PAGE)
    order = 'newest'
    videocount = db_session.query(func.count(MvVideo.extractor_data)).filter_by(source_extractor_data=ytc_id).scalar()
    channel = db_session.execute(select(MvChannel).filter(MvChannel.extractor_data == ytc_id)).scalar_one_or_none()
    if channel is None:
        abort(404)
    videos = channeli_videos_newest(ytc_id, PER_PAGE, offset)
    if not videos and page != 1:
        abort(404)
    pagination = Pagination(page, PER_PAGE, videocount)

    template = render_template('channel/channel_item.xml', pagination=pagination, channel=channel, videos=videos, videocount=videocount, order=order)
    response = make_response(template)
    response.headers['Content-Type'] = 'application/xml'
    return response
