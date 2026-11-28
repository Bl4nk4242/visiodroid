// Fichier de configuration du projet Android "visiodroid".
// Il indique à Gradle (l'outil de compilation) où télécharger les bibliothèques
// et quels modules font partie du projet.

pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "visiodroid"

// Un seul module : l'application elle-même (dossier app/).
include(":app")
