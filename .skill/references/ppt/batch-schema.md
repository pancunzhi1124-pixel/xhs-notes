# batch.json 配置格式

`<项目>/batch.json` 描述一份 PPT 的全部笔记。路径都相对 batch.json 所在目录（也可写绝对路径）。[完整示例](batch-example.json)使用 23 页课件、至少 6 页教案和至少 3 页逐字稿。实际使用时替换为当前原件和对应目录，按每份文档的真实页数选页。

## 顶层

| 字段 | 必填 | 说明 |
|---|---|---|
| `slides_dir` | 否 | PPT 页面图目录，默认 `slides` |
| `out_root` | 否 | 项目内的工作目录，默认 `.`。成品另由 `deliver` 导出 |
| `style` | 否 | 全局风格，见下方 style |
| `materials` | 否 | 按原文件顺序列出配套名称和各自的全文页图目录，成图集中放在末尾 |
| `word_plan` | 否 | 逐份指定配套的选页、张数和版式，见下方示例 |
| `brand` | 否 | 署名小字（部分版式右下角），一般不填 |
| `notes` | 是 | 每篇笔记一项 |

## 每篇笔记（notes[i]）

| 字段 | 说明 |
|---|---|
| `title` | 标题，18–20 字 |
| `body` | 正文，80–150 字，分 3–4 段（段间 `\n\n`） |
| `tags` | 正好 10 个标签，不带 `#` |
| `style` | 本篇风格，覆盖全局 style（常用于每篇换色卡） |
| `cover` | 首图配置（单张图配置，见下） |
| `display` | 展示图方式：`pair`（每张 2 页）/ `trio`（每张 3 页）/ `strip`（多图模板）/ `scene`（场景透视，每张 1 页） |
| `display_pages` | 升序、无重复的真实幻灯片页码。排除已用页和已用缩略图，超过剩余图位时按序抽取，尾组不补重复页 |
| `category` | 场景透视时按品类从 `scenes.json` 自动选场景 |
| `scenes` | 直接指定场景名列表（优先于 category） |
| `materials` | 本篇单独指定资料（覆盖顶层） |
| `word_plan` | 本篇优先，整份覆盖顶层计划。未指定的配套按缺省方式选页 |
| `images` | 显式逐图指定 PPT 时覆盖 `cover`、`display` 和 `display_pages`。配套仍独立计算并排到最后 |

每篇首图、展示图和全部配套图合计最多 18 张，实用内容少时可提前结束。显式指定的图和配套已超限时先调整计划。首图可以按升序选取不连续的重点页，正文从余下真实原页中按序安排，包含缩略图在内整篇不得重页。

## word_plan

先把每份 Word 的全部页面按原序转图，核对实际页数。配套目录只放这一份文档的原页图，按文件名中的数字排序，页号从 1 起。以下示例假定教案至少有 6 页、逐字稿至少有 3 页。

```json
{
  "materials": {
    "01_教案": "materials/01_教案",
    "02_逐字稿": "materials/02_逐字稿"
  },
  "word_plan": {
    "01_教案": [
      {"pages": [2, 4], "doc_style": "side_by_side"},
      {"pages": [6], "doc_style": "frame"}
    ],
    "02_逐字稿": [
      {"pages": [1, 3], "doc_style": "stacked"}
    ]
  }
}
```

- `materials` 的键决定文件顺序，`word_plan` 使用相同的键。每个数组项生成一张图。上例 5 页合成 3 张，最多还可排 15 张 PPT 图（含首图）。按规划填写配套最终图号，紧接最后一张 PPT。
- 未指定时每份默认用第 1、2 页各出一张，只有 1 页就出 1 张。可在单篇中另选原页及模板。显式 `[]` 表示本篇跳过该文件，仅在用户允许时采用。禁止省略必需配套、跨文档拼页、重复选页或选出界页。
- 单页可用 `frame`、`rail`、`corners`、`bands`，双页可用 `side_by_side` 或 `stacked`。配套沿用本篇 PPT 色组，原页等比完整展示，不另做生图。

## style

| 字段 | 默认 | 说明 |
|---|---|---|
| `palette` | 雾霾蓝 | 色卡名，见版式规范 |
| `font` | hei | `hei` / `round` / `hand` / `song` / `kai` / `wawa` / `xingkai` / `weibei` |
| `bg` `bg2` `text` `accent` | 取色卡 | 单独微调渐变起止色、标题色、点缀色（`#hex`） |
| `border` | 0 | PPT 白边框粗细 |
| `border_color` | #ffffff | 边框颜色 |
| `radius` | 10 | PPT 圆角，0 为直角 |
| `shadow` | true | PPT 投影 |
| `glow` | none | 标题字的描边/荧光色（如 `#f0ee78`） |
| `pill` | 取 bg2 | `vside` 竖条底色 |
| `line` | 取 accent | 分隔线、点缀线颜色 |
| `texture` | gradient | 背景：`gradient` / `plain` / `grid` / `dots` |

## 单张图配置

所有单张图都有 `layout`，大多有 `pages`（页码从 1 开始）。

| layout | 字段 |
|---|---|
| `sandwich` | `pages`[2]、`title`（可用 `\n` 分两行）、`sub` |
| `pair` | `pages`[2–3]、可选 `title`、`sub`（有 title 即首图） |
| `vside` | `pages`[3]、`title`（竖排）、`info`（用 `\|` 分行） |
| `hero` | `pages`[1 + 2/4/6]、`title`、`sub` |
| `vgrid` | `pages`[7]、`title`（竖排）、`info` |
| `grid8` | `pages`[8]、可选 `title`、`sub` |
| `strip` | `pages` 右侧主图，`thumbs` 左侧缩略图，按此顺序合并后须升序无重复。首图省略 `thumbs` 时从余下页面选取，`n_thumbs` 默认 9 |
| `scene` | `pages`[1]、`scene`（场景名或图片路径）、可选 `quad`（原图坐标四角）、`front`（保留区多边形）、`zoom`、`fit`（cover / contain）、`haze` |
| `doc` | 通常由 `word_plan` 生成。手写时用 `file` 或同一文档的 `files`，配合 `doc_style`。同一份文档不能同时配置显式 `doc` 和 `word_plan` |
| `free` | `elements` 或 `template`，见下 |

### free（自由排版 / 版式模板）

```json
{"layout": "free", "elements": [
  {"type": "text",  "text": "主题", "xy": [621, 100], "size": 84, "max_w": 1120},
  {"type": "vtext", "text": "竖排主题", "x": 1150, "y0": 60, "y1": 600, "size": 80},
  {"type": "slide", "page": 1, "box": [48, 200, 1146], "radius": 16},
  {"type": "rect",  "box": [48, 900, 160, 12], "fill": "@accent", "radius": 6},
  {"type": "line",  "xy": [220, 906, 1060, 906], "fill": "@text", "width": 3}
]}
```

- 颜色可写 `@text` / `@bg` / `@accent` 等，取当前 style 的颜色，模板就能跟着每份 PPT 换色（如 `色带标题八图` / `色带标题两图`）。
- 画布坐标 1242×1660；`slide` 的 `box` 给 `[x, y, w]` 时高度按 PPT 比例自动算。
- 存成模板 `assets/layouts/<名字>.json`（`{"desc": "...", "elements": [...]}`）时，`slide` 用 `"slot": n` 代替 `page`，文字用 `"$title"` / `"$sub"`；调用：`{"layout": "free", "template": "<名字>", "pages": [...], "title": "...", "sub": "..."}`。

## 产出的 note.json

每篇 `笔记XX/note.json`：`{"标题": "...", "正文": "...", "标签": "#a#b#c"}`，第二步上传直接读它。
