# managed_qq.py
import asyncio

from nonebot.adapters.qq.config import BotInfo
from nonebot.adapters.qq.utils import log
from nonebot.drivers import URL
from nonebot.utils import escape_tag

from nonebot.adapters.qq import Adapter, Bot


class ManagedQQAdapter(Adapter):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.bot_tasks: dict[str, set[asyncio.Task]] = {}
        self._bot_lock = asyncio.Lock()

    def _has_bot(self, bot_id: str) -> bool:
        return any(b.id == bot_id for b in self.qq_config.qq_bots)

    def _track_task(self, bot_id: str, task: asyncio.Task) -> None:
        tasks = self.bot_tasks.setdefault(bot_id, set())
        if task in tasks:
            return
        tasks.add(task)
        self.tasks.add(task)

        def _cleanup(done_task: asyncio.Task) -> None:
            tracked = self.bot_tasks.get(bot_id)
            if tracked is not None:
                tracked.discard(done_task)
                if not tracked:
                    self.bot_tasks.pop(bot_id, None)
            self.tasks.discard(done_task)
            if not done_task.cancelled():
                done_task.exception()

        task.add_done_callback(_cleanup)

    def _create_ws_task(
        self, bot: Bot, ws_url: URL, shard: tuple[int, int]
    ) -> asyncio.Task:
        task = asyncio.create_task(self._forward_ws(bot, ws_url, shard))
        self._track_task(bot.self_id, task)
        return task

    async def run_bot_websocket(self, bot_info: BotInfo) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._track_task(bot_info.id, task)
        try:
            if not self._has_bot(bot_info.id):
                return

            bot = Bot(self, bot_info.id, bot_info)

            # get sharded gateway url
            try:
                gateway_info = await bot.shard_url_get()
                ws_url = URL(gateway_info.url)
                if self.qq_config.qq_custom_gateway_url:
                    ws_url = self.qq_config.qq_custom_gateway_url
            except Exception as e:
                log(
                    "ERROR",
                    "<r><bg #f8bbd0>Failed to get gateway info.</bg #f8bbd0></r>",
                    e,
                )
                raise

            if (remain := gateway_info.session_start_limit.remaining) and remain <= 0:
                log(
                    "ERROR",
                    "<r><bg #f8bbd0>Failed to establish connection to QQ "
                    "because of session start limit.</bg #f8bbd0></r>\n"
                    f"{escape_tag(repr(gateway_info))}",
                )
                raise RuntimeError("QQ session start limit exceeded")

            if not self._has_bot(bot_info.id):
                return

            # start connection in single shard mode
            if bot_info.shard is not None:
                self._create_ws_task(bot, ws_url, bot_info.shard)
                return

            # start connection in sharding mode
            shards = gateway_info.shards or 1
            for i in range(shards):
                if not self._has_bot(bot_info.id):
                    return
                self._create_ws_task(bot, ws_url, (i, shards))
                # wait for session start concurrency limit
                await asyncio.sleep(
                    gateway_info.session_start_limit.max_concurrency or 1
                )
        finally:
            if task is not None:
                tracked = self.bot_tasks.get(bot_info.id)
                if tracked is not None:
                    tracked.discard(task)
                    if not tracked:
                        self.bot_tasks.pop(bot_info.id, None)
                self.tasks.discard(task)

    async def add_bot(self, bot_info: BotInfo) -> None:
        async with self._bot_lock:
            if self._has_bot(bot_info.id):
                await self._remove_bot_locked(bot_info.id)
            self.qq_config.qq_bots.append(bot_info)
            if not bot_info.use_websocket:
                # webhook 模式：列表里有了就行，下一条请求就会按 X-Bot-Appid 命中
                return
            task = asyncio.create_task(self.run_bot_websocket(bot_info))
            self._track_task(bot_info.id, task)
            try:
                await task
            except BaseException:
                await self._remove_bot_locked(bot_info.id)
                raise

    async def _remove_bot_locked(self, bot_id: str) -> None:
        self.qq_config.qq_bots[:] = [
            b for b in self.qq_config.qq_bots if b.id != bot_id
        ]
        tasks = list(self.bot_tasks.get(bot_id, ()))
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if (bot := self.bots.get(bot_id)) is not None:
            self.bot_disconnect(bot)  # 兜底；正常取消任务时 finally 已断开

    async def remove_bot(self, bot_id: str) -> None:
        async with self._bot_lock:
            await self._remove_bot_locked(bot_id)
