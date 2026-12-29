# 组态智构

本地运行的工业监控组态原型。输入设备、连接、点位表和监控要求，生成运行总览、一次图、工艺图及趋势页面；支持本地仿真、配置版本、人工复核和证据导出。

后端仅使用 Python 标准库，前端为原生 JavaScript、CSS 和 Canvas。默认监听 `127.0.0.1:8770`，这是本地开发与演示程序，未实现远程用户认证，不作为互联网生产服务直接部署。当前验证使用自拟数据、本地 Mock 和结构测试；尚未接入真实现场设备，真实云端模型需自行配置并联调。

## Windows 直接使用

从 [Releases](https://github.com/morpheus980506-hub/zutaizhigou/releases) 下载 Windows 便携 ZIP，完整解压，双击 `启动增强版.bat`。便携包包含 Python 运行时，使用期间保留启动窗口。

## 源码运行

源码仓库不包含 Python 运行时、密钥、个人项目和历史记录。安装 Python 3.10+ 后：

```sh
git clone https://github.com/morpheus980506-hub/zutaizhigou.git
cd zutaizhigou
python scripts/reset_demo.py
python server.py --open
```

macOS/Linux 可以使用 `python3`。`reset_demo.py` 用三个内置样例创建演示项目，默认保留已有项目；也可跳过该命令，启动后从模板新建。默认地址为 http://127.0.0.1:8770/ ，不要直接打开 HTML 文件。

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

当前开发版本为 `1.1.0-dev.1`，新增“维护与备份”：校验并下载整个项目库及配置历史，恢复工具仅写入新目录；使用环境检查会明确显示多人协作及现场采控的缺口。当前启动入口仅允许本机监听，尚未实现账号权限和真实设备驱动。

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
