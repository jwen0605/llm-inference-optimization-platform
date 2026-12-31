# 一份文件，两个人提问，应该交给哪张 GPU？

两名员工把同一份物流政策放在问题前面。第一个人问退货，第二个人问运费。GPU 0 处理过这份政策，可以复用开头相同部分的计算结果。GPU 1 没处理过，但现在空闲。

假设 GPU 0 要排队 90 ms，复用缓存再花 5 ms。GPU 1 从头处理只花 65 ms。选 GPU 1，用户就能早 30 ms 看到回答。这就是 **KV-aware Routing** 要考虑的取舍。这里的时间是教学假设。

![AWS 参考架构](architecture.png)

从上往下看，Gateway 接收问题，Dynamo 选 Worker，vLLM 在 GPU 上生成回答。LMCache 可以把计算结果保存在主机内存中。需要跨机器复用时，可以再接共享缓存。上图是设计方案，仓库里的实验可以分别体验。

## 你能从单卡实测中学到什么？

- **KV Cache** 能省多少重复计算？在腾讯云单张 T4 上，输入 1,024 个 token、生成 100 个 token 时，开启单次回答内部的缓存后，中位耗时从 33.31 秒降到 3.85 秒。
- **Concurrency** 越高越好吗？另一次 vLLM 测试中，并发从 1 提到 8，总吞吐量从 38.68 提到 233.84 tokens/s，但 P95 首字等待时间从 181 ms 升到 1,121 ms。
- **什么时候加 GPU？** 假设目标是 95% 的请求在 1 秒内开始回答，下一步先测并发 2 和 4。找到满足目标的吞吐量，再判断是否扩容。

[查看两组实验的条件与局限](t4.md)。多机共享缓存带来的收益仍需单独测试。

## 双卡路由模拟

模拟器给两台 Worker 分配 200 个突发请求。只看缓存命中时，200 个请求全去了同一台。把排队时间也算进去后，两台分别收到 102 和 98 个。关键是看用户等了多久。

## 三条命令各自干什么？

命令里的 `python3` 表示启动 Python，`-m` 表示运行指定模块。三条命令相互独立，在项目根目录使用 Python 3.10 或更高版本即可。

| 命令 | 用途 | 看哪里 |
|---|---|---|
| `python3 -m lab.routing` | 模拟两台 Worker 分配请求 | 看 burst 三行。hits 是命中次数，P95 wait 是排队时间的第 95 百分位 |
| `python3 -m lab.demo` | 模拟多人同时提问，生成网页报告 | 打开终端打印的 report.html，先看成功数，再看等第一段文字要多久 |
| `python3 -m unittest discover -v` | 自动找到并逐项检查代码 | 最后出现 OK 表示测试通过。只想看项目可以跳过 |

## 回到已有 T4

若原来的 vLLM 已经运行，直接进入本项目目录，在已导出 VLLM_API_KEY 的终端运行以下命令。不要再启动一份模型。

```bash
python3 -m lab.bench --requests 8 --concurrency 1 --warmup 1 --out results/t4.json
python3 -m lab.compare results/t4.json --out results/t4.html
```

先确认成功数为 8/8。之后按 [实验设计](experiments.md) 比较并发 1、4、8，再对比 APC 开关。这里用的是聊天请求，之前 Lab 06 用固定长度随机补全，两组数字不能直接对比。只有一张 T4 时，先把这一组实验做准。多卡路由与共享缓存的验证可以留到有合适硬件时再做。

## 云平台怎么选？

架构图最下面是 Distributed KV Cache，负责让不同主机共享模型计算结果。AWS 是图里的示例。各方案的[官方资料](../README.md#distributed-kv-cache-options)列在英文首页。

| 平台 | 方案 | 哪部分需要自己维护 |
|---|---|---|
| AWS | LMCache + ElastiCache for Valkey | 自己运行 LMCache，AWS 托管专用缓存集群 |
| Tencent Cloud | vLLM + FlexKV | 在 GPU 主机上部署腾讯云团队开源的 FlexKV，配置跨节点共享 |
| Google Cloud | LMCache + Bigtable 或 Managed Lustre | Google 托管存储，自己配置缓存读写 |
| Alibaba Cloud | PAI FlashKV | 在支持该服务的 PAI 环境中接入推理实例 |
| Azure、其他云或自建机房 | LMCache + Mooncake Store | 自己维护分布式缓存、容量和网络 |

单卡 T4 先用 vLLM Prefix Caching。多台主机反复读取相同长前缀时，再比较跨主机读取和重新计算的耗时。这里仅 AWS 提供了可选接入示例，其余是架构选项，尚未部署验证。
