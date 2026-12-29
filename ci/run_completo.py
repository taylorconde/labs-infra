import sys
import time

from labs import health

tenant, job = sys.argv[1:]
run_id = health.launch(tenant, job)
deadline = time.monotonic() + 180
while (status := health.run_status(tenant, run_id)) not in ("SUCCESS", "FAILURE", "CANCELED"):
    if time.monotonic() > deadline:
        break
    time.sleep(3)
print(f"{tenant} {job} {run_id}: {status}")
sys.exit(status != "SUCCESS")
