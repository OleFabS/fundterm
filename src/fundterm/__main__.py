import argparse
import os
import socket
import threading
import webbrowser

import uvicorn

from fundterm.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev", action="store_true", help="Enable development providers")
    if parser.parse_args().dev:
        os.environ["FUNDTERM_DEV"] = "1"

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port))

        def open_browser() -> None:
            if server.started:
                print(f"fundterm: http://127.0.0.1:{port}", flush=True)
                webbrowser.open(f"http://127.0.0.1:{port}")
            elif not server.should_exit:
                timer = threading.Timer(0.1, open_browser)
                timer.daemon = True
                timer.start()

        open_browser()
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
