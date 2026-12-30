# zeroline 进度清单

当前阶段：**P0/P1 完成，P2/P3 核心功能已实现，真机 CN 3.4.0 客户端已登录进主城**（58 项测试通过；52/52 CN handler + 2 个 OS 最新 handler + 2 个 QuickTeam handler + 1 个合作者档案 + 1 个动态壁纸 + 3 个角色养成 handler；完整命令流集成测试 + 真机验收通过；zinni 存档解析导出字节一致）

## 模块进度

| 模块 | zinni 对应 | 计划内容 | 状态 |
|---|---|---|---|
| 协议基础 | `Command.zig`, `rsa.zig`, `random.zig`, `protobuf.zig` | 帧/XOR/RSA/MT19937/动态 protobuf | 完成 |
| HTTP 入口 | `main.zig`, `http.zig`, `dispatch.zig`, `sdk/Account.zig` | dispatch/gateway/SDK/overlay | 完成（集成测试覆盖） |
| Gateway | `main/gateway.zig` | 握手、帧循环、分发、落盘 | 完成 |
| 会话/同步 | `session.zig` | Session/Sink/notify 链/features | 完成 |
| 玩家模型 | `Player.zig`, `Player/Storage.zig`, `Player/Temporaries.zig` | 角色/武器/驱动盘/场景/键位/存档 | 完成（JSON 持久化 + 二进制导入导出 + QuickTeam 编队预设） |
| 同步打包 | `protobuf/pack.zig`, `pack/main_city_object.zig` | Sync 通知与视野对象 | 完成（含 hall NPC/大世界群组实体通知） |
| 静态数据 | `templates.zig`, `assets.zig`, `battle.zig` | 模板表/关卡/战斗初始化 | 完成（含 battle 属性计算） |
| 工具 | `Player/Zon.zig`, `print-player.zig`, `pack-player.zig` | 存档互转、GM 页、差分工具 | schema/资产/retcode/client 提取、test_client、GM 页、print/pack（二进制↔JSON）、账号/存档导入、diff_zinni、日志落盘完成 |
| 配置 | `Configuration.zig`, `defaults/cecilia.zon` | config.json 加载与校验 | 完成 |

## 协议命令清单（来自 zinni `src/commands/`）

### player（5）

- [x] `PlayerLoginCsReq`
- [x] `GetSelfBasicInfoCsReq`
- [x] `GetServerTimestampCsReq`
- [x] `KeepAliveNotify`
- [ ] `ModAvatarCsReq`

### avatar（10）

- [x] `GetAvatarDataCsReq`
- [x] `AvatarFavoriteCsReq`
- [x] `WeaponDressCsReq`
- [x] `WeaponUnDressCsReq`
- [x] `EquipmentDressCsReq`
- [x] `EquipmentUnDressCsReq`
- [x] `EquipmentSuitDressCsReq`
- [x] `AvatarSkinDressCsReq`
- [x] `AvatarSkinUnDressCsReq`
- [x] `AvatarSetFormCsReq`

### item（4）

- [x] `GetWeaponDataCsReq`
- [x] `GetEquipDataCsReq`
- [x] `GetItemDataCsReq`
- [x] `GetWishlistDataCsReq`

### quest（8，CN 分支全集；`GetBattleInfo`/`BeginBossBattle` 不在 CN schema）

- [x] `GetQuestDataCsReq`
- [x] `GetHollowDataCsReq`
- [x] `GetArchiveDataCsReq`
- [x] `StartTrainingQuestCsReq`
- [x] `BeginHadalBattleCsReq`
- [x] `RebeginHadalBattleCsReq`
- [x] `HadalStatEndRoomCsReq`
- [x] `EndBattleCsReq`

### misc（7）

- [x] `VideoGetInfoCsReq`
- [x] `GetSystemSettingsCsReq`
- [x] `GetMiscDataCsReq`
- [x] `ModSystemSettingsCsReq`
- [x] `CameraMasterModeToggleCsReq`
- [x] `QuickTeamEditCsReq`（快速编队编辑，真机修复）
- [x] `QuickTeamModNameCsReq`（快速编队改名）

### world（7）

- [x] `EnterWorldCsReq`
- [x] `EnterSectionCompleteCsReq`
- [x] `LeaveCurSceneCsReq`
- [x] `EnterSectionCsReq`
- [x] `ModMainCityTimeCsReq`
- [x] `InteractWithUnitCsReq`
- [x] `SectionRefreshCsReq`

### map（5）

- [x] `GetAreaMapDataCsReq`
- [x] `GetNewAreaPortalListCsReq`
- [x] `GetFloorBlockedGroupListCsReq`
- [x] `GetFloorActiveGroupListCsReq`
- [x] `GetFloorGroupMemberListCsReq`

### hadal_zone（1）

- [x] `GetHadalZoneDataCsReq`

### buddy（1）

- [x] `GetBuddyDataCsReq`

### big_scene（6）

- [x] `GetBigSceneDataCsReq`
- [x] `BigSceneTeamReplaceCsReq`
- [x] `EnterFloorCsReq`
- [x] `EnterFloorDoneCsReq`
- [x] `ActiveRollbackPointCsReq`
- [x] `SceneEntityMoveCsReq`

## 证据与待确认假设

| 项 | 现状 | 置信度 |
|---|---|---|
| 目标版本 `CNPRODWin3.4.0` | 用户确认 | 确定 |
| CN schema 来自 `origin/prod-3.4.0-cn:src/protobuf/generated.zig` | 已在本地 git 对象中 | 高 |
| CN/OS schema 结构一致（5,055/5,055 签名相同，仅命名差异） | 脚本对比验证 | 确定 |
| 本地 CN 客户端版本 `CNPRODWin3.4.0`（`config.ini` nap_cn 3.4.0）+ `story.dll`/`teller.exe` | 检查客户端目录 | 确定 |
| 国服模板/关卡/文本/加密资产来自 CN 分支 | 已确认存在 | 高 |
| CN 分支 `Storage.zig` 存档版本 = 15 | 源码确认 | 高 |
| CN 分支落后 `kiddo` 20 个提交（缺 DoubleElite/BossBattle 等新逻辑） | 需以 `kiddo` 为逻辑参考 + CN schema 字段映射补齐 | 已确认 |
| `generated.zig` 与真实国服 3.4.0 客户端完全一致 | 需 P5 真机验证 | 待验证 |
| 真机验收所需配套（harp/storyteller） | 客户端已见 `story.dll`/`teller.exe` | 高 |
| 持久化采用 SQLite + players.data JSON | 已实现账号/玩家存档落盘与重连恢复 | 完成 |
| schema/模板表/关卡数据转换正确性 | 本地数据已生成并与条目数/样例断言一致 | 高 |
| 帧/握手/加密与 zinni 一致 | 对照 `zinni.exe`：query_gateway 签名一致、登录请求被接受、握手掌包被正确响应 | 高 |
| `zeroline serve` 端到端 | CLI 启动 + `tools/test_client.py` 通过 | 高 |

## P0/P1 验证记录

- `py -3.12 -m unittest discover -s tests`：37 项通过。
- `zinni.exe`（参考服务端）对照：
  - `query_gateway` 响应 sign 与 zeroline 重算明文签名逐字节一致；
  - `appLoginByPassword` 用 zeroline 的 `crypto.encrypt_for_server` 加密账号/密码，zinni 返回 retcode=0 / token；
  - `PlayerGetTokenCsReq` 用 zeroline ptypes 编码并 `initial_vector` XOR，zinni 正确返回 cmd 1290 的 `PlayerGetTokenScRsp`（uid 匹配、server_rand_key/sign 各 172B）。
- `zeroline serve` + `tools/test_client.py`：HTTP 登录 → Gateway 握手全链路通过。
- `tests/test_handlers.py`：确定性 server_rand_key 下走完 58 个 handler 的完整命令流（角色/武器/驱动盘/皮肤/形态/设置/杂项/QuickTeam 编队/动态壁纸切换/合作者档案/主城/交互/队伍/楼层/视野对象/训练场/危局战斗/结算），验证响应、通知序列与 SQLite 落盘/重连恢复；52 项测试全绿。
- 真机验收（CNPRODWin3.4.0 客户端 + `teller.exe`）：HTTP 登录 200 → query_gateway 200 → Gateway 握手 → `EnterWorldCsReq` → 客户端 `OnAllNpcLoaded` / `OnAllEntityLoadFinish` / `SceneSwitch：完成切换`（成功进入主城）；服务端无异常，玩家存档 133 KB 落盘；114 帧中 26 帧命中已实现 handler，88 帧未实现返回 DummyScRsp（与 zinni CN 分支覆盖一致）。
- `tools/import_zinni_accounts.py`：把 zinni `sdk_accounts.bin`（username/password_hash/token）导入 SQLite，保留 uid 与 token；导入账号首次密码登录自动重设本地 pbkdf2 哈希。
- 同步 zinni OS 最新分支：双精英/Boss 战模板表与 `GetBattleInfoCsReq`/`BeginBossBattleCsReq`、Hugie 核心技加成、双精英/VR Boss 交互页、hadal 区域过滤去重、默认 control guise 1681；新增 GM `/gm` 与 `/api/gm/*` 管理接口及测试。
- zinni 二进制存档兼容：`server/game/bin_storage.py` 完整解析/导出 version 15 布局（Avatar bits 位域、Weapon、Equipment 36B、MainCity/Role/Time/BigScene、键位、global_flags）；对 zinni 真实存档 `players/1.bin`（66 角色/106 武器/500 驱动盘，24,002 字节）解析后再导出**逐字节完全一致**；`print-player`/`pack-player` 支持二进制 ↔ JSON；新增 `import_zinni_players.py` 与 `diff_zinni.py`（支持 fixture 与字段忽略）。
- 真机交互验收（Round 6）：缓存账号自动登录 → 主城加载 → 键盘移动 / 地图（`GetAreaMapDataCsReq` 响应并使区域列表切换预览）/ 日程界面；`GetBattleInfoCsReq` 新增 handler 被真实客户端调用并成功；服务端零异常。
- 真机地图探索（Round 8）：切换“VR 拟真空间/破碎布亚斯特”地图预览；观测到地图 marker 相关未实现命令 `9106`/`163` 突发请求（DummyScRsp）；新增 `--log-file`/`--log-level` 日志配置与测试。
- 真机编队修复（Round 9）：`GetMiscDataCsReq` 原先未填充 `MiscData.quick_team`，导致“勋域编队”界面 6 个编队全部为空；现已默认下发 6 个 `QuickTeam`（编队 1 预置 1011/1021/1031，其余留空可编辑），并实现 `QuickTeamEditCsReq` / `QuickTeamModNameCsReq` 持久化与 `PlayerSyncScNotify.misc.quick_team` 同步；同时修复 `ptypes.make` 与字段名 `name` 冲突的问题。真机实测客户端发送 `QuickTeamEditCsReq slot=1, avatars=[1651,1661,1611]` 被正确接受并落盘，用户确认编队系统已修复。
- 真机动态壁纸修复（Round 10）：定位到壁纸解锁列表来自 `MiscData.post_girl.post_girl_item_list`（PostGirlConfigTemplateTb 共 71 条）；此前只填了 1 条 3510055（雷米埃尔），所以其它壁纸全部带锁，而 zinni 默认填 3510063（卡芙卡）因此显示不同。现下发全部 71 条 `PostGirlItem`，实现 `HCLMJNBMIAJ`（`show_post_girl_id_list` + `post_girl_random_toggle`）保存并同步 `PlayerSyncScNotify.misc.post_girl`，切换后落盘持久化。真机验证全部壁纸解锁、切换成功且选择写入存档。
- Sprint A/C 进展（Round 11）：默认存档固化 65 个角色专武与 66 个角色 6 件官方推荐驱动盘（4+2 套装/推荐主词条/推荐副词条，来源 `EquipmentAutoTemplateTb`）；新增物品/材料库存，`GetItemData` 下发 534 种养成材料；真机验证角色升级（cmd 568 `PKPOKHFEBCC`）、职级晋升（cmd 7299 `MCDIFEHBNJF`）、技能升级（cmd 9971 `FDKBNMCLCAP`）；`GetSelfBasicInfo` 等级提升到 60 并验证绳网等级门槛；`GetArchiveData` 恢复角色档案数据，`GetQuestData` 增加主线任务集合（数据层）。待继续：绳网日程主线列表字段/新手引导状态真机验证。
