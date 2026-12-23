# nonebot-adapter-qq-managed

> 给nonebot的qq机器人适配器增加动态注册/注销机器人功能

## 快速开始

```python
# bot.py
import nonebot
from nonebot.adapters.qq.managed import ManagedQQAdapter

nonebot.init()
driver = nonebot.get_driver()
driver.register_adapter(ManagedQQAdapter)

nonebot.run()
```

```python
# plugin.py
async def plugin_custom_handler():
    # 数据准备
    APPID = "xxx"
    APPSECRET = "xxx"
    adapter = nonebot.get_adapter("QQ")  # 或直接传入`ManagedQQAdapter`类
    info = BotInfo(
        id=APPID,
        secret=APPSECRET,
        intent=Intents(c2c_group_at_messages=True),
    )

    # 上线
    await adapter.add_bot(info)

    # 下线
    await adapter.remove_bot(APPID)
```

## 注意事项

本adapter与`nonebot.adapters.qq`原版adapter不共存，需要手动加载。且根据`nonebot`加载逻辑，遵循“先加载为准，后加载忽略”的原则