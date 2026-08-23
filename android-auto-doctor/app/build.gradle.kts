plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.jpd.aadoctor"
    compileSdk = 35

    // Clave de firma fija, compartida por todos los builds.
    //
    // Sin esto cada runner de CI arranca sin ~/.android/debug.keystore, Gradle
    // genera uno aleatorio, y cada release sale firmado con una clave distinta.
    // Android entonces rechaza instalar una version sobre la anterior con
    // "No se instalo la app": para el sistema son apps diferentes reclamando el
    // mismo applicationId.
    //
    // La clave vive en el repo a proposito. Es una app de diagnostico que se
    // instala a mano y nunca se publica en Play Store, asi que no protege nada.
    // NO reutilizarla para ninguna app que si vaya a publicarse.
    signingConfigs {
        create("shared") {
            storeFile = file("../keystore/aadoctor.keystore")
            storePassword = "android"
            keyAlias = "aadoctor"
            keyPassword = "android"
        }
    }

    defaultConfig {
        applicationId = "com.jpd.aadoctor"
        minSdk = 26
        targetSdk = 35
        versionCode = 3
        versionName = "1.2"
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("shared")
        }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("shared")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
}
