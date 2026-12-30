# © axfehlerlee | 상업적 이용 금지. 이용하려면 권리자의 사전 허락을 받아야 합니다. 허락 요청: axfehlerlee@gmail.com
# © axfehlerlee | Synthetic tests only; no external sends.
import inspect
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from tools.slack import register_slack_tools
from tools.weather import register_weather_tools

class Registry:
    def tool(self):
        def decorate(fn):
            setattr(self,fn.__name__,fn)
            return fn
        return decorate

class ToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_slack_destination_is_configuration_only(self):
        r=Registry();register_slack_tools(r)
        self.assertNotIn("webhook_url",inspect.signature(r.send_slack_approval).parameters)
        with patch.dict(os.environ,{"SLACK_WEBHOOK_URL":""}), patch("tools.slack.httpx.AsyncClient") as client:
            data=await r.send_slack_approval("synthetic","test",{},"synthetic")
            self.assertFalse(data["success"])
            client.assert_not_called()

    async def test_weather_unknown_location(self):
        r=Registry();register_weather_tools(r)
        with patch("tools.weather.httpx.AsyncClient") as context:
            client=AsyncMock();context.return_value.__aenter__.return_value=client
            client.get.return_value=MagicMock()
            client.get.return_value.json.return_value={"results":[]}
            result=await r.get_weather("synthetic unknown")
            self.assertEqual(result["condition"],"UNKNOWN")
            self.assertIsNone(result["is_rainy"])
            self.assertIn("도시 위치",result["error"])
            self.assertEqual(client.get.await_count,1)

    async def test_weather_failure_does_not_claim_clear(self):
        r=Registry();register_weather_tools(r)
        with patch("tools.weather.httpx.AsyncClient",side_effect=RuntimeError("synthetic sensitive detail")):
            result=await r.get_weather("synthetic unknown")
            self.assertEqual(result["condition"],"UNKNOWN")
            self.assertNotIn("sensitive detail",result["error"])
