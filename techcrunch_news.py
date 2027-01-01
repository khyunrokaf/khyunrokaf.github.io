#!/usr/bin/env python3
"""TechCrunch 최신 기사 20개를 모아 보여 주는 로컬 웹 도구.

실행:  python3 techcrunch_news.py   (Windows: python techcrunch_news.py)
파이썬 표준 라이브러리만 사용합니다. 종료는 Ctrl+C.
"""

import json
import re
import sys
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FEED_URL = "https://techcrunch.com/feed/"
LIMIT = 20
HOST = "127.0.0.1"  # 이 컴퓨터에서만 접속 가능
PORT = 8000

PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TechCrunch 최신기사</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 960px; margin: 32px auto; padding: 0 16px; color: #222; }
  header { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; }
  h1 { font-size: 22px; margin: 0; flex: 1; }
  form { display: flex; gap: 8px; margin: 16px 0 0; }
  input { flex: 1; min-width: 0; font-size: 15px; padding: 8px 10px; border: 1px solid #ccc; border-radius: 6px; }
  button { font-size: 15px; padding: 8px 18px; border: 0; border-radius: 6px; background: #0a8f3c; color: #fff; cursor: pointer; }
  button:disabled { background: #999; cursor: wait; }
  #status { color: #666; font-size: 14px; min-height: 20px; }
  #status.error { color: #c0392b; }
  table { width: 100%; border-collapse: collapse; font-size: 15px; }
  th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e5e5e5; vertical-align: top; }
  th { background: #f6f6f6; white-space: nowrap; }
  td.num, td.date, td.author { color: #666; font-size: 13px; }
  td.date { white-space: nowrap; }
  a { color: #1a4fa0; text-decoration: none; }
  a:hover { text-decoration: underline; }
</style>
</head>
<body>
<header>
  <h1>TechCrunch 최신기사</h1>
</header>
<form id="search">
  <input id="keyword" type="search" placeholder="키워드 (예: AI, Apple). 비워 두면 전체" aria-label="키워드">
  <button id="refresh">새로 수집</button>
</form>
<p id="status">[새로 수집] 버튼을 눌러 주세요.</p>
<table>
  <thead><tr><th>#</th><th>제목</th><th>작성자</th><th>게시 시각</th></tr></thead>
  <tbody id="rows"></tbody>
</table>
<script>
const button = document.getElementById("refresh");
const statusLine = document.getElementById("status");
const rows = document.getElementById("rows");
const form = document.getElementById("search");
const input = document.getElementById("keyword");

function cell(tr, text, cls) {
  const td = document.createElement("td");
  td.textContent = text;
  if (cls) td.className = cls;
  tr.appendChild(td);
  return td;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();  // 버튼 클릭과 Enter 키 모두 여기로 온다
  if (button.disabled) return;
  const keyword = input.value.trim();
  button.disabled = true;
  statusLine.className = "";
  statusLine.textContent = "수집 중...";
  try {
    const res = await fetch("/api/articles?q=" + encodeURIComponent(keyword), { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    rows.replaceChildren();
    data.articles.forEach((article, i) => {
      const tr = document.createElement("tr");
      cell(tr, i + 1, "num");
      const link = document.createElement("a");
      link.href = article.link;
      link.textContent = article.title;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      cell(tr, "").appendChild(link);
      cell(tr, article.author, "author");
      cell(tr, article.published ? new Date(article.published).toLocaleString("ko-KR") : "", "date");
      rows.appendChild(tr);
    });
    const summary = keyword
      ? `'${keyword}' 검색 결과 ${data.articles.length}건 (최신 ${data.total}개 중)`
      : `${data.total}개 수집 완료`;
    statusLine.textContent = `${summary} · ${new Date().toLocaleTimeString("ko-KR")}`;
  } catch (err) {
    statusLine.className = "error";
    statusLine.textContent = "수집 실패: " + err.message + (rows.children.length ? " (아래는 이전 결과)" : "");
  } finally {
    button.disabled = false;
  }
});
</script>
</body>
</html>
"""


def parse_feed(xml_bytes):
    """RSS 문서에서 기사 목록을 뽑는다."""
    articles = []
    for item in ET.fromstring(xml_bytes).iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link.startswith(("https://", "http://")):
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate")).isoformat()
        except (TypeError, ValueError):
            published = ""
        author = (item.findtext("{http://purl.org/dc/elements/1.1/}creator") or "").strip()
        articles.append({"title": title, "link": link, "author": author, "published": published})
    return articles


def download(url):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; news-reader)",
        "Cache-Control": "no-cache",
    })
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.read()


def collect(limit=LIMIT):
    """최신 기사 limit개. 피드 한 쪽에 모자라면 다음 쪽을 이어서 읽는다."""
    articles, seen = [], set()
    for page in range(1, 4):
        url = FEED_URL if page == 1 else f"{FEED_URL}?paged={page}"
        try:
            found = parse_feed(download(url))
        except Exception:
            if page == 1:
                raise
            break
        new = [a for a in found if a["link"] not in seen]
        if not new:
            break
        seen.update(a["link"] for a in new)
        articles.extend(new)
        if len(articles) >= limit:
            break
    if not articles:
        raise ValueError("피드에서 기사를 찾지 못했습니다.")
    return articles[:limit]


def filter_by_keyword(articles, keyword):
    """제목에 keyword가 단어로 들어간 기사만. 대소문자 무시, 영어 복수형(s, es) 허용."""
    keyword = keyword.strip()
    if not keyword:
        return articles
    # 영문·숫자만 경계로 보므로 "AI"는 "said"에 걸리지 않고, 한글 키워드도 동작한다.
    pattern = re.compile(
        rf"(?<![a-z0-9]){re.escape(keyword)}(?:e?s)?(?![a-z0-9])", re.IGNORECASE)
    return [a for a in articles if pattern.search(a["title"])]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/":
            self.reply(200, "text/html; charset=utf-8", PAGE.encode("utf-8"))
        elif url.path == "/api/articles":
            try:
                keyword = urllib.parse.parse_qs(url.query).get("q", [""])[0]
                articles = collect()
                status, data = 200, {"articles": filter_by_keyword(articles, keyword),
                                     "total": len(articles)}
            except Exception as error:
                status, data = 502, {"error": str(error)}
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.reply(status, "application/json; charset=utf-8", body)
        else:
            self.send_error(404)

    def reply(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    try:
        server = ThreadingHTTPServer((HOST, port), Handler)
    except OSError:
        server = ThreadingHTTPServer((HOST, 0), Handler)  # 사용 중이면 빈 포트 사용
    url = f"http://{HOST}:{server.server_address[1]}/"
    print(f"브라우저에서 {url} 를 여세요. 종료: Ctrl+C")
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
