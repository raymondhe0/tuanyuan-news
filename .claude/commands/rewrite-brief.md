把已经发布的一期按新版式重写。交易日和今天的日期：$ARGUMENTS

你站在那个交易日的晚上写，不知道之后发生了什么。全程不调用 Claude API，不提交，不推送。命令里不要用 `$?` 这类变量，也不要用 heredoc；只往 `content/` 里写文件。

1. 完整读 `WRITING.md`、`data/<交易日>/materials.md`、`data/<交易日>/original.json`（原稿），再读更早最近三期的 `content/*.json`。不要读更晚的各期。
2. 从原稿的事和来源出发，重新想：那天最说不通的矛盾是什么？读者会多一个什么本领？用哪句口号记住它？可以换主角，不要只把原稿搬进新格子。
3. 联网查细节，每个来源都打开读。**只用那天晚上之前已经公开的消息。** 后来才发布的文章、后来的价格、后来的结局，都不能用，也不能暗示。实时更新的网页，只用当天的部分。
4. 写 `content/<交易日>.json`，覆盖原稿：
   - 原样照抄，一个字都不改：`date`、整个 `judgments`、`lesson.id`、原有的每条 `corrections`。
   - 加一个字段：`"rewritten": "<今天的日期>"`。
   - 课还是那一课，按新写法重讲，加 `fair` 和 `question`。
   - 删掉 `watch`，有价值的放进 `arcs`。
   - `puzzle.quiz` 的例子必须发生在那天之前。`puzzle.test` 和 `arcs[].next` 写那天之后要看什么，不写结果。
   - 口号和题目不要和之前各期重复。
   - `verification` 写 `{"independent": false, "checked": 1, "fixed": 0}`。
5. 发现原稿有事实错误：正文写对，并在 `corrections` 末尾加一条，日期写今天，说明原来怎么写、错在哪、现在怎么写。只是换个讲法，不算更正。
6. 跑 `python3 -m pipeline.build --check <交易日>`，改到通过为止。

最后报告：主角是什么，原稿有没有事实错误。
