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
# 维护接口（后续开发版本）

- `GET /api/maintenance?profile=local|lan|field`：项目库可读性、结构、容量建议及相应部署缺口；无效类型返回400。成功响应的 `report.automatedChecksPassed` 只表示已覆盖自动项，无阻塞不等于已验收，仍须处理 `manual`。
- `GET /api/maintenance/backup`：在共享项目写锁内取得项目和历史快照，返回带下载文件名及 `Cache-Control: no-store` 的 ZIP。结构损坏、超限等返回422；文件不可读返回503，不返回部分备份。
- 不提供覆盖在线库的恢复 API。使用 `scripts/maintenance.py verify|restore` 校验并恢复到新目录。备份格式、范围、限制及切换演练见 `docs/OPERATIONS.md`。

启动命令当前仅允许 `127.0.0.1` 或 `localhost`，端口为1—65535。多人认证与权限未验收前不开放局域网监听。

## 虚拟设备联调（1.1.0-dev.2）

- 工作台 `GET /api/lab/status`：检查固定本机8870联调台和Docker命令可用性；不启动进程，不返回数据库密码。
- 独立联调台 `GET :8870/api/health`：PostgreSQL连通性与虚拟只读身份。
- 独立联调台 `GET :8870/api/telemetry`：事件/读数/拒绝计数、最新点值及最近30条历史，附来源、质量和采集时间；数据库不可用返回503。
- 独立联调台POST/PUT/DELETE返回405，不接受控制命令；接口没有跨源开放CORS。

采集数据使用独立PostgreSQL；工作台配置存储未迁移。工程ZIP不包含该数据库，须用 `scripts/lab.py backup` 单独备份。完整范围见 `docs/VIRTUAL_LAB.md`。
