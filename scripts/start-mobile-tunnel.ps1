[CmdletBinding()]
param(
    [string]$CloudflaredPath
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$runtimeDir = Join-Path $projectRoot '.mobile-runtime'
$cloudflaredExe = Join-Path $runtimeDir 'cloudflared.exe'
$stdoutLog = Join-Path $runtimeDir 'cloudflared.out.log'
$stderrLog = Join-Path $runtimeDir 'cloudflared.err.log'
$tunnelProcess = $null
$backendConfigured = $false
$locationPushed = $false
$previousPublicBase = $env:MOBILE_PUBLIC_BASE_URL

function Get-CloudflaredExecutable {
    param([string]$RequestedPath, [string]$DownloadPath)

    if ($RequestedPath) {
        $resolved = (Resolve-Path -LiteralPath $RequestedPath).Path
        if (-not (Test-Path -LiteralPath $resolved -PathType Leaf)) { throw "cloudflared introuvable : $RequestedPath" }
        return $resolved
    }
    $installed = Get-Command cloudflared.exe -ErrorAction SilentlyContinue
    if ($installed) { return $installed.Source }
    if (Test-Path -LiteralPath $DownloadPath -PathType Leaf) {
        $signature = Get-AuthenticodeSignature -FilePath $DownloadPath
        if ($signature.Status -eq 'Valid' -and $signature.SignerCertificate.Subject -match 'Cloudflare') {
            return $DownloadPath
        }
        Remove-Item -LiteralPath $DownloadPath -Force
    }

    Write-Host 'Téléchargement de cloudflared depuis les releases officielles Cloudflare…'
    Invoke-WebRequest -Uri 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile $DownloadPath
    $signature = Get-AuthenticodeSignature -FilePath $DownloadPath
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Cloudflare') {
        Remove-Item -LiteralPath $DownloadPath -Force -ErrorAction SilentlyContinue
        throw "La signature Authenticode de cloudflared n’est pas valide (état : $($signature.Status)). Téléchargement refusé."
    }
    return $DownloadPath
}

try {
    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) { throw 'Docker Desktop et docker.exe sont requis.' }
    if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.env') -PathType Leaf)) {
        throw 'Le fichier .env est absent. Copiez .env.example vers .env et renseignez les valeurs requises.'
    }
    Push-Location $projectRoot
    $locationPushed = $true
    New-Item -ItemType Directory -Path $runtimeDir -Force | Out-Null
    docker info *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Le daemon Docker ne répond pas. Démarrez Docker Desktop puis relancez ce script.' }

    $certDir = Join-Path $projectRoot 'ops/mobile-certs'
    $certFile = Join-Path $certDir 'server.crt'
    $keyFile = Join-Path $certDir 'server.key'
    $certExists = Test-Path -LiteralPath $certFile -PathType Leaf
    $keyExists = Test-Path -LiteralPath $keyFile -PathType Leaf
    if ($certExists -xor $keyExists) { throw 'Un seul des fichiers server.crt/server.key existe. Restaurez la paire LAN complète ou déplacez-la manuellement avant de relancer.' }
    if (-not $certExists) {
        New-Item -ItemType Directory -Path $certDir -Force | Out-Null
        $certMount = $certDir.Replace('\', '/')
        docker run --rm --volume "${certMount}:/certs" alpine/openssl req -x509 -newkey rsa:2048 -nodes `
            -keyout /certs/server.key -out /certs/server.crt -days 3650 -subj '/CN=Vistara LAN'
        if ($LASTEXITCODE -ne 0) { throw 'La création du certificat local Nginx a échoué.' }
        Write-Host 'Certificat auto-signé LAN créé localement; il ne sera pas envoyé au téléphone.'
    }

    $env:MOBILE_PUBLIC_BASE_URL = ''
    Write-Host 'Démarrage du backend privé et de Nginx (mobile uniquement)…'
    docker compose --profile mobile up -d --build backend mobile_gateway
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose n’a pas démarré le backend et Nginx.' }

    $exe = Get-CloudflaredExecutable -RequestedPath $CloudflaredPath -DownloadPath $cloudflaredExe
    Remove-Item -LiteralPath $stdoutLog, $stderrLog -Force -ErrorAction SilentlyContinue

    # cloudflared uses its loopback origin address as the origin Host. The backend
    # separately checks the browser Origin against the configured public URL.
    $arguments = @('tunnel', '--no-autoupdate', '--url', 'http://127.0.0.1:8080', '--http-host-header', '127.0.0.1:8080')
    $tunnelProcess = Start-Process -FilePath $exe -ArgumentList $arguments -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog

    $publicUrl = $null
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline -and -not $publicUrl) {
        if ($tunnelProcess.HasExited) {
            $details = (Get-Content -LiteralPath $stderrLog, $stdoutLog -ErrorAction SilentlyContinue | Select-Object -Last 20) -join "`n"
            throw "cloudflared s’est arrêté avant de fournir une URL.`n$details"
        }
        $logText = (Get-Content -LiteralPath $stdoutLog, $stderrLog -ErrorAction SilentlyContinue) -join "`n"
        if ($logText -match 'https://([a-z0-9-]+\.trycloudflare\.com)') {
            $publicUrl = "https://$($Matches[1].ToLowerInvariant())"
        } else {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $publicUrl) { throw "Aucune URL Quick Tunnel reçue après 90 secondes. Consultez $stderrLog et $stdoutLog." }

    # cloudflared supplies the incoming hostname to the origin as Host. The URL is
    # ephemeral, so configure it in the backend process environment and recreate
    # only that container. Compose volumes and data are left intact.
    $env:MOBILE_PUBLIC_BASE_URL = $publicUrl
    docker compose --profile mobile up -d --no-deps --force-recreate backend
    if ($LASTEXITCODE -ne 0) { throw 'Le backend n’a pas pu redémarrer avec MOBILE_PUBLIC_BASE_URL.' }
    $backendConfigured = $true

    Write-Host ''
    Write-Host "Tunnel actif : $publicUrl" -ForegroundColor Green
    Write-Host 'Le backend FastAPI reste privé sur 127.0.0.1:8000.'
    Write-Host 'Ouvrez http://127.0.0.1:8000, choisissez « Ligne d’inspection », puis « Connecter mon téléphone ».'
    Write-Host 'Le QR code inclura cette URL publique et un jeton valable 15 minutes.'
    Write-Host 'Appuyez sur Entrée pour arrêter le tunnel et restaurer le backend en mode LAN.'
    [void](Read-Host)
} catch {
    Write-Error $_
} finally {
    if ($tunnelProcess -and -not $tunnelProcess.HasExited) {
        Stop-Process -Id $tunnelProcess.Id -Force -ErrorAction SilentlyContinue
        try { $tunnelProcess.WaitForExit(5000) } catch { }
    }
    $env:MOBILE_PUBLIC_BASE_URL = $previousPublicBase
    if ($backendConfigured) {
        Push-Location $projectRoot
        try {
            docker compose --profile mobile up -d --no-deps --force-recreate backend
            if ($LASTEXITCODE -ne 0) { Write-Warning 'Le backend n’a pas été restauré automatiquement; redémarrez-le avec docker compose --profile mobile up -d --no-deps --force-recreate backend.' }
        } finally { Pop-Location }
    }
    if ($locationPushed) { Pop-Location }
}
