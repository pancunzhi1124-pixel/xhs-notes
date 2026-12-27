# batch.json 配置格式

`输出项目/<日期>_<资料包名>/batch.json` 描述一份资料包的全部笔记。路径都相对 batch.json 所在目录（也可写绝对路径）。完整示例：[batch-example.json](batch-example.json)。每种图片的参数细节见 [版式规范](layout.md)。

## 顶层

| 字段 | 必填 | 说明 |
|---|---|---|
| `notes` | 是 | 每篇笔记一项，按顺序出成 笔记01、笔记02… |
| `scale` | 否 | 出图倍率，默认 2（3:4 图 2484×3312，A4 资料页 2484×3514）。不要改小 |
| `style.hand` | 否 | 批注默认手写字体编号，默认 `09`（见 assets/fonts.json） |
| `style.hl` | 否 | `==荧光笔==` 的默认颜色，默认 `yellow` |
| `ignore_checks` | 否 | `true` 时文案校验不过也继续出图（只用于试样） |

## 每篇笔记（notes[i]）

| 字段 | 必填 | 说明 |
|---|---|---|
| `标题` | 是 | ≤20 字，带核心产品关键词 |
| `正文` | 是 | 一小段，40–200 字，不导流、不营销腔 |
| `标签` | 是 | `#a#b#c` 共 10 个 |
| `images` | 是 | 1–5 张成图的配置，含首图、可选目录和资料，评语也计入本上限 |
| `封面` | 否 | 封面类型（poster / firstpage / collage / product / free），写进 记录.json；不写取第 1 张的 type |
| `角度` | 否 | 本篇主打卖点，如「选择题100题」，写进 记录.json |
| `topic` / `focus_page` | 自制册有原封面时必填 | 「主推主题」写出具体问题，「主推页」指首图实际展示的重点内页，不能填书封 |
| `colors` | 可填 | 「配色」从底色、主色、文字到强调色，1–4 个 `#RRGGBB` 值 |
| `category` | 评语必填 | 「品类」填「评语」时按单卡核查 |
| `min_images` | 否 | 默认 1，可填 1–5。超限须重新规划，脚本不会截尾或补页 |

`标题`、`正文`、`标签` 会写进 `笔记XX/note.json`（上传用）和 `文案.md`。

## 自制资料册与评语

有原封面的自制册在规划表填写「原封面」，对应首图的 `cover_ref`。在 `free` 中用与该值相同的 `ref` 放置完整书封，另排该篇主问题的真实内页。书封不能加 `crop`、`cut`、蒙版或压字，旋转后四角都要在画布内。下例为书封元素。

```json
{"kind":"img","ref":"D01:1","x":64,"y":300,"w":510,"h":722,"fit":"contain","trim":false}
```

评语在规划表「品类」填「评语」，对应笔记的 `category`。单图试样可放在首图配置。每张用 `free`，一条原卡对应一个 `img` 元素。`card` 是**原页中**从 1 起的卡号，随机重排后仍保留原号。只在规划时用 `random.sample` 从同一 PDF 的全部卡中无放回抽取，再按每图 6 或 8 条分组并固定到配置。按实际卡片边界填 `crop`，下例仅表示一格。

```json
{"kind":"img","ref":"D01:2","card":3,"crop":[0.04,0.35,0.49,0.63],"x":40,"y":210,"w":565,"h":420,"fit":"contain","trim":false}
```

首图已包含评语，无需另外放书封。检查同页不同卡时以原页加卡号为准，每篇只取一份 PDF。通用标题字、装饰和人物须与其他图有区别。

## images[i]：单张图

每张一个对象，`type` 决定版式：

| type | 用在 | 关键字段 |
|---|---|---|
| `poster` | 封面·大字报 | `lines` `bg` `font` `align` `deco` `accent` |
| `firstpage` | 封面·首页+大标题 | `ref` `cut` `title`（只一行大标题，不写 `sub`）`frame` `band` |
| `photo` | 封面·实拍照片 + 描边大字 | `src` `style`（stroke / bluebox）`lines` `top` `table` `table_top` `zoom` |
| `collage` | 封面·多拼 | `pages` `grid` `cut` |
| `product` | 封面·产品展示 | `bg`（目录页 `"D01:2"` 或 4 / 9 页列表）`veil`（默认 0.4 / 0.5）`lines` `font` |
| `free` | 对标复刻 / 自由排版 | `elements` `bg`，或 `template` + `vars` |
| `shot` | 目录·截图 | `src`（一张或多张）`title` `sub` `frame` |
| `toc` | 目录·排版目录 | `items` `title` `sub` `cols` |
| `filelist` | 目录·文件列表（兜底） | `depth` `hide` `title` |
| `page` | 目录页直出 / 资料直接截图 | `ref` `cut` `crop` `fit` `title`（默认整页原样导出，A4 比例） |
| `retype` | 资料精排 | `body` `title` `cols` |

通用字段：

| 字段 | 说明 |
|---|---|
| `ref` / `pages` | 资料页 `"D05:3"`（编号见 inventory.json），也可以写图片路径 |
| `cut` | `[[y0, y1], …]` 整段删掉的纵向区间（比例 0–1，相对原页），去页眉页脚水印 |
| `crop` | `[x0, y0, x1, y1]` 只取某个区域（比例） |
| `trim` | 默认 true：自动去四周白边 |
| `title` `sub` `font` `title_size` `sub_color` | 顶部标题（page / firstpage / shot / toc / retype / filelist）；封面不用 `sub` |
| `ann` | 手写批注列表，见版式规范第 5 节 |
| `frame` | 资料页 / 目录页加整页彩色边框（与封面同色，如 `blue` `green`）：尺寸不变，自动裁上下页边距和页码后放进框里；`frame_w` 边框粗细、`frame_gap` 框内留白、`frame_y` 上下取景比例（默认 [0.025, 0.962]） |

## 产出

```
输出项目/<日期>_<资料包名>/
  inventory.json  text/  thumbs/  pages/  shots/        prepare / capture_finder 产出
  photos/                                               实拍照片封面用的照片（如教材封面照）
  规划.md                                               卖点 / 话术 / 每篇做法，用户确认后才生成 batch.json
  batch.json                                            本次配置
  记录.json                                             每篇的封面类型、角度、用过的资料页、标题（补笔记用）
  笔记01/ 01.png… · note.json · 文案.md · 预览.jpg
  上传记录.json · 工作台上传记录.json                     上传后写入；已上传的笔记 build 不会覆盖
  _cache/ _html/                                        中间文件，可删
```
