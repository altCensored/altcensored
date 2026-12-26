from flask_babelplus import lazy_gettext
import os

SECRET_KEY=os.getenv('ALTC_SECRET_KEY')
# shared with nginx (secure_link_md5) to verify the 'loggedin' cookie
LOGGEDIN_SECRET=os.getenv('ALTC_LOGGEDIN_SECRET')
SQLALCHEMY_DATABASE_URI=os.getenv('ALTC_DATABASE_URL')
SENDGRID_API_KEY=os.getenv('SENDGRID_API_KEY')
SECURITY_PASSWORD_SALT=os.getenv('SECURITY_PASSWORD_SALT')
MYSERVER_NAME_SHORT="altCensored"
MYSERVER_NAME="altCensored.com"
MYSERVER_URL="https://altCensored.com"
MYSERVER_TEST_URL="http://127.0.0.1:5000"
VIDEO_THUMB_ERROR_IMAGE="/image_error.webp"
CHANNEL_THUMB_ERROR_IMAGE="https://altCensored.com/channel_unnamed.jpg"

IARCHIVEURL="https://archive.org/download/youtube-"
#IARCHIVEURL="https%3A%2F%2Farchive.org/download/youtube-"
IARCHIVEITEMURL="https://archive.org/details/youtube-"
IARCHIVEMETAURL="archive.org/metadata/youtube-"

IARCHIVEITEMFS=os.getenv('IARCHIVEITEMFS')

# Images and channel art default to altcensored.com's public servers, for copies of the site run by others
VIDEOSERVER_URL=os.getenv('VIDEOSERVER_URL') or 'https://videos.altcensored.com/videos/'
#VIDEOSERVER_URL="https://videos.altCensored.com"
#VIDEOSERVER_URL="https://s3.altCensored.com/videos"
#IMAGESERVER_URL=os.getenv('IMAGESERVER_URL')

IPROXY=os.getenv('IPROXY') or 'https://altcensored.com/ip/180x102/'
IPROXYBIG=os.getenv('IPROXYBIG') or 'https://altcensored.com/ip/320x180/'
IPROXYHUGE=os.getenv('IPROXYHUGE') or 'https://altcensored.com/ip/448x252/'
IPROXYTW=os.getenv('IPROXYTW') or 'https://altcensored.com/ip/144x144/'
IPROXYTWBIG=os.getenv('IPROXYTWBIG') or 'https://altcensored.com/ip/'
PROPAGATE_EXCEPTIONS=False

ACIPROXYHUGE=os.getenv('ACIPROXYHUGE') or 'https://altcensored.com/acip/448x252/'
ACIPROXY=os.getenv('ACIPROXY') or 'https://altcensored.com/acip/-x-/'

SUPPORTED_LANGUAGES = {'en': 'English', 'de': 'Deutsch', 'es': 'Español', 'fr': 'Français', 'pt': 'Portuguese', 'nl': 'Nederlandse', 'it': 'Italiano', 'sv': 'Sverige'}
# Locales whose `translation` table column has a different name. Swedish is `sv`
# (ISO 639-1) but the column, defined in altcen-models, is still called `se`.
TRANSLATION_COLUMNS = {'sv': 'se'}
LEGACY_LOCALES = {'se': 'sv'}
SUPPORTED_THEMES = {'light', 'dark'}
DEFAULT_THEME = 'light'
DEFAULT_PLAYNEXT = 'True'
DEFAULT_LOOPLIST = 'True'
DEFAULT_AUTOPLAY = 'True'

BABEL_DEFAULT_LOCALE = 'en'
BABEL_DEFAULT_TIMEZONE = 'UTC'

UPLOAD_FOLDER = '/templates/newsletter'
SES_REGION_NAME=os.getenv('SES_REGION_NAME') or 'us-east-1'
SES_EMAIL_SOURCE=os.getenv('SES_EMAIL_SOURCE') or 'newsletter@altcensored.com'
SES_EMAIL_SOURCE_WELCOME=os.getenv('SES_EMAIL_SOURCE_WELCOME') or 'registration@altcensored.com'
AWS_ACCESS_KEY_ID=os.getenv('AWS_ACCESS_KEY_ID')
AWS_SECRET_ACCESS_KEY=os.getenv('AWS_SECRET_ACCESS_KEY')

MJ_API_KEY = os.getenv('MJ_APIKEY_PUBLIC')
MJ_API_SECRET = os.getenv('MJ_APIKEY_PRIVATE')


CACHE_TYPE = 'RedisCache'
CACHE_DEFAULT_TIMEOUT = 3600
CACHE_REDIS_HOST=os.getenv('CACHE_REDIS_HOST')
CACHE_REDIS_DB=1

from datetime import timedelta
PERMANENT_SESSION_LIFETIME = timedelta(days=7)

RATELIMIT_STORAGE_URI = 'redis://' + (os.getenv('CACHE_REDIS_HOST') or 'localhost') + '/1'

# API v1: free credits per key per calendar month
API_MONTHLY_CREDITS = int(os.getenv('API_MONTHLY_CREDITS', 1000))
# credit counters live in their own Redis DB, apart from the page cache and rate limiter (DB 1)
API_REDIS_DB = 0

REV_ID = os.getenv('REV_ID')

SENTRY_DSN = os.getenv('SENTRY_DSN')

AC_S3_ENDPOINT=os.getenv('AC_S3_ENDPOINT')
AC_S3_USER=os.getenv('AC_S3_USER', 'root')
AC_SSH_HOST=os.getenv('AC_SSH_HOST')
AC_S3_BUCKET=os.getenv('AC_S3_BUCKET')
AC_S3_ACCESS_KEY=os.getenv('AC_S3_ACCESS_KEY')
AC_S3_SECRET_KEY=os.getenv('AC_S3_SECRET_KEY')


# News banner on every page (HTML), or None. A visitor who closes it sees it again only when the text changes.
# New wording needs a msgstr in each translations/*/messages.po, else it shows in English.
NEWS = lazy_gettext('<b class="news-new">NEW:</b> <a href="/about/#api">API</a>, '
                    '<a href="/about/#kodi">Kodi add-on</a> and <a href="/about/#peertube">PeerTube plugin</a> '
                    'are now available!')

MAIL_SERVER = os.getenv('MAIL_SERVER') or 'smtp.mailersend.net'
MAIL_PORT = int(os.getenv('MAIL_PORT') or 2525)
MAIL_USE_TLS = os.getenv('MAIL_USE_TLS') or True
MAIL_USERNAME = os.getenv('MAIL_USERNAME')
MAIL_PASSWORD = os.getenv('MAIL_PASSWORD')
ADMINS = ['registration@altcensored.com','admin@altcensored.com']

CLOUDFLARE_SITE_KEY = os.getenv('CLOUDFLARE_SITE_KEY')
CLOUDFLARE_SECRET_KEY = os.getenv('CLOUDFLARE_SECRET_KEY')

OAUTH2_PROVIDERS = {
    # Google OAuth 2.0 documentation:
    # https://developers.google.com/identity/protocols/oauth2/web-server#httprest
    'google': {
        'client_id': os.getenv('GOOGLE_CLIENT_ID'),
        'client_secret': os.getenv('GOOGLE_CLIENT_SECRET'),
        'authorize_url': 'https://accounts.google.com/o/oauth2/auth',
        'token_url': 'https://accounts.google.com/o/oauth2/token',
        'userinfo': {
            'url': 'https://www.googleapis.com/oauth2/v3/userinfo',
            'email': lambda json, token: json['email'],
        },
        'scopes': ['https://www.googleapis.com/auth/userinfo.email'],
    },
    'github': {
        'client_id': os.getenv('GITHUB_CLIENT_ID'),
        'client_secret': os.getenv('GITHUB_CLIENT_SECRET'),
        'authorize_url': 'https://github.com/login/oauth/authorize',
        'token_url': 'https://github.com/login/oauth/access_token',
        'userinfo': {
            'url': 'https://api.github.com/user',
            'email': lambda json, token: json.get('email'),
        },
        'scopes': ['user:email'],
        'email_fallback_url': 'https://api.github.com/user/emails',
    },
}
WTF_CSRF_SSL_STRICT = False