# Codit-Bench — 大语言模型能否在代码审计中发现缺陷？

[English](README.md)

[论文](https://arxiv.org/abs/2612.01110) · [Codit-Bench 官网](https://fm-agent.ai/codit_bench) · [Hugging Face 数据集](https://huggingface.co/datasets/FM-Agent/Codit-Bench)

Codit-Bench 是一个包含 **516 项任务**的代码审计基准，用于评估大语言模型能否通过静态代码审计发现未知缺陷。

## 任务与评估

![论文图 1 中的任务示例，展示代码快照、限定范围的调用图、行为规范、缺陷真值与评估流程](assets/task-example.png)

每项任务提供一个包含缺陷的代码快照、一张限定范围的函数级调用图，以及描述预期行为和相关领域知识的行为规范。每项任务对应一个缺陷，其真值仅用于评分。

本仓库使用 mini-swe-agent 运行评估，并将模型预测打包以供评分。所有模型使用相同的提示词、工具和输出格式，每项任务最多 50 步。模型需阅读调用图中的函数，也可以查阅周边代码以了解上下文。仅允许查看文件和搜索代码，禁止执行代码或测试、修改源码、访问网络或 Git 历史，以及查阅目标 issue 或修复内容。

### 模型输出

模型可以报告零个或多个缺陷。对每个预测，模型需指出所给调用图中直接导致缺陷的函数，并说明触发条件、出错的操作和根本原因。

### 评分

对于每项任务，只要至少一条预测同时满足以下两项条件，即视为通过。

- **函数匹配。** 预测的函数集合必须与真值中直接导致缺陷的函数集合完全一致。
- **语义匹配。** 对触发条件、出错操作和根本原因的解释必须与真值语义一致。

## 运行基准

在 Linux 或 macOS 上运行，需要安装 **Python 3.11+、uv、Git、bash、tar 和 ripgrep (`rg`)**。

### 1. 安装

```bash
git clone --recurse-submodules https://github.com/fmagent-project/Codit-Bench.git
cd Codit-Bench
uv sync --locked
```

### 2. 下载数据集

```bash
uv run python download_dataset.py cases
```

此命令将 `FM-Agent/Codit-Bench` 的 516 项任务下载到 `cases/`。如果本地输入与数据集冲突，或本地存在数据集中没有的任务，下载命令会报错。

### 3. 配置模型

在 `bugfind.yaml` 中设置 `model.model_name`，并在 `model.model_kwargs` 中配置模型服务提供商、API 基础地址和 API 密钥。为便于比较评估结果，请使用默认提示词和 50 步预算。

### 4. 运行评估

```bash
uv run python evaluation.py cases --workers 4 --output-dir run1
```

此命令最多并行运行 4 项任务，并将每项任务的报告、日志和运行轨迹保存到 `cases/<owner_repo>/<issue>/run1/`。已生成报告的任务会自动跳过，评估中断后可用同一命令继续运行。

也可以先运行单项任务。

```bash
uv run python evaluation.py cases/django_django/31500 --output-dir run1
```

使用 `--workers 1` 顺序运行全部任务，使用 `--model MODEL` 覆盖模型名称，使用 `--force` 重新运行已完成的任务。请为不同模型或重复运行指定不同的 `--output-dir`。运行 `evaluation.py --help` 可查看全部选项。

## 提交预测

将一次评估的预测打包成一个提交文件。

```bash
uv run python pack_results.py cases --output-dir run1 --output result.jsonl
```

提交 `result.jsonl` 进行评分。每一行包含 `repo`、`bug_issue` 和 `result`。脚本会输出打包的报告数量。完整运行应包含 516 份报告，包括模型未发现缺陷的任务。

## 引用

```bibtex
@misc{feng2026coditbenchlargelanguage,
      title={Codit-Bench - Can Large Language Models Find Bugs in Code Auditing?},
      author={Yuesong Feng and Zheng Zhang and Haoran Ding and Zhaoguo Wang},
      year={2026},
      eprint={2612.01110},
      archivePrefix={arXiv},
      primaryClass={cs.SE},
      url={https://arxiv.org/abs/2612.01110},
}
```
