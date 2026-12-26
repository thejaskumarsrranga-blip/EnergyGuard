"""Optional always-on Render worker. Uses existing database and notification environment."""
import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from db import connect
from operations import jobs
if __name__=='__main__':
    while True:
        try:
            with connect() as c:jobs(c,limit=3)
        except Exception as e:print('Delivery worker error:',type(e).__name__,flush=True)
        time.sleep(5)
