FROM python:3.12

# psql, for docker-setup.sh
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY ./requirements.txt /app/requirements.txt
# yt-dlp is needed by the ytac command
RUN pip install -r requirements.txt "yt-dlp[default]"

COPY . /app
