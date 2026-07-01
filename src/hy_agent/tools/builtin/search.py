"""Baidu search tool"""
import json
import urllib.request
import urllib.parse
from typing import Any, Dict, List
from ..base import Tool


class BaiduSearchTool(Tool):
    """Baidu search tool for web searching"""

    def __init__(self, api_key: str = ""):
        super().__init__(
            name="baidu_search",
            description="Search the web using Baidu. Returns search results with titles, URLs, and snippets.",
            parameters={
                "query": {
                    "type": "string",
                    "description": "The search query string",
                    "required": True
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return (default: 5)",
                    "required": False
                }
            }
        )
        self.api_key = api_key

    async def execute(self, query: str, num_results: int = 5, **kwargs) -> List[Dict[str, Any]]:
        """Execute Baidu search"""
        try:
            encoded_query = urllib.parse.quote(query)
            url = f"https://www.baidu.com/s?wd={encoded_query}&rn={num_results}"

            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }

            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=10) as response:
                html = response.read().decode("utf-8")

            return self._parse_results(html)
        except Exception as e:
            return [{"error": str(e)}]

    def _parse_results(self, html: str) -> List[Dict[str, str]]:
        """Parse Baidu search results from HTML"""
        import re
        results = []

        pattern = r'<h3 class="news-title.*?"><a href="([^"]+)"[^>]*>([^<]+)</a></h3>'
        matches = re.findall(pattern, html, re.DOTALL)

        for url, title in matches[:10]:
            clean_title = re.sub(r'<[^>]+>', '', title)
            results.append({
                "title": clean_title.strip(),
                "url": url
            })

        return results
