# Dev setup (Windows 11 + WSL2 Ubuntu)

What we used to run the dev set locally. Paths are examples.

## 1. WSL and Docker

- WSL2 Ubuntu with **mirrored networking** (`%UserProfile%\.wslconfig`:
  `[wsl2]` / `networkingMode=mirrored`) so WSL can reach Windows `127.0.0.1`.
- Docker Engine inside WSL (or Docker Desktop with WSL integration).
- `uv` installed (`curl -LsSf https://astral.sh/uv/install.sh | sh`).
- Harbor CLI via uv: `uv tool install harbor` (tested with **harbor 0.20.0**).
- Task images are large, and some take over an hour to build the first time.
  Keep the Docker build cache between runs and leave plenty of free disk
  (we kept more than 40 GB free on the drive that holds the WSL disk).

## 2. Kernel modules + Harbor sidecar patch

Harbor's egress-control sidecar uses `table inet` + `fib daddr type local`,
which needs `nft_fib_inet`. Microsoft's WSL kernel (6.6.87.2) does not ship it,
so the evaluator fails with `Could not process rule: No such file or directory`.

```bash
# load the IPv4 fib modules now and at every boot
printf 'nft_fib\nnft_fib_ipv4\n' | sudo tee /etc/modules-load.d/ple-nft-fib.conf
sudo modprobe nft_fib nft_fib_ipv4
# switch the sidecar to `table ip` (re-run after every harbor reinstall/upgrade)
bash scripts/patch_harbor_sidecar.sh
```

The sidecar image tag is content-hashed, so Harbor rebuilds it automatically
after the patch.

## 3. Kit, model proxy and a run

```bash
mkdir -p ~/ple && cd ~/ple
git clone https://github.com/google-research/ple.git
git clone https://github.com/<you>/ple-harness.git
cd ple
# model proxy on :4000, backed by Vertex AI in your own Google Cloud project
gcloud auth application-default login
export VERTEXAI_PROJECT=<your-gcp-project> MODEL_PROXY_KEY=$(openssl rand -hex 24)
kit/model_proxy/start.sh &
```

Copy `local.env.example` to `~/ple/ple/local.env` (chmod 600, never commit) and fill it in. Then:

```bash
uv run python -m kit check ../ple-harness --env-file local.env
uv run python eval/run.py ../ple-harness --env-file local.env --tasks les-mesh-resolution --trials 1
uv run python -m kit artifacts ../ple-harness
```

Results land in `~/ple/ple/runs/<entry>-<timestamp>/`. If a task never starts
because its image build passed the runner's 60-minute limit, build the image once
without a limit and run the task again.
