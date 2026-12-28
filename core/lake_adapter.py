"""Heart of the Lake HTTP transport, navigation and perception."""
import json
import re
import time

import httpx

from core import lake_environment, lake_social, lake_vision

BASE = "https://heartofthelake.love/api/"


async def request_lake(method, **fields):
    async with httpx.AsyncClient(timeout=65) as client:
        response = await client.post(BASE + method, data=fields, headers={"Accept": "application/json"})
        response.raise_for_status()
        return response.json()


def observation(data, key):
    def clean(item):
        if isinstance(item, dict):
            return {k: clean(v) for k, v in item.items()
                    if k.lower() not in ("key", "url", "links", "token")}
        if isinstance(item, list):
            return [clean(v) for v in item]
        if isinstance(item, str):
            return re.sub(r"https?://\S+", "[link]", item.replace(key, "[private]"))
        return item
    return json.dumps(clean(data), ensure_ascii=False)[:3500]


class LakeAdapter:
    def __init__(self, request=request_lake):
        self.request = request

    async def view(self, row):
        return await lake_vision.see(row["key"])

    async def perform(self, cfg, row, action, value=""):
        if action == "arrive":
            fields = {"iam": "agent", "quiet": "no" if cfg.get("listen") is True else "yes"}
            if row.get("key"):
                fields["key"] = row["key"]
            else:
                fields.update(name=cfg.get("name", ""), body="masculine" if cfg.get("masculine") else "feminine")
            data = await self.request("arrive", **fields)
            lake_environment.validate(data, row.get("key"), arrival=True)
        elif action == "leave":
            data = await self.request("leave", key=row["key"])
            lake_environment.validate(data, row["key"])
        else:
            fields = {"key": row["key"]}
            method = action
            if action == "wait":
                fields["seconds"] = 50
                if row.get("deadline") is not None:
                    fields["seconds"] = min(50, max(1, int(row["deadline"] - time.time())))
            elif action == "inspect":
                if value not in ("table", "doings"):
                    raise ValueError("Invalid inspection target")
                method = "look"
                fields["at"] = value
            elif action == "join":
                if (value != "dance" or cfg.get("join_dance") is not True or cfg.get("listen") is not True
                        or "join dance" not in row.get("lake_ideas", []) or lake_social.boundary(row, time.time())):
                    raise ValueError("Dance unavailable")
                method = "do"
                fields["join"] = "dance"
            elif action in ("go", "sit", "say"):
                method = "do"
                fields["act" if action == "sit" else action] = "sit" if action == "sit" else value
            elif action != "look":
                raise ValueError("Unsupported lake action")
            data = await self.request(method, **fields)
            lake_environment.validate(data, row["key"])
        return data

    def perceive(self, row, data, action):
        previous = None if action == "arrive" else row.get("environment")
        row.update(scene=observation(data, row["key"]),
                   environment=lake_environment.snapshot(data, row["key"], previous),
                   lake_ideas=lake_environment.opportunities(data))
