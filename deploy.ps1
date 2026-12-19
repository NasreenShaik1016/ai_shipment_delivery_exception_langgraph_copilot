# Deploys the demo to Azure Container Apps. Run from the project root.
$RG = "rg-delivery-demo"
$APP = "delivery-copilot"
$LOCATION = "southcentralus"

function Assert-Ok($step) {
    if ($LASTEXITCODE -ne 0) { Write-Host "FAILED: $step" -ForegroundColor Red; exit 1 }
}

foreach ($file in "api.py", "Dockerfile", ".dockerignore", "pyproject.toml") {
    if (-not (Test-Path $file)) { Write-Host "Missing $file in this folder" -ForegroundColor Red; exit 1 }
}
if (-not (Select-String -Path .dockerignore -Pattern '^\.env\s*$' -Quiet)) {
    Write-Host ".dockerignore must list .env" -ForegroundColor Red; exit 1
}

$secure = Read-Host "OpenAI API key" -AsSecureString
$OPENAI = [System.Net.NetworkCredential]::new("", $secure).Password
$BASE = Read-Host "OPENAI_API_BASE (press Enter if your .env has none)"
$DEMO = [guid]::NewGuid().ToString("N")

az account show --output none; Assert-Ok "sign in (run az login --tenant first)"
az extension add --name containerapp --upgrade; Assert-Ok "container app extension"

az containerapp up --name $APP --resource-group $RG --location $LOCATION --source . --ingress external --target-port 8000
Assert-Ok "build and create app"

az containerapp secret set -n $APP -g $RG --secrets "openai-key=$OPENAI" "demo-key=$DEMO" --output none
Assert-Ok "store keys"

$settings = @(
    "OPENAI_API_KEY=secretref:openai-key", "DEMO_API_KEY=secretref:demo-key",
    "DEC_ENVIRONMENT=dev", "DEC_LOG_LEVEL=INFO", "LANGCHAIN_TRACING_V2=false",
    "DEPLOYED_AT=$(Get-Date -Format yyyyMMddHHmmss)"
)
if ($BASE) { $settings += "OPENAI_API_BASE=$BASE" }

az containerapp update -n $APP -g $RG --cpu 2 --memory 4Gi --min-replicas 1 --max-replicas 1 --set-env-vars $settings --output none
Assert-Ok "configure app"

$FQDN = az containerapp show -n $APP -g $RG --query properties.configuration.ingress.fqdn -o tsv
Assert-Ok "get address"

Write-Host "`nDeployed: https://$FQDN/docs" -ForegroundColor Green
Write-Host "Demo API key: $DEMO"
Write-Host "Delete everything after the demo: az group delete --name $RG"
