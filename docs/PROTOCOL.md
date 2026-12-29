# zeroline 协议说明

本文记录 zinni（国服参考分支 `origin/prod-3.4.0-cn` / `cecilia`，以及公开分支 `kiddo`）的传输与编码细节，作为 zeroline Python 实现的规格来源。所有结论均可在 zinni 源码中找到对应位置。

## 1. 链路总览

| 链路 | 默认地址 | 职责 |
|---|---|---|
| HTTP | `127.0.0.1:12401` | `query_dispatch`、`query_gateway`、SDK 账号登录/校验、`game_res` 音频热更重定向 |
| Gateway TCP | `127.0.0.1:20501` | `PlayerGetTokenCsReq` 握手 + 之后所有游戏命令（帧 + protobuf + XOR） |

默认 `public_url_prefix = http://127.0.0.1:12401`。

## 2. HTTP 接口

实现参考：`src/main.zig`（`HttpPath`、`serveHttpRequest`、`loginByPassword`、`loginByToken`、`comboGranter`、`serveGameResOverlay`）、`src/dispatch.zig`、`src/sdk.zig`、`src/sdk/Account.zig`。

### 2.1 `/query_dispatch`

- 校验 query 参数 `version` 是否等于 `config.version.tag`（国服 `CNPRODWin3.4.0`）；
- 匹配返回 `buildQueryDispatchResponse` 静态 JSON：`retcode=0`、`region_list` 单区域（`name="zinni"`/`title="Zinni"`、`dispatch_url={public_url_prefix}/query_gateway`、`game_biz="nap_global"`、`area=2`、`env=2`）；
- 不匹配返回 fallback：`{"retcode":72,"msg":"Your game version is not supported.\nSupported version: <tag>"}`。

### 2.2 `/query_gateway`

- 同样校验 `version` 参数，不匹配返回 fallback；
- 匹配返回 `{"content":"<base64 RSA 密文>","sign":"<base64 RSA 签名>"}`：
  - 明文为 JSON：`retcode`, `region_name`, `title`, `gateway{ip,port}`, `cdn_conf_ext`（即 `config.version.hotfix`，若有 `audio_overlay` 会被改写）, `client_secret_key`, `region_ext{"func_switch":{"isKcp":0}}`；
  - `content`：明文按每块 117 字节（128 字节 RSA 块减 11 字节填充）分块，用 **client 公钥**做 PKCS#1 v1.5 type 2 填充后 RSA 加密，再整体 base64；
  - `sign`：对**完整明文**计算的 SHA-256，按 PKCS#1 v1.5 type 1（带 SHA-256 OID）填充后用 **server 私钥**签名，base64；
  - RSA 参数（模数/指数/私钥指数）为 `src/rsa.zig` 内置常量。
- `client_secret_key` 来自 `assets/encryption/client_secret_key.txt`（CN 分支与 `kiddo` 均为 2769 字节）。

### 2.3 SDK 登录接口

所有请求/响应均为 JSON（忽略未知字段）。

| 路径 | 行为 |
|---|---|
| `/nap_global/mdk/shield/api/loadConfig` | 返回固定 `shield_config_json`（`src/sdk.zig`） |
| `/nap_global/account/ma-passport/api/appLoginByPassword` | 请求 `{account, password}` 均为 base64 的单个 RSA 块，用 server 私钥解密得到明文；账号限制字母数字/下划线、长度 ≤15；首次见到该账号则创建并落盘；bcrypt 校验密码；成功返回 `retcode=0` + `token` + `user_info`（`aid`/`mid` = uid，uid = 账号索引 + 1，`email` = 账号名，其余固定字段见 `respondLoginSuccess`） |
| `/nap_global/account/ma-passport/token/verifySToken` | 请求 `{mid, stoken}`；`mid` 解析为 uid → 账号索引；校验 `account.token` 后返回同样的登录成功结构 |
| `/nap_global/combo/granter/login/v2/login` | 请求 `{data: "<json string {uid, token}>"}`；返回 `{account_type:1, combo_id:uid, combo_token:token, data:{guest:false}, heartbeat:false, open_id:uid}` |

账号存储（zinni）：`<storage>/sdk_accounts.bin`，固定大小记录 `Username[16] + Authentication{password_hash[67], token[64]}`；用户名/密码（bcrypt）/token（64 位随机小写字母）均在结构体内。

### 2.4 `/game_res/*`（audio_overlay）

- 仅当 `config.version.audio_overlay` 非空时生效，否则 404；
- 请求路径以 `/audio_version` 结尾 → 301 到 `{upstream_url_overlay}/{last_revision_overlayed}/{directory_overlayed}/audio_version`；
- 路径含 `Audio/` 且含 `output_<rev>`：按规则映射 base/last revision 后 301 到 overlay 上游；
- 其它路径 301 到 `{upstream_url_prefix_original}{path}`。

## 3. Gateway TCP 协议

实现参考：`src/Command.zig`、`src/main/gateway.zig`、`src/random.zig`、`src/rsa.zig`、`src/session.zig`。

### 3.1 命令帧（`Command`）

全部大端：

| 偏移 | 大小 | 字段 |
|---|---|---|
| 0 | 4 | head magic `01 23 45 67` |
| 4 | 2 | `cmd_id`（u16 BE） |
| 6 | 2 | `head_len`（u16 BE） |
| 8 | 4 | `body_len`（u32 BE） |
| 12 | `head_len` | `PacketHead` protobuf |
| 12+head_len | `body_len` | 消息体 protobuf（与解密向量 XOR 后） |
| 尾部 4 | 4 | tail magic `89 AB CD EF` |

固定开销 16 字节；`head_magic`/`tail_magic` 与长度字段不做混淆。

`PacketHead` 字段：`packet_id=1`（u32）、`ack_packet_id=11`（u32）。

### 3.2 首包握手（`PlayerGetTokenCsReq`）

1. 客户端连接后第一帧必须是 `PlayerGetTokenCsReq`（cmd_id 取其生成值，若不符则断开）；
2. 该帧 body 先用 `assets/encryption/initial_vector.bin`（4096 字节）循环 XOR，再按 `PlayerGetTokenCsReq` 解码；
3. `request.client_rand_key` 是 base64 的 128 字节 RSA 块，用 **server 私钥**解密得到 8 字节 `client_rand_key`；
4. 用 `request.account_uid` + `request.token` 校验账号（uid = 账号索引 + 1，token 必须与存储一致）；
5. 服务端随机生成 8 字节 `server_rand_key`；用 **client 公钥** RSA 加密得 `server_rand_key` 密文，用 **server 私钥**对明文 `server_rand_key` 签名；
6. 返回 `PlayerGetTokenScRsp{uid, server_rand_key=<base64 密文>, sign=<base64 签名>}`，该响应 body 同样用 `initial_vector.bin` 做 XOR；
7. 双方共享密钥：`rand_key = LE64(client_rand_key) XOR LE64(server_rand_key)`；
8. 解密向量：MT19937-64 以 `rand_key` 为种子，输出 512 个 u64，按**大端**写入 4096 字节（`random.zig::getDecryptVector`）。

### 3.3 会话主循环

1. 读一帧 → 解码 `PacketHead` → body 与 `decrypt_vector` 按 `index % 4096` 循环 XOR；
2. 以 `cmd_id` 查 handler（`commands.zig` 按 `protobuf.gen` 中的 `cmd_id` 编译期建表，上限 10000）；
3. handler 通过 `Session` 发送响应与通知；每个响应帧：`packet_id = counter++`，`ack_packet_id = 请求的 packet_id`；通知帧 `ack_packet_id = 0`；
4. 本轮所有帧写入 buffer（zinni 为 1 MB），最后一次性 `writeAll` 给客户端；
5. 未注册 handler：若请求 `ack_packet_id != 0`，返回 `DummyScRsp`（`cmd_id=5104`），否则忽略；记录 debug 日志；
6. 若 handler 标记 `player.needs_save`，在写回响应前把玩家状态原子落盘。

`KeepAliveNotify` 处理为空操作（无需响应）。

### 3.4 登录时序（简化）

```text
客户端                         HTTP (12401)                    Gateway (20501)
  │ GET /query_dispatch?version= ──►  │
  │ ◄── region_list/dispatch_url      │
  │ GET /query_gateway?version= ────► │
  │ ◄── {content(enc), sign}          │
  │ POST appLoginByPassword ────────► │  创建/校验账号 → token
  │ ◄── token + user_info(aid/mid)    │
  │ POST verifySToken / combo login ─►│
  │ ◄── OK                            │
  │ TCP connect ───────────────────────────────────────────► │
  │ ── PlayerGetTokenCsReq (initial_vector XOR) ───────────► │ 校验账号/token
  │ ◄── PlayerGetTokenScRsp (server_rand_key + sign) ─────── │ 派生 rand_key/向量
  │ ── PlayerLoginCsReq 等（XOR decrypt_vector） ─────────► │ handler + notify 链
  │ ◄── 响应/通知序列 ────────────────────────────────────  │ 批量写回 + 保存
```

## 4. protobuf 实现变体（`src/protobuf.zig` + generated.zig）

生成的 schema 为每个消息保存：

- 普通字段：`name: Type = 默认值`（u32/i32/u64/i64/bool/f32/f64/bytes/string/嵌套消息/枚举）；
- `cmd_id: u16`（可选，请求/响应消息）；
- `FieldNumber` 枚举：字段名 → 字段编号；
- `xor_by_field`：字段级异或掩码（整数类型按位宽做 `value ^= mask`，编码前与解码后各一次；例如 `DummyScRsp.retcode` 掩码 `13572`）；
- `oneof_by_field`：字段名 → oneof 成员类型名；
- `encoding_by_field`：`normal` / `zig_zag`（每个整数字段独立）；
- `Decoded` 结构体：解码目标（repeated 字段用 `Iterator(...)`，默认空）。

编码规则：

- 标准 protobuf wire type：varint、64-bit、length-delimited、32-bit；
- 默认值（0/false/空串/空 repeated/null）**不编码**；
- 整数字段先应用 XOR 掩码，再按 `normal` 或 `zig_zag` 写 varint；enum 按 i32 varint、未知值解码回落 0；
- bytes/string 为 length-delimited；嵌套消息递归编码；repeated 逐元素编码（不打包 packed）；
- `KeyValue(K,V)` 是普通消息，字段 1=key、2=value（map 语义由模板/使用方处理）；
- 解码遇到未知字段号：按 wire type 跳过，**不保留**（重新编码不会回写未知字段）；
- 解码遇到未知枚举值：回落为 0。

> 由于存在 XOR 与逐字段 zig-zag，不能用标准 `protoc` 生成的 `*_pb2.py` 直接处理；zeroline 采用 `server/protocol/ptypes.py` 动态运行时 + P0 提取的 `schema.json`。

## 5. 版本兼容开关（`src/protobuf/features.zig`）

通过检查生成的 schema 是否包含某些消息/字段来决定能力开关（`hall_npcs`、`hall_time`、`hall_refresh`、`avatar_sync`、`big_scene_avatars`、`big_scene_sync`、`big_scene_floor`、`big_scene_group_members`、photo_* 等）。zeroline 的 `protocol/features.py` 在加载 `schema.json` 后按同样规则计算，避免硬编码版本判断。

## 6. 需要真机/抓包确认的点

- 国服 `CNPRODWin3.4.0` 客户端对上述 HTTP/Gateway 字段的实际校验顺序与错误码；
- `PlayerLoginCsReq` 后客户端首个请求序列与 zinni handler 的匹配度；
- `xor_by_field`、加密向量的 Python 实现需先通过单元测试对拍 zinni 的输出；
- 是否存在 CN 分支快照之外的协议字段（以 `src/protobuf/generated.zig` 为准，若客户端更新需重新提取）。

