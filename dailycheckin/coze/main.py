"""扣子（coze.cn，2026-12-11 起为 lite.trae.cn）每日登录积分。

机制（2026-12-08 抓包实测）：

- 「每日登录积分」没有领取按钮，服务端在当天首个带登录态的请求时自动发放。
  活动期（2026-12-04 14:00 ~ 12-15 24:00）每日 120，平时 60；积分当天过期，攒不住。
- 本插件先 GET 一次主站页面（等效浏览器打开网页，触发登录态），再查余额接口验收。
- ``GET /api/marketplace/trade/credit/balance`` 返回按 source 分组的积分快照：
  ``items[].total`` 是该来源累计获得，``items[].remaining`` 是未消耗余额，
  ``data.total_balance`` 是总余额，``data.total_remain`` 是总可用余额。
  实测签名参数（msToken / a_bogus）与业务参数均可省略，纯 Cookie 鉴权。
- **发放验收靠 Bark 数字对比**：当天 ``source=24``（活动积分）的 total 相比昨天
  +120/+60 即发放成功。CI 无状态存不了上趟值，明天由巡检核对。

注意事项：

- Cookie 是字节 passport 会话（核心字段 ``sessionid`` / ``sid_tt``），sid_guard
  实测 60 天有效、不自动续期；过期从浏览器重新导出。
- 2026-12-11 域名迁到 lite.trae.cn 且要求重新登录：届时 BASE 常量与 Cookie 都要更新。
- 只发 GET，不发任何 POST/claim：发放由服务端自动完成，没有已知的手动领取接口，
  盲打写接口只会碰风控。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from dailycheckin import CheckIn

# 2026-12-11 迁移后改为 https://lite.trae.cn（过渡期到 2027-01-07）
BASE = "https://www.coze.cn"
HOME_URL = BASE + "/"
BALANCE_URL = BASE + "/api/marketplace/trade/credit/balance"

SOURCE_REWARD = 24  # 活动/奖励积分（每日登录积分归入此来源）

BASE_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": BASE + "/",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
    ),
    "agw-js-conv": "str",
}


class NeedAuthError(RuntimeError):
    """Cookie 失效，需要重新导出 coze.cn 会话并更新 Secret。"""


def _request(url, cookie, timeout=20):
    """GET 请求，返回 (status, body)。401/403 视为登录态失效。"""
    headers = dict(BASE_HEADERS)
    headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise NeedAuthError(f"扣子会话已失效（HTTP {exc.code}），请重新导出 coze.cn 的 Cookie 并更新 Secret") from exc
        return exc.code, exc.read().decode("utf-8", "replace")
    except urllib.error.URLError as exc:
        raise RuntimeError(f"扣子请求网络错误：{exc.reason}") from exc


def _balance(cookie):
    """查积分余额，返回 data dict；非 JSON / code!=0 一律显式报错。"""
    status, raw = _request(BALANCE_URL, cookie)
    if not raw.strip():
        raise RuntimeError(f"余额接口 HTTP {status} 空响应")
    try:
        parsed = json.loads(raw)
    except ValueError:
        raise RuntimeError(f"余额接口 HTTP {status} 非 JSON 响应：{raw[:120]}") from None
    if not isinstance(parsed, dict) or "code" not in parsed:
        raise RuntimeError(f"余额接口 HTTP {status} 响应格式异常")
    if parsed.get("code") != 0:
        # 字节网关登录态失效时通常 code!=0 且带 110xxx/8 位码，文案里带上原样信息
        raise RuntimeError(
            f"扣子余额接口返回失败 code={parsed.get('code')} msg={parsed.get('message') or ''}（HTTP {status}）"
        )
    data = parsed.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("余额接口缺少 data，接口可能已改版")
    return data


class Coze(CheckIn):
    name = "扣子积分"

    def __init__(self, check_item):
        self.check_item = check_item

    def _cookie(self):
        cookie = (self.check_item.get("cookie") or "").strip()
        if not cookie:
            raise RuntimeError("COZE 配置缺少 cookie：需浏览器导出 coze.cn 的 Cookie 整串（含 sessionid）")
        if "sessionid" not in cookie:
            raise RuntimeError("COZE cookie 里没有 sessionid，请重新从浏览器导出完整会话")
        return cookie

    def check_only(self):
        """只读自检：仅查余额，不触发页面探针。"""
        cookie = self._cookie()
        data = _balance(cookie)
        return _summarize(data)

    def main(self):
        cookie = self._cookie()

        # 登录探针：GET 一次主站 HTML，等效浏览器打开网页。
        # 每日登录积分由服务端在登录态请求时自动发放，这里不猜具体触发接口。
        _status, _body = _request(HOME_URL, cookie)

        data = _balance(cookie)
        lines = _summarize(data)
        lines.insert(0, "登录探针已执行，当日额度由服务端自动发放")
        lines.append("验收口径：活动积分「累计获得」较昨日 +120/+60 即发放成功")
        return "\n".join(lines)


def _summarize(data):
    """把 balance 响应转成人读行；source=24 是每日登录积分所在来源。"""
    lines = []
    total_balance = data.get("total_balance")
    total_remain = data.get("total_remain")
    if total_balance is not None:
        lines.append(f"积分总余额：{total_balance}（可用 {total_remain}）")
    for item in data.get("items") or []:
        if not isinstance(item, dict):
            continue
        if item.get("source") == SOURCE_REWARD:
            lines.append(
                f"活动积分：累计获得 {item.get('total')}，剩余 {item.get('remaining')}（当天过期，勿攒）"
            )
    if not lines:
        lines.append(f"余额快照：{json.dumps(data, ensure_ascii=False)[:200]}")
    return lines


if __name__ == "__main__":
    import os

    _root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(_root, "config.json"), encoding="utf-8") as f:
        _datas = json.loads(f.read())
    print(Coze(check_item=_datas.get("COZE", [])[0]).main())
