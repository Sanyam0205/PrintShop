"""Tiny Printsbee REST client."""
import requests


class Printsbee:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/") + "/api/v1"

    def spools_in_location(self, location: str) -> list[dict]:
        r = requests.get(f"{self.base}/spool", params={"location": location, "allow_archived": "false"}, timeout=20)
        r.raise_for_status()
        return r.json()

    def use_weight(self, spool_id: int, grams: float) -> dict:
        r = requests.put(f"{self.base}/spool/{spool_id}/use", json={"use_weight": grams}, timeout=20)
        r.raise_for_status()
        return r.json()
