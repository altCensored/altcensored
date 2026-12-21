from flask import (Blueprint, render_template, flash)
from markupsafe import Markup
from .models import MvChannel
from .util import get_archivechannelcount
from . import config

bp = Blueprint('about', __name__, url_prefix='/about' )
FLASH_MSG = config.FLASH_MSG


@bp.route('/')
def index():
    archivechannelcount = get_archivechannelcount()
    channels = MvChannel.query.all()

    if FLASH_MSG is not None:
        flash(Markup(FLASH_MSG), 'error')

    return render_template('about/about_index.html', channels=channels, archchancount=archivechannelcount)

@bp.route('/accounts')
def accounts():
    return render_template('about/about_accounts.html')


@bp.route('/api')
def api():
    return render_template('about/about_api.html')


@bp.route('/example')
def example():
    return render_template('video/video_overtest.html')