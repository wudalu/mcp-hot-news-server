import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from mcp_hot_news.server import HotNewsProvider


@patch.dict(os.environ, {"HOT_NEWS_X_PROVIDER": "blipbird", "BLIPBIRD_API_KEY": "test",
                         "TWITTER_API_IO_TOKEN": "legacy", "ZYLA_API_KEY": "other"}, clear=True)
class TrendTests(unittest.IsolatedAsyncioTestCase):
    async def test_worldwide_trends(self):
        requests = []

        def reply(request):
            requests.append(request)
            return httpx.Response(200, json={"trends": [
                {"trend": {"name": "A & B", "target": {"query": "#A & B"}, "rank": 5}},
                {"trend": {"name": "extra"}},
            ]})

        client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        with patch("mcp_hot_news.server.httpx.AsyncClient", return_value=client):
            provider = HotNewsProvider()
            page = await provider._get_twitter_data(1)
        self.assertEqual(len(requests), 1)
        self.assertEqual(str(requests[0].url), "https://api.blipbird.com/twitter/trends?woeid=1")
        self.assertEqual(requests[0].headers["X-API-Key"], "test")
        self.assertEqual(page.total_count, 1)
        item = page.news_list[0]
        self.assertEqual((item.title, item.rank), ("A & B", 5))
        self.assertEqual(item.url, "https://x.com/search?q=%23A+%26+B")
        self.assertIsNone(item.hot_value)
        self.assertNotIn("0 tweets", item.description)
        self.assertIsNotNone(provider.cache_manager.get("news_twitter_1"))

    async def test_no_cross_provider_fallback(self):
        del os.environ["BLIPBIRD_API_KEY"]
        provider = HotNewsProvider()
        self.assertFalse(provider.config.has_twitter())
        with patch.object(provider, "_get_mock_news", new_callable=AsyncMock) as fallback:
            with patch("mcp_hot_news.server.httpx.AsyncClient") as client:
                await provider._get_twitter_data(3)
                client.assert_not_called()
            fallback.assert_awaited_once_with("twitter", 3)

    async def test_http_failure_keeps_mock_behavior(self):
        transport = httpx.MockTransport(lambda request: httpx.Response(429))
        client = httpx.AsyncClient(transport=transport)
        provider = HotNewsProvider()
        with patch.object(provider, "_get_mock_news", new_callable=AsyncMock) as fallback:
            with patch("mcp_hot_news.server.httpx.AsyncClient", return_value=client):
                await provider._get_twitter_data(3)
            fallback.assert_awaited_once_with("twitter", 3)

    async def test_existing_zyla_route_is_unchanged(self):
        del os.environ["HOT_NEWS_X_PROVIDER"]
        del os.environ["TWITTER_API_IO_TOKEN"]
        requests = []

        def reply(request):
            requests.append(request)
            return httpx.Response(200, json={"trends": [{"name": "legacy"}]})

        client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
        with patch("mcp_hot_news.server.httpx.AsyncClient", return_value=client):
            page = await HotNewsProvider()._get_twitter_data(1)
        self.assertEqual(requests[0].url.host, "zylalabs.com")
        self.assertNotIn("X-API-Key", requests[0].headers)
        self.assertEqual(page.news_list[0].title, "legacy")
