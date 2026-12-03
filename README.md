# 青槐社区读剧台

青槐社区读剧团用这个本机服务发表排练稿、签领固定台本页、核对台词与换人过渡，并把核齐的排练册交给下一班。编排员可以在领读员持有旧页时继续改编。场记用领页号和原页位置核对，舞监从现版待核清单安排补排。

## 运行

需要 Python 3.11 和其标准库。服务监听 `127.0.0.1`，进程重开时可继续使用同一个 SQLite 文件。初始化首次登记甲、乙、丙。再次打开保留现有名册、稿件和历史。

```sh
python3 -B -m records.service --db rehearsal.sqlite3 --port 8765
```

完整正常回归和整日演示分别运行：

```sh
python3 -B check_project.py
python3 -B -m tests.test_workday --demo
```

`check_project.py` 是物化环境提供的回归入口。普通 Python 环境也可用 `python3 -B -m unittest discover -s tests -t . -v`。回归和演示使用各自的临时数据库及本机随机可用端口。`samples/workday.json` 是从空库顺序调用的请求。`samples/workday_expected.json` 保存关键结果字段的手算预期。演示额外逐项核对封册中的页与回报，以及重开后的同号复领。

## 一天的排练

1. 编排员接到带角色的当天读稿。第一幕有甲的「进门」及乙的「停步」，第二幕为空，同批导入两幕。
2. 编排员以原稿发布 R1，固定幕次、台词顺序及角色。
3. 舞监为这一轮领取 R1 第一幕。领读员保存签领页号及两句的纸面位置。空幕也可领取有版源的空页。
4. 编排员以 R1 为基版，把原两句连续移到第二幕，再复制同字两句回第一幕。成功发布 R2。
5. 场记按旧页第 1 至 2 位提交连读。回报指向 R2 第二幕的原段，同时保留旧页出处。
6. 舞监查待核，第一幕的两句副本和中间的换人过渡仍待核。场记领出现页并逐句核对。
7. 舞监尝试封册，收到仍待核的第一幕换人过渡。
8. 场记补核现页上的连读，舞监封册并取得册号。
9. 下一班在 R3 发布和服务重开后查原册、旧页和首执，取得各自签发时的原内容。

## HTTP 接口

所有 POST 接收 UTF-8 JSON 对象，正文最大 1 MiB，字段须与下表一致。字符串编号及场景名不能为空。路径中的字符串编号使用 UTF-8 百分号编码。返回值为 JSON。以下为公开入口与成功结果。

| 方法与路径 | 参数及结果 |
| --- | --- |
| `POST /import` | `script` 和有序 `scenes`。每幕是 `{scene, lines}`，每行是 `{role, text}`。返回 `{script, scenes}`，其中 `scenes` 为已登记幕号列表。 |
| `POST /publish` | `{script, base, actions}`。首版用 `base: null`、`actions: []`。改编用现行整数基版与有序动作列表。返回 `{script, revision}`。 |
| `GET /revisions/{script}/{revision}` | 读取固定发布版。对象含 `script`、`revision` 及有序 `scenes`。将末段写成 `current` 可读现行版。 |
| `GET /history/{script}` | 按正式出版顺序读 `batches`，每批含 `revision`、`base` 和 `actions`。 |
| `POST /issue` | `{round, script, revision, scene}`。返回 `{page, round, script, revision, scene, lines}`。指定历史正式版也可领；同一轮固定归属一个台本。 |
| `GET /pages/{page}` | 按号复领同一个固定排版和版源。 |
| `POST /review` | `{request_id, page, positions}`。`positions` 是原页上的一个位置或原序连续位置列表。返回 `{request_id, source, revision, applicable, current}`。`source` 含 `page`、`round`、`script`、源 `revision`、`scene` 与 `positions`。顶层 `revision` 是首次裁决时的现行版，`current` 是适用时的 `{scene, positions}`，否则为 `null`。 |
| `GET /receipts/{request_id}` | 领取该号首次裁决的完整回报。 |
| `GET /coverage/{round}` | 返回现行版与 `pending_lines`、`pending_handoffs`、`effective_requests`。台词缺项含 `scene`、`position`、`role`。过渡缺项含 `scene`、`positions`、`roles`。 |
| `POST /close` | `{round}`。待核时返回 `{status: "pending", coverage}`。核齐时写入冻结册并返回 `{status: "closed", book, revision}`。一次核齐结场请求签发一册。 |
| `GET /books/{book}` | 复领整册对象，包含 `book`、`round`、`edition`、`pages`、`reviews`。每条有效回报含原 `receipt` 和封册版的 `current`。有临场替角单时另含 `cast`。 |

### 临场替角接口

后台与现场各用独立 SQLite 库，`CAST_SIDE` 为 `office` 或 `site`。后台以 `CAST_SITE_URL` 指向现场，替角申请经 HTTP 发往现场装妥。字段与状态见 CAST.md。

| 端及方法与路径 | 参数及结果 |
| --- | --- |
| 后台 `POST /casts` | `{request_id, round, page, positions, cue_actor, original_actor, standby_actor}`。登记一单并装妥后返回 `{cast, policy, source}`。 |
| 后台 `POST /casts/{cast}/replace` | `{request_id}`。把接词人换成候补，成功返回 `{cast, actor}`。 |
| 后台 `POST /casts/{cast}/reconcile` | `{request_id, cue_id, reply_id}`。核回本单原执，成功返回 `{cast, cue, reply}`。 |
| 后台 `GET /casts/{cast}` | `{cast, policy, source, installed, replacement, cue, reply}`。 |
| 现场 `POST /site-casts/{cast}/cue` | `{request_id, actor}`，记一次实说并返回 `cue` 原执对象。 |
| 现场 `POST /site-casts/{cast}/reply` | `{request_id, actor, cue_id}`，记一次实接并返回 `reply` 原执对象。 |
| 现场 `GET /site-casts/{cast}` | `{cast, policy, source, paused, replaced, cue, reply}`。 |

### 编排动作

* `move`、`copy` 使用 `{op, scene, start, count, target, at}`。`scene` 为源幕，`target` 为目的幕。`start` 与 `at` 从 1 起，`count` 为正整数。`move` 的 `at` 以摘下原段后的目的幕为准。`copy` 先取源段，再在指定目标位置插入副本。`at` 可为目的幕当前长度加一。
* `delete` 使用 `{op, scene, start, count}`，删除该连续源段。
* `insert` 使用 `{op, scene, at, role, text}`，在指定槽位补录新句。

后续动作使用前一步完成后的幕位。空幕可保留至任一正式版。移动后原句身份随台词保留，复制和补录各有新出现。幕及幕内台词顺序来自交稿和正式出版的编辑过程，位置均为整数。

### 核对与封册

原页单句随该原出现存续。连读整段须在当前版同幕、依原序、占相邻位置，才可整项贡献证据。每句都待核，同幕相邻且角色不同的每一对另有换人过渡核对。适用连读覆盖选区内的台词和实际换人过渡，逐句回报只覆盖台词。查待核或封册会在同一版重查曾适用回报的整段资格，依本轮有效证据取并集，再扣除应核项。两种缺项均按幕次和幕内位置排列。首次不适用的回报按原结局存留。已经封下的册按冻结数据读取。

同稿号同参复用原登记，同请求号同参复领原回报。错误响应含 `error` 与 `message`。参数或源选区非法、未知角色、越界动作返回 400。未知台本、版次、幕、轮、页、回报或册返回 404。稿号或回报号异参、过期基版、重复首版或轮归属冲突返回 409。合法不适用及待核结场返回 200 并包含业务结局。发布、回报和封册使用 SQLite 事务，失败时保留此前的正式版、领页、回报和册。此服务面向同一台本的本机排练流程。
