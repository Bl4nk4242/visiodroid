// Fichier de compilation "racine" : il déclare seulement la version du plugin
// Android (AGP). Les réglages de l'application sont dans app/build.gradle.kts.
//
// AGP 9 compile le Kotlin tout seul : pas besoin du plugin Kotlin séparé.

plugins {
    id("com.android.application") version "9.5.2" apply false
}
