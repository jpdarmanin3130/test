plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// El numero de build de CI es el versionCode, y CI etiqueta el release como
// "aa-doctor-v<numero>". Al coincidir ambos, el actualizador puede leer la etiqueta
// del ultimo release y compararla con BuildConfig.VERSION_CODE sin metadatos extra.
// En local, sin la propiedad, vale 1.
val appVersionCode = (project.findProperty("appVersionCode") as String?)?.toIntOrNull() ?: 1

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
        versionCode = appVersionCode
        versionName = "1.3.$appVersionCode"
    }

    buildFeatures {
        buildConfig = true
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
