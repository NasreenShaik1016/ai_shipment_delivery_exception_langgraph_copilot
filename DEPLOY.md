# Deploy the demo to Azure Container Apps (PowerShell)

Put `api.py`, `Dockerfile` and `.dockerignore` in the project root.
Check that `.dockerignore` lists `.env`, and that your sample data folder is not excluded.

## 1. Test locally

```powershell
pip install fastapi "uvicorn[standard]"
$env:DEMO_API_KEY = "test"
uvicorn api:app
```

In a second window:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/shipments/SHP-003 -Headers @{ "X-API-Key" = "test" } | ConvertTo-Json -Depth 5
```

## 2. Create the app (the first build can take a while)

```powershell
$RG = "rg-delivery-demo"
$APP = "delivery-copilot"

az containerapp up --name $APP --resource-group $RG --location southcentralus --source . --ingress external --target-port 8000
```

## 3. Add the keys and size the app

```powershell
$OPENAI = Read-Host "OpenAI API key"
$DEMO = [guid]::NewGuid().ToString("N")

az containerapp secret set -n $APP -g $RG --secrets openai-key=$OPENAI demo-key=$DEMO
az containerapp update -n $APP -g $RG --cpu 2 --memory 4Gi --min-replicas 1 --max-replicas 1 --set-env-vars OPENAI_API_KEY=secretref:openai-key DEMO_API_KEY=secretref:demo-key DEC_ENVIRONMENT=dev DEC_LOG_LEVEL=INFO LANGCHAIN_TRACING_V2=false
```

If your `.env` has a value for `OPENAI_API_BASE`, add it too:

```powershell
az containerapp update -n $APP -g $RG --set-env-vars OPENAI_API_BASE=<your-base-url>
```

## 4. Call it

```powershell
$FQDN = az containerapp show -n $APP -g $RG --query properties.configuration.ingress.fqdn -o tsv
Invoke-RestMethod -Method Post -Uri "https://$FQDN/shipments/SHP-003" -Headers @{ "X-API-Key" = $DEMO } | ConvertTo-Json -Depth 5
"Your demo key: $DEMO"
```

The interactive page is at `https://<FQDN>/docs`.

## If something fails

```powershell
az containerapp logs show -n $APP -g $RG --tail 100
```

- `TasksOperationsNotAllowed` during step 2: your subscription can't build in Azure. Build the image with Docker Desktop and push it to a registry instead.
- A package fails to install in the build: change the first Dockerfile line to `python:3.12-slim`.

## After the demo

The running instance costs money. Delete everything in this demo's resource group:

```powershell
az group delete --name $RG
```
