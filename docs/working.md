# 墨记 eink_diary — Working Log

## Changelog

### 2026-12-22

- AI sessions 源只留人说的话。此前子 agent 分片、定时任务提示词、后台任务回执全部以 User turn 进入素材，抽查 50 小时窗口 17,154 条里只有 115 条不是自动化内容。
- 三层规则：子 agent 会话整场跳过；标题命中 `DIARY_AI_SESSIONS_AUTOMATED_TITLE_REGEX` 的会话只去掉首条提示词，保留人后来插入的话；工具注入的 turn 和命中 `DIARY_AI_SESSIONS_AUTOMATED_TURN_REGEX` 的 turn 跳过。通用形态写在代码里，具体任务名放 `.env`。
- manifest 的 sources 增加 `excluded`，记录窗口内剔除条数。
- 规则写错（非法正则，或多余的 `|` 导致匹配所有内容）时直接报错并指出变量名。
- 验证：全套测试通过；真实窗口 12-21 12:00–14:00 从 276 条降到 8 条，judge LLM 正常产出单一瞬间画面描述（未出图、未推屏）。

### 2026-11-12

- 手动重刷 `2026-11-12/1000` 期：原 synthesize 误解了素材里一个有歧义的词，画出的场景不自然。改写 prompt 后重新出图、推送 Pi、替换归档 image/prompt/manifest note。
- 出图遇到 OpenAI 401 `ip_not_authorized`：OpenAI API key 配了 IP 白名单，当时的出口 IP 不在其中（当天 10:04 cron 跑通说明出口 IP 随后变化）。临时按项目既有 Gemini 配置用 `gemini-3.1-flash-image-preview` 出图成功。
- 用户修复 OpenAI IP 白名单后，用默认 `gpt-image-2.6-sunburst` 按同一 prompt 重新出图成功，替换归档图、重推 Pi 并重建 preview，本 period 最终产物为 sunburst 版本。

### 2026-11-10

- 默认出图模型从 `gpt-image-2.5-sunburst` 升到 `gpt-image-2.6-sunburst`（2026-11-04 发布，同 token 单价、更快）：内嵌 imagegen core 加 2.6 两个别名，`.env.example`、rfc、skill 文档同步。quality 默认 medium 不变（2.6 不支持 xhigh/max，本项目不用）。

### 2026-10-06

- 将 synthesize 的 OpenAI SDK 默认超时从 1800 秒改为 120 秒，max_retries 显式设为 1（最多发起 2 次请求），支持通过环境变量 `DIARY_LLM_TIMEOUT_SECONDS` 与 `DIARY_LLM_MAX_RETRIES` 覆盖。
- 增加即时输出的阶段日志，记录合成开始、响应返回、异常类型与耗时，不记录素材内容与错误正文；外层保护超时保持不变。默认限制针对单次合成调用，fallback 与 moderation 重试可能触发多次合成，不能保证整条流水线在外层预算内完成。
- 补充离线 MockTransport 测试，覆盖首次超时后恢复、连续超时两次停止、暂时性 HTTP 错误（408/409/429/5xx）重试及永久错误（400/401/403）不重试；空环境变量回落默认值，重试次数拒绝布尔值及非整数。测试使用真实 SDK 重试循环和公开配置属性，不依赖 SDK 私有模块或内部请求头。验证：全套 127 个测试通过。

### 2026-09-23

- 判断层 LLM 从本地 DS-V4（127.0.0.1:8001, `deepseek-v4-flash`）切换到自托管 Qwen 3.8 27B NVFP4（自托管 SGLang，openai-compatible，走私有网络；model `RadixArk/Qwen3.8-27B-NVFP4`）。只改 `.env` 三个 `DIARY_LLM_*` 变量，代码未动。
- `synthesize()` 增加 reasoning 模型兼容守卫：OpenAI client 显式 `timeout=1800`；`content` 为空时，仅当 `finish_reason=stop` 才采信 `reasoning_content`（带 stderr warning），否则 raise——防止截断/模板异常时静默产出只有配色后缀的假 prompt。
- 验证：105 个单元测试全过；真实窗口 `collect` + `synthesize`（~57s，content 直接有值未走守卫）；`run --no-push` 端到端跑通（gpt-image-2 2K，归档 `diary/2026-09-23/1010/`，manifest 正常，moment 模式非 fallback）。
- 文档同步：`.env.example` 加例 4（自托管 Qwen 27B）；skill / README 的"本地 DS-V4"表述更新；skill 已知陷阱补 reasoning 空 content 一条。
- 注意：判断层依赖从本机 always-on 服务变为私有网络上的自托管机器，网络断连时 synthesize 会失败（整次 run 失败，不会画错画）。回滚：把 `.env` 里三个 `DIARY_LLM_*` 换回注释掉的 DS-V4 值即可。

### 2026-08-08

- Switched the pre-collection AI-session refresh from the deprecated archive-local exporter to the canonical `contexts/ai_sessions/sync_sessions.sh` wrapper.
- Removed the competing legacy writer that was advancing shared export state every two hours and emitting Markdown without `turn_models`.

### 2026-07-22

- 修复 Markdown 首页 renderer 的 CI 测试：测试曾硬编码 macOS Helvetica 路径，Linux runner 无法加载。现在 mock 掉字体加载，仅验证 renderer 的跨平台版面与 RGB 输出。

### 2026-07-21

- 验证文字文档直显：将 OpenCode E-Ink Reader 的完整中文 PRD 排版为 `1200 x 1600` 页面并推送至 Pi 驱动的 E6 屏，确认 display server 接收、全刷和 `/api/state` 均正常。
- 确立当前文字阅读比例：标题 `40px` / 二级标题 `29px` / 正文与列表 `24px`，对应行距为 `52px` / `38px` / `33px`，左右边距 `72px`、顶部边距 `64px`。
- 记录文字直显 QA：必须使用 CJK 字体，按英文标识符而非单字符换行，避免中文标点孤立到行首；推送前人工查看最终 PNG。
- 纠正 Arduino ctags 兼容性结论：Homebrew `universal-ctags` 与 Arduino 的 prototype 生成协议不兼容，会生成无返回类型的函数原型。恢复 Arduino 自带 `ctags 5.8-arduino11` 并使用 `--clean` 后，ESP32 core `3.3.10`、`XIAO_ESP32S3`、OPI PSRAM 与 `BOARD_SCREEN_COMBO 521` 已完成 E1002 初始化、LittleFS 挂载和 Markdown 投递实机验证。

### 2026-06-30

- 修复 launcher 中 `eink_diary` 定时任务入口：从 workspace 根 `.venv/bin/eink-diary` 改为项目自己的 `.venv/bin/eink-diary`，避免根环境重建后命令消失导致 127。
- AI sessions export wrapper 现在把 subprocess timeout 单独报为 `AI sessions export timed out...`，和 export 脚本返回非零区分开；e-ink pipeline 调用的是 `scripts/export_sessions.sh` export-only wrapper，不会触发 `sync_sessions.sh --index` 的 semantic cache 刷新。

### 2026-06-17

- 新增 `eink-diary display IMAGE [--server-url URL]`：把本地图片直接推送到 Pi display server。CLI 只校验图片存在、读取 `EINK_SERVER_URL` 或显式 URL，然后复用 `pipeline.push_to_server()`；设备端继续统一做 1200×1600 / Spectra-6 处理和全刷。
- 更新 PRD/RFC/test/README/root skill，把“本地图直显”列为正式辅助功能。新增 CLI 单测覆盖命令注册、显式 server URL、缺配置和缺图片错误。
- 调整 privacy review 文档：区分 `.env.example` 中允许的 fake placeholder / generic 1Password 示例，与真实邮箱、真实主机、真实私有路径、真实 1Password item 名称。

### 2026-06-08

- 修复本地 preview 展开态用固定 `max-height: 5000px` 的隐性裁切问题；当天图片或 prompt 较多时，展开区域改为按内容自然高度显示，避免最后一排图被截断。
- 调整 synthesize 系统提示：英文 image prompt 中主角名字必须保留中文 `鸭哥`，禁止生成 `Duck哥` / `duck哥` 这类半翻译称呼。
- 新增 `eink-diary run --full-day`，把“全天版本”的时间窗语义固化到 CLI：本地时间 00:00–02:00 之间自动取昨天完整一天；其他时间取今天 00:00 到当前时刻。避免午夜后 agent 手算成当天前几分钟。
- 新增 `docs/preview.md`，把当前阶段从公开分享站收敛为本地静态 preview：`diary/index.html` 按天展示视觉日记，发布和隐私审核留给后续独立流程。
- 打通正式图像归档链路：`DIARY_ARCHIVE_DIR` 配置后，`eink-diary run` 会按刷新时刻写入 `YYYY-MM-DD/HHMM/`，保存 `image.*`、`prompt.txt`、`context_private.md`、`manifest.json`；归档发生在推送 Pi 前，设备离线不会导致已生成图片丢失。

### 2026-06-07

- 修复 `eink-diary run` / `collect` 读取 AI sessions 前不刷新导出的问题：若配置了 `DIARY_AI_SESSIONS_REPO`，采集前会自动调用该 repo 内的 `scripts/export_sessions.sh` / `export_sessions.sh` / `export_sessions.py`。
- 新增 `DIARY_AI_SESSIONS_AUTO_EXPORT=0/false/no` 逃生开关和 `DIARY_AI_SESSIONS_EXPORT_TIMEOUT` 超时配置；默认每次分析前刷新，避免两小时图只读到凌晨 04:00 的旧导出。
- 新增 `eink-diary run` 本地 debug log：默认写入 `logs/run_debug/`（gitignored），记录两小时 context、moment 判断结果、fallback 全天 context、最终 prompt 和 manifest，方便复盘 AI 判断链路。
- 调整 moment prompt 的 fallback 标准：多主题/多线程/素材分散不再等同于信息不足；只要有具体工程动作、判断、调试或决定，就优先挑一个单一瞬间来画。
- 微信源从只取“我发出的文本”改为“以我发出的文本为触发点，带同一会话窗口内前后各两条文本上下文”，并按 DB row 去重，避免模型只看到回应、看不到对话背景。

### 2026-06-05

- 初始化项目脚手架：docs（prd/rfc/test/working）、src/scripts/tests/skills 目录、AGENTS.md、.gitignore、.env.example、README、根 skill 文件。
- 定方向：视觉日记形态（每两小时一幅画，8:00–22:00，一天 8 幅，攒成视觉编年史）。
- 明确非目标：不做局部刷新（E6 介质级不支持，且两小时一画下全刷耗时无关紧要）。
- 仅文档，未实现代码。按公开 skill 标准初始化。

### 2026-06-06

- 实现 collector CLI（`eink-diary collect`）：三个数据源 adapter（resend 邮件 / wechat 我发出的话 / ai_sessions 我的 user turns）+ 时间窗 + 纯文本输出。
- 配置改为 public-ready：config.py 只是 schema，真实配置全从 .env 拿；某源配置缺失即自动跳过该源。
- 微信源直接读已解密 DB（`Multi/MSG*.db`，只读模式），跨分片 UNION，`IsSender=1 AND Type=1` + CreateTime 过滤——真实 DB 历史窗口冒烟测试通过（拉出 67 条我发的消息）。
- 写 24 个 offline unit test（fake fixture），全过。隐私扫描通过，fixture 无真实数据。
- 实验图归档：5 张移入 experiments/（gitignored，只留 README）。

### 2026-06-06（续）

- 第一次端到端"昨日八瞬间"日记跑通，方向（瞬间镜头 + 鸭哥）验证成功。
- 重写 PRD/RFC：正文只讲当前状态 + 核心设计决策，alternatives considered & why 全挪到附录。
- 确立核心架构决策：分两层、边界在"素材文件"——采集层确定性代码（瘦编排，shell out CLI / 读数据产物，不 import 别人代码），判断层可插拔 AI（默认单次 API call，需动态补料才升级 agent）。
- 数据源排除业务/对外类（Circle/Stripe/Growth/iMessage/Typefully）；健康量化列为候选第四源。

### 2026-06-06（判断层）

- 实现 synthesize（判断层）：素材文件 → 一段"瞬间"画面描述。OpenAI SDK，base_url/model/api_key 全从 .env 读，provider 无关。
- 新增 `eink-diary synthesize` 子命令（--input/--output，支持 stdin 管道）。
- .env.example 给三个 LLM 例子：GPT-5.5 / 远程 DeepSeek V4 Flash / 本地 DS-V4。.env 用本地 DS-V4。
- DS-V4 配置摸清：`adhoc_jobs/ds4` always-on 服务，openai-compatible，端口 8001，model `deepseek-v4-flash`，base_url `http://localhost:8001/v1`。
- 加 4 个 synthesize offline test（mock client），共 52 test 全过。

### 2026-06-06（display server 上 Pi）

- 精简 display server 实现 + 12 test（67 全过）+ 部署脚本 + README。
- **真硬件端到端跑通**：开发机 POST 鸭哥图 → Pi server 处理成 1200x1600 七色 → Waveshare 驱动刷屏，返回 ok。health/刷屏都验证通过。
- 原 overkill 控制端归档到 adhoc_jobs/archived/pi_eink_control_original。

### 2026-06-06（推送旋转）

- `push_to_server` 推送前可把整张图物理旋转 180°（屏上下颠倒挂反时用）。新增开关 `EINK_ROTATE_180`，默认 true；取 0/false/no 关闭。旋转只作用于推送字节（Pillow `transpose(ROTATE_180)`、原 format 重存），不改原图文件，归档保持正向。.env.example/README 同步说明，加 pipeline 旋转 test，全部 test 通过。

### 2026-06-06（fallback 端到端验证）

- 用 1416 窗口（仅 1 条转发微信、0 session）实测 fallback 全链路，三项全通：
  1. trigger：DS-V4 对稀疏素材正确返回 FALLBACK。
  2. collage：fallback 出图是"今日鸭哥拼贴"——三只鸭哥分身做白天真事（服务器/UPS退货/API key），黏土小羊肖恩风、富细节、对应真实。
  3. 端到端：自动走 FALLBACK→全天采集→collage→出图→旋转180→推 Pi，屏成功刷新。

## Lessons Learned

- 导出里的 `## User` 不等于人说的话。自动化会话也不能整场丢：用户会直接在失败诊断、巡检、终审会话里接着说话，这些恰好是好素材。新增定时任务时，把标题开头补进 `.env` 的 title regex；素材突然变大时先看 manifest 的 `count` / `excluded`。

- Archives can expose `sync_diary_sessions.sh` for a bounded recent-session refresh. If it fails or times out, the diary keeps using the available archive and records the degraded refresh in the run manifest instead of retrying the full export. Archives without the new entrypoint retain the legacy sync behavior.

- HTTP 客户端超时限制连接与读写等阶段的等待，并非整次调用的严格墙钟截止。退避等待与重复合成同样占用时间，仍需保留外层保护。120 秒是参考近期 11 次成功合成（24–59 秒）设定的初始经验阈值，后续配合阶段耗时日志调整；不要让内层单次等待超过外层总预算。
- **reasoning 模型的响应要检查 content 是否为空**：SGLang 上的 Qwen 3.8 27B 默认开 thinking，最终答案在 `content`、thinking 在 `reasoning_content`（OpenAI python SDK 把未知字段保留为属性，可直接读）。截断或模板异常时 `content` 可能为空，旧代码 `.content.strip()` 会静默产出假 prompt。守卫策略：仅在 `finish_reason=stop` 时采信 `reasoning_content`（thinking 全文不是画面描述），否则 fail loud。换 LLM 后端时先打一个最小 chat completion 看响应字段结构，别假设和上一个 provider 一样。
- Multiple exporters must not share one incremental state file: an older writer can advance the cursor and permanently prevent the canonical exporter from enriching those sessions.
- **Pi 上装依赖用 uv，别用 pip**：pip 在 ARM 上慢且 pillow 可能编译；uv 几秒装完（pillow 有 ARM wheel）。uv 在 `~/.local/bin/uv`，不在默认 PATH。
- **远程起常驻进程用 tmux，别用 nohup/setsid**：经 SSH 远程 nohup 起的 uvicorn 会被连接关闭带走（表现为"进程没了/log 空/端口不监听"，极易误判为 server 崩溃）。tmux session 才真正存活。诊断时用 `timeout N python -m uvicorn ... > /tmp/x.log 2>&1; cat /tmp/x.log` 能看到真实启动日志。
- FastAPI 单端点不能同时优雅接 JSON body 和 multipart file：url 也走 form 字段，调用方一律 multipart。

- AI sessions 导出 markdown 只有 session 级 `date`、无逐条时间戳，无法精确过滤到两小时。collector 此源退而取"当天" user turns 作近似。若要精确，需改导出器带消息级时间戳。
- 微信 DB 必须只读打开（`file:...?mode=ro`），绝不写回 `Msg/`。消息按库分片不按时间，必须扫全部 `MSG*.db`。
- 微信片段只看我说的话会丢掉语义锚点。更好的边界是用我发出的消息作为触发点，但把同一会话局部前后文带上；上下文仍限制在当前时间窗内，避免历史回放时引入窗口之后的未来消息。
- resend received list 的输出可能是 python-dict 风格文本（单引号 + has_more 尾巴），不是严格 JSON；解析要兼容两种。
- test fixture 里的群 ID/邮箱必须自己编 fake 值，不要从真实 DB/收件箱粘贴。
- **`op` 命令静默挂起的坑**：1Password 升级后首次启动 `op` 时，macOS Gatekeeper 会弹 "downloaded from internet 是否打开" 对话框，`op` 进程会一直等这个系统对话框被点掉。表现是所有走 `op run`/`op read` 的命令无限挂起、后台任务超时、甚至出现 "exit 0 但无产出"（拿到空 key 静默退出）的假象。排查时先 `op whoami` 确认 op 能否非交互工作；若卡住，去电脑前点掉那个 Gatekeeper 对话框。不是 service account token 的问题。

- 局部刷新对 13.3" E6（Spectra 6 / ACeP）是介质级死路，不是固件锁：彩色像素需长多阶段 waveform 做色粒分离，无法截短。厂商无局刷 LUT，自标定有损屏风险。E-Ink Ripple/T2000 的"局部更新"需专用控制器+新面板，标准 Waveshare HAT+ 不具备。后续 agent 不要在驱动层尝试局刷。
- 本项目是编排层，采集与生成两端全部复用 workspace 已有 skill（resend / image_generation / ai_sessions / wechat）。不要重复实现这些能力。
- scene prompt 是必须可单独 inspect/重放的中间产物，要和图一起归档——调风格、重试、审计都依赖它。
- 风格选型样本在 workspace `tmp/ambient_eink_art/`（tmp 随时可能清，正式选定后要把风格描述固化进 config，不要依赖 tmp 里的文件长期存在）。
- 定时视觉日记依赖 AI sessions 时，导出刷新必须属于 e-ink pipeline 自己的前置步骤，而不能只依赖每日 cron；两小时窗口对新鲜度的要求高于每日索引任务。
- OpenAI API key 若配置了 IP 白名单，ISP 出口 IP 变化（动态分配）会导致出图 401 `ip_not_authorized`，且 cron 会持续失败。诊断时先区分 key 无效（`invalid_api_key`）与 IP 被拒（`ip_not_authorized`）：用 `op read <ref>` 取真 key 打免费端点 `/v1/models` 即可判定。临时出路是同 `.env` 里已配置的 Gemini 出图（`eink-diary-image -m gemini-flash`），画面风格与 gpt-image sunburst 会有差异但管线兼容。
- `FALLBACK` 不能只看主题数量。高信号但多线程的窗口仍然适合画单一瞬间；fallback 应保留给几乎没有主动行为、只有自动通知、或全是无上下文测试句的窗口。AI 判断链路必须落 debug log，否则事后只能从最终图反推原因。
