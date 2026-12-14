"""Run locally. Create a fresh personal Telegram session for your Render trial."""
import asyncio
from getpass import getpass
import os
from pathlib import Path
import re
import sys

OUT = Path("render-session.secret")


async def login():
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    if OUT.exists():
        raise FileExistsError
    api_id = int(getpass("你的应用 API ID：").strip())
    api_hash = getpass("你的应用 API Hash：").strip()
    if api_id <= 0 or not re.fullmatch(r"[a-fA-F0-9]{32}", api_hash):
        raise ValueError
    client = TelegramClient(StringSession(), api_id, api_hash)
    try:
        await client.start(phone=lambda: input("你自己的 Telegram 手机号（含国家区号）：").strip(),
                           code_callback=lambda: getpass("Telegram 登录验证码：").strip(),
                           password=lambda: getpass("Telegram 两步验证密码："))
        me = await client.get_me()
        if not me or me.bot:
            raise ValueError
        fd = os.open(OUT, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as out:
            out.write(client.session.save() + "\n")
    finally:
        if client.is_connected():
            await client.disconnect()
    print("已保存到 render-session.secret，未显示会话内容。只在 Render 的 TG_SESSION 私密配置栏粘贴。")


if __name__ == "__main__":
    try:
        asyncio.run(login())
    except KeyboardInterrupt:
        sys.exit(130)
    except FileExistsError:
        print("render-session.secret 已存在，未覆盖。", file=sys.stderr)
        sys.exit(2)
    except Exception as error:
        print(f"未生成会话（{type(error).__name__}）。请检查凭据和 Telegram 登录状态。", file=sys.stderr)
        sys.exit(2)
