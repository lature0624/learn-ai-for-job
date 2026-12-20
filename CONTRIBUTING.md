# 参与开发

中文、英文都可以。第一次参与开源也没关系，按下面的步骤来。

## 可以做什么

| 你擅长 | 可以做 | 在哪里 |
|---|---|---|
| 某个职业 | 指出题目不符合真实工作的地方，或出一道新题 | 提 Issue「题目」 |
| 写代码 | 修 bug、做功能 | 标了 `good first issue` 或 `help wanted` 的 Issue |
| 设计、文案 | 改进界面和说明 | 提 Issue「建议」 |
| 外语 | 翻译 | 提 Issue「建议」 |

改动较大时，**先开 Issue 说清想法，得到维护者回复再动手**，免得白做。

## 五步提交代码

1. 点仓库右上角 **Fork**，再把自己的那份克隆到电脑
2. 新建分支：`git checkout -b fix/login-button`
3. 修改，并跑通下面的检查
4. 推到自己的仓库，点 **Compare & pull request**
5. 自动检查通过、维护者审核同意后，合并进主分支

一个 PR 只做一件事，越小越快通过。

## 本机开发

最省事是 `docker compose up -d --build`。要单独改某一部分：

**前端**（Node 22）

```bash
cd app/web
npm ci
npm test          # 部分测试要和后端对照，先按下面“后端”一节建好 app/server/.venv
npm run dev:h5        # 接口自动转到 127.0.0.1:8710
```

**后端**（Python 3.12、PostgreSQL 16）

```bash
cd app/server
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
createdb pathpilot_test
export DATABASE_URL=postgresql://用户:密码@localhost/pathpilot_test JWT_SECRET=dev-only-secret-dev-only-secret-32
python -m pathpilot.content_io init ../../content
python -m pytest
```

**App**：见 [docs/MOBILE.md](docs/MOBILE.md)。

## 出一道协作题

协作题在 `app/server/pathpilot/mcp/bank.py`，照现有两题的写法加。要求：

- 需求来自真实工作，普通人看得懂
- 不问清关键问题就会做错，而且材料里不写答案
- 表格不超过 40 行、数字取整，人在手机上也能核对
- 程序判分，每次的数字都不同
- 普通档次的模型在需求问清后能做对。只有顶级模型才能做对的题不收

`tests/test_mcp.py` 会自动检查新题。

## 规则

- 不要提交密钥、手机号、真实客户资料
- 引用别人的内容，要写明来源和许可证；只收 CC0、CC BY、CC BY-SA、MIT、Apache-2.0 或有书面授权的
- 用 AI 写的代码可以提交，但你要看懂、测过，并为它负责
- 遵守[行为准则](CODE_OF_CONDUCT.md)

## 贡献者协议

提交 PR 即表示你同意[贡献者许可协议](CLA.md)：你保留自己代码的版权，同时允许项目方使用并再授权。PR 里有一个勾选项用来确认。
