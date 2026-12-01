# Cree un raccourci « Visiodroid » sur le Bureau, qui ouvre l'interface
# graphique sans fenetre noire de console.
#   - si le programme Windows a ete fabrique (dist\Visiodroid\Visiodroid.exe,
#     voir construire-exe.ps1), le raccourci l'ouvre directement ;
#   - sinon, il ouvre interface.py avec Python.
#
# Utilisation (une seule fois), dans PowerShell :
#     powershell -ExecutionPolicy Bypass -File pc\windows\creer-raccourci.ps1
#     (depuis PowerShell ouvert dans le dossier du projet)

$dossierPc = Split-Path -Parent $PSScriptRoot          # le dossier pc\
$exe = Join-Path $dossierPc 'dist\Visiodroid\Visiodroid.exe'
$bureau = [Environment]::GetFolderPath('Desktop')
$raccourci = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $bureau 'Visiodroid.lnk'))

if (Test-Path $exe) {
    $raccourci.TargetPath = $exe
    $raccourci.Arguments = ''
    $raccourci.WorkingDirectory = Split-Path -Parent $exe
    $raccourci.IconLocation = "$exe,0"
} else {
    # pythonw / pyw lancent Python sans console. On prend le premier trouve.
    $lanceur = $null
    foreach ($nom in 'pyw', 'pythonw') {
        $commande = Get-Command $nom -ErrorAction SilentlyContinue
        if ($commande) { $lanceur = $commande.Source; break }
    }
    if (-not $lanceur) {
        Write-Error "Python introuvable (ni pyw ni pythonw). Installe Python, puis relance ce script."
        exit 1
    }
    $raccourci.TargetPath = $lanceur
    $raccourci.Arguments = "`"$(Join-Path $dossierPc 'interface.py')`""
    $raccourci.WorkingDirectory = $dossierPc
    $raccourci.IconLocation = (Join-Path $dossierPc 'visiodroid.ico')
}
$raccourci.Description = "Visiodroid : le telephone comme webcam"
$raccourci.Save()

Write-Host "Raccourci cree sur le Bureau : Visiodroid -> $($raccourci.TargetPath)"
