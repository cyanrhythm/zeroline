# 数据与资产管线

目标版本：**CNPRODWin3.4.0**。zeroline 不把游戏资产提交进仓库，而是从本地 zinni 仓库的国服分支提取，再转换成 Python 运行时可读的格式。

## 1. 数据来源

本地 zinni 仓库：`..\convenantofdayat\zinni`，分支 `origin/prod-3.4.0-cn`（内部名 `cecilia`）。

该分支已提交 zeroline 需要的全部国服数据：

| 路径 | 大小/规模 | 用途 |
|---|---|---|
| `src/protobuf/generated.zig` | 6,190,820 字节 / 155,513 行 | 国服 3.4.0 全部 protobuf 消息、字段、cmd_id、xor/oneof/encoding 元数据 |
| `assets/TemplateTb/*.bin` | 33 张表（+3 张 OS 补充，见下） | 原始 FlatBuffers 模板表（角色/武器/驱动盘/任务/区域等） |
| `assets/LevelWorld/bin/ConfigFloor.bin` | 37,252 字节 | 楼层配置（转换后格式） |
| `assets/LevelWorld/bin/ConfigGroup.bin` | 1,136,401 字节 | 群组/怪物/机关配置（转换后格式） |
| `assets/textmap.bin` | 31,168 字节 | 仅保留名称类条目的文本表（角色/武器/驱动盘/区域等名称） |
| `assets/encryption/client_secret_key.txt` | 2,769 字节 | `query_gateway` 下发的客户端密钥 |
| `assets/encryption/initial_vector.bin` | 4,096 字节 | 首包 `PlayerGetToken` 异或向量 |
| `defaults/cecilia.zon` | 2,209 字节 | 国服默认配置（已转写到 `config.json`） |
| `src/Player/Storage.zig` | — | 玩家二进制存档格式（`current_version = 15`） |

另外 `origin/prod-3.4.0-cn` 未提交但 `kiddo` 缓存中已有的 OS 资产仅作对照，不用于国服。

### 1.1 CN / OS schema 对照与命名映射

对 `origin/prod-3.4.0-cn` 与 `kiddo` 缓存的 OS 3.4.0 `generated.zig` 做了结构对比：

- 两者规模完全一致：5,055 条消息、334 个枚举、2,706 条带 `cmd_id` 的消息、15,004 个字段；
- 以 `(cmd_id, 字段号, 归一化类型, xor 掩码)` 生成规范化签名后，5,055/5,055 条消息签名完全一致（仅消息/字段名不同）；
- 可读名比例接近：CN 199 条可读消息 / 3,515 条可读字段，OS 209 条 / 3,547 条（约 23%）。

因此 P0 可由 `tools/extract_schema.py` 顺带生成 `os_to_cn_name_map.json`（按 `cmd_id` + 结构签名匹配），把 `kiddo` 分支较新的 handler 逻辑（如 DoubleElite/BossBattle、RC/NH 交互）映射到 CN 混淆字段名上。

### 1.2 本地国服客户端环境（已确认）

- 路径：`F:\GameLibrary\StarwardGames\miHoYo\ZenlessZoneZero Game`
- `version_info` = `CNPRODWin3.4.0`，`config.ini`：`game_biz=nap_cn`、`game_version=3.4.0`，与 CN 分支配置一致；
- 客户端根目录已有 `story.dll` / `teller.exe`（2026-12-28 安装），即 storyteller 风格加载器已部署，后续 P5 可直接用于真机验收。

## 2. 提取流程（P0 实现）

计划在 `tools/extract_schema.py` / `tools/convert_assets.py` 中实现，产物放在 `server/data/generated/`（gitignore）：

```powershell
# 1) 从本地 zinni 仓库的 CN 分支导出上游数据与参考源码（不修改 zinni 工作区）
git -C ..\convenantofdayat\zinni archive origin/prod-3.4.0-cn `
    src/protobuf/generated.zig assets/TemplateTb assets/LevelWorld/bin `
    assets/textmap.bin assets/encryption defaults/cecilia.zon src build `
    | tar -x -C server/data/upstream

# 2) 提取 schema
py -3.12 tools/extract_schema.py --input server/data/upstream/src/protobuf/generated.zig `
    --output server/data/generated/schema.json
py -3.12 tools/extract_retcode.py

# 3) 转换模板表 / 关卡 / 文本
py -3.12 tools/convert_assets.py --upstream server/data/upstream `
    --output server/data/generated
```

> `convert_assets.py` 会读取 `build/convert-templatetb.zig` 的字段/Fbs 元数据与 `src/templates.zig` 的表名/字段名/key 字段，所以导出时需包含 `src/` 与 `build/`（或至少这两个文件）。
>
> **DoubleEliteQuest / BossBattleDifficulty / BossBattleQuest 三张表**由 zinni 较新的 OS 分支引入，CN 分支的转换器与资产目录没有它们；`convert_assets.py` 已内置其字段布局，若 `server/data/upstream/assets/TemplateTb/` 缺少对应 `.bin`，会自动回退到相邻 zinni 的 OS 构建缓存 `.zig-cache/o/*/assets/dist/TemplateTb/<Name>.bin`（或手动从 OS 客户端资产复制到该目录）。

> 若后续客户端小版本变化，替换 `generated.zig` 与 `assets/` 后重跑上述两步即可。

## 3. 格式说明与转换计划

### 3.1 `generated.zig` → `schema.json`

每个顶层定义为两类：

- `pub const Xxx = struct { ... }`：消息；包含 `message_name`、可选 `cmd_id`、字段声明（带默认值）、`xor_by_field`、`oneof_by_field`、`FieldNumber`、`Decoded`、`encoding_by_field`。
- `pub const Xxx = enum(i32) { ... }`：枚举；`Decoded = @This()`。

提取结果结构建议：

```json
{
  "messages": {
    "PlayerGetTokenCsReq": {
      "cmd_id": 12345,
      "fields": [
        {"name": "account_uid", "type": "bytes", "number": 1, "encoding": "normal", "xor": null}
      ],
      "oneof": {},
      "repeated": ["..."],
      "nested": ["..."]
    }
  },
  "enums": {"SomeEnum": {"A": 0, "B": 1}}
}
```

需要保留的细节：带 `@"..."` 转义的标识符、`[]const u8`（bytes/string 取决于字段，与 zinni 一致按 bytes 处理）、`Iterator(KeyValue(K,V).Decoded)` 与 `[]const KeyValue(K,V)` 的 repeated 判定、类型为 `u31` 等 xor 掩码的位宽。

### 3.2 `TemplateTb` 原始 FlatBuffers → 列式表

zinni `build/convert-templatetb.zig` 定义了 36 张表各自关心的字段（其余字段丢弃），输出列式二进制：

```text
u32 item_count
u32 offsets[field_count]        # 每个字段列相对数据区起点的字节偏移
column 0: FieldType[item_count]
column 1: ...
...
string_table                    # 字符串字段里存 u32 偏移；0xFFFFFFFF 表示空
```

（具体对齐与字段顺序以 `convert-templatetb.zig` 为准，`templates.zig::TemplateTb` 是读取端参考。）

zeroline 选择：在 `tools/convert_assets.py` 中移植 FlatBuffers 解析（参考 `convert-templatetb.zig` 的 `fbs` 辅助结构），直接输出 Python 易读的 JSON/列式文件到 `server/data/generated/template_tb/`，并由 `server/game/templates.py` 加载为 `Table` 对象（`items(field)`、`get_by_key`、`get_at_index`、`get_string`）。

### 3.3 `LevelWorld`

- `ConfigFloor.bin` / `ConfigGroup.bin` 是 zinni `convert-levelworld.zig` 从客户端 JSON 转出的列式二进制（见 `src/assets.zig` 的 `ConfigFloorHeader` / `ConfigGroupHeader` 与 `Slice` 结构）；Python 可直接按同样 `struct` 布局解析，输出 JSON 缓存或运行时惰性读取。
- 也可用 `kiddo` 缓存中的 `LevelWorld/ConfigFloor.json` 对照校验解析结果。

### 3.4 `textmap.bin`

由 `build/convert-textmap.zig` 从 `TextMap_EnTemplateTb.bin` 过滤生成，只保留 7 类前缀（`Avatar_Female_Size*_En`、`Avatar_Male_Size*_En`、`Item_Weapon_*_Name`、`Item_Equipment_*_name`、`SectionName_*`、`AvatarVersion_*`、`AvatarForm_*`）的键值。格式包含条目数与 key/value 字符串表，P0 照 `convert-textmap.zig` 解析即可；主要服务于 `Player/Zon.zig` 的名称映射（`NameMap`）与调试输出。

### 3.5 加密资产

`client_secret_key.txt` 原样作为 `query_gateway` 的 `client_secret_key`；`initial_vector.bin` 原样用于首包 XOR。RSA 的模数/私钥指数不在文件里，直接抄自 zinni `src/rsa.zig`（或 CN 分支对应文件）。

## 4. 运行时目录约定

```text
server/data/
  upstream/     # git archive 导出的原始文件（忽略）
  generated/
    schema.json
    template_tb/*.json
    levelworld/*.json
    textmap.json
    encryption/
```

`server/game/*` 只读取 `generated/`；缺失时提示先运行提取脚本。运行期存档与数据库放在 `zeroline-storage/`（忽略）。

## 5. 合规注意

- 游戏资产（模板表、文本、关卡、密钥）不入库、不随仓库分发；
- zinni 为 AGPLv3，zeroline 采用相同许可证并保留来源声明；
- 仅用于互操作性研究/本地离线用途。
