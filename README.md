# 灵聊自动应答中台（LingChat Auto Agent） (MiniMax + OCR + RAG)

一个基于 Python 的自动化聊天代理项目：
- 通过屏幕自动化 + OCR 读取聊天窗口内容
- 使用概率策略决定是否回复
- 使用 RAG（本地向量检索）增强回复上下文
- 通过 MiniMax API 生成回复并自动发送

## 1. 项目目标与边界

### 1.1 目标
- 模拟真实聊天中的“看消息 -> 决策 -> 回复 -> 发送”流程
- 在不接入聊天软件官方 API 的前提下，支持通用桌面聊天窗口
- 通过配置可调，实现不同对话风格与响应策略

### 1.2 非目标
- 不保证 100% 消息识别正确（OCR 天然存在噪声）
- 不保证对所有 UI/主题/缩放下都零误差
- 不包含反检测、绕平台限制等高风险功能

## 2. 核心能力

- 通用 UI 标定：`F1/F2/F3/F4` 记录输入框、发送按钮、消息区域
- OCR 识别：对聊天区域做文本提取并分组
- 消息增量检测：当前可见消息列表与上次列表做差分
- 回显过滤：过滤“自己刚发送的消息”避免自循环
- 概率决策：按未回复消息数 N 的概率表判断是否回复
- 多条发送：先生成 1 条，再按分布随机拆分为 1~5 条发送
- RAG 检索：PDF/Markdown 入库后按语义检索 top-k 片段
- 长期记忆：按用户名加载/保存对话摘要
- 紧急停止：`F12`
- 日志追踪：关键流程均有结构化日志

## 3. 系统架构

### 3.1 模块划分
- `main.py`：程序入口、信号处理
- `src/agent.py`：主循环、状态机、流程编排
- `src/calibration.py`：热键标定
- `src/screenshot.py`：截图 + 变化检测
- `src/ocr_parser.py`：OCR 与文本分组
- `src/decision.py`：概率决策引擎
- `src/llm.py`：MiniMax 调用、JSON 解析与降级
- `src/rag.py`：本地 embedding + Chroma 检索
- `src/automation.py`：点击/粘贴/发送自动化
- `src/profile_store.py`：用户摘要存取与清洗
- `src/logger.py`：日志与条目上限控制
- `src/message_utils.py`：差分/文本规范化/拆分等工具

### 3.2 运行时流程
1. 读取配置与用户目标名
2. 加载历史摘要（若存在）
3. 初始化 RAG（本地模型 + 本地向量库）
4. 标定坐标
5. 循环：截图 -> OCR -> 差分 -> 决策 -> RAG -> LLM -> 发送
6. 停止时总结会话并落盘

## 4. 技术选型与理由

- **OCR**: `rapidocr-onnxruntime`
  - 本地推理，延迟低，避免每轮走多模态 API
- **向量检索**: `ChromaDB`
  - 本地持久化，轻量易用，便于演示
- **Embedding**: `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
  - 多语言支持、体积适中
- **自动化**: `pyautogui + pyperclip`
  - 简单稳定，适合桌面点击输入
- **LLM**: `MiniMax` API
  - 用于回复生成、回显纠错判定、会话总结

## 5. 隐私与离线策略

- MiniMax 之外，其它核心能力可本地完成（OCR/RAG/向量库）
- RAG embedding 模型支持本地目录加载
- 默认可配置为仅本地模型，不重复访问 HuggingFace
- 提供隐私清理脚本：`reset_for_github.py`

## 6. 安装与启动

### 6.1 环境
- Python 3.10+
- Windows（当前主要验证环境）

### 6.2 安装
```bash
pip install -r requirements.txt
```

### 6.3 配置
编辑 [config.yaml](/E:/work/chat/config.yaml)：
- `minimax.api_key`：必填
- `runtime.is_test`：`true` 时仅日志，不实际发送
- `rag.allow_online_download`：首次下载模型时临时设为 `true`

### 6.4 启动
```bash
python main.py
```

启动后按提示完成：
1. 输入目标用户名
2. 回答“最后一条是否自己发送 (y/n)”
3. `F1/F2/F3/F4` 标定
4. 进入监控循环

## 7. 关键配置说明

### 7.1 回复概率（可调）
- `decision.reply_probability_by_unanswered`
  - N=1: 75%
  - N=2: 80%
  - N=3: 85%
  - N=4: 90%
  - N=5: 100%

### 7.2 拆分概率（可调）
- `decision.reply_count_distribution`
  - 1 条: 60%
  - 2 条: 25%
  - 3 条: 10%
  - 4 条: 4%
  - 5 条: 1%

### 7.3 OCR 回显纠错
- `ocr.llm_echo_check_enabled`
- `ocr.llm_echo_check_max_recent`
- `ocr.llm_echo_check_min_len`

用于判定 OCR 文本是否属于“自己刚发内容的 OCR 变体”。

## 8. 常见问题（Troubleshooting）

### 8.1 为什么会“自说自话”？
常见原因：
- OCR 错字/断句导致回显匹配失败
- 消息窗口滚动导致差分漂移
- LLM 回显判定未返回可解析 JSON

建议：
- 缩小聊天区域，仅覆盖气泡区
- 调高 `poll_interval_seconds`
- 开启并观察 `ocr.debug_output`
- 使用 `is_test=true` 先验证策略再实发

### 8.2 为什么没发送？
- `runtime.is_test=true`
- LLM 本轮生成失败
- 概率策略本轮未命中

### 8.3 为什么会访问 HuggingFace？
- 首次缺本地 embedding 模型时需要下载
- 下载后可配置为本地加载


## 9. 安全清理（上传 GitHub 前）

运行：
```bash
python reset_for_github.py
```

脚本会：
- 重置 `config.yaml` 敏感项
- 删除 `runtime/` 与 `__pycache__/`
- 扫描替换常见密钥模式

建议清理后执行：
```bash
git diff
```
确认无敏感信息再 push。

## 10. 免责声明

本项目仅用于学习与工程实践演示。请遵守目标平台协议、当地法律法规与隐私规范，不要在未授权场景中使用。
