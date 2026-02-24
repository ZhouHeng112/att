# att 项目：网络与公网访问配置参考

供你在新项目（Nuxt + NestJS + Cloudflare Tunnel）里对照使用的模式说明。

---

## 1. 整体架构（谁监听、谁转发）

```
用户浏览器
    ↓
Cloudflare 边缘（公网域名 DNS）
    ↓                           从v                                             
cloudflared（跑在你 Mac 上的进程，与 Cloudflare 保持长连接）
    ↓
本机 localhost:5000  ←  Flask (app.py)
```

- **应用**：只负责在本机监听一个端口，不关心公网域名。
- **隧道**：和 Cloudflare 建连，把「公网域名」映射到「本机某端口」，配置在 Cloudflare 后台或本地 `~/.cloudflared/`。

---

## 2. att 侧：应用如何“接网”

### 2.1 监听方式（app.py 末尾）

| 项目 | 配置 | 位置 |
|------|------|------|
| 框架 | Flask | `app = Flask(__name__, ...)` |
| 启动 | `app.run(debug=True, port=5000, threaded=True)` | `app.py` 约 2138 行 |
| 默认 host | 未写则 Flask 默认 `127.0.0.1` | 仅本机可访问 |

含义：

- 服务只监听 **127.0.0.1:5000**（本机）。
- cloudflared 和 app 在同一台 Mac 上，访问 `http://localhost:5000` 即可，**不需要**在 app 里写 `host="0.0.0.0"`。
- 若希望同一 WiFi 下别人不通过隧道、直接用「你 Mac 的 IP:5000」访问，可在 `app.run(..., host="0.0.0.0")`。

### 2.2 不依赖“当前访问的域名”

- 链接生成用 Flask 的 `url_for(...)`，不写死域名。
- 没有 `BASE_URL` / `ORIGIN` 之类环境变量。
- 所以无论用户从 `localhost:5000`、`192.168.x.x:5000` 还是公网域名进来，行为一致。

### 2.3 环境变量（和“网络连接”相关的）

- `API_TOKEN`：接口鉴权，与谁连进来无关。
- `OPENAI_BASE_URL` / `OPENAI_API_KEY`：调用外部 API，与本站是否经隧道无关。

att 项目里**没有**“公网域名 / 隧道 URL”的配置，公网访问完全由 Cloudflare + cloudflared 负责。

---

## 3. att 侧：隧道怎么接上（你本机的操作）

### 3.1 启动顺序（你平时用的两条命令）

1. **先起应用**（占住端口）  
   ```bash
   export API_TOKEN="..."
   python app.py
   ```  
   → Flask 监听 `127.0.0.1:5000`。

2. **再起隧道**（把公网流量转到本机）  
   ```bash
   cloudflared --loglevel info tunnel run cuberflow-local
   ```  
   → 进程名是 `cuberflow-local`，和 Cloudflare 上创建的隧道名一致。

### 3.2 隧道配置不在 att 仓库里

- att 目录下**没有** `cloudflared`、`tunnel` 的配置文件。
- 隧道的「公网域名 → localhost:5000」是在下面之一里配的：
  - **Cloudflare Zero Trust**：Networks → Tunnels → 选中隧道 → **Public Hostname**；
  - 或本机 **`~/.cloudflared/config.yml`**（若用本地 config）。

所以“路标”是：**公网域名**（如 `xxx.example.com`）→ **Service URL**：`http://localhost:5000`。

### 3.3 你新项目 522 的原因（对应关系）

| att（能打开） | 你的新项目（522） |
|---------------|-------------------|
| 隧道已 run，且有一条 Public Hostname：某域名 → `http://localhost:5000` | 隧道已 run，但 **没有** Public Hostname：`www.thisdoer.com` → `http://localhost:3000` |
| 一个服务一个端口，一条 Hostname 即可 | 前端 3000、后端 3001，需要至少两条 Hostname（或一条域名 + 路径规则） |

---

## 4. 新项目参考清单（按 att 模式对齐）

1. **应用层**
   - Nuxt 监听 `localhost:3000`（或 0.0.0.0:3000，看是否需要本机以外直连）。
   - NestJS 监听 `localhost:3001`。
   - 不写死公网域名；前端调后端用相对路径或同一隧道下的子域名（如 `api.thisdoer.com` → 3001）。

2. **隧道层**
   - 起一个 tunnel（可以复用 cuberflow-local 或新建一个），例如：  
     `cloudflared tunnel run <隧道名>`。
   - 在 Cloudflare 该隧道的 **Public Hostname** 里：
     - `www.thisdoer.com` → **HTTP** → `http://localhost:3000`；
     - 若后端单独域名：`api.thisdoer.com` → **HTTP** → `http://localhost:3001`。

3. **不依赖 att 仓库里的文件**
   - 隧道名、域名、端口都在 Cloudflare（或 `~/.cloudflared/`）里配置，att 只负责「本机 5000」；你的项目只负责「本机 3000 / 3001」。

---

## 5. 小结：att 的“网络连接模式”一句话

- **本机**：Flask 默认 `127.0.0.1:5000`，不写 host 即可配合本机 cloudflared。
- **公网**：同一台机器上跑 `cloudflared tunnel run cuberflow-local`，在 Cloudflare 里为该隧道配置 Public Hostname：公网域名 → `http://localhost:5000`。
- **仓库**：无隧道配置；端口、隧道名、域名都可在不改 att 代码的前提下调整。

你新项目只需把「5000 → 3000/3001」「一条 Hostname → 两条（或按路径/子域名）」按上面对照即可。
