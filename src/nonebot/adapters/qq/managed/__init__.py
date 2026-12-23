# managed_qq.py
import asyncio

from nonebot.adapters.qq.config import BotInfo
from nonebot.drivers import URL

from nonebot.adapters.qq import Adapter, Bot


class ManagedQQAdapter(Adapter):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.bot_tasks: dict[str, set[asyncio.Task]] = {}

    # 记录每个账号（每个分片）的长连接任务
    async def _forward_ws(self, bot: Bot, ws_url: URL, shard: tuple[int, int]):
        task = asyncio.current_task()
        assert task is not None
        self.bot_tasks.setdefault(bot.self_id, set()).add(task)
        try:
            await super()._forward_ws(bot, ws_url, shard)
        finally:
            self.bot_tasks.get(bot.self_id, set()).discard(task)

    async def add_bot(self, bot_info: BotInfo) -> None:
        if any(b.id == bot_info.id for b in self.qq_config.qq_bots):
            await self.remove_bot(bot_info.id)
        self.qq_config.qq_bots.append(bot_info)
        if bot_info.use_websocket:
            await self.run_bot_websocket(bot_info)  # 取网关 + 起 _forward_ws 任务
        # webhook 模式：列表里有了就行，下一条请求就会按 X-Bot-Appid 命中

    async def remove_bot(self, bot_id: str) -> None:
        tasks = list(self.bot_tasks.get(bot_id, ()))
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.qq_config.qq_bots[:] = [
            b for b in self.qq_config.qq_bots if b.id != bot_id
        ]
        if (bot := self.bots.get(bot_id)) is not None:
            self.bot_disconnect(bot)  # 兜底；正常取消任务时 finally 已断开
