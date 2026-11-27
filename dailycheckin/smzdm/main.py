import hashlib
import json
import os
import time

import requests
import urllib3

from dailycheckin import CheckIn

urllib3.disable_warnings()


class CookieExpiredError(RuntimeError):
    """Cookie 已失效或接口异常，需要重新导出并更新 Secret。

    失败必须抛异常：外层 main() 只在异常时打 ❌ 并把原文写进 CI 日志。
    旧版只取 error_msg 不判 error_code，Cookie 失效时 CI 照打 ✅，
    失效与否只能靠 Bark 文本人工辨认。
    """


class SMZDM(CheckIn):
    name = "什么值得买"

    def __init__(self, check_item: dict):
        self.check_item = check_item

    def robot_token(self, headers):
        ts = round(time.time() * 1000)
        url = "https://user-api.smzdm.com/robot/token"
        data = {
            "f": "android",
            "v": "10.4.1",
            "weixin": 1,
            "time": ts,
            "sign": hashlib.md5(
                bytes(
                    f"f=android&time={ts}&v=10.4.1&weixin=1&key=apr1$AwP!wRRT$gJ/q.X24poeBInlUJC",
                    encoding="utf-8",
                )
            )
            .hexdigest()
            .upper(),
        }
        html = requests.post(url=url, headers=headers, data=data)
        result = html.json()
        if not (result.get("data") or {}).get("token"):
            raise CookieExpiredError(
                "什么值得买 robot_token 获取失败（error_code={}，error_msg={}），"
                "Cookie 可能已失效，需重新导出 smzdm.com 的 Cookie "
                "整串并更新 Secret".format(
                    result.get("error_code"), result.get("error_msg")
                )
            )
        token = result["data"]["token"]
        return token

    def sign(self, headers, token):
        time_stamp = round(time.time() * 1000)
        data = {
            "f": "android",
            "v": "10.4.1",
            "sk": "ierkM0OZZbsuBKLoAgQ6OJneLMXBQXmzX+LXkNTuKch8Ui2jGlahuFyWIzBiDq/L",
            "weixin": 1,
            "time": time_stamp,
            "token": token,
            "sign": hashlib.md5(
                bytes(
                    f"f=android&sk=ierkM0OZZbsuBKLoAgQ6OJneLMXBQXmzX+LXkNTuKch8Ui2jGlahuFyWIzBiDq/L&time={time_stamp}&token={token}&v=10.4.1&weixin=1&key=apr1$AwP!wRRT$gJ/q.X24poeBInlUJC",
                    encoding="utf-8",
                )
            )
            .hexdigest()
            .upper(),
        }
        url = "https://user-api.smzdm.com/checkin"
        resp = requests.post(url=url, headers=headers, data=data)
        return resp.json(), data

    def main(self):
        cookie = self.check_item.get("cookie")
        headers = {
            "Host": "user-api.smzdm.com",
            "Content-Type": "application/x-www-form-urlencoded",
            "Cookie": cookie,
            "User-Agent": "smzdm_android_V10.4.1 rv:841 (22021211RC;Android12;zh)smzdmapp",
        }
        token = self.robot_token(headers)
        result, _ = self.sign(headers, token)
        if str(result.get("error_code")) != "0":
            raise CookieExpiredError(
                "什么值得买签到异常（error_code={}，error_msg={}），"
                "Cookie 可能已失效，需重新导出 smzdm.com 的 Cookie "
                "整串并更新 Secret".format(
                    result.get("error_code"), result.get("error_msg")
                )
            )
        info = result.get("data") or {}
        # 正常业务回显（含「已签到」）error_code 都是 '0'；is_signed_today
        # 为 '1' 时展示确定状态，否则用 error_msg 原文兜底。
        signed = str(info.get("is_signed_today")) == "1"
        msg = [
            {"name": "签到状态", "value": "已签到" if signed else result.get("error_msg")},
            {"name": "连续签到", "value": "{} 天".format(info.get("daily_num"))},
            {"name": "积分", "value": info.get("cpoints")},
            {"name": "经验", "value": info.get("cexperience")},
            {"name": "金币", "value": info.get("cgold")},
            {"name": "碎银", "value": info.get("cprestige")},
        ]
        msg = "\n".join([f"{one.get('name')}: {one.get('value')}" for one in msg])
        return msg


if __name__ == "__main__":
    with open(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json"),
        encoding="utf-8",
    ) as f:
        datas = json.loads(f.read())
    _check_item = datas.get("SMZDM", [])[0]
    print(SMZDM(check_item=_check_item).main())
