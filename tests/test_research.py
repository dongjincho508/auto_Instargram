from types import SimpleNamespace as NS

from agent.config import Config
from agent.research import find_sources


class Client:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        return self.responses.pop(0)


def result(*items):
    return NS(type="web_search_tool_result",
              content=[NS(type="web_search_result", url=u, title=t) for u, t in items])


def text(*cites):
    return NS(type="text", text="요약",
              citations=[NS(type="web_search_result_location", url=u, title="", cited_text=q) for u, q in cites])


def resp(*blocks, stop="end_turn"):
    return NS(stop_reason=stop, content=list(blocks))


def test_collects_cited_sources_and_sorts_gov_first():
    c = Client(resp(result(("https://news.example/a", "뉴스"), ("https://www.mohw.go.kr/b", "복지부")),
                    text(("https://news.example/a", "내년부터 바뀝니다"), ("https://www.mohw.go.kr/b", "1월 1일 시행"))))
    out = find_sources(c, Config(), "약 제도")
    assert [s.url for s in out] == ["https://www.mohw.go.kr/b", "https://news.example/a"]
    assert out[0].quote == "1월 1일 시행" and out[0].title == "복지부"
    tool = c.calls[0]["tools"][0]
    assert tool["type"] == "web_search_20260318" and tool["max_uses"] == 5


def test_error_result_gives_no_sources():
    err = NS(type="web_search_tool_result", content=NS(type="web_search_tool_result_error", error_code="max_uses_exceeded"))
    assert find_sources(Client(resp(err, NS(type="text", text="x", citations=None))), Config(), "t") == []


def test_pause_turn_continues_once():
    c = Client(resp(NS(type="server_tool_use", id="1"), stop="pause_turn"),
               resp(result(("https://a.go.kr/1", "A")), text(("https://a.go.kr/1", "인용"))))
    out = find_sources(c, Config(), "t")
    assert len(c.calls) == 2 and [s.url for s in out] == ["https://a.go.kr/1"]
    assert c.calls[1]["messages"][-1]["role"] == "assistant"


def test_uncited_results_are_dropped():
    c = Client(resp(result(("https://a.go.kr/1", "A"), ("https://b.example/2", "B")), text(("https://a.go.kr/1", "q"))))
    assert [s.url for s in find_sources(c, Config(), "t")] == ["https://a.go.kr/1"]


def test_duplicate_citations_merge():
    c = Client(resp(result(("https://a.go.kr/1", "A")), text(("https://a.go.kr/1", "q1"), ("https://a.go.kr/1", "q2"))))
    out = find_sources(c, Config(), "t")
    assert len(out) == 1 and out[0].quote == "q1"


def test_refusal_returns_empty():
    assert find_sources(Client(resp(stop="refusal")), Config(), "t") == []
