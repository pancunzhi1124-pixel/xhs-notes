# batch.json 配置格式

`<项目>/batch.json` 描述一份 PPT 的全部笔记。路径都相对 batch.json 所在目录（也可写绝对路径）。完整示例：[batch-example.json](batch-example.json)。

## 顶层

| 字段 | 必填 | 说明 |
|---|---|---|
| `slides_dir` | 否 | PPT 页面图目录，默认 `slides` |
| `out_root` | 否 | 输出目录，默认 `.`（即 batch.json 所在目录） |
| `style` | 否 | 全局风格，见下方 style |
| `materials` | 否 | 配套资料页：`{"教案": "materials/教案", "逐字稿": "materials/逐字稿"}`，有就自动追加在每篇末尾 |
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
| `display_pages` | 展示哪些页，一般首图之后到最后一页；自动按顺序排满，超出上限均匀抽样 |
| `category` | 场景透视时按品类从 `scenes.json` 自动选场景 |
| `scenes` | 直接指定场景名列表（优先于 category） |
| `materials` | 本篇单独指定资料（覆盖顶层） |
| `images` | 高级用法：手动逐张写单张图配置；写了就忽略 cover / display / 资料页 |

一篇最终 = `cover` + 展示图 + 资料页，总数 ≤18（脚本自动控制）。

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
| `strip` | `pages`[3]（右侧大图）、可选 `thumbs`（左侧缩略图页码，默认从 pages[0] 顺延 9 页）、`n_thumbs`（默认 9） |
| `scene` | `pages`[1]、`scene`（场景名或图片路径）、可选 `quad`（原图坐标四角）、`front`（保留区多边形）、`zoom`、`fit`（cover / contain）、`haze` |
| `doc` | `file`（资料页 PNG；一般由 materials 自动生成，不手写） |
| `free` | `elements` 或 `template`，见下 |

### free（自由排版 / 版式模板）

```json
{"layout": "free", "elements": [
  {"type": "text",  "text": "主题", "xy": [621, 100], "size": 84, "max_w": 1120},
  {"type": "vtext", "text": "竖排主题", "x": 1150, "y0": 60, "y1": 600, "size": 80},
  {"type": "slide", "page": 1, "box": [48, 200, 1146], "radius": 16},
  {"type": "rect",  "box": [x, y, w, h], "fill": "#hex", "radius": 24},
  {"type": "line",  "xy": [x0, y0, x1, y1], "fill": "#hex", "width": 3}
]}
```

- 颜色可写 `@text` / `@bg` / `@accent` 等，取当前 style 的颜色，模板就能跟着每份 PPT 换色（如 `色带标题八图` / `色带标题两图`）。
- 画布坐标 1242×1660；`slide` 的 `box` 给 `[x, y, w]` 时高度按 PPT 比例自动算。
- 存成模板 `assets/layouts/<名字>.json`（`{"desc": "...", "elements": [...]}`）时，`slide` 用 `"slot": n` 代替 `page`，文字用 `"$title"` / `"$sub"`；调用：`{"layout": "free", "template": "<名字>", "pages": [...], "title": "...", "sub": "..."}`。

## 产出的 note.json

每篇 `笔记XX/note.json`：`{"标题": "...", "正文": "...", "标签": "#a#b#c"}`，第二步上传直接读它。
