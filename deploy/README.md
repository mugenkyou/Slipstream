# Slipstream on EC2

Use only `us-west-2` or `us-east-1`. The provisioning script creates one Amazon Linux 2023 `t3.medium` with an encrypted 24 GiB root disk and SSH access from the operator's IPv4 address. Compose runs the backend, one LiveKit node, and a private Mem0 service. Its named volumes keep SQLite and the Mem0 index across container restarts.

## Verify AWS and start the VM

Configure an AWS CLI profile locally. If your event credentials are temporary, save the session token in the same profile. The EC2 instance needs no AWS CLI credentials for this stack.

```powershell
.\tools\aws.bat sts get-caller-identity --region us-west-2 --profile slipstream
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\slipstream-ec2"
.\deploy\ec2.ps1 -Region us-west-2 -Profile slipstream -SshCidr "YOUR_PUBLIC_IPV4/32" -PublicKeyPath "$env:USERPROFILE\.ssh\slipstream-ec2.pub"
```

The script reuses a tagged VM if it finds one. EC2, its IPv4 address, and retained storage can incur charges. Use the AWS console or CLI to stop resources when no longer needed.

## Upload and run

With the generated key at `backend/data/ec2/slipstream-operator`, run the publisher from the repository root. It uses the saved OpenAI key and creates the stack's app, Mem0, and LiveKit secrets locally. The AWS credentials stay on the workstation.

```powershell
.\backend\.venv\Scripts\python.exe deploy/publish.py --host VM_IP --region us-west-2
```

For a manual deployment, use the steps below.

Bundle the source and configuration templates. Transfer the bundle over SSH. Keep provider keys and AWS credentials out of the archive.

```powershell
tar -czf slipstream-cloud.tar.gz backend/Dockerfile backend/Dockerfile.voice backend/.dockerignore backend/requirements.txt backend/requirements-voice.txt backend/voice_agent.py backend/app backend/eval/results deploy/Dockerfile.mem0 deploy/.dockerignore deploy/mem0_service.py deploy/compose.yaml deploy/livekit.yaml deploy/Caddyfile deploy/.env.example
scp -i "$env:USERPROFILE\.ssh\slipstream-ec2" slipstream-cloud.tar.gz ec2-user@VM_IP:~/
ssh -i "$env:USERPROFILE\.ssh\slipstream-ec2" ec2-user@VM_IP
```

On the VM, wait for cloud-init to finish, unpack the bundle, and create an owner-readable environment file.

```bash
cloud-init status --wait
mkdir -p ~/slipstream
tar -xzf ~/slipstream-cloud.tar.gz -C ~/slipstream
cd ~/slipstream
umask 077
cp deploy/.env.example deploy/stack.env
chmod 600 deploy/stack.env
vi deploy/stack.env
docker compose --env-file deploy/stack.env -f deploy/compose.yaml up -d --build
docker compose --env-file deploy/stack.env -f deploy/compose.yaml ps
curl --fail http://127.0.0.1:8080/health
```

Set the OpenAI key and generate distinct values for `APP_TOKEN`, `MEM0_TOKEN`, and `LIVEKIT_API_SECRET` with `openssl rand -hex 32`. Set `AWS_REGION` to the selected region. SQLite remains the source of truth. Mem0 indexes explicit, active, non-sensitive user facts as a fallback for memory questions. It uses the OpenAI embedding provider in this setup. Keep both data volumes when moving or backing up the stack.

## Open the app and pair Slipstream bar

For the initial private deployment, forward the app port to your workstation.

```powershell
ssh -N -i "$env:USERPROFILE\.ssh\slipstream-ec2" -L 18080:127.0.0.1:8080 ec2-user@VM_IP
```

Open `http://127.0.0.1:18080/app2/?token=APP_TOKEN` with the token from the VM environment file. Run the existing desktop companion with `SLIPSTREAM_URL=http://127.0.0.1:18080` and the same `APP_TOKEN` in its environment. The **Slipstream bar** switch is at the top left of Talk. It controls the connected Windows bar while keeping the same session on the server.

## Public HTTPS and live voice

The private setup supports push-to-talk. For browser or phone access over the internet, create two DNS records pointing to the VM and set `APP_DOMAIN`, `LIVEKIT_DOMAIN`, `PUBLIC_BASE_URL=https://APP_DOMAIN`, and `LIVEKIT_PUBLIC_URL=wss://LIVEKIT_DOMAIN`. Open TCP 80 and 443 in the VM security group for Caddy. Mem0 remains on the private Compose network.

To enable live media, also set `VOICE_LIVE_ENABLED=1` and `LIVEKIT_RTC_BIND=0.0.0.0`, and allow the intended clients to reach TCP 7881 and UDP 7882. Start both profiles.

```bash
docker compose --env-file deploy/stack.env -f deploy/compose.yaml --profile public --profile live up -d --build
```

The private SSH tunnel exposes the app. A full LiveKit call from outside the VM also needs reachable WebRTC media ports. Restrictive networks may require TURN with its own domain and certificate.
