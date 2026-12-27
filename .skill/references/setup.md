# 安装与自检

首次使用，或 `run.py doctor` 出现 ❌ 时，按本文处理。用户可以直接说「按 .skill/references/setup.md 帮我把环境配好」。

**执行要求**：先判断是 macOS 还是 Windows，只做对应那一栏；`<skill>` = `.skill` 文件夹的绝对路径，路径一律加引号；Mac 用 `python3`，Windows 用 `python`；安装软件前先告诉用户装什么、为什么，需要输密码或管理员授权的步骤让用户自己操作；**用户的令牌、密钥、密码不写进任何文件，也不替用户登录**；完成后告诉用户装了什么、还差什么。

## 1. 依赖

| 依赖 | 用途 | macOS | Windows | 是否必需 |
|---|---|---|---|---|
| Python 3.9+ | 运行脚本 | python.org 下载 | python.org 下载，勾选「Add python.exe to PATH」；或 `winget install -e --id Python.Python.3.12` | 必需 |
| Chrome 或 Edge | 资料路线出图 | 安装 Google Chrome | 系统自带 Edge | 必需 |
| poppler | PDF 抽字、按段落裁剪更准 | `brew install poppler` | `winget install -e --id oschwartz10612.Poppler` | 建议 |
| LibreOffice | Word / PPT 转 PDF | `brew install --cask libreoffice` 或官网下载 | 官网下载；没装时自动改用本机的 Microsoft Office 或 WPS 导出 | 有 Word / PPT 资料时 |
| 封面系统字体 | 大字报、标题 | 系统自带；「兰亭黑·特黑」「宋体-简」首次使用时在「字体册」里下载 | 自带微软雅黑、黑体、宋体 | 自带 |
| 屏幕录制权限 | 访达真截屏 | 系统设置 → 隐私与安全性 → 屏幕录制，勾选运行 AI 的 App | 不需要 | 可选 |

## 2. 运行 setup 和自检

```bash
python3 "<skill>/scripts/run.py" setup
```

setup 会：安装 Pillow、pypdfium2（到 `<skill>/.deps`）→ 在 skill 的上一级目录建好 `输入资料/`、`输出项目/` → 检测到 Claude Code 时安装 `/资料笔记` `/PPT笔记` `/上传飞书` `/上传工作台` 四个快捷指令 → 提示选发布目标（第 3 节）→ 运行自检。之后可以随时单独自检：

```bash
python3 "<skill>/scripts/run.py" doctor
```

全部 ✅ 即可使用；⚠️ 是可选项；❌ 必须处理：

| 现象 | 处理 |
|---|---|
| 找不到 Chrome / Edge | Mac 安装 Chrome；装在特殊位置时设置环境变量 `XHS_BROWSER=<浏览器路径>` |
| poppler ⚠️ | 不装也能用（自动改用 pypdfium2），资料页按段落裁剪会稍粗 |
| LibreOffice ⚠️ | Windows 上会自动改用 Microsoft Office / WPS；都没有就请用户自己另存为 PDF（PPT 优先导出图片版 PDF） |
| 访达真截屏仅支持 macOS | Windows 上目录图改用按真实文件夹生成的文件列表图 |

skill 文件夹移动了位置或更换了新版本后，重新运行一次 `setup`。

工作区（`输入资料/`、`输出项目/` 所在目录）按以下顺序确定：环境变量 `XHS_NOTES_HOME` → skill 上一级目录 → `~/.xhs-notes/偏好.json` 里记录的 workspace → 当前目录。

## 3. 选发布目标（首次使用时引导）

笔记做好后发到哪里，首次使用时问用户一次，按选择带用户配好。`run.py target` 可随时查看或更换。

| | A. 飞书多维表格 | B. 流量蜂矩阵工作台 |
|---|---|---|
| 适合 | **只发小红书**：笔记存进一张表，自己在小红书上发 | **多平台发布**：笔记存进工作台草稿箱，可分发到多个平台、多个账号 |
| 需要 | 飞书账号 + 飞书 CLI | 流量蜂账号 + 流量蜂 MCP 密钥 |
| 上传指令 | `/上传飞书` | `/上传工作台` |

暂时不上传：`run.py target none`。

### 3.1 飞书多维表格

1. 安装飞书 CLI：先装 Node.js，再运行 `npm install -g @larksuite/cli`。
2. 让用户自己登录授权（见 [upload/feishu.md](upload/feishu.md) 第 2 节；登录链接生成二维码给用户扫）。
3. 选表：
   - 用户已有多维表格：让用户在表格里点「分享」复制链接（`/base/` 或知识库 `/wiki/` 链接都行），运行
     ```bash
     python3 "<skill>/scripts/run.py" target feishu --url "<多维表格链接>"
     ```
     表里要有 标题、正文、标签（文本）和 图片（附件）四个字段，名字一字不差；不对会提示缺哪个。
   - 用户没有表：**先征得用户同意**，再新建一张带好四个字段的表：
     ```bash
     python3 "<skill>/scripts/run.py" target feishu --create --name "小红书笔记"
     ```
     报缺权限时，按报错里写的权限重新授权后重跑。
4. 命令会自动查出字段 ID，写入工作区的 `config.local.json`，并把发布目标记为飞书。之后用 `run.py upload feishu <项目> --dry-run` 演练一次。

`config.local.json` 只含表格地址和字段 ID，但属于个人信息，**不要放进 `.skill/`，也不要随包分发**。手动配置时可参考 `<skill>/config.example.json`。

### 3.2 流量蜂矩阵工作台

1. 让用户按流量蜂官方的接入说明，在自己的 AI 工具里添加 `liuliangfeng-publisher` MCP，**密钥由用户自己粘贴**。
2. 新开一个会话，确认能看到流量蜂的工具（`get_state`、`create_draft`、`add_media`、`reorder_media`、`get_draft` 等）。AI 只做一次只读的 `get_state` 确认可用；不可用就说明原因，不用其他办法绕过。
3. 记录发布目标：
   ```bash
   python3 "<skill>/scripts/run.py" target workbench
   ```

## 4. 登记已有项目

已有项目放在其他目录时，登记后即可按项目名继续补笔记、重新上传：

```bash
python3 "<skill>/scripts/run.py" prefs --add-root "<其他工作区>/输出项目"
```

## 5. 常见问题

| 现象 | 处理 |
|---|---|
| Windows 终端中文乱码 | 先运行 `chcp 65001`（脚本输出统一是 UTF-8，不会因为 GBK 报错，但旧终端可能显示乱码） |
| Windows 提示 `python` 不是命令 | 重装 Python 并勾选「Add python.exe to PATH」，或改用 `py` |
| 快捷指令不出现 | 重新运行 `setup`，再新开一个会话 |
| Mac 看不到 `.skill` 文件夹 | 访达里按 Cmd+Shift+. 显示隐藏文件 |
| setup 提示某个快捷指令「是别的 skill，跳过」 | `~/.claude/skills/` 下已有同名的其他 skill；改名或移走后重跑 `setup` |

## 6. 已知平台差异

- 访达真截屏只在 macOS 上有；Windows 上目录图用按真实文件夹生成的文件列表图。
- Windows 没有「兰亭黑·特黑」，特粗大字报用微软雅黑 Bold 代替，粗细会弱一档。
- 没装 poppler 时用 pypdfium2 读 PDF，资料页按段落裁剪会稍粗。
