# 本机 API 约定

请求和响应使用 JSON。默认本机监听，未实现多用户身份认证。

- `GET /api/health`：服务与模型配置状态，不返回 Key。
- `GET /api/samples`、`GET /api/samples/{id}`：输入样例。
- `POST /api/generate`：原始对象表加 `mode: "offline" | "auto"`；其他模式返回400，不自动切换模型。
- `GET /api/projects`、`GET /api/projects/{id}`：项目列表和详情。
- `POST /api/projects/{id}/preview`：`baseRevision`、`input`、`note`、可选 `mode`/`overrides`；只生成预览。
- `POST /api/projects/{id}/commit`：`baseRevision`、`draftId`；版本冲突返回409。
- `POST /api/projects/{id}/runtime`：`baseRevision`、非空 `values` 对象。整批检查通过后保存；未知点、只读点、非数值或越界值返回400，不静默忽略或截断。
- `POST /api/projects/{id}/reset`：`baseRevision`。旧版本或缺少版本号返回409。
- `GET /api/projects/{id}/history`、`audit`、`evidence`：历史、检查、证据包。
- `GET /api/models`：接口列表，只返回 `hasKey` 标志。
- `POST /api/models/save`、`activate`、`test`、`delete`：保存、选择、测试和删除接口。

运行写入示例：

```json
{"baseRevision":1,"values":{"VFD01.FREQ":25}}
```

请先读取项目当前 revision。配置保存后，旧运行页应重新打开项目再操作。重试前应读取实际状态，避免把网络超时当成“操作一定未执行”。
