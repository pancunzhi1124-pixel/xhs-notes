# 工作台上传

快捷指令：`/上传工作台 <项目>`。资料笔记、PPT 笔记两条路线通用，两边不同处在文中分别注明。

目标为**流量蜂矩阵发布工作台的本地草稿箱**。使用 `liuliangfeng-publisher` MCP（工具名称前缀通常为 `mcp__liuliangfeng_publisher__publisher_`），由 agent 直接编排工具调用。这里不依赖飞书配置或 `lark-cli`。

## 1. 准备与查重

1. 只读调用 `publisher.get_state({})`、`publisher.list_capabilities({})`，确认当前会话能调用草稿工具。工具不可用或返回业务错误时，说明原因并停止；不要改用 HTTP、数据库或桌面 UI 绕过 MCP。
2. 按 `笔记01 → N` 读取 `note.json`，只收集每篇目录下的 `01.png`、`02.png`… 成品图，最多 18 张，排除 `预览.jpg`、`总览.jpg`，以及原始素材——资料路线：资料原页（pages/）、截图（shots/）；PPT 路线：PPT 原页和配套资料原图。首图 `01.png` 为封面；文件缺失、不可读或没有成品图时，先停止修复。
3. 字段映射：`标题 → content.title`、`正文 → content.body`（保留分段换行）、`标签 → content.tags`。`note.json` 的标签形如 `#a#b#c`，按 `#` 拆分、去空白和空项，得到 `["a", "b", "c"]`；不把整串当作一个标签，也不改写已确认文案。
4. 读取 `<项目>/工作台上传记录.json`。每篇首次写入前，固定并保存 `idempotencyKey`，例如 `xhs-ziliao-note:<笔记绝对路径的SHA256>`（资料路线）、`xhs-ppt-note:<笔记绝对路径的SHA256>`（PPT 路线）；`actionId` 从该键派生，按操作区分（如 `:media:01`、`:order`），重试同一操作必须复用原键。同时记录标题、正文、标签及图片清单（文件名、SHA256），用于续传时核对源文件。
5. 有已保存的 draft ID 时，先调用 `publisher.get_draft({ draftId })` 对账。没有 ID 时，调用 `publisher.list_drafts({ query: 标题, limit: 100 })` 并检查后续分页。标题相同只是候选，须回读核对文案和素材；无法确认对应关系时询问用户，不能直接覆盖或另建一篇。

## 2. 逐篇写入

以下使用 MCP 的业务工具名表示调用；参数以当前工具 schema 为准。每步都检查 `ok` 和 `error`，成功后立即写回本地记录，再继续下一步。

### 建图文草稿

```javascript
publisher.create_draft({
  idempotencyKey: 固定的幂等键,
  contentMode: "image_text",
  content: { title: 标题, body: 正文, tags: 标签数组 }
})
```

保存返回的 draft ID。已有对应草稿则复用，不重新创建。

### 按顺序登记图片

逐张调用，第一张标为 `cover`，其余为 `content`：

```javascript
publisher.add_media({
  actionId: 固定的幂等键 + ":media:01",
  draftId: 草稿ID,
  media: [{ absolutePath: 首图绝对路径, role: "cover" }]
})
```

第二张起使用 `:media:02`… 及相应图片绝对路径、`role: "content"`。保存每次返回的真实素材 ID 与本地文件的对应关系，不猜测素材 ID。

### 排序并回读

```javascript
publisher.reorder_media({
  actionId: 固定的幂等键 + ":order",
  draftId: 草稿ID,
  mediaAssetIds: 按01到末图排列的真实素材ID数组
})
publisher.get_draft({ draftId: 草稿ID })
```

回读须确认标题、正文（含换行）、标签一致；图片数量、素材对应关系和顺序一致；封面为 `01.png`；草稿及素材校验无阻断问题。全部通过后才记为 `uploaded`，继续下一篇。

## 3. 记录与续传

`工作台上传记录.json` 与飞书的 `上传记录.json` 分开保存。每篇至少记录：`status`（`pending` / `partial` / `uploaded`）、`idempotencyKey`、`draft_id`、文案与源图清单、`media`（本地文件到素材 ID 的映射）、操作进度、`check` 和错误信息。

- `uploaded`：先回读，与本次源文件一致且核对通过再跳过。
- `partial` 或调用结果不确定：先回读已有草稿；缺 ID 时按标题查找并用原幂等键对账，再仅续传缺失素材、完成排序和核对。不得换键盲目重试。
- 记录中的源文件或文案已变化：停止该篇并说明差异，确认修改已有草稿还是另存新稿后再继续。
- 任何业务错误或回读不一致：保存已知进度，停止当前批次并报告，不继续创建后续草稿。

## 4. 交付范围

回复每篇标题、draft ID、图片张数、封面/顺序核对结果和 `工作台上传记录.json` 的绝对路径，明确已保存到工作台草稿箱。

此指令不调用 `publisher.submit_post`、创建/启动发布任务或定时发布工具，不选发布账号。`save_to_platform_draft` 属于写入小红书等平台后台草稿箱的发布流程，不用于本指令。用户另行要求发布时，再按该任务和 MCP 的发布预检规则处理。
