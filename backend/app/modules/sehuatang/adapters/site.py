"""Discuz adapter. Live writes require explicit operator validation opt-in."""

import os
from urllib.parse import urljoin
import httpx
from bs4 import BeautifulSoup
from ..schemas import AccountCreate
from ..types import SessionData, OperationResult
from .http_client import PinnedTransport
from .urls import validate_target, normalize_board
from .parsers import parse_topics, parse_login_state, parse_signin_state

UA = "Mozilla/5.0 MediaForge-Sehuatang/1.0"


class SehuatangSite:
    def __init__(self, base_url: str, transport=None):
        self.base_url = AccountCreate.valid_base(base_url)
        self.transport = transport
        self.before_submit = lambda: True

    def request(self, session, method, path, **kwargs):
        url = urljoin(self.base_url + "/", path)
        cookies = httpx.Cookies()
        host = httpx.URL(self.base_url).host
        for c in session.cookies:
            import time

            expiry = c.get("expirationDate", c.get("expires"))
            if (
                expiry is not None
                and float(expiry) > 0
                and float(expiry) <= time.time()
            ):
                continue
            domain = str(c.get("domain", "")).lstrip(".")
            if host != domain and not host.endswith("." + domain):
                continue
            cookies.set(
                c["name"], c["value"], domain=c["domain"], path=c.get("path", "/")
            )
        with httpx.Client(
            transport=self.transport
            or PinnedTransport(before_write=self.before_submit),
            cookies=cookies,
            headers={"User-Agent": session.user_agent, "Referer": self.base_url + "/"},
            timeout=15,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            for _ in range(5):
                validate_target(url, self.base_url)
                r = client.request(method, url, **kwargs)
                if r.status_code in (301, 302, 303, 307, 308):
                    if method != "GET":
                        return r  # Never replay a POST across redirects.
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                r.raise_for_status()
                return r
            raise ValueError("站点重定向次数过多")

    def test_session(self, session):
        text = self.request(session, "GET", "/index.php").text
        state = parse_login_state(text)
        if state == "authenticated":
            from .parsers import parse_user_id

            session.user_id = parse_user_id(text)
        return OperationResult(
            "succeeded" if state == "authenticated" else "needs_attention",
            (
                "登录状态有效"
                if state == "authenticated"
                else ("登录已失效" if state == "anonymous" else "需要登录或人工验证")
            ),
        )

    def login(self, auth):
        from .browser import BrowserSessionProvider

        return BrowserSessionProvider().login(auth, self.base_url)

    def list_topics(self, session, fids):
        found = {}
        failures = 0
        for fid in fids:
            try:
                fid = normalize_board(fid, self.base_url)
                r = self.request(
                    session, "GET", f"/forum.php?mod=forumdisplay&fid={fid}&page=1"
                )
                if parse_login_state(r.text) == "blocked":
                    raise PermissionError("站点需要人工验证")
                for topic in parse_topics(r.text, fid, self.base_url):
                    found[topic.tid] = topic
            except PermissionError:
                raise
            except (httpx.HTTPError, OSError, ValueError):
                failures += 1
        if fids and failures == len(fids):
            raise OSError("所有板块读取失败")
        return list(found.values())

    def check_topic(self, session, topic):
        text = self.request(session, "GET", topic.url).text
        if parse_login_state(text) != "authenticated":
            return OperationResult("needs_attention", "登录状态无法确认")
        soup = BeautifulSoup(text, "html.parser")
        if not soup.select_one('input[name="formhash"]') or not soup.select_one(
            "#fastpostsubmit"
        ):
            return OperationResult("not_submitted", "帖子不可回复")
        return OperationResult("succeeded", "帖子可回复")

    def signin(self, session):
        text = self.request(session, "GET", "/plugin.php?id=dd_sign:index").text
        if parse_signin_state(text) == "signed":
            return OperationResult("already_done", "今日已签到")
        if os.getenv("SEHUATANG_WRITES_VERIFIED") != "1":
            return OperationResult(
                "needs_attention", "尚未完成站点写入验收，自动签到未启用"
            )
        if parse_login_state(text) != "authenticated":
            return OperationResult("needs_attention", "需要重新登录或人工验证")
        soup = BeautifulSoup(text, "html.parser")
        form = soup.select_one('form#signform, form[name="signform"]')
        if form is None:
            return OperationResult(
                "needs_attention", "当前签到需动态或人工验证，未提交"
            )
        from urllib.parse import urlsplit, parse_qs

        action = urljoin(self.base_url + "/", form.get("action", ""))
        validate_target(action, self.base_url)
        query = parse_qs(urlsplit(action).query)
        if (
            not query.get("id", [""])[0].startswith("dd_sign")
            or form.get("method", "").lower() != "post"
        ):
            return OperationResult("not_submitted", "未识别可信的签到表单")
        fields = {
            n["name"]: n.get("value", "")
            for n in form.select(
                'input[type="hidden"][name], input[name="formhash"], button[name="signsubmit"]'
            )
        }
        if not fields.get("formhash"):
            return OperationResult("not_submitted", "缺少签到凭据")
        try:
            if not self.before_submit():
                return OperationResult(
                    "not_submitted", "执行窗口结束或账号锁失效，未提交"
                )
            self.request(session, "POST", action, data=fields)
            return self.verify(session, "signin")
        except Exception:
            return OperationResult("unknown", "签到提交结果不明，请只读核实")

    def reply(self, session, topic, message):
        if os.getenv("SEHUATANG_WRITES_VERIFIED") != "1":
            return OperationResult(
                "needs_attention", "尚未完成站点写入验收，自动回帖未启用"
            )
        if not topic.tid.isdecimal() or not topic.fid.isdecimal():
            return OperationResult("not_submitted", "帖子标识无效")
        text = self.request(session, "GET", topic.url).text
        if parse_login_state(text) != "authenticated":
            return OperationResult("needs_attention", "请重新登录或人工验证")
        soup = BeautifulSoup(text, "html.parser")
        token = soup.select_one('input[name="formhash"]')
        if not token or not soup.select_one("#fastpostsubmit"):
            return OperationResult("not_submitted", "帖子不可回复")
        pid = None
        try:
            if not self.before_submit():
                return OperationResult(
                    "not_submitted", "执行窗口结束或账号锁失效，未提交"
                )
            r = self.request(
                session,
                "POST",
                f"/forum.php?mod=post&action=reply&fid={topic.fid}&tid={topic.tid}&replysubmit=yes&inajax=1",
                data={
                    "formhash": token.get("value", ""),
                    "message": message,
                    "usesig": "",
                    "subject": "",
                },
            )
            # Only a structured acknowledgement tied to this user and thread supplies a locator.
            try:
                receipt = r.json()
            except ValueError:
                receipt = {}
            if (
                receipt.get("code") == "post_reply_succeed"
                and str(receipt.get("tid")) == topic.tid
                and session.user_id
                and str(receipt.get("uid")) == session.user_id
                and str(receipt.get("pid", "")).isdecimal()
            ):
                pid = str(receipt["pid"])
                result = self.verify(session, "reply", topic.tid, message, pid)
                result.remote_post_id = pid
                return result
            return OperationResult("unknown", "已提交，未取得可信的本次回帖标识")
        except Exception:
            return OperationResult(
                "unknown", "提交结果不明确，请只读核实，勿重复发布", pid
            )

    def verify(self, session, kind, tid=None, message=None, remote_post_id=None):
        if kind == "signin":
            state = parse_signin_state(
                self.request(session, "GET", "/plugin.php?id=dd_sign:index").text
            )
            return OperationResult(
                "already_done" if state == "signed" else "unknown",
                "已签到" if state == "signed" else "签到状态无法确认",
            )
        if (
            not remote_post_id
            or not tid
            or not tid.isdecimal()
            or not remote_post_id.isdecimal()
        ):
            return OperationResult("unknown", "缺少本次回帖定位标识，不能可靠确认")
        url = f"/forum.php?mod=viewthread&tid={tid}&pid={remote_post_id}&page=1"
        soup = BeautifulSoup(self.request(session, "GET", url).text, "html.parser")
        post = soup.select_one("#postmessage_" + remote_post_id)
        from urllib.parse import parse_qs, urlsplit

        container = soup.select_one("#post_" + remote_post_id)
        authors = container.select(".authi a[href]") if container else []
        author_matches = any(
            str(parse_qs(urlsplit(a.get("href", "")).query).get("uid", [""])[0])
            == session.user_id
            or ("space-uid-" + str(session.user_id) + ".html") in a.get("href", "")
            for a in authors
        )
        if (
            session.user_id
            and author_matches
            and post
            and post.get_text(strip=True) == (message or "").strip()
        ):
            return OperationResult(
                "succeeded", "回帖作者及内容已核实", remote_post_id, self.base_url + url
            )
        return OperationResult("unknown", "未确认本次回帖")
