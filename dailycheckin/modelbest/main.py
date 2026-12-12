"""面壁智能 ModelBest（platform.modelbest.cn）每日签到。

接口（前端 bundle 实测）：
  GET  /api/rewards              → {daily_checkin_enabled, daily_checkin_points, claimed_today}
  POST /api/rewards/daily-checkins → 领取今日签到（无 body）

鉴权：Authorization: Bearer <map_token>（浏览器 localStorage['map_token']，JWT，约 7 天有效）。
响应信封 {code, message, data}，code=0 成功。签到后重查 /rewards 确认 claimed_today。
"""

from __future__ import annotations

import requests

from dailycheckin import CheckIn

BASE = "https://platform.modelbest.cn"
REWARDS_URL = f"{BASE}/api/rewards"
CLAIM_URL = f"{BASE}/api/rewards/daily-checkins"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)


class ModelBest(CheckIn):
    name = "面壁ModelBest积分"

    def __init__(self, check_item):
        self.check_item = check_item

    def main(self):
        token = (self.check_item.get("token") or "").strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if not token:
            raise RuntimeError("缺少 token：请在 config.json 的 MODELBEST 里填 map_token")
        session = requests.Session()
        session.headers.update({
            "user-agent": USER_AGENT,
            "accept": "application/json",
            "accept-language": "zh-CN,zh;q=0.9",
            "authorization": f"Bearer {token}",
        })
        proxy = self.check_item.get("proxy", "")
        if proxy:
            session.proxies.update({"http": proxy, "https": proxy})

        data = self._api(session, "GET", REWARDS_URL)
        points = data.get("daily_checkin_points")
        if not data.get("daily_checkin_enabled"):
            return "每日签到未开启（daily_checkin_enabled=false）"

        if data.get("claimed_today"):
            return f"今日已领取（每日 {points} 积分）"

        self._api(session, "POST", CLAIM_URL)
        after = self._api(session, "GET", REWARDS_URL)
        if after.get("claimed_today"):
            return f"领取成功 +{after.get('daily_checkin_points') or points} 积分"
        raise RuntimeError("领取后复查仍显示未领取（claimed_today=false）")

    @staticmethod
    def _api(session: requests.Session, method: str, url: str) -> dict:
        resp = session.request(method, url, timeout=30)
        if resp.status_code in (401, 403):
            raise RuntimeError(f"HTTP {resp.status_code}：登录态已失效（map_token 约 7 天过期），请重新获取 token")
        try:
            payload = resp.json()
        except ValueError:
            raise RuntimeError(f"响应不是 JSON（HTTP {resp.status_code}）：{resp.text[:120]}")
        code = payload.get("code")
        if code != 0:
            raise RuntimeError(f"接口返回失败 code={code} msg={payload.get('message') or ''}")
        data = payload.get("data")
        return data if isinstance(data, dict) else {}


if __name__ == "__main__":
    import json
    import os

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(_root, "config.json"), encoding="utf-8") as f:
        datas = json.loads(f.read())
    _check_item = datas.get("MODELBEST", [])[0]
    print(ModelBest(check_item=_check_item).main())
