"""Entry point for Local Chatter."""
from __future__ import annotations

import argparse
import logging

from local_chatter.config import AppConfig
from local_chatter.gui.app import App
from local_chatter.net.session import Session
from local_chatter.util.logging import init_logging


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Chatter — LAN voice call")
    parser.add_argument("--mode", choices=("host", "client"), help="preselect mode")
    parser.add_argument("--peer", help="peer host IP (client mode)")
    parser.add_argument("--name", help="username override")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    args = parser.parse_args()

    init_logging(level=logging.DEBUG if args.debug else logging.INFO)

    config = AppConfig.load()
    if args.name:
        config.username = args.name
    if args.peer:
        config.last_host_ip = args.peer

    session = Session()
    app = App(session=session, config=config, preselect_mode=args.mode)
    try:
        app.mainloop()
    finally:
        session.disconnect()


if __name__ == "__main__":
    main()
