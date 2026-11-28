// Réglages de compilation de l'application Visiodroid.

plugins {
    id("com.android.application")
}

android {
    // Identifiant interne de l'app (ne plus le changer une fois installée).
    namespace = "fr.visiodroid"
    compileSdk = 37

    defaultConfig {
        applicationId = "fr.visiodroid"
        minSdk = 26          // Android 8.0 minimum
        targetSdk = 37
        versionCode = 10
        versionName = "0.9.1"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
}

dependencies {
    // CameraX : la bibliothèque officielle et simple pour utiliser la caméra.
    val versionCameraX = "1.7.0"
    implementation("androidx.camera:camera-camera2:$versionCameraX")   // moteur caméra
    implementation("androidx.camera:camera-lifecycle:$versionCameraX") // arrêt/reprise automatiques
    implementation("androidx.camera:camera-view:$versionCameraX")      // aperçu à l'écran

    // Bases d'une application Android moderne (écran, permissions).
    implementation("androidx.activity:activity:1.13.0")
    implementation("androidx.core:core:1.19.1")
}
