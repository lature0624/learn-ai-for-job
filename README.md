# Transkill

**用真实任务，证明你会和 AI 一起工作。**

[English](README.en.md) · [在线使用](https://gohk.work) · [参与开发](CONTRIBUTING.md) · [许可证](LICENSE)

> [!IMPORTANT]
> **禁止在中国内地、香港、澳门进行商业化使用。** 个人学习、研究、课堂教学和公益用途免费。
> 在这三个地区商用，需先取得书面授权：wuyouxinxi@gmail.com。完整条款见 [LICENSE](LICENSE)。

## 它做什么

AI 能完成越来越多的中间步骤，雇主更需要的是：**能问清需求、能看出 AI 哪里做错、能负责拿主意的人**。Transkill 按这个思路训练和考核：

1. **人**：向客户问清需求
2. **AI**：用你自己的 AI 工具读材料、做成果
3. **人**：验收、纠错、做决定

我们考的是人的能力，不是哪个大模型更强。

## 主要功能

| 功能 | 说明 |
|---|---|
| 选目标 | 7 条职业路线、66 项技能，从入门到管理 |
| 学习和训练 | 每项技能配学习链接和可以上手操作的训练场 |
| 考试 | 近 700 道题：协作题、现场任务、模拟操作、选择题 |
| 带自己的 AI 考试 | 通过 MCP 连接你的 AI 工具，**平台不接触你的模型密钥** |
| 技能卡 | 通过的技能可以公开分享，别人能核对真伪 |
| 多端 | 网页、Android、iOS 共用一套代码 |

职业路线：AI 视觉设计、AI 视频内容、AI 硬件与端侧、AI 应用与自动化、算力与机房运维、AI 协同数据分析、AI 协同 UI/UX。

## 五分钟跑起来

需要 [Docker](https://docs.docker.com/get-docker/)，建议 4 GB 以上内存。

```bash
git clone https://github.com/lature0624/learn-ai-for-job.git transkill
cd transkill
docker compose up -d --build
```

打开 <http://localhost:8080>。登录时输入任意内地手机号，验证码不会真的发短信，用这条命令查看：

```bash
docker compose exec api tail -n 1 /data/sms_dev.log
```

不填模型密钥也能用：选择题、模拟操作和协作题都由程序判分。需要 AI 看图评分的作品题，把 `.env.example` 复制成 `.env` 后填上自己的密钥。

自行部署的结果只是自测，不是 Transkill 官方认证。仓库不含真实招聘数据，「选目标」页用的是虚构的示例职位和薪资。

## 用自己的 AI 连接

在支持远程 MCP 的工具里添加地址：

- 官方站：`https://gohk.work/api/mcp`
- 自己部署：`http://localhost:8080/api/mcp`

工具不弹出授权页时，在「我的 → 连接我的 AI」生成连接码。

## 代码结构

```
app/server   后端：FastAPI + PostgreSQL
app/web      前端：uni-app（Vue 3）
app/mobile   Android / iOS：Capacitor
content      技能树和题目（JSONL）
docker       部署文件
docs         开发文档
```

## 参与开发

改一个错字、补一道题、修一个 bug，都欢迎。先看 [CONTRIBUTING.md](CONTRIBUTING.md)，再从 [`good first issue`](../../issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) 里挑一个。安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 许可证

[Transkill 社区许可证 1.0](LICENSE)：源码公开，免费使用、修改和分发，附带地区商业限制。因为有这条限制，它**不是** OSI 定义的开源许可证。

| 用途 | 中国内地、香港、澳门 | 其他地区 |
|---|---|---|
| 个人学习、研究、教学、公益 | ✅ | ✅ |
| 商业化使用 | ❌ 需书面授权 | ✅ |
| 修改后提供网络服务 | 须公开修改后的源码 | 须公开修改后的源码 |

引用的第三方题目和素材按各自的许可证，见 [NOTICE](NOTICE)。「Transkill」名称和标志不在授权范围内，见 [TRADEMARKS.md](TRADEMARKS.md)。
