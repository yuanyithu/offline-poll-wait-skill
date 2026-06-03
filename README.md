# Offline Poll Wait

<details open>
<summary><strong>中文</strong></summary>

这是一个 Codex skill，用来在长时间实验、训练、服务器部署或远程任务运行时，让 Codex 安全、低成本地等待。

它解决的问题是：长任务还没结束时，反复唤醒 `/goal` 会浪费 token，也可能因为查看半成品输出而触发错误的后续处理。

它的原理是：启动一个前台阻塞工具调用，运行一个小型、本地、只读的轮询 checker；checker 会睡眠、轮询、写入 JSONL 日志，并且只在可信停止条件成立或计划超时时退出。

最关键的规则是：在开始阻塞等待前，必须先设计并检查好离线 checker。错误的 checker 可能让流程卡住、过早停止，或者触发昂贵而不正确的后续处理。

</details>

<details>
<summary><strong>English</strong></summary>

This is a Codex skill for making Codex wait safely and cheaply while a long experiment, training job, server deployment, or remote command runs.

It solves this problem: repeated `/goal` activations during a long task waste tokens and may inspect half-finished outputs, causing incorrect downstream work.

It works by starting a foreground blocking tool call that runs a small local read-only polling checker. The checker sleeps, polls, writes JSONL logs, and exits only on a trusted stop condition or a planned timeout.

The core rule is: do not start a blocking wait until the offline checker has been designed and sanity-checked. A wrong checker can stall the workflow, stop too early, or trigger expensive and incorrect downstream processing.

</details>
