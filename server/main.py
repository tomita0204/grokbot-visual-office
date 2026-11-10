"""ローカル専用オフィスサーバーの起動点。"""
import argparse
import logging
import threading
from .collector import Collector
from .config import load_config
from .http import OfficeServer


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='config/office.json')
    args = parser.parse_args()
    cfg = load_config(args.config)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    collector = Collector(cfg)
    threading.Thread(target=collector.run, daemon=True, name='collector').start()
    server = OfficeServer((cfg['listen']['host'], cfg['listen']['port']), collector, cfg)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == '__main__': main()
