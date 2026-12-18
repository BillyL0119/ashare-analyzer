# AGENTS.md — bestfriendstock.com（ashare-analyzer）

给在这个仓库里工作的 AI 编码助手（Codex、Claude Code 等）看的说明。网站面向学生：用真实行情学投资和经济学。
线上地址 https://bestfriendstock.com 。负责人：Billy（仓库主人，所有上线决定由他做）。

## 1. 仓库与目录

- 本机路径：`/Users/billyl/ashare-analyzer`，主分支 `main`（GitHub：BillyL0119/ashare-analyzer）
- 同机其他目录（不要动，除非 Billy 叫你）：
  - `/Users/billyl/ashare-merge`：分支 `sweep-merge`，合并后本地复查用
  - `/Users/billyl/ashare-instagram`：分支 `instagram-promo`，Instagram 图片素材，**永远不合进 main**
  - `/Users/billyl/bestfriendstock-app`：旧的 React Native App，独立仓库
  - `.claude/worktrees/`：Claude Code 的工作树，不要在里面改东西

```
backend/        FastAPI 后端（main.py、routers/ 约 65 个、services/、tests/、tools/、data/）
frontend/       React 19 + Vite 8 前端（src/App.jsx 电脑版、src/mobile/ 手机版、src/i18n/、tools/ 构建脚本）
ios/            原生 SwiftUI App（XcodeGen：ios/project.yml，iOS 17+）
deploy/         nginx 等部署配置
tools/          仓库级脚本（browser_check.mjs、uptime_check.py 等）
.github/workflows/  ci.yml、browser-check.yml、ios.yml、uptime.yml、maintenance-check.yml
```

## 2. 技术栈

- 前端：React 19、Vite 8（rolldown）、react-router-dom 7、zustand、ECharts 6、axios、@supabase/auth-js
- 后端：Python 3.11、FastAPI、uvicorn；数据来自 akshare、yfinance、Nasdaq、腾讯、新浪、SEC、FT 等；
  pandas / numpy / scipy；AI 主要用 DeepSeek（OpenAI SDK），也有 Anthropic
- 登录和数据库：Supabase
- 生产环境：腾讯云服务器 + nginx；后端两份（8001 主、8002 备用），由 `backend/tools/restart_backend.sh` 无缝重启

## 3. 本机环境（这台 Mac 的特殊情况）

- **没有 Homebrew，也没有 sudo**，不要建议 `brew install` 或任何需要管理员密码的安装。
- Node 22 和 gh 不在默认 PATH 里，每个 shell 先执行：
  `export PATH="$HOME/.local/node/bin:$HOME/bin:$PATH"`
- 后端 venv：`backend/.venv`（Python 3.11.18）。uv 在 `~/.local/bin/uv`。
- 本机**没有** `backend/.env`（密钥只在服务器上），所以本地不直接跑完整的 `main.py`。

## 4. 常用命令

```bash
# 前端开发服务器，/api 代理到线上（只能浏览）
cd frontend && API_TARGET=https://bestfriendstock.com npx vite --port 5179

# 本地后端：只跑行情/事件等路由，其余 GET 只读转发到线上，所有写操作被拒绝
cd backend && .venv/bin/uvicorn tools.dev_quote_app:app --port 8001
cd frontend && API_TARGET=http://localhost:8001 npx vite --port 5180

# 后端测试（完整环境）
cd backend && .venv/bin/python -m pytest tests -q

# 后端测试（和 CI 一样：只装 pytest + numpy，在仓库根目录执行）
~/.cache/bfs-ci-venv/bin/python -m pyflakes backend tools
~/.cache/bfs-ci-venv/bin/python -m pytest -q -p no:cacheprovider backend/tests

# 前端检查、单元测试、构建
cd frontend && npx eslint src && node --test src/utils/*.test.js && npm run build
```

手机版界面在电脑上测试：网址加 `?ui=mobile`。指定语言：`?lang=zh` / `?lang=en`。

## 5. 绝对不能做的事

1. **不要对线上 API 做写操作**：不下单、不建班级、不注册账号、不在线上启动自动规则、不发统计数据。
   本地测试接线上时只能浏览。
2. **不要部署、不要 ssh 到服务器、不要 push 到 main**，除非 Billy 在对话里明确要求。
3. 服务器上**只用 `git pull`，永远不用 `git reset --hard`**；不用 `pm2 restart all`（会同时重启主备，出现 502）。
4. 不提交密钥和运行数据：`.env*`、`*.key`、`*.pem`、`backend/data/` 下的账户/缓存文件（见 `.gitignore`）。
5. 不要把 `instagram-promo` 分支的内容带进 main。
6. 不要改 `frontend/src/mobile/strings.js`（它是生成的，见第 7 节）。

## 6. 和 Claude Code 协作的规则

- **一人一个分支或工作树**。开始工作前先建自己的：
  `git worktree add ../ashare-codex-<主题> -b codex/<主题>`，在里面改，改完告诉 Billy 分支名，由他决定合并。
- 两个助手**不要同时改同一个文件**。开始前看一下 `git status` 和 `git worktree list`，
  有人在改的区域先问 Billy。
- **合并后、部署前一定要复查合并结果**（12-16 那轮：复查已合并的修复，找出了 13 个回归）。
- 每次 push 后看 CI：`gh run list --workflow CI --limit 1`，等到 `success` 才算完成；
  失败时用 `gh run view <id> --log-failed` 看原因。
- 提交信息用英文，一句话说清"改了什么、为什么"（参考 `git log`），不写 "fix stuff" 这种。

## 7. 代码约定

### 后端测试必须能在 CI 里导入
CI 只装 `pyflakes pytest numpy`；fastapi / requests / pandas / akshare 用 `backend/tests/stubs.py` 里的替身，
pydantic 和 cryptography **根本没装**。只要一个测试文件导入失败，pytest 就一个测试也不跑。
- 需要路由（pydantic）的测试：先 `import stubs; stubs.stub()`，再
  `NO_PYDANTIC = importlib.util.find_spec("pydantic") is None`，用 `pytest.mark.skipif` 标记路由测试，
  把 router 的 import 放在 `if not NO_PYDANTIC:` 里。**不要**用 `try/except ImportError` 包起来（坏掉会静默跳过）。
- 全部依赖 cryptography 的文件：顶部 `pytest.importorskip("cryptography")`（参考 `test_alerts.py`）。

### 界面风格（Billy 定过的，新界面照做）
- 颜色变量在 `frontend/src/index.css`：深蓝底色；`--accent-blue` 用于文字，`--accent-fill` 用于白字下面的底色。
- 字体 Geist + JetBrains Mono，字重只用 400–600；句首大写，不用全大写加字距的标签，不用斜体。
- 图标统一用 `components/Icon.jsx`（手机版里叫 `LineIcon`），单色。
- **禁止**：渐变、渐变文字、发光、模糊、背景色块、启动画面、悬停上浮、入场动画、emoji 图标、彩色图标底块、
  700 以上字重、纯黑或纯灰底色、标签后加 "→"、中点分隔的信息串、一排一模一样的卡片。
- 改现有外观之前先给 Billy 看截图；他自己要求的新功能可以正常开发上线。

### 电脑版 / 手机版
- 手机版能处理哪些地址，由 `frontend/src/utils/device.js` 里的 `mobileSupports()` 决定
  （测试在 `utils/device.test.js`）。新增手机页面要两边一起改，见 `Root.jsx` 和 `mobile/Elsewhere.jsx`。
- 手机版文案由脚本生成：`python3 frontend/tools/gen_mobile_strings.py`，不要手改 `mobile/strings.js`。
- 重新加载页面用 `freshLoad()`（`utils/chunkReload.js`），不用 `location.reload()`；
  改懒加载前先读 `utils/lazyRetry.js` 文件头的说明。
- 用 `getComputedStyle` 取颜色的图表要订阅 `useThemeStore((s) => s.theme)`，否则切换主题后颜色不变。

### 语言
- 网站默认英文，按来源自动选中文/日文/韩文/法文（`frontend/src/store/langStore.js`）。
  新的语言选择器必须调用 `rememberLang()`，不要直接写 localStorage。
- 新的界面文字要提供各语言版本；法律页面（条款、隐私等）的翻译要等 Billy 审阅。

### 构建与部署
- `npm run build` 先构建到 `dist.next`，再生成静态路由页（`tools/route_pages.mjs`）和报价文字，最后切换成 `dist`。
  新增页面地址要在 `frontend/src/routes.js` 里登记，否则 nginx 会返回 404。
- `package-lock.json` 改了的话，服务器上需要 `npm ci`（普通部署只跑 `npm run build`），要提前告诉 Billy。
- 部署命令（只在 Billy 要求时，且已经 push 之后）：
  `ssh -i ~/.ssh/id_ed25519 root@43.132.172.8 "cd /root/ashare-analyzer && git pull && cd frontend && npm run build && cd .. && bash backend/tools/restart_backend.sh"`

## 8. 当前进度（2026-12-18）

已上线：美股为主，另有 A 股、港股、日股；仿 Yahoo 的个股页（K 线、均线、指标、事件日历）、模拟盘 v2（含做空和比赛）、
历史穿越交易、回测和配对实验、自己搭规则回测、规则自动跑模拟盘、K 线训练、因子实验室、蒙特卡洛区间、涨跌原因、
价格/均线提醒和网页推送、经济学案例库、图表实验室、班级模式、美联储主席游戏、今日大事、每日名言、
信任页面（关于/条款/方法/隐私/联系）、管理员专用的量化台和投资记录。

最近的工作：全站排查和修 bug，数据源备用方案（例如 Nasdaq 连不上时用腾讯），缓存和多语言细节。

等 Billy 决定或还没做的：
- 12-03 设计评审提的 6 个方案（字号、首页指数条、按钮填充、个股标签、案例列表、页面宽度）
- 法律页面的审阅
- 轮换 Polygon key
- 自动规则的手机版和 iOS 界面
- 提醒功能里"返回首页"的缺口
- 网页推送在真机上的实际送达验证
