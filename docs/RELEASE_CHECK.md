# 首次公开发布检查

本轮修复：

1. 运行 API 对非数值、未知点、只读点和越界值明确拒绝，整批校验失败时不保存任何部分；保留有效数值精度。
2. 运行写入与重置携带配置版本，旧页或缺失版本的命令返回409，避免旧页面控制新配置。
3. 非法生成模式直接返回400，避免错误拼写触发模型调用。
4. 前端命令测试改用独立夹具，不依赖被忽略的本机项目目录，支持全新检出。
5. 默认本机监听时检查 Host；DELETE 与 POST 都拒绝跨来源修改请求；工作台仅允许同源框架嵌入，独立只读页面仍支持嵌入。

回归项目：64项冒烟断言、24项模型 Mock 断言、40项工程测试、6项接口配置测试、7场景各5次结构评测，以及前端命令测试。便携包还验证实际 Windows 启动入口。

公开源码以文件白名单重新整理，不含原对话、原始竞赛文档、本机工程、历史快照、接口配置、调试日志、工作目录、打包备份和运行时二进制。Windows Release 单独附带原有 Python 运行时、随附 LICENSE 及重新生成的演示数据。Git 历史从此次检查后的文件重新建立，不携带本地历史。

已知范围：本地原型，无远程用户认证；Key 在本机配置文件中为明文；未配置真实云端模型联调，未接入现场设备。公开仓库不代表系统通过赛事或生产验收。

参考：[GitHub 仓库可见性说明](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)、[OWASP CSRF](https://owasp.org/www-community/attacks/csrf)。用户选择公开，并在60天后由提醒通知其手动处理权限；不自动改变仓库权限。
