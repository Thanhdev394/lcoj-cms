#!/usr/bin/env python3
"""Build CMS 1.6 configuration from its installed TOML samples."""
import argparse
import json
import os
from pathlib import Path
import secrets
import tomllib
from urllib.parse import quote


def value(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=True)
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return '[' + ', '.join(value(item) for item in v) + ']'
    raise TypeError('Unsupported TOML value: ' + repr(type(v)))


def dump(data):
    lines = []
    def table(obj, path):
        if path:
            lines.append('[' + '.'.join(json.dumps(x) for x in path) + ']')
        for key, v in obj.items():
            if not isinstance(v, dict):
                lines.append(json.dumps(key) + ' = ' + value(v))
        lines.append('')
        for key, v in obj.items():
            if isinstance(v, dict):
                table(v, path + [key])
    table(data, [])
    result = '\n'.join(lines)
    tomllib.loads(result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cms-dir', type=Path, default=Path('/opt/cms'))
    p.add_argument('--run-dir', type=Path, default=Path('/opt/cms-run'))
    args = p.parse_args()
    rws_password = os.environ.get('CMS_RWS_PASSWORD')
    if not rws_password:
        p.error('CMS_RWS_PASSWORD must be set')
    with (args.cms_dir / 'config/cms.sample.toml').open('rb') as f:
        cms = tomllib.load(f)
    with (args.cms_dir / 'config/cms_ranking.sample.toml').open('rb') as f:
        rws = tomllib.load(f)
    # Assert that the expected upstream structure still exists before writing.
    required = {'services': ['Worker', 'Checker', 'EvaluationService', 'ScoringService'],
                'database': ['url'], 'web_server': ['secret_key'],
                'contest_web_server': ['listen_address', 'listen_port'],
                'admin_web_server': ['listen_address', 'listen_port'],
                'proxy_service': ['rankings']}
    for section, keys in required.items():
        for key in keys:
            if key not in cms.get(section, {}):
                raise ValueError('Unsupported CMS sample: missing ' + section + '.' + key)
    for key in ('bind_address', 'http_port', 'username', 'password'):
        if key not in rws:
            raise ValueError('Unsupported ranking sample: missing ' + key)
    db_password = quote(os.environ.get('CMS_DB_PASSWORD', 'lcoj_cms_2026'), safe='')
    cms['database']['url'] = 'postgresql+psycopg2://cmsuser:' + db_password + '@127.0.0.1:5432/cmsdb'
    cms['web_server']['secret_key'] = secrets.token_hex(16)
    cms['contest_web_server'].update(listen_address=['0.0.0.0'], listen_port=[8888])
    cms['admin_web_server'].update(listen_address='127.0.0.1', listen_port=8889)
    cms['proxy_service']['rankings'] = []
    # CWS requires coordinates for EvaluationService and ScoringService even
    # if neither process is started; an empty list prevents CWS from starting.
    for service in ('Worker', 'Checker', 'ProxyService'):
        if service in cms['services']:
            cms['services'][service] = []
    rws.update(bind_address='0.0.0.0', http_port=8890, username='rws_admin',
               password=rws_password, lib_dir=str(args.run_dir / 'rws-data'))
    etc = args.run_dir / 'etc'
    etc.mkdir(parents=True, exist_ok=True)
    (args.run_dir / 'rws-data').mkdir(parents=True, exist_ok=True)
    pairs = [('cms.toml', cms, 'cms.sample.toml'), ('cms_ranking.toml', rws, 'cms_ranking.sample.toml')]
    # The upstream installer copies unmodified sample files on first install.
    # Refuse to overwrite any existing customized configuration.
    for name, _, sample in pairs:
        path = etc / name
        if path.exists() and path.read_bytes() != (args.cms_dir / 'config' / sample).read_bytes():
            raise FileExistsError('Refusing to overwrite customized configuration: ' + str(path))
    import tempfile
    for name, config, _ in pairs:
        path = etc / name
        fd, temporary = tempfile.mkstemp(dir=etc, prefix='.' + name + '.')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(dump(config))
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)


if __name__ == '__main__':
    main()
