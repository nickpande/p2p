# Free Cloud Deployment Guide: P2P AI Compute Platform

Deploy the full platform (FastAPI coordinator, WebSocket relay, and React Ops Console) to the cloud for free with full public HTTPS & WSS support.

---

## Option 1: Render.com (Recommended — 1-Click Blueprints)

Render provides free hosting for Docker web services with native WebSocket support.

### Steps:
1. **Push this repo to GitHub**:
   ```bash
   git add .
   git commit -m "feat: phase 1 compute platform and ops console"
   git push origin main
   ```
2. Go to [dashboard.render.com](https://dashboard.render.com/).
3. Click **New +** → **Blueprint**.
4. Connect your GitHub repository.
5. Render detects `render.yaml` automatically:
   - Sets up the Docker web service.
   - Generates secure `P2P_ADMIN_SECRET` and `P2P_API_KEYS`.
   - Mounts the single container serving both API and the Ops Console.
6. Click **Apply**.
7. Once deployed, Render gives you a public HTTPS URL (e.g. `https://p2p-compute-platform.onrender.com`).

---

## Option 2: Fly.io (Best for Persistent WebSockets)

Fly.io gives free usage for 3 shared micro VMs with persistent volumes.

### Steps:
1. Install Fly CLI:
   - Linux/macOS: `curl -L https://fly.io/install.sh | sh`
   - Windows (PowerShell): `iwr https://fly.io/install.ps1 -useb | iex`
2. Authenticate:
   ```bash
   fly auth login
   ```
3. Create persistent storage for the SQLite database:
   ```bash
   fly volumes create p2p_data --region iad --size 1
   ```
4. Set secrets:
   ```bash
   fly secrets set P2P_ADMIN_SECRET="your-admin-secret" P2P_API_KEYS="your-user-key"
   ```
5. Deploy:
   ```bash
   fly launch --now
   # or
   fly deploy
   ```

---

## How to Register Remote Machines Once Deployed

Once deployed to `https://your-app.onrender.com`:

1. Open `https://your-app.onrender.com` in your browser.
2. Enter your Admin Secret in **Settings / Connect**.
3. Go to **Providers** → Click **Add Provider** to get a 15-minute link code.
4. On any remote machine anywhere in the world:
   ```bash
   python3 -m agent.src.cli link --server https://your-app.onrender.com --code <ONE_TIME_CODE>
   python3 -m agent.src.cli run
   ```
5. The machine will connect via secure WebSockets (`wss://`) and instantly appear **Online** in your dashboard!
