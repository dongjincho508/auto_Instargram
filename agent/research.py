"""Sources for 'news' ideas: Claude's web search, keeping only results it actually cited."""
from agent.config import Config
from agent.models import Source

SYSTEM = (
    "당신은 한국 생활 정보 콘텐츠의 사실 확인 담당자입니다. 주제와 관련해 최근 바뀌었거나 곧 바뀌는 "
    "제도·일정·규칙을 웹에서 찾아 한국어로 짧게 정리하세요. 한국 공공기관(go.kr), 언론사, 공식 발표만 "
    "근거로 쓰고, 모든 사실에는 출처를 인용하세요. 출처가 없는 내용은 쓰지 마세요."
)


def _url_key(url: str) -> tuple[int, str]:
    host = url.split("//", 1)[-1].split("/", 1)[0]
    return (0 if host.endswith(".go.kr") or host == "go.kr" else 1, url)


def find_sources(client, cfg: Config, topic: str, max_pages: int = 3) -> list[Source]:
    """Cited web sources about `topic`, government sites first. Errors and refusals give []."""
    messages: list[dict] = [{"role": "user", "content": f"주제: {topic}"}]
    titles: dict[str, str] = {}
    quotes: dict[str, str] = {}
    for _ in range(max_pages):
        resp = client.messages.create(
            model=cfg.model,
            max_tokens=8000,
            system=SYSTEM,
            tools=[{"type": "web_search_20260318", "name": "web_search",
                    "max_uses": cfg.research_max_uses,
                    "user_location": {"type": "approximate", "country": "KR"}}],
            messages=messages,
        )
        if resp.stop_reason == "refusal":
            return []
        for block in resp.content:
            if block.type == "web_search_tool_result" and isinstance(block.content, list):
                for r in block.content:
                    titles.setdefault(r.url, getattr(r, "title", "") or "")
            elif block.type == "text":
                for c in getattr(block, "citations", None) or []:
                    url = getattr(c, "url", None)
                    if url and getattr(c, "cited_text", ""):
                        quotes.setdefault(url, c.cited_text)
        if resp.stop_reason != "pause_turn":
            break
        messages = messages + [{"role": "assistant", "content": resp.content}]
    return [Source(url=u, title=titles.get(u, ""), quote=quotes[u]) for u in sorted(quotes, key=_url_key)]
