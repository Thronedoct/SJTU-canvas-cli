# SJTU Canvas CLI

通用的 Canvas 数据获取与文件操作工具，面向终端用户、脚本和 Agent。

核心能力是获取课程、作业、测验、单元、页面、文件，以及 SJTU 课堂视频的文字稿和投影 OCR。命令返回结构化数据，后续可用于检索、提醒、备份、学习笔记或其他应用。业务流程通过这些操作组合，工具不会默认把抓取结果加工成某种文档。

## 快速使用

首次使用先克隆项目并安装依赖（需要 Python 3.11+ 和 uv）：

```powershell
git clone https://github.com/Thronedoct/SJTU-canvas-cli.git
cd SJTU-canvas-cli
uv sync --extra browser
```

然后在项目目录的 PowerShell 中运行：

```powershell
# 首次认证（二选一）
.\canvas.cmd login
.\canvas.cmd login --browser

# 查询不需要绑定本地目录，直接使用任意可访问课程的 ID
.\canvas.cmd courses
$courseId = Read-Host '从课程列表选择课程 ID'
.\canvas.cmd assignments list $courseId
$assignmentId = Read-Host '从作业列表选择作业 ID'
.\canvas.cmd assignments get $courseId $assignmentId

# 抓取作业 + 附件元数据，保存为 JSON
.\canvas.cmd --json assignments fetch $courseId $assignmentId --output homework.json

# 显式请求题目或自己的提交记录
.\canvas.cmd --json assignments fetch $courseId $assignmentId --questions --submission

# 下载选定的文件
.\canvas.cmd files list $courseId
$fileId = Read-Host '从文件列表选择文件 ID'
$outputPath = Read-Host '文件保存路径（含文件名）'
.\canvas.cmd files download $fileId --output $outputPath
```

## 命令模型

| 资源 | 命令 | 返回内容 |
| --- | --- | --- |
| 课程 | `courses [COURSE]` | 活跃课程列表，或单个课程详情 |
| 作业 | `assignments list COURSE` | 作业列表，支持 `--search` |
| 作业 | `assignments get COURSE ID` | 原始作业对象：HTML 说明、时间、分值、提交类型、评分规则等 |
| 作业 | `assignments fetch COURSE ID` | 作业与附件元数据；可加 `--questions` / `--submission` |
| 作业附件 | `assignments attachments COURSE ID` | 说明中引用的 Canvas 文件元数据 |
| 我的提交 | `assignments submission COURSE ID` | 当前账号的提交状态、成绩等服务端返回信息 |
| 测验 | `quizzes list/get COURSE [ID]` | 列表或详情 |
| 题目 | `quizzes questions COURSE ID` | 已完成测验的题目、选项及可见的标答、个人选择和正误 |
| 文件 | `files list COURSE` / `files get ID` | 文件列表或元数据 |
| 文件下载 | `files download ID --output PATH` | 下载单个文件并校验 |
| 单元 | `modules list/get COURSE [ID]` | 单元列表或详情 |
| 单元内容 | `modules items COURSE ID` | 单元中的文件、页面、作业等条目 |
| 页面 | `pages list COURSE` / `pages get COURSE SLUG` | 页面列表或 HTML 正文 |

资源查询命令支持 `--output PATH` 另存 JSON。`files download --output` 指文件保存路径。列表默认遍历全部分页，`--search` 按名称做本地筛选。

## 课堂视频与语音文字稿（0.3）

复用现有登录，自动发现课程的课堂视频入口。下面沿用快速使用中的 `$courseId`，日期是可替换的示例。

```powershell
.\canvas.cmd videos list $courseId
$recordingId = Read-Host '从视频列表选择录像 ID'
.\canvas.cmd videos list $courseId --since 2025-01-01 --until 2025-03-01

# 单节：原始数据、句子、段落与毫秒时间戳
.\canvas.cmd --json videos transcript $courseId $recordingId --output transcript.json
.\canvas.cmd videos transcript $courseId $recordingId --format txt --output lecture.txt

# 批量导出；日期边界包含当天，latest 取筛选后最近 N 节
.\canvas.cmd videos subtitles $courseId --until 2025-03-01 --output .\subtitles --formats json,txt,srt,vtt

# 查找关键词，返回所在节次、时间点和原文
.\canvas.cmd --json videos search $courseId '关键词' --until 2025-03-01

# 已有投影截图的时间点、链接与 OCR 原始数据
.\canvas.cmd --json videos slides $courseId $recordingId --output slides.json
```

语音文字稿来自平台已有的自动识别结果，可能存在错字。没有已发布文字稿时明确返回 `unavailable` 和退出码 `3`；不会自行启动新的语音转写。视频适配器目前支持 SJTU 新版课堂视频；普通 Canvas 资源命令仍独立可用。批量导出会跳过相同内容，覆盖不同内容须显式传 `--overwrite`。

[视频命令、数据格式与局限](docs/VIDEO.md)

## 数据契约

```powershell
.\canvas.cmd --json assignments get $courseId $assignmentId
```

stdout 输出 `{"ok":true,"data":...}`。`list/get` 的 `data` 保留 Canvas 原始字段和 HTML，保持 `id`、`description`、`due_at` 等 API 命名，不为某个应用裁剪字段。`--output` 文件仅保存 `data`，可直接由 Python / PowerShell / jq 读取。进度与人类提示写入 stderr。

`fetch` 返回 `{assignment, attachments, questions, submission, partial, warnings}`。未请求的可选项为 `null`。题目 API 成功时保留原始字段。若只能从结果页取得题目，题目集标为 `source=result_html`。

### 已评分测验

用 `login --browser` 登录后，`quizzes questions`、`assignments fetch --questions` 和 `sync --questions` 会自动读取当前账号可见的经典测验结果页。支持单选、判断和多选题。只使用 GET 请求，不会开始或提交测验。仅使用 API Token 时仍可读取有权限的题目，但无法补充网页判分信息。

有可见反馈时，每道题增加 `result`。其中 `source` 为 `result_html`，`correct_indices` 和 `selected_indices` 分别列出标答和个人选择在该题 `answers` 中的下标，从 0 开始。`is_correct` 记录 Canvas 的正误判定。无法确认的字段为 `null`。同一道题的网页和 API 选项可能乱序，程序按题目和选项 ID 匹配，匹配失败时保留原题并省略 `result`。

`answer_key_count` 表示取得标答的题数。`partial` 仍按题目等原有资源的完整性计算，教师隐藏标答不会导致题目下载失败。导出前请注意，快照和复习文档可能包含个人作答记录。

退出码：`0` 完成；`2` 参数、认证或网络等错误；`3` 已取得部分结果但有缺失；`130` 用户中断。部分成功仍输出取得的数据，调用方可检查 `partial` 与 `warnings`。

## 可选工作流

```powershell
# 只有希望同步到固定目录时，才需要 bind
.\canvas.cmd bind $courseId '..\课程资料' --name 示例课
.\canvas.cmd sync 示例课 --dry-run
.\canvas.cmd sync 示例课

# 明确请求采集题目，保存为本地快照
.\canvas.cmd sync 示例课 --questions

# 明确请求转换为 Markdown；这是一个可选消费者
.\canvas.cmd export review 示例课
```

`sync` 默认归档课件和作业附件，不自动读取测验题目或生成复习文档。可用 `--review` 显式执行采集加导出的组合。旧版 `review` 入口仍兼容，新的文档入口为 `export review`。

[复习导出工作流与局限](docs/REVIEW-WORKFLOW.md) · [离线示例](examples/README.md)

## 安装与认证

需要 Python 3.11+ 和 uv。安装所需能力：

```powershell
uv sync                                      # 基础 CLI
uv sync --extra browser                       # 额外支持手动浏览器登录
uv sync --extra browser --extra export --group dev  # 本地开发与全部现有能力
```

核心不依赖 PDF 或 Markdown 转换库。资源层可直接供 Python 调用：`CanvasClient` 处理认证/分页/重试，`resources.py` 提供可复用的抓取操作；它们不创建本地目录或导出文档。

Token 在终端隐藏输入，来自 Canvas 账户设置。浏览器模式使用独立 Edge 窗口，完成登录后回终端按 Enter。Windows 使用 DPAPI 加密保存凭据；其他系统目前使用 `CANVAS_TOKEN` 环境变量。API Token / Cookie 仅发往配置的 Canvas 站点，文件跨站跳转时不携带它们。

本机入口 `.\canvas.cmd` 默认使用项目的 `.local/` 配置；全局安装默认 `%LOCALAPPDATA%\CanvasStudy`。可用 `--home` 或 `CANVAS_STUDY_HOME` 选择配置目录。`config.json` 的 `base_url` 默认 SJTU Canvas；修改站点后须重新登录并重新设置对应课程绑定。其他 Canvas 部署尚未实测。

项目目录和 Python 包暂保留 `canvas-study` 名称以兼容 0.1，本版命令和核心职责已改为通用资源接口。

[项目比较与架构](docs/RESEARCH.md) · [验证记录](docs/VALIDATION.md)
