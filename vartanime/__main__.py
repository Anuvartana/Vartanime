# Backend launcher: `python -m vartanime` → API + static app on :8756.
import threading

from .server import start_server


def main():
  port = start_server(port=8756)
  print(f"Vartanime backend: http://127.0.0.1:{port}")
  threading.Event().wait()


if __name__ == '__main__':
  main()
