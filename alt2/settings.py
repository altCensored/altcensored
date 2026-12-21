import datetime
import logging
from datetime import timezone

logger = logging.getLogger(__name__)

from flask import (
    Blueprint, abort, flash, redirect, render_template, request, url_for, current_app, session
)
from flask_babelplus import lazy_gettext
from .database import db_session
from .models import Translation, User, Playlist, MvVideo
from . import api, util
from .util import (
    email_exists, validate_user_email, username_exists,
    send_confirm_email
)

bp = Blueprint('settings', __name__, url_prefix='/settings')

@bp.route('/')
def index():
    return render_template('settings/settings_index.html')

@bp.route('/update_site', methods=['GET', 'POST'])
def update_site():
    if request.method == 'POST':
        fnt1 = request.form['navtab1_value']
        fnt2 = request.form['navtab2_value']
        fnt3 = request.form['navtab3_value']

        session['theme'] = request.form['theme']
        session['autoplay'] = util.str_to_bool(request.form['autoplay'])
        session['playnext'] = util.str_to_bool(request.form['playnext'])
        session['looplist'] = util.str_to_bool(request.form['looplist'])

        form_locale = request.form.get('locale', '')
        if form_locale not in current_app.config['SUPPORTED_LANGUAGES']:
            abort(400)

        if session['locale'] != form_locale:
            row = db_session.query(Translation).with_entities(util.translation_column(session['locale']),
                                                              util.translation_column(form_locale)).all()
            rowtuple = tuple(row)
            navtabs_change_locale = dict(rowtuple)

            fnt1 = navtabs_change_locale[fnt1]
            fnt2 = navtabs_change_locale[fnt2]
            fnt3 = navtabs_change_locale[fnt3]

        session['locale'] = form_locale

        row = db_session.query(Translation).with_entities(util.translation_column(session['locale']), Translation.en).all()
        rowtuple = tuple(row)
        navtabs_build_index = dict(rowtuple)

        session['navtabs_index']['navtab1'] = navtabs_build_index[fnt1]
        session['navtabs_index']['navtab2'] = navtabs_build_index[fnt2]
        session['navtabs_index']['navtab3'] = navtabs_build_index[fnt3]

        session['navtabs']['navtab1'] = fnt1
        session['navtabs']['navtab2'] = fnt2
        session['navtabs']['navtab3'] = fnt3

        if 'user' in session:
            user = db_session.get(User, session['user']['id'])
            now = datetime.datetime.now(timezone.utc)
            user.updated = now
            user.settings = {
                **(user.settings or {}),
                "theme": session['theme'],
                "locale": session['locale'],
                "autoplay": session['autoplay'],
                "playnext": session['playnext'],
                "looplist": session['looplist']
            }
            user.navtabs = [session['navtabs']['navtab1'], session['navtabs']['navtab2'], session['navtabs']['navtab3']]
            user.navtabs_index = [session['navtabs_index']['navtab1'], session['navtabs_index']['navtab2'],
                                  session['navtabs_index']['navtab3']]
            try:
                db_session.commit()
            except Exception:
                db_session.rollback()
                flash(lazy_gettext('Error saving settings'), 'error')

        return redirect(url_for('settings.index'))

    session['locale'] = util.get_locale()
    locales = (current_app.config['SUPPORTED_LANGUAGES'].keys())
    locales = list(locales)
    locales.remove(session['locale'])

    session['theme'] = util.get_theme()
    themes = (current_app.config['SUPPORTED_THEMES'])
    themes = list(themes)
    themes.remove(session['theme'])

    session['navtabs'] = util.get_navtabs()
    navtab_values = db_session.query(Translation).with_entities(util.translation_column(session['locale'])).all()
    navtab_values = [r[0] for r in navtab_values]


    navtab1_values = list(navtab_values)
    navtab2_values = list(navtab_values)
    navtab3_values = list(navtab_values)

    navtab1_values.remove(session['navtabs']['navtab1'])
    navtab2_values.remove(session['navtabs']['navtab2'])
    navtab3_values.remove(session['navtabs']['navtab3'])

    return render_template('settings/settings_site.html', locales=locales, themes=themes,
                           navtab1_values=navtab1_values, navtab2_values=navtab2_values, navtab3_values=navtab3_values)


@bp.route('/update_user', methods=['GET', 'POST'])
@util.login_required
def update_user():
    if request.method == 'POST':
        femail = request.form['email']
        fusername = request.form['username']
        fdescription = request.form['description']
        fpublic = util.str_to_bool(request.form['public'])
        femail_subscribed = util.str_to_bool(request.form['email_subscribed'])
        ffeatured_playlist = request.form.get('featured_playlist')
        email_changed = False

        if session['user']['email'] != femail:
            if email_exists(femail):
                conf = lazy_gettext('Email exists')
                flash(conf, 'error')
                return redirect(url_for('settings.update_user'))
            ret_val = validate_user_email(femail)
            if ret_val is not None:
                flash(str(ret_val), 'error')
                return redirect(url_for('settings.update_user'))
            email_changed = True

        if username_exists(fusername):
            conf = lazy_gettext('Username exists')
            flash(conf, 'error')
            return redirect(url_for('settings.update_user'))

        prof_none = lazy_gettext('Profanity forbidden')
        if util.contains_profanity(fusername):
            flash(prof_none, 'error')
            return redirect(url_for('settings.update_user'))
        if util.contains_profanity(fdescription):
            flash(prof_none, 'error')
            return redirect(url_for('settings.update_user'))

        session['user']['email'] = femail
        session['user']['username'] = fusername
        session['user']['description'] = fdescription
        session['user']['public'] = fpublic
        session['user']['email_subscribed'] = femail_subscribed
        session.modified = True

        user = db_session.get(User, session['user']['id'])
        playlist = Playlist.query.filter(Playlist.title == ffeatured_playlist).scalar()
        if playlist is not None and playlist.featured_video_id is not None:
            from sqlalchemy import select as sa_select
            fv = db_session.execute(
                sa_select(MvVideo).filter(MvVideo.extractor_data == playlist.featured_video_id)
            ).scalar_one_or_none()
            user.featured_playlist = {
                "pl_id": playlist.id,
                "pl_title": playlist.title,
                "extractor_data": playlist.featured_video_id,
                "thumbnail": fv.thumbnail_ytdlp if fv else None,
                "thumbnail_ac": fv.thumbnail_ac if fv else None,
                "exists_ac": bool(fv.ac_exists) if fv else False,
                "exists_ia": bool(fv.ia_exists) if fv else False,
            }
        elif playlist is not None and playlist.featured_video_id is None:
            flash(lazy_gettext('Playlist has no featured video — add a video to the playlist first'), 'error')

        if email_changed is True:
            user.email_verified = False

        now = datetime.datetime.now(timezone.utc)
        user.updated = now
        user.email = femail
        user.username = fusername
        user.description = fdescription
        user.public = fpublic
        user.email_subscribed = femail_subscribed

        try:
            db_session.commit()
        except Exception:
            db_session.rollback()
            flash(lazy_gettext('Error saving user settings'), 'error')
            return redirect(url_for('settings.update_user'))

        if email_changed is True:
            send_confirm_email(femail)
            flash(lazy_gettext('New Email not verified. Confirmation email sent'), 'success')

        return redirect(url_for('settings.index'))

    playlist_titles = db_session.query(Playlist).with_entities(getattr(Playlist, "title")) \
        .filter((Playlist.public), (Playlist.user_id == session['user']['id'])).all()
    playlist_titles = [r[0] for r in playlist_titles]
    playlist_titles = list(playlist_titles)

    user = db_session.get(User, session['user']['id'])
    featured_playlist = None

    if user.featured_playlist is not None:
        featured_playlist = (user.featured_playlist).get("pl_title")
        try:
            playlist_titles.remove(featured_playlist)
        except Exception:
            pass

    api_key_version = (user.settings or {}).get('api_key_version')
    return render_template('settings/settings_user_update.html', playlist_titles=playlist_titles,
                           featured_playlist=featured_playlist, api_key_new=session.pop('api_key_new', None),
                           api_has_key=api_key_version is not None,
                           api_used=api.credits_used(user.id) if api_key_version is not None else None,
                           api_limit=current_app.config['API_MONTHLY_CREDITS'])


@bp.route('/api_key', methods=['POST'])
@util.login_required
def api_key():
    """Create or regenerate the API key. The new key is shown once, on the next page load."""
    user = db_session.get(User, session['user']['id'])
    if not user.email_verified:
        flash(lazy_gettext('Verify your email to get an API key'), 'error')
        return redirect(url_for('settings.update_user'))
    version = ((user.settings or {}).get('api_key_version') or 0) + 1
    user.settings = {**(user.settings or {}), 'api_key_version': version}
    try:
        db_session.commit()
    except Exception:
        db_session.rollback()
        flash(lazy_gettext('Error saving user settings'), 'error')
        return redirect(url_for('settings.update_user'))
    session['api_key_new'] = api.make_key(user.id, version)
    return redirect(url_for('settings.update_user'))
