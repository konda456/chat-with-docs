# Deploy to AWS EC2

One Ubuntu server runs everything: nginx on port 80 → Next.js → Django (gunicorn) → SQLite. The app needs one machine with a persistent disk (SQLite, uploaded files, background ingestion threads, local embedding model), so don't use Lambda, Amplify or several servers behind a load balancer.

Cost: about $15/month for a t3.small, plus about $2/month for 20 GB of disk.

## 1. Put the code on GitHub

The server downloads the code from GitHub. Commit and push your latest changes first.

If the repository is **private**, the server needs access. The simplest way is a GitHub personal access token with read access to this repo. Use it as the password when `git clone` asks.

## 2. Launch the server

In the AWS console, open **EC2 → Launch instance**:

| Setting | Value |
|---|---|
| Name | `chat-with-docs` |
| Image | **Ubuntu Server 24.04 LTS** |
| Instance type | **t3.small** (2 GB RAM). t2.micro / t3.micro (1 GB) is too small. |
| Key pair | Create a new one, type RSA, format `.pem`. Save the file, e.g. `C:\Users\<you>\.ssh\cwd.pem`. |
| Network → Security group | Create one. Allow **SSH (22) from My IP** and **HTTP (80) from Anywhere**. |
| Storage | **20 GB** gp3 |

Click **Launch instance**.

## 3. Give it a fixed IP

An instance's public IP changes every time it stops and starts. To keep it fixed:

1. **EC2 → Elastic IPs → Allocate Elastic IP address → Allocate.**
2. Select it, then **Actions → Associate Elastic IP address**. Choose your instance and click **Associate**.

Write this IP down. Below it is called `<IP>`.

## 4. Connect and install

In PowerShell on your PC:

```powershell
ssh -i C:\Users\<you>\.ssh\cwd.pem ubuntu@<IP>
```

If SSH complains about key permissions, run this once and try again:

```powershell
icacls C:\Users\<you>\.ssh\cwd.pem /inheritance:r /grant:r "$($env:USERNAME):(R)"
```

On the server:

```bash
git clone https://github.com/<your-account>/chat-with-docs.git
cd chat-with-docs
bash deploy/install.sh
```

The script takes 5–10 minutes. It asks for your **Groq API key**; typing is hidden. It finds the server's IP itself. When it prints `Done`, open **http://<IP>** in a browser and sign up.

## Update after code changes

Push to GitHub, then on the server:

```bash
cd ~/chat-with-docs && git pull && bash deploy/install.sh
```

## Day-to-day

| Task | Command (on the server) |
|---|---|
| Live logs | `journalctl -u cwd-api -u cwd-web -f` |
| Restart | `sudo systemctl restart cwd-api cwd-web` |
| Status | `systemctl status cwd-api cwd-web nginx` |
| Edit settings | `nano ~/chat-with-docs/.env`, then restart |

## Backups

All data lives in `~/chat-with-docs/backend/data/` (database, uploaded files and the model cache). The simplest backup is an EBS snapshot: **EC2 → Volumes → select the volume → Actions → Create snapshot**. For automatic daily snapshots, use **EC2 → Lifecycle Manager**.

## Security: read before sharing the link

- **Plain HTTP is not encrypted.** Passwords and documents travel in clear text. That's fine for a short test with dummy data, but not for real users or real resumes.
- **To get HTTPS you need a domain name.** Point an A record at `<IP>`, then on the server:
  ```bash
  sudo sed -i 's/server_name _;/server_name docs.example.com;/' /etc/nginx/sites-available/chat-with-docs
  sudo apt-get install -y certbot python3-certbot-nginx
  sudo certbot --nginx -d docs.example.com
  ```
  Then set `APP_URL=https://docs.example.com` in `.env` (secure cookies switch on automatically), allow **HTTPS (443)** in the security group, and run `sudo systemctl restart cwd-api cwd-web`.
- Keep SSH limited to **My IP**. Never commit `.env`.
