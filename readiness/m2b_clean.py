"""Delete each paper's staged Moodle files once the test tab has built it (keeps disk use small)."""
import time, re
from pathlib import Path
OUT = Path(__file__).resolve().parent / "data" / "out"
while True:
    for r in OUT.glob("m2b_result_*.json"):
        code = r.name[len("m2b_result_"):-5]
        for f in OUT.glob(f"m2b_{code}_*.json"):
            if re.fullmatch(rf"m2b_{re.escape(code)}_\d+\.json", f.name): f.unlink(missing_ok=True)
    time.sleep(30)
