"""One command for local demo: run a worker thread and loopback server."""
import threading
import time
import uvicorn
from app.config import Settings
from app.main import create_app
from app.store import Store
from app.worker import run_one

def main():
    settings=Settings()
    store=Store(settings)
    store.initialise()
    stop=threading.Event()
    def work():
        while not stop.is_set():
            if not run_one(store):
                stop.wait(settings.poll_seconds)
    thread=threading.Thread(target=work,daemon=True)
    thread.start()
    try:
        uvicorn.run(create_app(settings),host="127.0.0.1",port=8000)
    finally:
        stop.set()
        thread.join(timeout=5)

if __name__=="__main__":
    main()
