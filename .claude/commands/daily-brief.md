生成今天的市场简报。全程不调用 Claude API，由你在这个会话里完成分析和写作。

**跑命令时**

无人值守时只有 `.claude/settings.json` 里列出的命令能跑，其余的直接被拒，换个写法重试只会浪费时间：

- 命令里不要用 `$?`、`${PIPESTATUS[0]}` 这类变量，也不要用 heredoc（`<<`）喂给 `python3`。看退出码就直接跑命令，看它最后几行输出。
- 不要用 `sleep` 等子代理。开了核对员以后，它做完会自动通知你。
- 只往 `content/` 里写文件，不要写 `/tmp` 或别的地方。改内容文件用编辑工具，不用脚本。

**第 1 步：抓数据**

```bash
python3 -m pipeline.fetch
```

看最后几行输出：

- 退出码不是 0（核心行情拿不到）：过 10 分钟再试一次。还不行就停下，报告拿不到的是什么。不要出简报。
- `STATUS=already_written`：这个交易日的简报已经写过（周末、节假日或重复运行）。停下，说明原因。
- `STATUS=new`：记下 `SESSION=` 后面的日期，下面记作 `<交易日>`，继续。

**第 2 步：读材料和规则**

完整读 `WRITING.md` 和 `data/<交易日>/materials.md`。材料较长，分页读全。

**第 3 步：分析**

按 `WRITING.md` 的“先分析，再动笔”做：看价格异动、挑事、联网查细节和出处、拿价格对新闻、分清证实程度、给到期的旧判断下结论。

**第 4 步：写内容文件**

写 `content/<交易日>.json`，以最近一期的内容文件为样板。

**第 5 步：检查并生成**

```bash
python3 -m pipeline.build --check <交易日>
```

按报错修改，直到通过。然后生成整个网站：

```bash
python3 -m pipeline.build
```

内容文件里的 `verification` 这时先照格式填一个临时的数（比如 `"independent": false, "checked": 1, "fixed": 0`），让检查能通过，第 6 步再改成真实的。

**第 6 步：独立核对**

写的人查不出自己的错。这一步要交给一个不知道你怎么写的核对员。

1. 用 Agent 工具另开一个子代理（不要用 fork，它不能带着你的上下文）。给它的任务只有这些：读 `VERIFY.md`，按它核对 `content/<交易日>.json`，行情以 `data/<交易日>/market.json` 和 `materials.md` 为准，不许改文件，按 `VERIFY.md` 的格式交回列表。不要告诉它你是怎么选事、怎么查的。
2. 它交回的每一条 `[必须改]`：先自己打开它给的出处确认，属实就改。`[建议改]` 能改的都改。`[没法确认]` 的：不重要的从正文删掉，要留的写进 `verification.unconfirmed`。
3. 把 `verification` 改成真实的数：`independent` 为 `true`，`checked` 和 `fixed` 用核对员报的数和你实际改的数。
4. 如果这个会话里没有 Agent 工具：自己按 `VERIFY.md` 从头逐条核对一遍，`independent` 写 `false`。
5. 改完再跑一次 `python3 -m pipeline.build --check <交易日>` 和 `python3 -m pipeline.build`。

**第 7 步：发布**

你不提交、不推送。到这一步停下，报告今天写了哪几件事（或者是平静的一天）、留了哪些判断、核对改了几处、有哪些没能确认、有哪些数据没拿到。

- 在 VM 上无人值守时，这个命令由 `pipeline/run_daily.py` 启动。你停下以后，脚本自己把关：内容文件通过 `build --check`，并且 `verification.independent` 是 `true`，才提交推送 `content/<交易日>.json`、`data/<交易日>/market.json` 和 `docs/`。过不了就不发，当晚 GitHub 上的漏发检查会开 issue 提醒。所以第 6 步一定要把 `verification` 改成真实的数，临时值发不出去。
- 在本机手动跑时，要不要发布由用户决定，先问。
