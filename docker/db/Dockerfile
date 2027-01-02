# PostgreSQL 16 with PostGIS, for Intel and Apple silicon alike. postgis/postgis is
# published for Intel only, which makes an Apple silicon host translate it.
#
# PostGIS stays at the version the old image had, so an existing database opens as it is.
# What does change is Debian, 11 to 12, and with it how the C library sorts text:
# `kerp migrate` sees that and rebuilds the indexes once (app/services/text_order.py).
FROM postgres:16-bookworm

# The regular package list only has the newest PostGIS; the archive keeps every version.
ARG POSTGIS_VERSION=3.5.2+dfsg-1.pgdg120+1
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && echo "deb [signed-by=/usr/local/share/keyrings/postgres.gpg.asc] \
        https://apt-archive.postgresql.org/pub/repos/apt bookworm-pgdg-archive main" \
        > /etc/apt/sources.list.d/pgdg-archive.list \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install -y --no-install-recommends \
        "postgresql-16-postgis-3=${POSTGIS_VERSION}" \
        "postgresql-16-postgis-3-scripts=${POSTGIS_VERSION}" \
    && rm /etc/apt/sources.list.d/pgdg-archive.list \
    && rm -rf /var/lib/apt/lists/*
