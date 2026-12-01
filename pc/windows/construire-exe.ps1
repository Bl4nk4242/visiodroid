# Fabrique le programme Windows de Visiodroid : pc\dist\Visiodroid\Visiodroid.exe
# (avec tout ce qu'il faut à l'intérieur : plus besoin d'installer Python pour
# l'utiliser), plus une archive pc\dist\Visiodroid-windows.zip à copier sur
# un autre PC.
#
# Il faut Python sur CE PC uniquement (celui qui fabrique le .exe).
# Utilisation, dans PowerShell :
#     powershell -ExecutionPolicy Bypass -File pc\windows\construire-exe.ps1
#     (depuis PowerShell ouvert dans le dossier du projet)

$ErrorActionPreference = 'Stop'
$dossierPc = Split-Path -Parent $PSScriptRoot          # le dossier pc\
Set-Location $dossierPc

Write-Host "1/3 Outils necessaires (PyInstaller et bibliotheques de Visiodroid)..."
py -m pip install --upgrade --quiet pyinstaller -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Error "Installation impossible (connexion Internet ?)"; exit 1 }

Write-Host "2/3 Fabrication du programme (1 a 2 minutes)..."
# --windowed     : pas de fenetre noire de console
# --collect-all  : pyvirtualcam (lien avec la camera d'OBS) et av (decodage H.264,
#                  avec FFmpeg) contiennent des modules natifs a embarquer en entier
# --add-data     : icones, utilisees par la fenetre
$ico = Join-Path $dossierPc 'visiodroid.ico'
$png = Join-Path $dossierPc 'visiodroid.png'
py -m PyInstaller --noconfirm --clean --log-level WARN `
    --name Visiodroid --windowed --icon $ico `
    --add-data "${ico};." --add-data "${png};." `
    --collect-all pyvirtualcam --collect-all av `
    --distpath dist --workpath build --specpath build `
    (Join-Path $dossierPc 'interface.py')
if ($LASTEXITCODE -ne 0) { Write-Error "La fabrication du programme a echoue (voir les messages ci-dessus)."; exit 1 }

# OpenCV livre de quoi lire des fichiers video (39 Mo) : Visiodroid n'en a pas besoin.
Get-ChildItem (Join-Path $dossierPc 'dist\Visiodroid\_internal\cv2') -Filter 'opencv_videoio_ffmpeg*.dll' |
    Remove-Item

# Licence de Visiodroid (GPL) et liste des composants tiers, a joindre au programme.
Copy-Item (Join-Path $dossierPc '..\LICENSE') (Join-Path $dossierPc 'dist\Visiodroid\LICENSE.txt')
Copy-Item (Join-Path $dossierPc '..\LICENCES-TIERCES.md') (Join-Path $dossierPc 'dist\Visiodroid\LICENCES-TIERCES.md')

Write-Host "3/3 Archive a partager..."
$archive = Join-Path $dossierPc 'dist\Visiodroid-windows.zip'
if (Test-Path $archive) { Remove-Item $archive }
Compress-Archive -Path (Join-Path $dossierPc 'dist\Visiodroid') -DestinationPath $archive

Write-Host ""
Write-Host "Termine !"
Write-Host "  Programme : $dossierPc\dist\Visiodroid\Visiodroid.exe"
Write-Host "  Archive   : $archive"
Write-Host "Pour un raccourci sur le Bureau : windows\creer-raccourci.ps1"
