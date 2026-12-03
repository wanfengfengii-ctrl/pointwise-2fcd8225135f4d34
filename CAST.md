# 临场替角

## 办理范围

舞监为未封册轮选一张本轮已领的正式页和相邻异角色两句。前句是引句，后句是接词。演员编号与台本角色分开，三位演员的编号须非空且互异。每轮只登记一单。登记后该轮按领页版本查待核和封册。正常改编发布继续，新版不改变该轮的指定两句。装妥表示现场已确认能凭此单办理。后台停机后，现场仍可用已装单办理。

全服务公布一种口径，单据中的 `policy` 填 `race` 或 `pause`。采用 `race` 时，替角尚未在现场生效，原演员仍可首接。采用 `pause` 时，现场确认暂停前原演员仍可首接，现场确认暂停后至换角完成前，两人的接词请求均返回 202。暂停前已实接的原执仍然有效，替角返回 409。引句实说后、首次实接前，合格的替角请求在两端可用时可办成。办成后候补接原引句，原演员不能再首次实接。

## HTTP 办理

沿用 README.md 的 JSON、编号及路径规则。`cast` 是替角单字符串编号。`source` 含 `round`、`page`、`script`、`revision`、`scene` 和原页 `positions`。`cue` 和 `reply` 原执均含 `request_id`、`cast`、`source` 和实际 `actor`。`reply` 另含所接实说原执的 `cue_id`。此处 `cue_id` 和 `reply_id` 分别是对应动作的 `request_id`。现场记录及后台核回都以本单实际发生的记录为准。

| 端及方法 | 路径、输入与成功结果 |
| --- | --- |
| 后台 POST | `/casts` 接收 `{request_id, round, page, positions, cue_actor, original_actor, standby_actor}`。`positions` 为两个相邻的原页位置。现场装妥后返回 `{cast, policy, source}`。 |
| 后台 POST | `/casts/{cast}/replace` 接收 `{request_id}`，申请将本单接词人换为已登记候补。确认成功返回 `{cast, actor}`。 |
| 后台 POST | `/casts/{cast}/reconcile` 接收 `{request_id, cue_id, reply_id}`，向现场核认本单原执。核齐返回 `{cast, cue, reply}`。已知异单原执或互不配对的原执返回 409。 |
| 后台 GET | `/casts/{cast}` 返回 `{cast, policy, source, installed, replacement, cue, reply}`。`replacement` 是 `none`、`pending`、`replaced` 或 `refused`，表示后台已知结局。`cue`、`reply` 未知时为 `null`。 |
| 现场 POST | `/site-casts/{cast}/cue` 接收 `{request_id, actor}`，由引句人记一次实说并返回 `cue` 原执对象。 |
| 现场 POST | `/site-casts/{cast}/reply` 接收 `{request_id, actor, cue_id}`，由当时有资格的人记一次实接并返回 `reply` 原执对象。 |
| 现场 GET | `/site-casts/{cast}` 返回 `{cast, policy, source, paused, replaced, cue, reply}`。`paused` 表示现场当前是否暂缓接词。`replaced` 表示现场是否已实际换角。尚未实说或实接时对应原执为 `null`。 |

新增 POST 办成返回 200。尚不能确认的办理返回 202，含 `{cast, status: "pending"}`。可以同号同参继续办理；未确认的结果不能当作成功或拒绝。已办成的请求在该端同号同参复领原结果，改参或在同端改办其他动作返回 409。已知串件、已实接后的替角、未取得资格的首次接词及另号重复实说或实接返回 409。未知引用返回 404，无效字段返回 400。两端的 GET 只读本端所知，不替申请人继续办理。

## 待核和排练册

`GET /coverage/{round}` 与 `POST /close` 保持原入口和状态格式。在登记轮，核项来自固定领页版的完整台本。新提交的普通回报按该版裁决，已有普通首执原样保留，曾适用的普通证据按固定版复查。普通回报可核两句，也可核同页其余过渡。指定过渡只认本单成对的现场实据。正确两执核回前，即使普通连读已核齐两句，指定过渡仍在 `pending_handoffs` 中。正确两执核回后，两句及指定过渡均可核销。

`POST /close` 仍以 HTTP 200 报告待核或签成。待核时无册号。签成的册沿 `/books/{book}` 领取，扩充的 `cast` 对象包含 `{cast, policy, source, cue, reply}`。`edition` 为固定版。正常轮、普通版页首执、已签旧册的原格式照常。

## 请求演练

用 `samples/cast.json` 导稿并发布 R1，为轮 `evening` 领 I 幕，按文件列出的演员和位置登记。各情形可用同一领页输入在独立库重跑。

- 甲实说，现场记成乙的实接后丢弃响应。随后申请替角，应得到 409。核回后册中实际接词人是乙，实接原执指向甲的原实说号。
- 甲实说后乙尚未接，替角成功后停后台。乙首次申请接词返回 409，丙凭甲原实说号实接。现场重开后丙同号同参拿到原执，改演员返回 409。后台恢复后核回两执，册只认这次实际接词。
- 在甲已实说时留置替角办理的 HTTP 请求。现场尚未暂停或换人时，乙仍可首接。若公布 `pause`，可在现场已确认暂停、最终换角尚未到场时检查，乙和丙的接词请求均待核。后台尚无现场结局时只能报待核。
- 普通连读先到，或另一轮以同文做了真实接词而将原执交错，指定过渡都应保持欠据。可在核回前发布删除 R1 第二句的 R2。核齐本单原执后，原入口仍签 R1，重开后按册号读回相同的版源、演员和原执。

## 本地运行

可从 `cast_lab` 使用 `Process(database, side, site_url='')` 启动独立 SQLite 文件上的进程。后台的 `CAST_SIDE` 为 `office`，现场为 `site`。后台用 `CAST_SITE_URL` 指定现场 HTTP 地址。运行清单的默认入口可在独立库上启动后台。`Relay(upstream)` 可作为现场地址使用，`arm('hold')` 留置下一请求直到 `gate.release`，`arm('drop')` 在收到完整上游响应后断开下游连接。直连现场地址可检查实际结果。`python3 -B cast_lab.py check` 使用现有导稿和出版接口检查夹具。原正常回归与整日演示入口沿用 README.md。
