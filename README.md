# 免费 Render 试跑版

这个版本**不会转发消息**。它只接收你已加入、获准使用的指定私人群的新消息，检查发言者是否在名单里，并在 Render 日志中显示是否命中。不用向群里添加机器人，不记录消息正文、媒体、群 ID 或用户 ID。禁止转发或限时内容不会处理。运行前取得所需许可。

## 我们准备部署什么

- Render 类型：**Web Service**；Runtime：**Python**；Instance type：**Free（$0）**。不建磁盘、数据库或付费后台服务。
- 另建服务，不覆盖旧网址、旧服务或数据库。只上传干净源码，再在自己设备上生成登录会话。
- 免费档不保证 24 小时在线。Render 休眠、重启或 Telegram 连接中断时可能漏消息，本版本不会补历史，也不设置自动保活。
- Render 有工作区每月用量限制；如果工作区已有付款方式，检查 Billing 的用量和可用消费上限。不启用额外付费用量；不要因为跑测试而升级套餐。

## 1. Render 上新建免费 Web Service

仅把压缩包中的**源码文件**放进 Render 能访问的 GitHub 仓库。不要上传凭据，也不要上传本机运行后新产生的文件。Render 官方支持 [GitHub 仓库部署](https://render.com/docs/github) 和 [Web Service](https://render.com/docs/web-services)。

在 [Render 控制台](https://dashboard.render.com/) 选 **New → Web Service**，选仓库；手动填以下设置（仓库根目录应该有 requirements.txt 和 render_trial.py）：

| 设置 | 值 |
| --- | --- |
| Name | telegram-personal-trial |
| Runtime | Python |
| Instance type | **Free** |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python render_trial.py` |
| Health Check Path | `/healthz` |

确认部署页面显示免费再提交。未填写账号配置时可以先部署空壳，`/healthz` 可用但 `/readyz` 会显示未就绪。

## 2. 自己在 Mac 生成登录会话

先在 [my.telegram.org](https://my.telegram.org) 准备自己的应用 API ID / API Hash。在你自己的 Mac 上打开项目目录，运行：

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python make_render_session.py
```

在本机终端输入自己的手机号、验证码和可能需要的两步验证密码。命令会单独生成 `render-session.secret`，不会显示文件内容。这是一个**可登录你的 Telegram 的凭据**，等同密码：不要发聊天、截图、上传 GitHub 或和其他机器共用。Render 试跑必须能读到这个凭据；仅在你信任的 Render 私有账号保存。

## 3. 在 Render 私下填配置

进入新服务的 **Environment**，填入：

- `TG_API_ID`、`TG_API_HASH`：你的 Telegram 应用凭据。
- `TG_SESSION`：`render-session.secret` 的整行内容。Mac 可以用 `pbcopy < render-session.secret` 复制，只粘贴到 Render 的变量值栏，然后复制一段无关文字来清空剪贴板中的凭据。不要粘到聊天、终端命令或日志。
- `SOURCE_CHAT_ID`：指定私人群的负数 ID。
- `SOURCE_USER_IDS`：指定群友的正数 ID，多个用英文逗号分隔。可按前一份个人账号版 README 的 `groups` 和 `sender` 步骤在本机获取，不用改群设置。

保存并重新部署。打开服务网址加 `/readyz`：`trial ready` 表示 Telegram 已连接并验证源群。接着让名单内的知情群友发一条新消息，核对 Render **Logs** 是否出现「指定群友的新消息命中」。`/healthz` 只检验网页进程；HTTP 在线不能证明 Telegram 正常，也不能证明转发成功。

## 停止试跑

到 Telegram 的 **设置 → 设备**终止本次生成的登录会话，删除 Render 的 `TG_SESSION`，然后停掉新试跑服务。不要删除或改动其他服务。

官方参考：[Render 免费档](https://render.com/docs/free) · [Render 私密环境变量](https://render.com/docs/configure-environment-variables) · [Telethon 会话](https://docs.telethon.dev/en/stable/concepts/sessions.html)
