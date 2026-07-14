import subprocess
import threading
import time
import uvicorn
from core.api import app

def start_backend():
    print("Starting FastAPI backend on http://127.0.0.1:8000...")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")

def start_frontend():
    print("Starting Next.js Web Frontend on http://127.0.0.1:3000...")

    subprocess.run(["npm", "run", "dev"], cwd="frontend")

if __name__ == "__main__":

    t_api = threading.Thread(target=start_backend, daemon=True)
    t_api.start()
    

    time.sleep(2)
    

    start_frontend()
