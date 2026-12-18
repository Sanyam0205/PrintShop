"""Prints the raw last print tasks so we can confirm field names and status codes."""
import json
import os

import bambu_cloud as bc

state = os.environ.get("STATE_DIR", "/data")
for t in bc.fetch_tasks(bc.load_token(state), os.environ.get("BAMBU_REGION", "global"), limit=5):
    slim = {k: v for k, v in t.items() if k not in ('cover', 'instRateItem', 'designTitleTranslated', 'instanceTitleTranslated')}
    print(json.dumps(slim, indent=1, ensure_ascii=False))
    print("---")
