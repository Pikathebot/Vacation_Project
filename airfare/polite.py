"""Safeguards a live collector must pass before each request: robots.txt, rate limits, and access challenges.

Access challenges (CAPTCHA, bot checks, 403/429) stop collection for that source. They are never bypassed.
"""
import math
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

USER_AGENT = "APIx-research-collector"
CHALLENGE_STATUSES = {403, 429}
CHALLENGE_MARKERS = ("captcha", "are you a robot", "verify you are human", "unusual traffic", "cf-chl")


class AccessBlocked(RuntimeError):
    """robots.txt disallows the URL or the site presented an access challenge. Stop collecting this source."""


class PoliteGate:
    def __init__(self, client, min_interval=10.0, clock=time.monotonic, sleep=time.sleep):
        self.client = client
        self.min_interval = min_interval
        self.clock, self.sleep = clock, sleep
        self.robots, self.last = {}, {}

    def _rules(self, origin):
        if origin not in self.robots:
            response = self.client.get(f"{origin}/robots.txt", headers={"User-Agent": USER_AGENT})
            rules = RobotFileParser()
            if response.status_code in (401, 403) or response.status_code >= 500:
                rules.disallow_all = True  # RFC 9309: an unreachable robots.txt means full disallow
            elif response.status_code >= 400:
                rules.allow_all = True
            else:
                rules.parse(response.text.splitlines())
            self.robots[origin] = rules
        return self.robots[origin]

    def check(self, url):
        """Call before every page load (httpx or Playwright). Blocks until the per-site delay has passed."""
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        rules = self._rules(origin)
        if not rules.can_fetch(USER_AGENT, url):
            raise AccessBlocked(f"robots.txt disallows {url}")
        delay = max(self.min_interval, float(rules.crawl_delay(USER_AGENT) or 0))
        wait = self.last.get(origin, -math.inf) + delay - self.clock()
        if wait > 0:
            self.sleep(wait)
        self.last[origin] = self.clock()

    def get(self, url):
        self.check(url)
        response = self.client.get(url, headers={"User-Agent": USER_AGENT})
        raise_if_challenged(response.status_code, response.text, url)
        response.raise_for_status()
        return response


def raise_if_challenged(status, body, url):
    lowered = body.lower()
    if status in CHALLENGE_STATUSES or any(marker in lowered for marker in CHALLENGE_MARKERS):
        raise AccessBlocked(f"Access challenge at {url} (HTTP {status}). Stop collecting this source.")
