plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.openspeakereq"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.openspeakereq"
        minSdk = 28
        targetSdk = 35
        versionCode = 20103
        versionName = "2.1.3"
    }

    buildFeatures {
        buildConfig = true
    }

    flavorDimensions += "distribution"

    productFlavors {
        create("foss") {
            dimension = "distribution"
            applicationIdSuffix = ".foss"
            buildConfigField("String", "DISTRIBUTION_CHANNEL", "\"foss\"")
            resValue("string", "app_distribution_label", "OpenSpeaker EQ (FOSS)")
        }
        create("store") {
            dimension = "distribution"
            buildConfigField("String", "DISTRIBUTION_CHANNEL", "\"store\"")
            resValue("string", "app_distribution_label", "OpenSpeaker EQ")
        }
    }

    dependenciesInfo {
        // Deshabilita el bloque de metadatos de dependencias encriptado de Google (requisito F-Droid)
        includeInApk = false
        includeInBundle = false
    }

    signingConfigs {
        create("release") {
            val storeFilePath = project.findProperty("android.injected.signing.store.file")?.toString()
                ?: System.getenv("ANDROID_KEYSTORE_PATH")
            if (!storeFilePath.isNullOrBlank()) {
                storeFile = file(storeFilePath)
                storePassword = project.findProperty("android.injected.signing.store.password")?.toString()
                    ?: System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = project.findProperty("android.injected.signing.key.alias")?.toString()
                    ?: System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = project.findProperty("android.injected.signing.key.password")?.toString()
                    ?: System.getenv("ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            val hasReleaseSigning = !project.findProperty("android.injected.signing.store.file")?.toString().isNullOrBlank() ||
                !System.getenv("ANDROID_KEYSTORE_PATH").isNullOrBlank()
            if (hasReleaseSigning) {
                signingConfig = signingConfigs.getByName("release")
            }
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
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
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
}
