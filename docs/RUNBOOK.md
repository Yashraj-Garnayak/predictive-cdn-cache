# Runbook: Azure environment

Operating procedures for the single-VM deployment defined in `infra/`.

## Overview

| Item | Value |
|---|---|
| Resources | Resource group, virtual network, public IP, network security group, one Ubuntu 24.04 VM |
| Size and region | `Standard_B2s` (2 vCPU, 4 GB) in `polandcentral` (configurable) |
| Access | Inbound ports 22, 8000, 8080, 8081 and 8082, from one allow-listed IPv4 address only; SSH key authentication |
| Cost control | Automatic shutdown daily at 23:00 (W. Europe time); `make infra-stop` deallocates on demand |
| Estimated cost | About €35 per month if running continuously; about €5 per month while deallocated (disk and IP) |

## Prerequisites

- Terraform 1.6 or later and the Azure CLI (`brew install terraform azure-cli`)
- An authenticated Azure session (`az login`)
- An SSH key pair (`ssh-keygen -t ed25519`)

## Provisioning

1. Create the variables file:
   ```bash
   cp infra/terraform.tfvars.example infra/terraform.tfvars
   ```
   Set `subscription_id` (`az account show --query id -o tsv`) and `my_ip` (`curl -s ifconfig.me`).
2. Review and apply the plan. The command asks for confirmation before applying:
   ```bash
   make infra-up
   ```
3. Wait about three minutes for first boot. cloud-init installs Docker and clones the repository.
4. Copy the datasets, which are not under version control:
   ```bash
   make infra-copy-data
   ```
5. Configure and start the services on the VM:
   ```bash
   make infra-ssh
   cd predictive-cdn-cache && cp .env.example .env   # then set the values
   docker compose up -d --build
   ```
6. Verify from the workstation:
   ```bash
   make smoke HOST=<public-ip>
   ```

## Daily operation

| Task | Command |
|---|---|
| Start the VM | `make infra-start` |
| Stop and deallocate the VM | `make infra-stop` |
| Open a shell on the VM | `make infra-ssh` |
| Allow a new client IP | Update `my_ip` in `infra/terraform.tfvars`, then `make infra-up` (only the firewall rules change) |

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| Edges return HTTP 502 | Origin is down | `docker compose ps`, `docker compose logs origin`, restart the service |
| Replay reports `FAIL ... differs` | The edge service no longer matches the validated policy | Treat as a defect; redeploy the last known good image tag |
| Origin serves only 1 KB objects | Size table not found (`/health` shows `"objects": 0`) | Check the data mount and that `ORIGIN_REGION` matches the replay `--region` |
| Connection timeouts from the workstation | Client IP changed | Update `my_ip` and run `make infra-up` |

## Credential rotation

1. Revoke and reissue the credential at its provider (for example, the Docker Hub access token).
2. Update `.env` on the VM.
3. Restart the affected services: `docker compose up -d`.

## Decommissioning

```bash
make infra-down
```

This removes every resource created by Terraform. Source code and datasets are unaffected.
