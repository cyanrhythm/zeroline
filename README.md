# zeroline

面向《绝区零》国服 **CNPRODWin3.4.0** 的本地离线服务端，使用 Python 重写实现。

> **当前状态：P0/P1 完成，P2/P3 核心功能已实现，真机 CN 3.4.0 客户端已登录并进入主城，完成移动 / 地图 / 日程 / 动态壁纸界面交互验证。** 协议层、静态数据转换、HTTP 登录链、Gateway 握手与命令循环、完整 Player/Storage 模型与持久化、`pack`/`battle`/`Temporaries`、zinni CN 分支全部 **52 个 handler + OS 最新 2 个 handler + QuickTeam 编队 2 个 handler + 合作者档案 1 个 + 动态壁纸 1 个（共 58 个）** 均已实现并通过集成测试与真机验证；动态壁纸全部解锁并支持切换持久化；GM 页（`/gm`）、`print-player`/`pack-player`（zinni 二进制存档 ↔ JSON）、zinni 账号/存档导入、`tools/diff_zinni.py` 均已可用。待办：大世界/训练场/危局等玩法链路真机验证与细节打磨（见 [docs/ROADMAP.md](docs/ROADMAP.md)）。

## 参考与来源

- 协议与功能参考 [zinni](https://git.xeondev.com/CovenantOfDayat/zinni)（AGPLv3）。国服 3.4.0 对应其 `origin/prod-3.4.0-cn` 分支（内部名 `cecilia`），网关/协议层同时对照 `kiddo` 分支。
- 工程分层与持久化思路参考 SilverServerReborn（Python 离线服务端）。
- zeroline 同样以 **AGPLv3** 发布，见 [LICENSE](LICENSE)。

## 环境

- Windows / Linux，Python **3.12**（`py -3.12`）
- 当前骨架只依赖标准库；P0 预计使用本机已有的 `cryptography`、`protobuf` 等
- 目标客户端版本：`CNPRODWin3.4.0`

## 快速开始

```powershell
# 1) 从本地 zinni 仓库的 CN 分支导出上游数据与参考源码
git -C ..\convenantofdayat\zinni archive --format=tar -o upstream.tar origin/prod-3.4.0-cn `
    src assets/TemplateTb assets/LevelWorld/bin assets/textmap.bin assets/encryption `
    defaults/cecilia.zon build/convert-templatetb.zig build/convert-textmap.zig build/convert-levelworld.zig
# 用 Python tarfile 解包到 server/data/upstream（详见 docs/DATA_AND_ASSETS.md）

# 2) 生成运行数据（server/data/generated/，不入库）
py -3.12 tools/extract_schema.py
py -3.12 tools/extract_retcode.py
py -3.12 tools/convert_assets.py

# 3) 启动服务端 + 测试客户端
py -3.12 zeroline.py serve --config-path=config.json
py -3.12 tools/test_client.py --account test --password test
```

日志默认写到 stderr；可加 `--log-file=logs/zeroline.log` 同时落盘，`--log-level=DEBUG` 输出协议帧与 HTTP 请求细节。

`print-player` / `pack-player` 支持 zinni 二进制存档（version 15）与可读 JSON 互转：

```bash
py -3.12 zeroline.py print-player zinni-storage/players/1.bin --output=player.json
py -3.12 zeroline.py pack-player player.json --output=player.bin
```

从 zinni 迁移存档/账号（SQLite）：`py -3.12 tools/import_zinni_accounts.py ...` +
`py -3.12 tools/import_zinni_players.py --players-dir=... --storage=zeroline-storage`。
对比 zinni 与 zeroline 的 HTTP 响应：`py -3.12 tools/diff_zinni.py --zinni-http=http://127.0.0.1:12402 --zeroline-http=http://127.0.0.1:12401`（支持 `--fixture`）。
运行服务端需要先生成 `server/data/generated/` 数据（被 gitignore）。

### 真机客户端启动（CNPRODWin3.4.0）

1. 用默认端口启动 zeroline：`py -3.12 zeroline.py serve`（HTTP `127.0.0.1:12401` / Gateway `127.0.0.1:20501`）；
2. 在客户端目录（含 `teller.exe`/`story.dll`）运行 `teller.exe`；
3. 首次使用在登录页输入任意新用户名/密码（自动创建账号），进入电视画面后点击屏幕即可进入主城；
4. 若之前使用过 zinni 且客户端缓存了旧账号，可执行
   `py -3.12 tools/import_zinni_accounts.py --input ..\convenantofdayat\zinni\zinni-storage\sdk_accounts.bin`
   迁移 uid/token（导入账号首次通过登录页输入密码时会自动接管并重设密码）。

管理页：服务启动后访问 `http://127.0.0.1:12401/gm` 可查看账号/玩家存档摘要、详情与重置存档（API：`/api/gm/status`、`/api/gm/accounts`、`/api/gm/players`、`/api/gm/players/<uid>`、`POST /api/gm/players/<uid>/reset`）。

运行骨架自检：

```powershell
py -3.12 -m unittest discover -s tests
```

## 目录结构

```text
zeroline/
  zeroline.py                  # 入口（对应 SilverServerReborn 的 ssr.py）
  config.json                  # 默认配置（国服 3.4.0 hotfix / training / hadal）
  server/
    zeroline_server.py         # CLI 命令分发（serve / print-player / pack-player / version）
    config.py                  # 配置加载
    net_server.py              # 进程生命周期与 HTTP + Gateway 双监听（占位）
    http_server.py             # dispatch / SDK 登录 / game_res 重定向（占位）
    gateway.py                 # TCP 帧、PlayerGetToken 握手、会话循环（占位）
    session.py                 # Session / Sink / notify 链（占位）
    handlers.py                # cmd_id -> handler 注册表（占位）
    session_handlers_*.py      # 按 zinni commands/*.zig 划分的 handler 模块（占位）
    protocol/                  # 帧格式、RSA/MT19937、动态 protobuf 运行时（占位）
    game/                      # 模板表、关卡数据、战斗、Player、存档、zon、pack（占位）
    store/                     # SQLite 持久层（占位）
    data/                      # 生成/提取的数据目录（内容不入库）
  tools/                       # schema/资产提取、测试客户端、差分工具（占位）
  tests/                       # 单元/协议/集成测试（52 项）
  docs/                        # 架构、协议、数据、路线图、进度清单
```

## 文档

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：总体架构、模块映射、设计决策
- [docs/PROTOCOL.md](docs/PROTOCOL.md)：HTTP 接口、Gateway 帧/握手/加密、protobuf 变体
- [docs/DATA_AND_ASSETS.md](docs/DATA_AND_ASSETS.md)：国服 schema/资产来源与转换管线
- [docs/ROADMAP.md](docs/ROADMAP.md)：P0–P5 分阶段计划与验收标准
- [docs/TRACKER.md](docs/TRACKER.md)：handler 功能清单与当前进度
