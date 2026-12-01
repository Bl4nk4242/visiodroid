# Fabrique le programme Windows de Visiodroid (avec tout ce qu'il faut à
# l'intérieur : plus besoin d'installer Python pour l'utiliser), sous deux formes :
#   - pc\dist\Visiodroid\Visiodroid.exe et son dossier, plus la même chose en
#     archive : pc\dist\Visiodroid-windows.zip (démarre plus vite) ;
#   - pc\dist\Visiodroid-windows.exe : un seul fichier, rien à décompresser
#     (recette : visiodroid-un-fichier.spec).
# Les deux contiennent la caméra virtuelle Visiodroid (pc\windows\camera) et
# son outil d'installation, lancé par le bouton « Installer… » de la fenêtre.
#
# Il faut Python sur CE PC uniquement (celui qui fabrique le .exe), et, pour la
# caméra Visiodroid, les « Build Tools » de Visual Studio 2022 (C++) et CMake.
# Utilisation, dans PowerShell :
#     powershell -ExecutionPolicy Bypass -File pc\windows\construire-exe.ps1
#     (depuis PowerShell ouvert dans le dossier du projet)

$ErrorActionPreference = 'Stop'
$dossierPc = Split-Path -Parent $PSScriptRoot          # le dossier pc\
Set-Location $dossierPc

Write-Host "1/5 Outils necessaires (PyInstaller et bibliotheques de Visiodroid)..."
py -m pip install --upgrade --quiet pyinstaller -r requirements.txt
if ($LASTEXITCODE -ne 0) { Write-Error "Installation impossible (connexion Internet ?)"; exit 1 }

Write-Host "2/5 Camera virtuelle Visiodroid (module C++)..."
$camera = Join-Path $PSScriptRoot 'camera'
$fabricationCamera = Join-Path $camera 'build'
$fichiersCamera = @('VisiodroidCam.dll', 'VisiodroidCamera.exe') |
    ForEach-Object { Join-Path $fabricationCamera "Release\$_" }
$ajoutsCamera = @()
if (Get-Command cmake -ErrorAction SilentlyContinue) {
    cmake -S $camera -B $fabricationCamera -G "Visual Studio 17 2022" -A x64 | Out-Null
    if ($LASTEXITCODE -eq 0) { cmake --build $fabricationCamera --config Release | Out-Null }
    if ($LASTEXITCODE -ne 0) { Write-Error "La fabrication de la camera a echoue (lance cmake --build a la main pour voir pourquoi)."; exit 1 }
    # Rangees dans le sous-dossier « camera » du programme.
    $ajoutsCamera = $fichiersCamera | ForEach-Object { '--add-data'; "${_};camera" }
} else {
    Write-Warning "CMake introuvable : programme fabrique SANS la camera Visiodroid (seulement OBS)."
}

Write-Host "3/5 Fabrication du programme (1 a 2 minutes)..."
# --windowed     : pas de fenetre noire de console
# --collect-all  : pyvirtualcam (lien avec la camera d'OBS) et av (decodage H.264,
#                  avec FFmpeg) contiennent des modules natifs a embarquer en entier
# --add-data     : icones, utilisees par la fenetre (et la camera Visiodroid)
# --exclude-module PIL : Pillow, parfois installe sur le PC, inutile a Visiodroid
$ico = Join-Path $dossierPc 'visiodroid.ico'
$png = Join-Path $dossierPc 'visiodroid.png'
py -m PyInstaller --noconfirm --clean --log-level WARN `
    --name Visiodroid --windowed --icon $ico `
    --add-data "${ico};." --add-data "${png};." `
    --collect-all pyvirtualcam --collect-all av @ajoutsCamera `
    --exclude-module PIL `
    --distpath dist --workpath build --specpath build `
    (Join-Path $dossierPc 'interface.py')
if ($LASTEXITCODE -ne 0) { Write-Error "La fabrication du programme a echoue (voir les messages ci-dessus)."; exit 1 }

# OpenCV livre de quoi lire des fichiers video (39 Mo) : Visiodroid n'en a pas besoin.
Get-ChildItem (Join-Path $dossierPc 'dist\Visiodroid\_internal\cv2') -Filter 'opencv_videoio_ffmpeg*.dll' |
    Remove-Item
# Fichiers Python precompiles copies avec les licences de PyAV : inutiles, et ils
# contiennent le chemin de Python sur le PC qui fabrique (nom de session Windows).
Get-ChildItem (Join-Path $dossierPc 'dist\Visiodroid\_internal') -Directory -Recurse -Filter '__pycache__' |
    Remove-Item -Recurse

# PortAudio (son) : seule la version Windows 64 bits sert (pas Mac, 32 bits, ARM ni ASIO).
Get-ChildItem (Join-Path $dossierPc 'dist\Visiodroid\_internal\_sounddevice_data\portaudio-binaries') -File |
    Where-Object Name -ne 'libportaudio64bit.dll' | Where-Object Name -ne 'README.md' | Remove-Item

# Licence de Visiodroid (GPL) et liste des composants tiers, a joindre au programme.
Copy-Item (Join-Path $dossierPc '..\LICENSE') (Join-Path $dossierPc 'dist\Visiodroid\LICENSE.txt')
Copy-Item (Join-Path $dossierPc '..\LICENCES-TIERCES.md') (Join-Path $dossierPc 'dist\Visiodroid\LICENCES-TIERCES.md')

Write-Host "4/5 Archive a partager..."
$archive = Join-Path $dossierPc 'dist\Visiodroid-windows.zip'
if (Test-Path $archive) { Remove-Item $archive }
Compress-Archive -Path (Join-Path $dossierPc 'dist\Visiodroid') -DestinationPath $archive

Write-Host "5/5 Programme en un seul fichier (1 a 2 minutes)..."
py -m PyInstaller --noconfirm --log-level WARN --distpath dist --workpath build `
    (Join-Path $PSScriptRoot 'visiodroid-un-fichier.spec')
if ($LASTEXITCODE -ne 0) { Write-Error "La fabrication du programme en un seul fichier a echoue (voir les messages ci-dessus)."; exit 1 }
$unFichier = Join-Path $dossierPc 'dist\Visiodroid-windows.exe'

Write-Host ""
Write-Host "Termine !"
Write-Host "  Programme : $dossierPc\dist\Visiodroid\Visiodroid.exe"
Write-Host "  Archive   : $archive"
Write-Host "  Un seul fichier : $unFichier"
Write-Host "Pour un raccourci sur le Bureau : windows\creer-raccourci.ps1"
