# 组态智构

本地运行的工业监控组态原型。输入设备、连接、点位表和监控要求，生成运行总览、一次图、工艺图及趋势页面；支持本地仿真、配置版本、人工复核和证据导出。

工作台后端使用 Python 标准库，前端为原生 JavaScript、CSS 和 Canvas；可选虚拟设备联调使用独立容器和额外依赖。工作台默认监听 `127.0.0.1:8784`，未实现远程用户认证，不作为互联网生产服务直接部署。尚未接入真实现场设备，真实云端模型需自行配置并联调。

## 1.2.0-dev.1 团队功能整合

保留现有排版、三表输入、生成与运行控制、动画教程、连接恢复、维护备份和 Docker 联调，合入复核中心、三组对照与实验条件快照、标准工程成果包及校验导入。修复纯模型空工程误判、实验期间切换接口导致快照错配，以及实验 CSV 公式文本处理和确认字段类型问题。新增可选 Temperature / Top P，并按实际请求记录。

整合版默认使用 **8784**，原安装版继续使用 8770；联调台仍为 8870。标准成果包导入可从“新建项目”直接打开；导入后生成待复核草稿，不继承原复核发布状态。实验记录与模型配置不包含在原工作区备份中，须按 [整合说明](docs/INTEGRATION.md) 单独导出。本地检查覆盖 Mock 和虚拟设备，未执行真实模型或真实硬件验收。

## Windows 直接使用

从 [Releases](https://github.com/morpheus980506-hub/zutaizhigou/releases) 下载 Windows 便携 ZIP，完整解压，双击 `启动增强版.bat`。便携包包含 Python 运行时，使用期间保留启动窗口。

## 许可证

本项目采用 **MIT + NO CLAUDE License (MITNC-1.0)**，标识为 `LicenseRef-MITNC-1.0`，完整条款见 [LICENSE](LICENSE)。除原文定义的排除方外，允许使用、修改、分发与商用；不额外禁止其他人商用。Anthropic、关联方及原文定义的相关人员、系统不获得许可。

这是带特定主体排除条件的源码可用许可，不是标准 MIT 或 OSI 批准的开源许可。第三方组件继续遵循各自许可证，Python 运行时许可证随便携包保留。原文来源与版本锁定记录见 [许可来源](docs/LICENSE_PROVENANCE.md)。

## 源码运行

源码仓库不包含 Python 运行时、密钥、个人项目和历史记录。安装 Python 3.10+ 后：

```sh
git clone https://github.com/morpheus980506-hub/zutaizhigou.git
cd zutaizhigou
python scripts/reset_demo.py
python server.py --open
```

macOS/Linux 可以使用 `python3`。`reset_demo.py` 用三个内置样例创建演示项目，默认保留已有项目；也可跳过该命令，启动后从模板新建。默认地址为 http://127.0.0.1:8784/ ，不要直接打开 HTML 文件。

端口占用时：`python server.py --port 8780 --open`。

## 操作

- 项目列表打开已有工程；模板库用于新建。
- 页面页签切换总览、一次图、工艺图和趋势；点设备打开详情。
- 启动/停止是独立命令；频率修改后点“应用”，也可取消。
- “编辑配置”保存配置，支持 Ctrl+S；关闭未保存表单会提示。
- “更多”包含检查、人工复核、版本还原预览、导入和导出。
- “重置仿真”只恢复模拟运行值，保留配置和版本。

## 模型接口

左下角“模型接口设置”可保存多个接口，自定义名称、地址和模型名。支持非流式 OpenAI Chat Completions 兼容协议，提供 DeepSeek、通义千问、OpenAI 和本机服务预设；不等同于支持各厂商的全部原生协议或所有型号。

保存不会调用模型；“测试连接”会发送一条简短请求，可能产生费用。选定当前接口后，在新建/编辑窗口选择“当前模型接口”。模型输出仍须经过输入、引用、量程和结构检查；失败会明确提示并回退本地规则。

Key 保存在本机 `data/model-profiles.json`，页面不回显，但该文件为明文，应限制文件访问。旧 `ai.env` 配置仍可使用，模板见 `ai.env.example`。这两类真实配置不在源码或公开 Release 中；请不要将它们提交到版本库。

## 商业交付开发

当前开发版本为 `1.2.0-dev.1`。除备份、隔离恢复和部署检查，还增加了误开HTML启动提示、连接恢复、四个动画教程和虚拟设备联调入口。虚拟联调采用 MQTT/Mosquitto 与 PostgreSQL，现有工程库未迁移。启动步骤及边界见 [虚拟联调说明](docs/VIRTUAL_LAB.md)。

资料依据、分期及验收矩阵见 [商业交付基线](docs/COMMERCIAL_DELIVERY.md)，备份恢复和部署检查步骤见 [运维手册](docs/OPERATIONS.md)。这些新增功能不回写到已发布的 v1.0.0 ZIP。

## 验证

```sh
python scripts/verify_all.py
node tests/runtime_commands.test.js
python scripts/check_public_files.py
```

Python 回归使用临时项目和临时模型配置，不访问真实模型。Node.js 仅用于前端命令测试，程序运行不需要 Node.js。Windows 便携启动入口测试在存在随包运行时时执行。详见 [测试说明](docs/TESTING.md) 和 [发布检查](docs/RELEASE_CHECK.md)。

## 目录

| 路径 | 用途 |
| --- | --- |
| `server.py` | 本机 HTTP 服务与项目存储 |
| `app/engine.py` | 对象规范化、布局和基线生成 |
| `app/assurance.py` | 输入检查、独立检查与差异 |
| `app/workflow.py` | 版本、复核、预览和证据包 |
| `app/ai.py`, `app/model_profiles.py` | 可选模型适配与本地接口配置 |
| `web/` | 工程工作台和只读预览 |
| `data/samples/` | 三个自拟输入样例 |
| `tests/` | 回归、失败注入和命令测试 |

## 来源与范围

原始原型来自用户提供的工程材料，后续增强使用 AI 辅助开发。保留来源说明，见 `NOTICE.txt`。本仓库尚未指定新的开源许可证；Public 表示可访问，不表示本项目已作赛事验收或获得第三方认证。便携包内 Python 的许可随运行时一并保留。
