# Runbook: the Azure VM

**Cost:** one B2s VM in polandcentral costs about €35 a month if it runs nonstop. It switches itself off at 23:00 every night, and `make infra-stop` stops it any time. While it's off you only pay for the disk and the IP, roughly €5 a month. Your budget alert is set at €10.

## First time
1. `brew install terraform azure-cli`, then `az login`.
2. `cp infra/terraform.tfvars.example infra/terraform.tfvars`, then fill in your subscription ID (`az account show --query id -o tsv`) and your IP (`curl -s ifconfig.me`).
3. If you have no SSH key yet: `ssh-keygen -t ed25519`.
4. Run `make infra-up`. It shows the plan and asks before it creates anything.
5. Wait about 3 minutes for first boot (Docker gets installed and the repo cloned), then run `make infra-copy-data`.
6. Run `make infra-ssh`, then on the VM: `cd predictive-cdn-cache`, `cp .env.example .env` (fill it in), and `docker compose up -d --build`.
7. From your Mac: `make smoke HOST=<vm ip>`. Jenkins is at `http://<vm ip>:8080`.

## Every day
- Start: `make infra-start`. Stop: `make infra-stop`.
- If your home IP changes, update `my_ip` in `terraform.tfvars` and run `make infra-up` again. Only the firewall rule changes.

## When something breaks
- **Edges return 502:** the origin is down. Check `docker compose ps` and `docker compose logs origin`.
- **The replay says "FAIL ... differs":** the edge service and the in-memory policy disagree. That's a real bug. Roll back by redeploying the last good image tag.
- **A credential leaked:** rotate the token on Docker Hub, update `.env` on the VM, then restart Jenkins. casc.yaml reads it again on start.

## Tear down
`make infra-down` deletes everything Terraform created. Your code and data stay on your Mac.
