"""設定を読み、信頼境界の前提を検証する。"""
import json
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent


def load_config(path=ROOT / 'config/office.json'):
    with open(path, encoding='utf-8') as f:
        cfg = json.load(f)
    if cfg['listen']['host'] != '127.0.0.1':
        raise ValueError('listen_host_invalid')
    upstream = urlsplit(cfg['upstream']['baseUrl'])
    if upstream.scheme != 'http' or upstream.hostname != '127.0.0.1' or upstream.username or upstream.password or upstream.path not in ('', '/') or upstream.query or upstream.fragment:
        raise ValueError('upstream_invalid')
    if cfg['display']['agents'] != ['aya','miku','kyoko','haruka','yuki','sakura','yoko','mausbot']:
        raise ValueError('display_agents_invalid')
    if cfg['public']['basePath'] != '/' or cfg['public']['roomDeepLink']:
        raise ValueError('unsupported_public_configuration')
    origin = cfg['public']['origin']
    if origin:
        parsed = urlsplit(origin)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise ValueError('origin_invalid')
    app_url = cfg['public']['appUrl']
    if app_url:
        parsed = urlsplit(app_url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('app_url_invalid')
    if cfg['state']['refreshSec'] < 10:
        raise ValueError('refresh_invalid')
    return cfg
