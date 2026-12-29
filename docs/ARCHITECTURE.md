# zeroline 架构设计

## 1. 目标

在 Python 3.12 上实现一个兼容 zinni 行为、面向国服 `CNPRODWin3.4.0` 的《绝区零》离线服务端：

- 对客户端暴露 zinni 同样的 HTTP 接口（dispatch / SDK 登录 / game_res）与 TCP 游戏网关；
- 用 Python 复刻 zinni 的帧格式、RSA/MT19937 加密、protobuf 编解码变体与会话同步机制；
- 逐步覆盖 zinni 现有玩法 handler：登录、主城/大世界、调查区域、式舆防卫战/危局强袭战、音擎/驱动盘/潜能/皮肤、训练场；
- 参考 SilverServerReborn（SSR）的工程形态：单进程多线程、`server/session_handlers_*.py` 分模块、`server/store/` SQLite 状态、`tools/` 数据构建与测试脚本、根目录一键启动脚本。

## 2. 参考源与版本

| 来源 | 用途 |
|---|---|
| zinni `origin/prod-3.4.0-cn`（内部名 `cecilia`） | **主参考**：`CNPRODWin3.4.0` 的 `src/protobuf/generated.zig`、模板/关卡/文本资产、`defaults/cecilia.zon`、CN 分支 handler 源码 |
| zinni `kiddo`（HEAD `7eb0a15`） | 协议层细节（`Command.zig` / `rsa.zig` / `random.zig` / `gateway.zig` / `session.zig`）与较新的代码组织 |
| SilverServerReborn | 工程结构、`ssr.py` 启动方式、`server/` 与 `store/` mixin 组织、`tools/test_*.py`、日志与 GM HTTP 经验 |

> 本地 `zinni.zon` 与 CN 分支 `defaults/cecilia.zon` 内容一致；zeroline 的 `config.json` 即由它转写而来。

## 3. 总体结构

```text
                         ┌─────────────────────────────────────────┐
                         │            zeroline.py                  │
                         │   CLI: serve / print-player / pack-player│
                         └──────────────────┬──────────────────────┘
                                            │
                           server/zeroline_server.py (argparse + config)
                                            │
                 ┌──────────────────────────┴──────────────────────────┐
                 │                                                     │
   ┌─────────────▼─────────────┐                         ┌─────────────▼─────────────┐
   │ server/http_server.py     │                         │ server/gateway.py         │
   │ 127.0.0.1:12401           │                         │ 127.0.0.1:20501 (TCP)     │
   │ - /query_dispatch         │                         │ - 帧解析 Command          │
   │ - /query_gateway          │                         │ - PlayerGetToken 握手     │
   │ - SDK 账号登录/校验       │                         │ - 命令分发 + 响应批量写回 │
   │ - /game_res 重定向        │                         └─────────────┬─────────────┘
   └─────────────┬─────────────┘                                       │
                 │                                                     │
                 │                                      ┌──────────────▼──────────────┐
                 │                                      │ server/session.py           │
                 │                                      │ Session / Sink / notify 链  │
                 │                                      └──────────────┬──────────────┘
                 │                                                     │
                 │                                      ┌──────────────▼──────────────┐
                 │                                      │ server/handlers.py          │
                 │                                      │ cmd_id -> session_handlers_*│
                 │                                      └──────────────┬──────────────┘
                 │                                                     │
   ┌─────────────▼─────────────────────────────────────────────────────▼─────────────┐
   │ server/game/ (Player / Sync / Storage / Templates / Assets / Battle / Pack / Zon)│
   └─────────────┬───────────────────────────────────────────────────────────────────┘
                 │
   ┌─────────────▼─────────────┐          ┌───────────────────────────────────────────┐
   │ server/store/ (SQLite)    │          │ server/data/ (提取的静态数据，不入库)     │
   └───────────────────────────┘          └───────────────────────────────────────────┘
```

线程模型（参考 SSR，简单直接）：

- 主线程负责启动、信号处理（Ctrl+C / SIGTERM）与等待；
- `ThreadingHTTPServer` 线程服务 HTTP 请求；
- Gateway `accept` 循环线程，每个客户端连接一个线程；
- 每个会话独占 `Session` / `Player` 临时状态，写回数据库用事务；
- 全局共享数据（账号表、模板表、配置）只读或在锁内访问。

## 4. 模块映射

| zinni / cecilia（Zig） | zeroline（Python） | SSR 对应 |
|---|---|---|
| `src/main.zig` | `server/zeroline_server.py`, `server/net_server.py` | `ssr.py`, `server/silver_server.py`, `server/net_server.py` |
| `src/http.zig`, `src/dispatch.zig`, `src/sdk.zig`, `src/sdk/Account.zig` | `server/http_server.py`, `server/store/` | `server/gm_http.py`（HTTP 服务形态） |
| `src/main/gateway.zig` | `server/gateway.py` | `server/session_core.py`（连接循环） |
| `src/Command.zig` | `server/protocol/wire.py` | 帧编解码部分 |
| `src/rsa.zig`, `src/random.zig` | `server/protocol/crypto.py` | AES-GCM/KDF 部分 |
| `src/protobuf.zig`, `src/protobuf/generated.zig`, `retcode.zig`, `features.zig` | `server/protocol/ptypes.py`, `retcode.py`, `features.py`, `server/data/generated/schema.json` | `server/proto_gen/*_pb2.py` |
| `src/session.zig`, `src/commands.zig` | `server/session.py`, `server/handlers.py` | `server/session_core.py` |
| `src/commands/*.zig`（10 个命名空间） | `server/session_handlers_*.py`（10 个模块） | `server/session_handlers_*.py` |
| `src/Player.zig`, `src/Player/Storage.zig`, `src/Player/Temporaries.zig` | `server/game/player.py`, `storage.py` | `server/store/mixins_*.py`, `state.py` |
| `src/protobuf/pack.zig`, `pack/main_city_object.zig` | `server/game/pack.py` | 响应构造逻辑 |
| `src/templates.zig`, `src/assets.zig` | `server/game/templates.py`, `assets.py` | `app_context.py` 中的配置加载 |
| `src/battle.zig` | `server/game/battle.py` | `server/store/mixins_battle.py` |
| `src/Player/Zon.zig`, `main/print-player.zig`, `main/pack-player.zig` | `server/game/zon.py`, `tools/` | GM 数据编辑面板 |
| `src/Configuration.zig`, `defaults/cecilia.zon` | `server/config.py`, `config.json` | `app_context.py` settings |
| `build/extract-*`、`convert-*` | `tools/extract_schema.py`, `tools/convert_assets.py` | `tools/build_*_config.py` |
| 无 | `tools/test_client.py`, `tools/diff_zinni.py`, `tests/` | `tools/test_core.py`, `test_handshake.py` |

## 5. 关键抽象

### 5.1 协议帧与加密（`server/protocol/`）

- `wire.py`：`Command` 帧 = 12 字节头（magic `01 23 45 67`、cmd u16 BE、head_len u16 BE、body_len u32 BE）+ head + body + 4 字节尾（`89 AB CD EF`）；body 与 4096 字节解密向量循环 XOR。
- `crypto.py`：RSA PKCS#1 v1.5 风格加解密/签名（模数/指数为 zinni 内置常量）、base64 单块解密、MT19937-64 生成 4096 字节向量（seed = client_rand_key XOR server_rand_key）。算法必须与 `rsa.zig` / `random.zig` 逐位一致。
- `ptypes.py`：**动态 protobuf 运行时**。由 P0 从 CN 分支 `src/protobuf/generated.zig` 提取 `schema.json`（消息名、字段名/编号/类型、`cmd_id`、`xor_by_field`、`oneof_by_field`、`encoding_by_field`、枚举），运行时按需构建消息类，完整支持 zinni 的 XOR 字段、zig_zag、oneof、KeyValue 重复字段语义。

为什么不直接用 `protoc`：

1. zinni 协议带字段级 XOR 常量与每字段 zig-zag 标记，标准 `proto3` 无法表达；
2. `generated.zig` 已包含全部元数据，直接提取可避免反推 `.proto` 的命名/结构丢失；
3. 需要在解码/编码行为上与 zinni 一致（默认值省略、未知字段跳过、枚举未知值回落 0）。

### 5.2 会话与同步（`server/session.py`）

对应 zinni `src/session.zig`：

- 每个请求处理时构造 `Session`（等同于 Zig 的 `TypeErased`），持有 `player`、`command`、`time`、`sink`、`config`；
- `respond(...)` / `success()` / `fail(retcode)` 发送响应；`notify(...)` 主动推送；
- 在写响应/通知之前统一触发 `notify()` 链：`PlayerSyncScNotify` → `EnterSceneScNotify` → `HallRefreshScNotify` → `EnterFloorScNotify` → 视野对象通知（由 `Player` 的 dirty 状态决定是否生成）；
- `Sink` 把本轮所有帧顺序写入缓冲区，handler 结束后一次性写出；
- `packet_id` 自增、响应头带 `ack_packet_id`、通知 `ack_packet_id=0`。

### 5.3 Player 与持久化（`server/game/` + `server/store/`）

zinni 的 `Player` 是面向 handler 的运行时视图，状态来自 `Storage`（二进制存档，header version 15）并写入 `Temporaries`（会话级）。Python 初始实现拆成：

- `game/player.py`：领域模型与操作（头像/武器/驱动盘迭代、装备穿脱、主城/大世界场景、时间、键位、同步状态）；
- `game/storage.py`：玩家档案的加载/初始化/保存接口；
- `store/`：SQLite 持久层（SSR 验证过的方案），默认存账号与玩家状态；zinni 二进制存档作为后续导入/导出兼容目标（见 `ROADMAP.md` P4）。

> 存储格式不是协议的一部分，P1 前可调整；优先可读、可调试、可回滚。

### 5.4 静态数据（`server/game/templates.py`, `assets.py`, `battle.py`）

- `templates.py`：36 张模板表的访问层（对应 `templates.zig`），提供按主键/复合键查询；
- `assets.py`：`ConfigFloor.bin` / `ConfigGroup.bin` 解析（对应 `assets.zig`），查询楼层、群组、怪物/机关位置；
- `battle.py`：训练场、空洞、Boss/双精英战斗的关卡初始化与实体生成；
- 数据由 `tools/convert_assets.py` 从 CN 分支资产转换到 `server/data/generated/`。

### 5.5 配置（`server/config.py`）

`config.json` 字段对应 zinni `Configuration.zig`：

- `version.tag` / `version.hotfix` / `version.audio_overlay`：`query_gateway` 返回的 CDN 热更配置；
- `training_override`：VR 训练替换（`none` / `combat_pause`）；
- `hadal.zones`：危局强袭战入口与区域 ID。

启动选项对应 zinni CLI：`--http-listen-address`（默认 `127.0.0.1:12401`）、`--gate-listen-address`（默认 `127.0.0.1:20501`）、`--public-url-prefix`、`--storage-path`、`--config-path`。

## 6. 设计决策摘要

| 决策 | 选择 | 理由 |
|---|---|---|
| 语言/版本 | Python 3.12 | 与 SSR 一致，本机已装 `cryptography` / `protobuf` |
| 网络模型 | 线程 + `http.server` + 阻塞 socket | SSR 已验证，逻辑直观，便于逐协议调试 |
| protobuf | 自研动态运行时 + 从 `generated.zig` 提取 schema | 必须支持 XOR/zigzag/oneof 等非标准行为 |
| 持久化 | SQLite（`server/store/`） | 事务、可查询、GM 工具友好；二进制存档兼容放 P4 |
| 配置 | `config.json` | 标准库 `json` 可读可写，字段与 zinni.zon 一一对应 |
| 静态数据 | 从本地 zinni CN 分支 git 对象提取，不入库 | 不需要外网，避免提交游戏资产 |
| 验证 | 测试客户端 + 对照 zinni 二进制差分 | 无真机客户端时也能回归；最终仍需客户端验收 |

## 7. 日志、错误处理与线程安全

- 日志统一前缀，按方向/会话/命令记录：`HTTP`、`GW C->S cmd=<id> <Name>`、`GW S->C cmd=<id> <Name>`、`STORE`；
- 未知命令默认记录并返回空 `DummyScRsp`（仅当 `ack_packet_id != 0`，对齐 zinni 行为），不静默断开；
- 协议解码失败 → 记录原始头部/长度并关闭连接；业务校验失败 → `session.fail(RET_*)`；
- SQLite 写操作使用事务；同一 uid 的并发登录需按 zinni 语义替换旧会话；
- 账号表在进程内缓存并加锁，变更后原子落盘（对应 `sdk_accounts.bin` 的 `createFileAtomic`）。

## 8. 测试策略

1. **单元测试**：wire/crypto（对 zinni 常量/样本向量）、ptypes（对样本字节 roundtrip）、config、模板/资产解析；
2. **协议级测试**：`tools/test_client.py` 模拟客户端完成 HTTP 登录 → Gateway 握手 → 登录/基础查询；
3. **差分测试**：同一请求序列分别发给 `zinni.exe` 与 zeroline，比较响应（除随机/时间字段）；
4. **客户端验收**：原版国服 3.4.0 客户端实际登录、进主城、进战斗（需要 storyteller/harp 等配套，按实际环境确认）。

## 9. 当前限制

- 骨架阶段，所有 handler 与协议逻辑均为占位；
- 真机客户端验收环境与配套（harp/storyteller）尚未确认；
- 国服 schema/资产来自 zinni CN 分支快照，若客户端小版本不同需要重新提取。

