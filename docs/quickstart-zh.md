# 从单卡实验到 Cache-aware Routing

## 先在 Mac 上跑

在解压后的项目目录中运行，使用 Python 3.10 或更新版本。

```bash
python3 -m lab.routing
python3 -m lab.demo
python3 -m unittest discover -v
```

第一条看调度，第二条看压测报告，第三条检查代码。打开第二条命令打印的 report.html。数据来自本机模拟服务，无需 API Key，也不会连接你的云主机。

## 读懂结果

假设 GPU 0 有相同前缀的 KV Cache，还得排队 90 ms，命中后再用 5 ms。GPU 1 空闲，重新做 Prefill 需要 65 ms。这个例子里，发给 GPU 1 可以让用户早 30 ms 看到第一个字。模拟器里的耗时是教学假设。

- **TTFT** 表示等多久才看到第一段文字。**P95** 关注较慢的那批请求。
- **Goodput** 表示每秒有多少成功请求能在目标时间内返回首段文字。
- **Output tok/s** 统计所有并发用户的总生成速度。它升高时，单个用户仍可能等得更久。
- **Prefix Caching** 复用相同开头的计算结果。**KV-aware Routing** 决定请求发给哪个 Worker。**LMCache** 可以让 KV 数据进主机内存或共享存储。

## 回到已有 T4

若原来的 vLLM 已经运行，直接进入本项目目录，在已导出 VLLM_API_KEY 的终端运行以下命令。不要再启动一份模型。

```bash
python3 -m lab.bench --requests 8 --concurrency 1 --warmup 1 --out results/t4.json
python3 -m lab.compare results/t4.json --out results/t4.html
```

先确认成功数为 8/8。之后按 [实验设计](experiments.md) 比较并发 1、4、8，再对比 APC 开关。这里用的是聊天请求，之前 Lab 06 用固定长度随机补全，两组数字不能直接对比。只有一张 T4 时，先把这一组实验做准。多卡路由与共享缓存的验证可以留到有合适硬件时再做。
