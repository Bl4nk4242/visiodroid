# Crée un raccourci « Visiodroid » sur le Bureau, qui ouvre l'interface
# graphique sans fenêtre noire de console.
#
# Utilisation (une seule fois), dans PowerShell :
#     powershell -ExecutionPolicy Bypass -File C:\Visiodroid\pc\windows\creer-raccourci.ps1

$dossierPc = Split-Path -Parent $PSScriptRoot          # le dossier pc\
$interface = Join-Path $dossierPc 'interface.py'

# pythonw / pyw lancent Python sans console. On prend le premier trouvé.
$lanceur = $null
foreach ($nom in 'pyw', 'pythonw') {
    $commande = Get-Command $nom -ErrorAction SilentlyContinue
    if ($commande) { $lanceur = $commande.Source; break }
}
if (-not $lanceur) {
    Write-Error "Python introuvable (ni pyw ni pythonw). Installe Python, puis relance ce script."
    exit 1
}

$bureau = [Environment]::GetFolderPath('Desktop')
$raccourci = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $bureau 'Visiodroid.lnk'))
$raccourci.TargetPath = $lanceur
$raccourci.Arguments = "`"$interface`""
$raccourci.WorkingDirectory = $dossierPc
$raccourci.Description = "Visiodroid : le telephone comme webcam"
$raccourci.Save()

Write-Host "Raccourci cree sur le Bureau : Visiodroid"
