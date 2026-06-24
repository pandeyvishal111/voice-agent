# Azure A100 VM Deployment

Target VM:

```text
resource group: provaantech-poc-rg
vm name:        ultravox-a100-1
username:       azureuser
public ip:      20.46.170.186
nsg:            ultravox-a100-1-nsg
repo:           https://dev.azure.com/azureai0051/_git/utravoxai
```

The VM-specific compose override uses:

```text
model mount: /mnt/models/llama3 -> /models:ro
HF cache:    /mnt/extradisk/hfcache -> /cache
API:         http://20.46.170.186:8080
WS demo:     http://20.46.170.186:4000/voice-assistant.html
HTTPS demo:  https://20.46.170.186/
```

## Open NSG Ports

Run from Azure Cloud Shell or a workstation with Azure CLI:

```bash
RG="provaantech-poc-rg"
NSG="ultravox-a100-1-nsg"

az network nsg rule create -g "$RG" --nsg-name "$NSG" -n allow-http-80 \
  --priority 1101 --access Allow --direction Inbound --protocol Tcp \
  --source-address-prefixes Internet --source-port-ranges '*' \
  --destination-address-prefixes '*' --destination-port-ranges 80

az network nsg rule create -g "$RG" --nsg-name "$NSG" -n allow-https-443 \
  --priority 1102 --access Allow --direction Inbound --protocol Tcp \
  --source-address-prefixes Internet --source-port-ranges '*' \
  --destination-address-prefixes '*' --destination-port-ranges 443

az network nsg rule create -g "$RG" --nsg-name "$NSG" -n allow-demo-ws-4000 \
  --priority 1103 --access Allow --direction Inbound --protocol Tcp \
  --source-address-prefixes Internet --source-port-ranges '*' \
  --destination-address-prefixes '*' --destination-port-ranges 4000

az network nsg rule create -g "$RG" --nsg-name "$NSG" -n allow-api-8080 \
  --priority 1104 --access Allow --direction Inbound --protocol Tcp \
  --source-address-prefixes Internet --source-port-ranges '*' \
  --destination-address-prefixes '*' --destination-port-ranges 8080
```

If the NSG already has an inbound allow rule for one of these ports, reuse the existing rule instead of creating another rule with the same priority.

## Deploy Over SSH

SSH to the VM:

```bash
ssh azureuser@20.46.170.186
```

Clone or update the repo, then run the deploy script:

```bash
cd /home/azureuser

if [ ! -d utravoxai/.git ]; then
  git clone https://dev.azure.com/azureai0051/_git/utravoxai utravoxai
fi

cd utravoxai
git pull --ff-only

export HF_TOKEN="<your-hugging-face-token>"
bash deploy-azure-vm.sh
```

If `/home/azureuser/utravoxai/.env` already contains `HF_TOKEN=...`, the export line is optional.

## Deploy With Azure Run Command

Use this when SSH is not convenient. Run it from Azure Cloud Shell after replacing the token placeholder:

```bash
RG="provaantech-poc-rg"
VM="ultravox-a100-1"

az vm run-command invoke \
  --resource-group "$RG" \
  --name "$VM" \
  --command-id RunShellScript \
  --scripts '
set -e
cd /home/azureuser
if [ ! -d utravoxai/.git ]; then
  git clone https://dev.azure.com/azureai0051/_git/utravoxai utravoxai
fi
cd utravoxai
git pull --ff-only
export HF_TOKEN="<your-hugging-face-token>"
bash deploy-azure-vm.sh
'
```

## Deploy With Azure DevOps Pipeline

The repo includes [azure-pipelines.yml](azure-pipelines.yml). It uses a Microsoft-hosted `ubuntu-latest` agent, opens the VM NSG ports, then runs deployment on `ultravox-a100-1` with `az vm run-command`.

Before running it:

1. Create an Azure Resource Manager service connection named `ultravox-a100-service-connection`, or edit `azureServiceConnection` in `azure-pipelines.yml`.
2. Add a secret pipeline variable named `HF_TOKEN`.
3. Enable pipeline access to the OAuth token so the VM can pull this Azure Repos Git repo during deployment.
4. Make sure the service connection can manage the VM and NSG in `provaantech-poc-rg`.

The pipeline deploys the branch that triggered it. On the VM it uses:

```bash
docker compose -f docker-compose.yml -f docker-compose.vm.yml up -d --build
```

The Azure DevOps token is only used for `git fetch/clone`; the script resets the VM repo remote back to the clean repo URL afterward.

## Verify

From your laptop:

```bash
curl http://20.46.170.186:8080/health
curl -k https://20.46.170.186/health
```

Open the demo:

```text
https://20.46.170.186/
```

For remote microphone access, use HTTPS. The deploy script creates a self-signed certificate if `certs/cert.pem` and `certs/key.pem` are missing, so the browser will show a certificate warning unless you install a trusted certificate.

## Operations

On the VM:

```bash
cd /home/azureuser/utravoxai

docker compose -f docker-compose.yml -f docker-compose.vm.yml ps
docker compose -f docker-compose.yml -f docker-compose.vm.yml logs -f ultravox
docker compose -f docker-compose.yml -f docker-compose.vm.yml logs -f ws-proxy
docker compose -f docker-compose.yml -f docker-compose.vm.yml logs -f nginx
```

To redeploy after pushing code:

```bash
cd /home/azureuser/utravoxai
git pull --ff-only
bash deploy-azure-vm.sh
```
