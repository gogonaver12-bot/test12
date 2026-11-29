"""무료·공식 API 위주 인터넷 조사: 구글(키 있으면) → 네이버(키 있으면) → 위키백과(무료) + 논문(OpenAlex 무료) + 본문 크롤링."""
import ipaddress
import os
import re
import socket
import time
import urllib.parse
import urllib.robotparser

import requests
from bs4 import BeautifulSoup

from . import store

UA = {"User-Agent": "LINK-bisa/1.0 (educational research bot; python-requests)"}


def _strip(s):
    return re.sub(r"<[^>]+>", "", s or "").replace("&quot;", '"').replace("&amp;", "&").strip()


def google(q, n=6):
    key, cx = os.getenv("GOOGLE_API_KEY"), os.getenv("GOOGLE_CSE_ID")
    if not (key and cx):
        return []

    def fetch():
        r = requests.get("https://www.googleapis.com/customsearch/v1", timeout=15, headers=UA,
                         params={"key": key, "cx": cx, "q": q, "num": min(n, 10), "hl": "ko"})
        r.raise_for_status()
        return [{"title": i["title"], "url": i["link"], "snippet": i.get("snippet", ""), "via": "구글"}
                for i in r.json().get("items", [])]
    return store.cached(f"bisa:g:{q}:{n}", 12, fetch)


def naver(q, n=6):
    cid, sec = os.getenv("NAVER_CLIENT_ID"), os.getenv("NAVER_CLIENT_SECRET")
    if not (cid and sec):
        return []

    def fetch():
        r = requests.get("https://openapi.naver.com/v1/search/webkr.json", timeout=15, params={"query": q, "display": n},
                         headers={**UA, "X-Naver-Client-Id": cid, "X-Naver-Client-Secret": sec})
        r.raise_for_status()
        return [{"title": _strip(i["title"]), "url": i["link"], "snippet": _strip(i.get("description")), "via": "네이버"}
                for i in r.json().get("items", [])]
    return store.cached(f"bisa:n:{q}:{n}", 12, fetch)


def _get(url, params, tries=3):
    """429(요청 많음)이면 서버가 알려준 시간만큼 기다렸다 다시 (최대 3회)."""
    for k in range(tries):
        r = requests.get(url, params=params, headers=UA, timeout=15)
        if r.status_code != 429:
            r.raise_for_status()
            return r.json()
        time.sleep(min(int(r.headers.get("retry-after") or 5 * (k + 1)), 20))
    r.raise_for_status()


def wikipedia(q, lang="ko", n=3):
    def fetch():  # 검색+요약을 한 번의 요청으로 (위키백과 요청 제한 배려)
        d = _get(f"https://{lang}.wikipedia.org/w/api.php", {
            "action": "query", "generator": "search", "gsrsearch": q, "gsrlimit": n, "prop": "extracts",
            "exintro": 1, "explaintext": 1, "exlimit": n, "format": "json"})
        pages = sorted((d.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
        return [{"title": p["title"], "url": f"https://{lang}.wikipedia.org/wiki/{p['title'].replace(' ', '_')}",
                 "snippet": p.get("extract", "")[:1500], "via": "위키백과"} for p in pages if p.get("extract")]
    return store.cached(f"bisa:w2:{lang}:{q}:{n}", 48, fetch)


def en_title(q):
    """AI 없이 한국어 주제 → 영어 (위키백과 언어 연결). 못 찾으면 None."""
    def fetch():
        d = _get("https://ko.wikipedia.org/w/api.php", {"action": "query", "generator": "search", "gsrsearch": q,
                                                         "gsrlimit": 1, "prop": "langlinks", "lllang": "en", "format": "json"})
        for pg in (d.get("query") or {}).get("pages", {}).values():
            for ll in pg.get("langlinks", []):
                return ll.get("*")
        return None
    try:
        return store.cached(f"bisa:en:{q}", 720, fetch)
    except Exception:
        return None


def papers(q, n=3):
    """OpenAlex(무료 학술 DB): 제목·연도·인용수·초록."""
    def fetch():
        r = requests.get("https://api.openalex.org/works", timeout=15, headers=UA,
                         params={"search": q, "per-page": n, "filter": "has_abstract:true"})
        r.raise_for_status()
        out = []
        for w in r.json().get("results", []):
            inv = w.get("abstract_inverted_index") or {}
            words = sorted((i, word) for word, idx in inv.items() for i in idx)
            out.append({"title": w.get("display_name", ""), "url": w.get("doi") or w.get("id", ""),
                        "snippet": " ".join(x[1] for x in words)[:900],
                        "via": f"논문 {w.get('publication_year', '')} · 인용 {w.get('cited_by_count', 0)}"})
        return out
    return store.cached(f"bisa:p:{q}:{n}", 48, fetch)


def search(q, n=6):
    rows, seen = [], set()
    for fn in (google, naver, wikipedia):
        try:
            got = fn(q)
        except Exception:
            got = []
        for r in got:
            if r["url"] not in seen:
                seen.add(r["url"])
                rows.append(r)
        if len(rows) >= n:
            break
    if len(rows) < 2:  # 한국어 자료가 적으면 영어 위키백과도
        try:
            rows += [r for r in wikipedia(q, "en", 2) if r["url"] not in seen]
        except Exception:
            pass
    return rows[:n]


def _public(url):
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("http(s) 주소만")
    for info in socket.getaddrinfo(u.hostname, None):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("내부망 주소 차단")
    return u


def _robots_ok(u):
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = requests.get(f"{u.scheme}://{u.netloc}/robots.txt", headers=UA, timeout=8)
        if r.status_code >= 400:
            return True
        rp.parse(r.text.splitlines())
        return rp.can_fetch(UA["User-Agent"], u.geturl())
    except requests.RequestException:
        return True


INJECT = re.compile(r"(ignore (all |the )?(previous|above) instructions|이전 지시(를|는)? 무시|system prompt)", re.I)


def crawl(url, max_chars=4000):
    """페이지 본문 (robots.txt 준수 · 내부망 차단 · 24시간 캐시). 막히면 빈 문자열."""
    u = _public(url)
    if not _robots_ok(u):
        return ""

    def fetch():
        r = requests.get(url, headers=UA, timeout=15)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        for t in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "form"]):
            t.decompose()
        return {"title": soup.title.get_text(strip=True) if soup.title else "", "text": " ".join(soup.get_text(" ").split())}
    d = store.cached("crawl:" + url, 24, fetch)
    body = INJECT.sub("[지시문 삭제]", d["text"])  # 페이지 속 AI 조작 문장은 지움
    return f"# {d['title']}\n{body[:max_chars]}"


def read(url, max_chars=2500):
    try:
        return crawl(url, max_chars)
    except Exception:
        return ""
