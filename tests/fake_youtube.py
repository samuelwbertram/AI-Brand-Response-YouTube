"""A fake YouTube Data API v3 for offline tests.

Mimics the endpoints the scraper uses (search, videos, commentThreads, comments), the
separate 100-call search bucket and the 10,000-unit shared bucket, comments-disabled
videos, and videos whose comments grow over time. Fully deterministic per video ID.
"""
import json
import random


class Resp:
    def __init__(self, code, js=None, text=""):
        self.status_code, self._js = code, js
        self.text = text or json.dumps(js or {})

    def json(self):
        return self._js


class FakeYouTube:
    def __init__(self, clock, small=False, unit_quota=10000, search_quota=100):
        self.clock = clock            # callable returning the simulated "now"
        self.small = small
        self.unit_quota, self.search_quota = unit_quota, search_quota
        self.videos = {}
        self.new_day()

    def new_day(self):
        self.units_today = 0
        self.search_today = 0

    def _video(self, vid):
        if vid not in self.videos:
            r = random.Random(vid)
            sizes = [0, 3, 10, 30] if self.small else [0, 5, 40, 300, 1500, 4000]
            self.videos[vid] = {"born": self.clock(), "base": r.choice(sizes), "disabled": r.random() < 0.05}
        return self.videos[vid]

    def _threads(self, vid):
        v = self._video(vid)
        age = max(0, (self.clock() - v["born"]).days)
        n = int(v["base"] * (1 + 0.2 * min(age, 10)))
        r = random.Random(vid + "t")
        return [(f"{vid}_c{i}", r.choice([0, 0, 0, 1, 3, 8]) + (age if i % 50 == 0 else 0)) for i in range(n)]

    # requests.Session-compatible
    def get(self, url, params, timeout=30):
        ep = url.rsplit("/", 1)[1]
        if ep == "search":
            self.search_today += 1
            if self.search_today > self.search_quota:
                return Resp(403, text="quotaExceeded")
            r = random.Random(params["q"] + params["publishedAfter"] + params["publishedBefore"][:10])
            tag = params["publishedAfter"][:10] + "_" + params["publishedBefore"][:10]
            items = [{"id": {"videoId": f"{params['q'][:6]}_{tag}_{k}"},
                      "snippet": {"title": "t", "description": "d", "channelTitle": "ch",
                                  "channelId": "UC1", "publishedAt": params["publishedBefore"]}}
                     for k in range(r.choice([0, 1, 2, 3]))]
            return Resp(200, {"items": items, "pageInfo": {"totalResults": len(items)}})
        self.units_today += 1
        if self.units_today > self.unit_quota:
            return Resp(403, text="quotaExceeded")
        if ep == "videos":
            return Resp(200, {"items": [{"id": i, "snippet": {"tags": ["x"]}, "statistics": {"viewCount": "10"},
                                         "contentDetails": {}, "status": {}, "topicDetails": {}}
                                        for i in params["id"].split(",")]})
        if ep == "commentThreads":
            vid = params["videoId"]
            if self._video(vid)["disabled"]:
                return Resp(403, text="commentsDisabled")
            th = self._threads(vid)
            if params["order"] == "relevance":
                th = sorted(th, key=lambda x: -x[1])
            start = int(params.get("pageToken") or 0)
            items = []
            for cid, rc in th[start:start + 100]:
                inline = [{"id": f"{cid}.r{j}", "snippet": {"authorChannelId": {"value": "UCx"}, "likeCount": j,
                                                             "textDisplay": "reply",
                                                             "publishedAt": "2026-11-01T00:00:00Z",
                                                             "updatedAt": "2026-11-01T00:00:00Z"}}
                          for j in range(min(rc, 5))]
                items.append({"snippet": {"topLevelComment": {"id": cid, "snippet": {
                    "authorChannelId": {"value": "UCa"}, "likeCount": rc * 2, "textDisplay": "hello",
                    "publishedAt": "2026-11-01T00:00:00Z", "updatedAt": "2026-11-01T00:00:00Z"}},
                    "totalReplyCount": rc, "canReply": True, "isPublic": True},
                    "replies": {"comments": inline}})
            js = {"items": items}
            if start + 100 < len(th):
                js["nextPageToken"] = str(start + 100)
            return Resp(200, js)
        if ep == "comments":
            pid = params["parentId"]
            return Resp(200, {"items": [{"id": f"{pid}.r{j}", "snippet": {"authorChannelId": {"value": "UCx"},
                                                                       "likeCount": 0, "textDisplay": "reply",
                                                                       "publishedAt": "2026-11-01T00:00:00Z",
                                                                       "updatedAt": "2026-11-01T00:00:00Z"}}
                                        for j in range(8)]})
        return Resp(404, text="not found")
