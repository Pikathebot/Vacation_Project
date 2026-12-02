import httpx
import pytest

from airfare.polite import AccessBlocked, PoliteGate

ROBOTS = "User-agent: *\nDisallow: /private\nCrawl-delay: 30\n"


def gate(pages, robots_status=200):
    def site(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(robots_status, text=ROBOTS)
        status, body = pages[request.url.path]
        return httpx.Response(status, text=body)

    now, slept = [0.0], []
    def sleep(seconds):
        slept.append(seconds)
        now[0] += seconds
    client = httpx.Client(transport=httpx.MockTransport(site))
    return PoliteGate(client, min_interval=10, clock=lambda: now[0], sleep=sleep), slept


def test_robots_and_crawl_delay():
    polite, slept = gate({"/fares": (200, "ok")})
    assert polite.get("https://example.test/fares").text == "ok"
    polite.get("https://example.test/fares")
    assert slept == [30]  # Crawl-delay beats the shorter minimum interval
    with pytest.raises(AccessBlocked, match="robots.txt"):
        polite.check("https://example.test/private/x")


@pytest.mark.parametrize("status, body", [(429, ""), (403, ""), (200, "<div class='g-recaptcha'>")])
def test_access_challenges_stop_collection(status, body):
    polite, _ = gate({"/fares": (status, body)})
    with pytest.raises(AccessBlocked, match="Stop collecting"):
        polite.get("https://example.test/fares")


def test_unreachable_robots_disallows_everything():
    polite, _ = gate({"/fares": (200, "ok")}, robots_status=503)
    with pytest.raises(AccessBlocked, match="robots.txt"):
        polite.get("https://example.test/fares")
