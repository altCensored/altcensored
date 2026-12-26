from flask import (Blueprint, render_template)
from .models import MvChannel
from .util import get_archivechannelcount

bp = Blueprint('about', __name__, url_prefix='/about' )


@bp.route('/')
def index():
    archivechannelcount = get_archivechannelcount()
    channels = MvChannel.query.all()

    return render_template('about/about_index.html', channels=channels, archchancount=archivechannelcount)

@bp.route('/example')
def example():
    return render_template('video/video_overtest.html')