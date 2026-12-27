# 更新记录

## PPT 专属设计与视觉记忆 · 2026-12-27

- G25、G26、P11、P13、P14：把现有版式作为参考，按课件适配性调用生图工具。生图前先预检，按实际图框排列和尺寸判重。以设计质量为先，在流程中减少无效请求。
- 私有记忆增加色组、装饰及画风的紧凑编码。真实 PPT 和配套文档独立合成。

## 云端模板记忆 · 2026-12-27

- G25、P13、M12、M21：按素材内容跨设备排除旧模板，兼容新增版式。初始记录为空，仅正式生成成功后同步内容指纹及模板编号。
- 新增 memory、new --last。规划和出图分别检查，离线和并发冲突不放行。保留 G24 的人工确认流程。

## v1.1.0 · 2026-11-30

按 Agent Skill 标准规范目录结构、整理发布包。**规则内容未改动。**

- **目录结构**：skill 本体文件夹仍为 `.skill/`；规范文档从 `routes/` 移到 `references/`，文件名统一为英文（如 `references/material/layout.md` = 资料版式规范），文档正文仍为中文；`规则资产清单.md` → `references/rules-index.md`；快捷入口目录改为英文（`shortcuts/material-notes/` 等），指令名不变（`/资料笔记` 等）。
- **合并重复文档**：两条路线几乎相同的「飞书上传」「工作台上传」合并为 `references/upload/feishu.md`、`references/upload/workbench.md`，两边不同处在文中分别注明，内容没有删减。
- **拆分 README**：安装、自检、常见问题移到 `references/setup.md`（给 AI 执行）；给人看的 README 移到工作区根目录（`.skill/` 是隐藏文件夹，放里面用户看不到）；更新记录移到本文件。
- **资源文件英文命名**：手写字体、场景实拍图、版式模板、对标模板、色卡改为英文文件名。版式模板、对标模板在文件里加了 `"name"`（中文名），规划表和 batch.json 里继续写中文名即可，脚本两种都认。
- **清理**：删除只做转发的旧兼容脚本 `ppt_to_slides.sh`、`upload_note.sh`（文档里的命令改为对应的 `.py`）；删除 `__pycache__`；发布包不再包含 `.deps/`（由 `setup` 安装）。
- **setup 更安全**：去掉迁移旧版 skill 的逻辑；`~/.claude/skills/` 下已有同名的其他 skill 时跳过，不覆盖。
- **对外发布脱敏**：去掉内部来源说明和面向特定人群的说法（方法论标题里的出处说明等，2026-11-30 确认）；个人飞书配置 `config.local.json` 留在工作区，不进发布包。
- **Windows 适配修复**：
  - 所有脚本统一输出 UTF-8：此前在 Windows 中文系统（GBK）下，打印 ✅ ❌ 会直接报 UnicodeEncodeError 退出；
  - 读取 poppler、lark-cli 等外部命令输出时统一按 UTF-8 解码，避免中文乱码，以及飞书回读核对因此失败；
  - 飞书上传先解析 `lark-cli` 完整路径（Windows 上 npm 装的是 `lark-cli.cmd`，直接调用会找不到命令）；
  - 没装 LibreOffice 时，Word / PPT / Excel 自动改用本机的 Microsoft Office 或 WPS 导出 PDF（PowerShell 调用 COM）；
  - 下一步提示按系统给出 `python` / `python3`，路径加引号；封面个别装饰字补上 Windows 字体兜底。
- **首次使用引导选发布目标**：飞书多维表格（只发小红书）或流量蜂矩阵工作台（多平台发布），也可以暂不上传。新增 `run.py target`：
  - `target feishu --url <链接>`：用已有的表（支持 `/base/` 和知识库 `/wiki/` 链接），自动核对四个字段、查出字段 ID、生成 `config.local.json`，不用再手填；
  - `target feishu --create`：征得同意后新建一张带好四个字段的多维表格；
  - `target workbench` / `target none`；
  - setup、doctor、交付提示都会按所选目标给出下一步；`references/setup.md` 第 3 节改为「选发布目标」，飞书上传文档第 1 节加了一句指向自动配置（不是规则改动）。
- **路线自动判断**：一文件夹的页面图片按横竖版判断（横版居多 → PPT 截图，竖版居多 → 资料拍照），手机照片按 EXIF 方向校正；`图片素材` 文件夹不参与判断。
- **兼容性验证**：Python 3.9 下全流程跑通；无 poppler（pypdfium2 兜底）环境下两条路线跑通；Mac 上出图与改动前逐字节一致。

## v1.0.0 · 2026-11-30

合并「小红书资料笔记」和「小红书PPT笔记」为一个「小红书笔记」skill（xhs-notes）。

- **规则未改动**：两边全部规范原文搬进 `routes/material/`、`routes/ppt/`，只替换了脚本路径、指令名、配置文件名和目录说明；原来的 SKILL.md 正文分别成为两条路线的 `流程.md`；脚本里的规则值原样保留，`scripts/rules.json` 汇总；6 款手写字体原样随包。同日用户确认的三条已写进原文：封面之后的图叫「层图」；批注只放空白处、要有价值有人味；只有一个确认点（规划）。
- **新指令**：`/资料笔记`、`/PPT笔记`、`/上传飞书`、`/上传工作台`；不用指令时自动判断路线。旧指令 `/笔记制作`、`/资料笔记上传` 下线。
- **统一入口** `scripts/run.py`：setup、doctor、prefs、new、facts、plan、build、qa、deliver、more、upload、theme。规划表.csv 自动生成出图配置；脚本出质检报告；交付清单 + 封面总览。
- **流程**：PPT 路线也加上规划确认；产出从 skill 目录移到工作区 `输出项目/`。
- **跨平台**：自动找 Chrome / Edge；Windows 字体兜底（Mac 出图不变）；没有 poppler 时用 pypdfium2；Office 转换多种回退；PPT 转图、飞书上传改成 Python。
- **配置**：飞书配置改为 `config.local.json`（不随包），随包 `config.example.json`；老项目目录可用 `prefs --add-root` 登记。
- **品类包**：PPT 8 个品类、资料 K12 教辅（从规则原文抽取）；升学考试、职场资料的规则写成草稿待确认。
- **回归**：同一份 batch.json，新旧引擎出图逐像素一致（资料 42 张、PPT 97 张）。
