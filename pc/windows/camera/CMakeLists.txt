# Caméra virtuelle Visiodroid pour Windows 11 (sans OBS).
#
# Produit :
#   VisiodroidCam.dll     : le module caméra, chargé par le service caméra de Windows ;
#   VisiodroidCamera.exe  : l'outil qui l'installe ou le désinstalle.
#
# Fabrication (faite aussi par pc/windows/construire-exe.ps1), depuis ce dossier :
#   cmake -S . -B build -G "Visual Studio 17 2022" -A x64
#   cmake --build build --config Release

cmake_minimum_required(VERSION 3.20)
project(VisiodroidCamera LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
# Bibliothèque C++ intégrée au module : rien d'autre à installer sur le PC.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

# (C4324 : simple remarque d'alignement venant des en-têtes WRL de Microsoft.)
add_compile_options(/utf-8 /W4 /permissive- /wd4324)
add_compile_definitions(UNICODE _UNICODE NOMINMAX)
# Même code = même fichier, octet pour octet (pas de date dedans) : Visiodroid
# compare le module installé à celui qu'il livre pour proposer une mise à jour.
add_compile_options(/Brepro)
add_link_options(/Brepro)

add_library(VisiodroidCam SHARED
    src/dll.cpp
    src/source.cpp
    src/flux.cpp
    src/mire.cpp
    src/partage.cpp
    src/VisiodroidCam.def)
target_link_libraries(VisiodroidCam PRIVATE mfplat mfuuid propsys runtimeobject)

add_executable(VisiodroidCamera outil/installation.cpp)
target_link_libraries(VisiodroidCamera PRIVATE mfplat mfsensorgroup ole32 shell32 advapi32)
# Windows demande l'accord d'un administrateur au lancement.
target_link_options(VisiodroidCamera PRIVATE "/MANIFESTUAC:level='requireAdministrator'")

# Outil de vérification du module, sans l'installer (pour les développeurs).
add_executable(VisiodroidEssai outil/essai.cpp)
target_link_libraries(VisiodroidEssai PRIVATE mf mfplat mfreadwrite mfuuid ole32)
