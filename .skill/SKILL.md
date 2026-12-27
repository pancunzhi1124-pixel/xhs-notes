---
name: xhs-notes
description: 小红书商品笔记生成：把 PPT（课件、班会、家长会、幼儿园、医护、答辩、述职、模板；.pptx/.ppt/.key/PDF）或资料包（教辅、考试、职场资料；PDF/Word/图片/文件夹）做成可直接发布的小红书商品笔记（封面 + 层图 + 标题 + 正文 + 10 个标签），并可上传到飞书多维表格或流量蜂矩阵发布工作台草稿箱。自动判断路线，按素材内容查云端已用模板，支持跨设备补做。当用户输入 /资料笔记、/PPT笔记、/上传飞书、/上传工作台，或说「把这个做成小红书笔记」「给这套资料 / 这个 PPT 做笔记」「笔记上传飞书 / 工作台」时使用。支持 macOS 和 Windows。
---

# 小红书笔记（xhs-notes）

输入一份 PPT 或资料包 → 自动判断路线 → **确认一次规划** → 生成 N 篇可直接发布的笔记 → 按需上传。

## 指令

| 指令 | 作用 |
|---|---|
| `/资料笔记 <资料> [N篇] [对标图] [说明]` | 资料路线做笔记；`/资料笔记 补 <项目> [N篇]` 用于出单后补笔记 |
| `/PPT笔记 <PPT或文件夹> [N篇] [版式图] [场景图] [说明]` | PPT 路线做笔记 |
| `/上传飞书 <项目>` | 上传到飞书多维表格 |
| `/上传工作台 <项目>` | 上传到流量蜂工作台草稿箱 |

不用指令、直接说「做成小红书笔记」时自动判断路线。只说「做笔记」就只做笔记；明确说上传才上传；只说上传没说目标时，先问上传到哪里（G08）——已设好发布目标的，把它作为推荐选项问一句。

## 规则优先级（先读）

- **产出标准以 `references/<路线>/` 下的规范原文为准**，不得自行改写。全部规则的编号索引见 [references/rules-index.md](references/rules-index.md)（G 通用 / M 资料 / P PPT / S 脚本）。
- **执行步骤以本文件为准**：两条路线的 `workflow.md` 是各自的完整做法（规则都在里面）；其中的命令、确认方式与本文件不一致时，按本文件。
- 用户看图后提的意见：先改这次的图；以后也适用的，**改对应的规范原文**，在 `references/material/lessons.md`（资料）或对应规范里记一条，并在 `references/rules-index.md` 和 `CHANGELOG.md` 登记（G24）。用户没确认的规则，不改、不加。

## 同素材模板记忆（G25，规划前执行）

- 以 [云端 main 分支](https://github.com/pancunzhi1124-pixel/xhs-notes/tree/main/.skill) 的 Skill 为准。旧压缩包没有云端检查。调用时优先使用该分支最新检出，别把历史成品自动补进记忆。
- 同一素材只用尚未使用过的结构。换账号、换电脑、改名、换路径、换标题或色卡都不能重置记录。先运行 `$RUN memory <原素材或项目> --count N`，再按用户要求设计 N 种方案，常见为两三种。多课件逐份查。此条优先于旧版封面配比及复用示例。
- 未重发素材时，沿用本机上次路径，`$RUN memory` 查看，`$RUN new --last` 新建批次。换电脑后只需提供同一份原件并登录有权限的 GitHub 账号。不要猜文件夹名。
- 已用模板不能通过其他绘图脚本绕开。专属排版可以直接在项目中构建。候选不足就设计新结构，禁止循环凑数。查不到云端则暂停正式出图。仅正式 build 同步模板记录，不自动上传笔记或发布。见 [模板记忆](references/template-memory.md)。

## PPT 专属设计（G26）

- 每次先读 [PPT 专属排版与生图](references/ppt/custom-design.md)。现有模板仅供参考，先看具体课件再设计。允许调用生图工具。原素材再多，只要与目标效果不匹配，就调用生图工具定制无字背景或插画。真实页和标题独立合成。
- 调用生图前，先查同一素材的云端配色、装饰和图片尺寸，写好方案，执行 `$RUN plan <项目> --check`。把应避开的旧色组与视觉元素写进生图要求。优先变换构图。同样“上一下四”可调整真实主、小图尺寸，尺寸与排列未变时换字、换图案或换色都不能当新模板。
- 先保证以上设计、数量、原页、配套和质量要求，再通过合并检查、保留合格中间结果和局部修改节省额度。不能以额度为由少生图或降低要求。G26 优先于旧的固定分配、直接复刻和预设色卡示例。

## 路径约定

- `<skill>`：本文件所在目录（规范文档里写作 `$SKILL`），命令里一律展开为绝对路径并加引号。
- `$RUN`：`python3 "<skill>/scripts/run.py"`（Windows 用 `python`）。每条命令的最后一行会提示「下一步」。
- `<项目>`：`<工作区>/输出项目/<YYYY-MM-DD>_<名称>/`；命令里写项目名（可不带日期）或路径均可。用户的资料在别处时直接用原路径，不移动、不修改原文件（M10）。
- 首次使用，或 `$RUN doctor` 出现 ❌：按 [references/setup.md](references/setup.md) 处理。

## 工作流程（6 步，1 个确认点）

### 0. 开工
首次使用先运行 `$RUN doctor`。读取用户偏好：`$RUN prefs`（项目里有 `偏好.md` 的，以项目偏好为准）。

**首次使用：引导用户选发布目标**（`$RUN prefs` 里没有 `publish_target` 时做一次，不耽误做笔记——用户急着做笔记就先做，交付前再问）。用一句话问用户笔记做好后发到哪里：

| 选项 | 适合 | 配置（按 [references/setup.md](references/setup.md) 第 3 节带用户做） |
|---|---|---|
| A. 飞书多维表格 | 只发小红书：笔记存进一张表，自己在小红书发 | 装好 `lark-cli` 并让用户自己登录 → 用户有表就给链接：`$RUN target feishu --url <链接>`；没有就新建（先征得同意）：`$RUN target feishu --create` |
| B. 流量蜂矩阵工作台 | 多平台、多账号发布：笔记存进工作台草稿箱 | 用户在 AI 工具里接入 `liuliangfeng-publisher` MCP（密钥自己粘贴）→ 新开会话 → 只读调用 `get_state` 确认可用 → `$RUN target workbench` |
| C. 暂不上传 | 只要图和文案 | `$RUN target none` |

用户的令牌、密钥、密码不写进任何文件，也不替用户登录。之后随时可以用 `$RUN target` 查看或更换。

### 1. 入库
```bash
$RUN new "<资料或PPT>" [--route material|ppt] [--name 名称]
```
- 用了 `/资料笔记` 加 `--route material`，用了 `/PPT笔记` 加 `--route ppt`；未用指令则不加，由脚本自动判断（横版 PDF / .pptx / 配套教案 → PPT；竖版 PDF / Word / 多份资料 → 资料），判断结果和理由写入 `project.json`。指令与内容明显不符时，照指令执行，并在规划第一行提醒用户。
- 资料路线：盘点、抽字、缩略总览、导流 / 水印 / 教材风险报告 → 按 `references/material/workflow.md` 第 1 步回复一句（M76–M79）。多份资料时接着截目录（第 3 步；访达真截屏仅限 macOS，其他系统用 `filelist`，并告知用户）。
- PPT 路线：转图、配套教案 / 逐字稿只转前 3 页、生成 `总览.jpg`（P03–P05）；回复一句用了哪些文件。

### 2. 读懂资料 → 资料卡
- 资料路线按 `references/material/workflow.md` 第 2 步阅读；PPT 路线按 `references/ppt/workflow.md` 第 2 步阅读并判定品类。
- 填写项目里的《资料卡.md》：品类、事实（每条带出处）、候选卖点（只写真实存在的，G01）。
- 运行 `$RUN facts <项目>`：卖点中的数字在资料里找不到的，要么补出处，要么不用。

### 3. 规划 → 唯一确认点（G23）
写《规划.md》并把核心内容发给用户，同时把每篇填进《规划表.csv》（写法见下表）。规划必须一次说全：
- 判断结果（资料 / PPT、品类）、篇数、**核心卖点（由用户圈定；用户给定了就只用这些，M01）**、话术方向；
- 每篇：封面类型和封面文案、标题、角度、**几张图、用哪几页**、层图如何排列、**批注写什么、放在哪张**；
- 正文样例和标签。
- 资料路线依据 `references/material/workflow.md` 第 4 步（M05–M07）和 `planning.md`；PPT 路线依据 `references/ppt/workflow.md` 第 3、4 步和 `layout.md`、`copywriting.md`。
- 先问一句有没有对标笔记 / 版式图；有就复刻，优先级最高（G07）。
- 用户改哪条就改哪条，再贴出改动处，直到确认。用户说「直接做 / 不用确认」时，规划照写，但不等待确认（M07）。

**规划表.csv 填写方法**（`run.py new` 已建好表头；每篇一行；UTF-8 CSV，单元格含逗号时用英文双引号包起来）。通用写法：正文换行写 `\n`（PPT 分段写 `\n\n`）；页码写 `1,2` / `2-23`；资料页写 `D01:3-8, D02:5`；标签写 `#a#b#c` 或 `a、b、c`。

| 路线 | 列 | 填写内容 |
|---|---|---|
| 资料 | 篇 · 封面类型 | `poster` 大字报 · `firstpage` 首页+大标题 · `collage` 多拼 · `product` 产品展示 · `photo` 实拍照片 · `free` 对标复刻 |
| 资料 | 封面文案 | 大字报 / 产品展示 / 实拍：逐行用 ` / ` 分隔（标记语法见 `references/material/layout.md` 第 1 节）；首页+大标题：一行大标题 |
| 资料 | 封面参数 | JSON，合并进封面配置，如 `{"bg":"dotgrid","font":"heavy"}`、`{"ref":"D01:1","cut":[[0,0.16]]}`、`{"pages":["D01:2","D01:3","D01:4","D01:5"]}` |
| 资料 | 标题 · 正文 · 标签 · 角度 | 原样写入；角度记入 `记录.json` |
| 资料 | 目录 | `;` 分隔：截图路径（`shots/finder.png`）、目录页 `D01:2`、`filelist`，或整段 JSON |
| 资料 | 资料页 · 批注 | 资料页 `D01:3-8, D02:5`（顺序即出图顺序）；批注 `D01:3=这页我让学生抄了3遍; #2=4单元20课全覆盖`（`#2` 表示第 2 张），自动找空白放置 |
| 资料 | 边框 · 最少张数 | 封面带彩色边框的篇写颜色（如 `blue`），目录页、资料页自动加同色框（M55）；最少张数仅在资料很少时填写 |
| PPT | 篇 · 标题 · 正文 · 标签 | 原样写入，正文分段用 `\n\n` |
| PPT | 首图布局 · 首图页码 | `sandwich` `pair` `vside` `hero` `vgrid` `grid8` `strip` `scene`；页码如 `1,10` |
| PPT | 首图标题 · 首图小字 | 大字写全「品类 + 具体主题」；小字不超过一行（vside / vgrid 用 `\|` 分行） |
| PPT | 展示方式 · 展示页码 | `pair` `trio` `strip` `scene`；页码一般为 `2-最后一页` |
| PPT | 品类 · 色卡 · 字体 · 版式模板 · 高级 | 场景透视按品类选场景；色卡名；字体 `hei` `round` `hand` `song` `kai`；版式模板名（`$RUN theme` 可列出）；高级 = JSON，合并进该篇 |

配套教案 / 逐字稿自动追加在每篇末尾（P20）。`plan` 之后如需逐张微调（crop、title、批注的 at / rot / color 等），直接改 `batch.json`（字段见各路线的 `batch-schema.md`）。

### 4. 生成（确认后一次做完，中途不停）
```bash
$RUN plan <项目>      # 规划表.csv → batch.json；对标复刻等高级写法可再直接改 batch.json
$RUN build <项目>     # 生成全部图片（资料路线可用 --only 3 --img 1,4 只重出几张）
$RUN qa <项目>        # 质检，写《质检报告.md》
```
- ⛔ 拦截项自行修改（改规划表后重跑 `plan`，或改 `batch.json`）→ 重新出图 → 再跑 `qa`，直到清零；⚠️ 警告逐条判断，改掉或在交付时说明理由。
- 有看图能力时，按路线的「出图后自查」检查预览和封面大图（资料：`layout.md` 第 7 节；PPT：`layout.md` 第 8 节）；照对标做的用 `--compare` 并排对照（G07）。
- 已上传过的笔记不覆盖（G09）。

### 5. 交付
```bash
$RUN deliver <项目>
```
回复每篇的标题、张数、正文、标签，并发送各篇 `预览.jpg`（G22）；资料路线另外说明用了哪些资料、跳过 / 裁掉了什么、手写字体授权提醒和发布节奏（M11）。最后按发布目标提示下一步：飞书 → `/上传飞书`；流量蜂 → `/上传工作台`；还没选 → 按第 0 步问一句。

### 6. 上传（用户要求时才做）
- **飞书多维表格**（G10–G14）：`$RUN upload feishu <项目> --dry-run` 演练 → `$RUN upload feishu <项目>` 正式上传（耗时几分钟，放后台运行）。出错修好后重跑同一条命令；改了图用 `--replace 1,4`，只改文案用 `--update-text 1,3`。详见 [references/upload/feishu.md](references/upload/feishu.md)。
- **流量蜂工作台**（G15–G21）：`$RUN upload workbench <项目>` 整理清单，再按 [references/upload/workbench.md](references/upload/workbench.md) 通过流量蜂 MCP 逐篇执行：查重 → 建图文草稿 → 逐张传图（01 为封面）→ 排序 → 回读核对。只存草稿箱，不选账号、不发布。当前会话没有流量蜂工具时，说明原因并停止，让用户按 `references/setup.md` 第 3.2 节自行接入。
- 还没配置所选目标的（飞书缺 `config.local.json`、会话里没有流量蜂工具）：先按第 0 步带用户配好，再上传。
- 只有几张图（非本 skill 产出）：写 `note.json`，运行 `python3 "<skill>/scripts/upload/upload_note.py" <note.json> <图1> <图2> …`。

### 补笔记（出单后）
`$RUN more <项目>` 列出用过的封面类型、角度、页码、标题 → 在规划表末尾追加新篇（换没用过的页、标题、封面文案；参考出单角度，选择云端未用模板，M12）→ 请用户确认 → `plan` → `build`。

## 目录结构

```
<工作区>/
  README.md                  给人看：介绍、快速开始、字体
  .skill/                    本 skill（隐藏文件夹）
    SKILL.md                 给 AI：流程 + 规划表写法（本文件）
    CHANGELOG.md             更新记录
    config.example.json      飞书上传配置模板（run.py target feishu 会自动生成配置，一般不用手填）
    references/
      rules-index.md         规则资产清单（全部规则编号索引）
      setup.md               安装、自检、常见问题
      material/              资料路线规范：workflow · methodology · lessons · planning · layout · copywriting · batch-schema · batch-example.json · profiles/
      ppt/                   PPT 路线规范：workflow · layout · scenes · copywriting · batch-schema · batch-example.json · profiles/
      upload/                上传规范：feishu · workbench（两条路线通用）
    assets/                  fonts/（6 款手写字体）· fonts.json · templates/（资料对标模板）· layouts/（PPT 版式）· scenes/（场景实拍）· themes/
    scripts/                 run.py（统一入口）· plan.py · qa.py · rules.json · paths.py · compat.py · material/ · ppt/ · upload/
    shortcuts/               /资料笔记 /PPT笔记 /上传飞书 /上传工作台 的入口（run.py setup 安装到 Claude Code）
  输入资料/                  资料包、PPT；对标图放 输入资料/对标图/<主题>/
  输出项目/                  每份资料一个项目：<YYYY-MM-DD>_<名称>/
  config.local.json          飞书上传目标（run.py target feishu 生成，不随包分发）
```

## 换对话继续

项目里的 `project.json`（路线）、`资料卡.md`、`规划.md`、`规划表.csv`、`batch.json`、`质检报告.md`、`记录.json` 就是进度；先读这些文件，用户定过的事不再重复询问。
