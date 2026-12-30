# zeroline 路线图

状态图例：`[ ]` 未开始，`[~]` 进行中，`[x]` 完成。

## P0 — 基建与数据提取

目标：把协议与静态数据变成 Python 可用的确定性基础件，并有自动化测试。

- [x] `tools/extract_schema.py`：解析 CN 分支 `generated.zig` → `server/data/generated/schema.json`（5,055 消息 / 334 枚举 / 14,995 字段）
- [x] `server/protocol/ptypes.py`：动态 protobuf 编解码（XOR 字段、zig-zag、oneof、repeated/KeyValue、枚举、未知字段跳过）
- [x] `server/protocol/wire.py`：`Command` 帧读写 + XOR 向量
- [x] `server/protocol/crypto.py`：RSA 加解密/签名、base64 单块、MT19937-64 向量
- [x] `server/protocol/retcode.py`（415 个错误码）、`features.py`
- [x] `tools/convert_assets.py`：36 张 TemplateTb（含 OS 最新分支引入的 DoubleEliteQuest / BossBattleDifficulty / BossBattleQuest）+ textmap + LevelWorld + encryption → `server/data/generated/`
- [x] `server/game/templates.py`、`assets.py`：表访问与楼层/群组查询（222 楼层 / 6,288 群组）
- [x] `server/config.py`（hotfix/training/hadal/region；audio_overlay 保留解析）
- [x] `tests/`：wire/crypto 单元测试、ptypes roundtrip、模板表/资产抽样断言
- [x] `tools/test_client.py`：最小协议客户端（HTTP login → gateway 握手；可选 `--server-rand-key-hex` 继续发命令）
- [x] `tools/diff_zinni.py`：默认对比 query_dispatch/loadConfig/query_gateway，支持 `--fixture` 请求序列与字段忽略

**验收**：`py -3.12 -m unittest discover -s tests` 全绿；测试客户端可解出 zinni 生成的样本帧并重组出等价字节；模板表条目数与 zinni 一致。

> **P0 完成记录**：37 项测试通过；实测 `zinni.exe`（参考服务端）：
> `query_gateway` 响应签名与 zeroline 用相同明文重算的签名完全一致；
> zeroline 构造的 `appLoginByPassword` 请求被 zinni 接受并返回 token；
> zeroline 构造的 `PlayerGetTokenCsReq` 握手被 zinni 正确响应（cmd 1290、uid 匹配、signature/cipher 172B）。
> `zeroline serve` + `tools/test_client.py` 端到端通过。

## P1 — 登录链 MVP

目标：原版客户端（或测试客户端）完成 HTTP 登录、Gateway 握手并进入主城所需的基础响应。

- [x] `server/http_server.py`：`/query_dispatch`、`/query_gateway`（RSA 加密+签名）、SDK 登录/校验/combo、`/game_res/*` 重定向
- [x] `server/store/`：SQLite 账号表（pbkdf2 + 64 字符 token）与玩家档案 JSON 持久化
- [x] `server/gateway.py`：首包 `PlayerGetToken` 握手 + 会话主循环 + 批量写回 + 存档加载/落盘
- [x] `server/session.py`：Session/Sink + 完整 notify 链
- [ ] `server/handlers.py` + P1 handler：
  - [x] `player`：`PlayerLoginCsReq`、`GetSelfBasicInfoCsReq`、`GetServerTimestampCsReq`、`KeepAliveNotify`、`ModAvatarCsReq`
  - [x] `avatar`：`GetAvatarDataCsReq`、好感、武器/驱动盘/套装穿脱、皮肤、形态、角色升级（`PKPOKHFEBCC`）、职级晋升（`MCDIFEHBNJF`）、技能升级（`FDKBNMCLCAP`）
  - [x] `item`：`GetWeaponDataCsReq`、`GetEquipDataCsReq`、`GetItemDataCsReq`、`GetWishlistDataCsReq`
  - [x] `misc`：`GetSystemSettingsCsReq`、`GetMiscDataCsReq`（含 QuickTeamData、PostGirl 动态壁纸全量解锁）、`ModSystemSettingsCsReq`、`CameraMasterModeToggleCsReq`、`VideoGetInfoCsReq`、`QuickTeamEditCsReq`、`QuickTeamModNameCsReq`、`HCLMJNBMIAJ`（动态壁纸切换/随机播放）
  - [x] `partner`：`LBGOIPAONLJ`（合作者档案/信赖数据）
  - [x] `world`：`EnterWorldCsReq`、`EnterSectionCsReq`、`EnterSectionCompleteCsReq`、`LeaveCurSceneCsReq`、`SectionRefreshCsReq`、`ModMainCityTimeCsReq`、`InteractWithUnitCsReq`
  - [x] `big_scene`：`GetBigSceneDataCsReq`、`BigSceneTeamReplaceCsReq`、`EnterFloorCsReq`、`EnterFloorDoneCsReq`、`ActiveRollbackPointCsReq`、`SceneEntityMoveCsReq`
  - [x] `map`：`GetAreaMapDataCsReq` 等 5 个地图查询
  - [x] `quest`：`GetQuestDataCsReq`（含双精英/Boss 任务集合）、`GetHollowDataCsReq`、`GetArchiveDataCsReq`、`GetBattleInfoCsReq`、`StartTrainingQuestCsReq`、`BeginBossBattleCsReq`、`BeginHadalBattleCsReq`、`RebeginHadalBattleCsReq`、`HadalStatEndRoomCsReq`、`EndBattleCsReq`
  - [x] `buddy`：`GetBuddyDataCsReq`
  - [x] `hadal_zone`：`GetHadalZoneDataCsReq`
- [x] `server/game/player.py` / `storage.py` / `pack.py` / `battle.py` / `temporaries.py`：完整 Avatar/Weapon/Equipment 模型、默认存档 + 500 随机驱动盘、同步包、视野对象/实体生成、属性计算、QuickTeam 编队预设（6 队持久化 + 编辑/改名 + `PlayerSyncScNotify.misc.quick_team` 同步）

> **覆盖度**：zinni CN 分支 52 个 handler 已全部对齐，并额外移植了 OS 最新分支（`kiddo` HEAD）的 `GetBattleInfoCsReq` / `BeginBossBattleCsReq`（CN schema 中对应混淆名 `NIDMEFIFIPN` / `EONBJEGFGAA`），以及真机新增的 `QuickTeamEditCsReq` / `QuickTeamModNameCsReq`、`LBGOIPAONLJ`、`HCLMJNBMIAJ`、`PKPOKHFEBCC`、`MCDIFEHBNJF`、`FDKBNMCLCAP`；同时同步了双精英/Boss 模板表、Hugie 核心技特殊加成、双精英/VR Boss 交互页、hadal 区域去重/过滤、默认 control guise（1681）等最新差异，合计 61 个 handler。

**验收**：测试客户端完成 handshake + `PlayerLoginCsReq` + 各 `Get*Data`，响应与 zinni 差分一致；真机客户端能停在主城/大世界（若已有客户端与配套）。

## P2 — 主城与大世界玩法

- [x] NPC 生成与交互（hall NPC 通过 XXH64(UTF-16LE) 匹配 NpcTransform；UI/换区/传送动作）
- [x] 主城分区切换、时间推进、键位设置、相机大师模式
- [x] 大世界楼层/传送门/队伍/回滚点/实体移动（含视野对象/群组成员通知）
- [x] 地图组与楼层活跃/阻塞组/成员列表
- [x] 武器/驱动盘穿脱、套装、皮肤、形态（Potential Vision/awake 字段按模型保留）
- [x] 存档兼容：`print-player` / `pack-player`（zinni 二进制存档 version 15 ↔ 可读 JSON，与 zinni 原始存档逐字节一致）、`tools/import_zinni_players.py`

**验收**：真机客户端主城可移动、交互、进大世界；重启后状态保持。

## P3 — 战斗与任务玩法

- [x] `battle.py`：属性计算、核心技特殊加成、驱动盘套装效果、`battle.AvatarInit`
- [x] `quest`：训练场（含 `combat_pause` 覆盖）、双精英/Boss 战（`GetBattleInfoCsReq` / `BeginBossBattleCsReq`）、空洞战斗（Begin/Rebegin/HadalStatEndRoom/EndBattle）、结算通知
- [x] `hadal_zone`：式舆防卫战/危局强袭战入口数据与战果
- [x] 任务/档案/空洞/战斗信息：双精英/Boss 战已移植（CN schema 混淆名 `NIDMEFIFIPN` / `EONBJEGFGAA`），其余按 CN 分支最小数据

**验收**：客户端能进入训练/双精英/Boss/危局关卡并完成战斗结算。

## P4 — 工具与体验

- [x] `print-player` / `pack-player`（zinni 二进制存档 ↔ JSON；Zon 文本格式可作后续扩展）
- [x] GM HTTP 页面（`/gm` + `/api/gm/*`：账号/存档摘要与详情、重置存档；参考 SSR `gm_http.py`）
- [x] 日志分文件与级别：`--log-file` / `--log-level`（同时写 stderr 与文件）
- [ ] 可选：TLS/多区域/配置热加载
- [ ] `docs/TRACKER.md` 持续更新
- [x] `tools/import_zinni_accounts.py` / `tools/import_zinni_players.py`：导入 zinni 账号（uid/token）与二进制玩家存档

## P5 — 原版客户端验收与收尾

- [x] 国服 3.4.0 客户端**登录 → 进入主城**验收（teller.exe + 默认端口；登录、query_dispatch/gateway、Gateway 握手、`EnterWorld`、场景/NPC 加载全部成功）
- [~] 主城交互 → 大世界 → 训练场/危局战斗等玩法链路真机验收：自动登录、主城移动（`SavePosInMainCityCsReq`）、打开地图（`GetAreaMapDataCsReq` / `GetFloorBlockedGroupListCsReq`，区域列表可切换预览）、日程界面（`J`）已验证；大世界/训练场/危局战斗待验证
- [ ] 失败/重连/重启/异常包路径测试
- [ ] 文档补齐（运行手册、已知限制、回滚方式）

> **真机验收记录（2026-12-29）**：CNPRODWin3.4.0 客户端经 `teller.exe` 连接 zeroline；
> `verifySToken`/`appLoginByPassword`/`combo granter`/`query_gateway` 200，Gateway 握手成功，
> `EnterSceneScNotify` 后客户端日志出现 `OnAllNpcLoaded`、`OnAllEntityLoadFinish`、`SceneSwitch：完成切换`；
> 服务端日志无 ERROR/Traceback，共收到 114 帧命令：26 次命中已实现 handler，88 帧未实现按 zinni 语义返回 DummyScRsp；
> 玩家存档成功落盘（133 KB JSON）。观测到的未实现命令多为 CN 混淆名（如 `SavePosInMainCityCsReq`、`GetAuthkeyCsReq`、`AbyssGetDataCsReq` 等），与 zinni CN 分支覆盖范围一致。
>
> **真机交互记录（2026-12-29，Round 6）**：缓存账号自动登录成功（`Auto Login completes with retcode: 0`）；
> 点击电视进入主城后新增 `GetBattleInfoCsReq`（CN 名 `NIDMEFIFIPN`）被正确响应，未处理唯一命令数 88 → 83；
> 按住 `W` 移动触发 `SavePosInMainCityCsReq`；按 `M` 打开主城地图，`GetAreaMapDataCsReq` / `GetFloorBlockedGroupListCsReq`
> 正常响应并可切换预览“澄辉坪”地图；按 `J` 打开日程界面（客户端请求 `479` 为未实现命令，返回 DummyScRsp）；
> 全流程服务端无 ERROR/Traceback。
>
> **真机地图补充记录（Round 8）**：地图中点击“VR 拟真空间 / 破碎布亚斯特”可切换预览该区域地图；
> 客户端会突发发送大量 `9106`（`IHPJMHFDPDI`，group/config 查询）与少量 `163` 命令，均为未实现命令，按 zinni 语义返回 DummyScRsp；
> 点击地图节点会出现 BlackCurtain 转场但未触发场景切换（与 zinni 覆盖范围一致）。
