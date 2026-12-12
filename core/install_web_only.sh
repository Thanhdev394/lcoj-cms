#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
if [[ $EUID -ne 0 ]]; then echo 'Run as root.' >&2; exit 1; fi
. /etc/os-release
if [[ ${ID:-} != ubuntu || ${VERSION_ID:-} != 24.04 ]]; then echo 'Ubuntu 24.04 is required.' >&2; exit 1; fi
python3 -c 'import sys; assert sys.version_info >= (3,11)'
: "${CMS_DB_PASSWORD:=lcoj_cms_2026}"
: "${CMS_RWS_PASSWORD:?Set CMS_RWS_PASSWORD before installing}"
export CMS_DB_PASSWORD CMS_RWS_PASSWORD
apt-get update
apt-get install -y build-essential git postgresql postgresql-client python3-dev python3-pip python3-venv libpq-dev libyaml-dev libffi-dev shared-mime-info zip curl fonts-dejavu-core
service postgresql start
# Refuse to change the database password underneath an existing configuration.
if [[ -f /opt/cms-run/etc/cms.toml && -f /opt/cms/config/cms.sample.toml ]] && ! cmp -s /opt/cms-run/etc/cms.toml /opt/cms/config/cms.sample.toml; then
  python3 - <<'PYCONFIG'
import os, tomllib
from urllib.parse import quote
with open('/opt/cms-run/etc/cms.toml', 'rb') as f:
    cms = tomllib.load(f)
expected = 'postgresql+psycopg2://cmsuser:' + quote(os.environ['CMS_DB_PASSWORD'], safe='') + '@127.0.0.1:5432/cmsdb'
if cms['database']['url'] != expected:
    raise SystemExit('Existing CMS database settings differ; refusing to change database password.')
with open('/opt/cms-run/etc/cms_ranking.toml', 'rb') as f:
    ranking = tomllib.load(f)
if ranking['username'] != 'rws_admin' or ranking['password'] != os.environ['CMS_RWS_PASSWORD']:
    raise SystemExit('Existing ranking credentials differ; refusing to change database settings.')
PYCONFIG
fi
# psql variables are SQL-quoted, so passwords cannot become SQL commands.
runuser -u postgres -- psql -v ON_ERROR_STOP=1 --set=password="$CMS_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE cmsuser LOGIN PASSWORD %L', :'password') WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='cmsuser') \gexec
SELECT format('ALTER ROLE cmsuser PASSWORD %L', :'password') \gexec
SELECT 'CREATE DATABASE cmsdb OWNER cmsuser' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='cmsdb') \gexec
SQL
if [[ ! -d /opt/cms ]]; then git clone --depth 1 https://github.com/cms-dev/cms.git /opt/cms; fi
(cd /opt/cms && python3 /opt/cms/install.py --dir=/opt/cms-run --skip-isolate cms --editable)
/opt/cms-run/bin/pip install openpyxl fpdf2 requests psycopg2-binary pillow
python3 "$ROOT/core/patch_cms_web.py" --cms-dir /opt/cms
mkdir -p /opt/cms-run/{etc,rws-data,run}
# The upstream installer copies default samples the first time.
if cmp -s /opt/cms-run/etc/cms.toml /opt/cms/config/cms.sample.toml && cmp -s /opt/cms-run/etc/cms_ranking.toml /opt/cms/config/cms_ranking.sample.toml; then
  /opt/cms-run/bin/python "$ROOT/core/configure_cms_toml.py"
else
  echo 'Keeping existing CMS configuration; verify credentials match.'
fi
export CMS_CONFIG=/opt/cms-run/etc/cms.toml CMS_RANKING_CONFIG=/opt/cms-run/etc/cms_ranking.toml
if [[ $(runuser -u postgres -- psql -d cmsdb -Atc "SELECT to_regclass('public.users') IS NOT NULL") == f ]]; then
  /opt/cms-run/bin/cmsInitDB
fi
if [[ $(runuser -u postgres -- psql -d cmsdb -Atc "SELECT EXISTS(SELECT 1 FROM admins WHERE username='admin')") == f ]]; then
  /opt/cms-run/bin/cmsAddAdmin -p "${CMS_ADMIN_PASSWORD:-admin123}" admin
  echo 'Change the initial administrator password before using the system.'
fi
