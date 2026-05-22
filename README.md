# Local RAG Starter

一个零第三方依赖的本地 RAG 项目：启动后在浏览器上传文档，系统会分块、建立 SQLite 索引，并基于检索片段回答问题。若本机运行了 Ollama，则会调用本地模型生成答案；否则返回带引用的检索式答案。

## 功能

- 本地网页上传 `.txt`、`.md`、`.csv`、`.json`、`.log` 文件
- SQLite 持久化文档块和词频索引
- BM25 风格关键词检索
- 可选 Ollama 本地大模型回答
- 无外部 Python 依赖，适合先跑通再扩展

## 快速开始

先确认已安装 Python 3.11+：

```powershell
python --version
```

如果提示找不到 `python`，请先安装 Python，并在安装时勾选 `Add python.exe to PATH`。

```powershell
python app.py
```

打开：

```text
http://127.0.0.1:8000
```

如果你的系统 PATH 里没有 Python，可以安装 Python 3.11+ 后再运行。

## 可选：启用本地大模型

安装并启动 Ollama：

```powershell
ollama pull llama3.1
ollama serve
```

然后启动本项目时指定模型：

```powershell
$env:OLLAMA_MODEL="llama3.1"
python app.py
```

没有 Ollama 时，系统仍会返回引用片段和简短结论。

## 测试

```powershell
python tests/smoke_test.py
```

看到类似下面的输出说明接口链路正常：

```text
OK: uploaded 1 chunk(s), got 1 source(s).
```

## 目录结构

```text
.
├── app.py              # 本地 HTTP 服务和 API
├── rag_engine.py       # 文档处理、索引、检索和回答逻辑
├── static/
│   ├── index.html      # 网页界面
│   ├── styles.css
│   └── app.js
├── tests/
│   └── smoke_test.py   # 端到端健康检查
├── data/               # 运行后自动生成，本地索引和上传文件
├── requirements.txt    # 当前无需第三方依赖
└── README.md
```

## 上传到 GitHub

先安装 Git，并确认命令可用：

```powershell
git --version
```

然后执行：

```powershell
git init
git add .
git commit -m "Initial local RAG project"
git branch -M main
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

`data/` 默认被 `.gitignore` 忽略，避免把本地上传资料和索引提交到仓库。
