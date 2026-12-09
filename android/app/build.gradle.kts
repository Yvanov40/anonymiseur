import java.io.File

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Même numéro de version que l'application pour ordinateur (version.py, « … - v44 »)
val numero = Regex("""- v(\d+)""").find(rootProject.file("../version.py").readText())!!.groupValues[1].toInt()
// Signature : clé fournie par la fabrication GitHub (secret), sinon clé de débogage (essais)
val cle = System.getenv("LIASSE_CLE")?.let { File(it) }?.takeIf { it.exists() }

android {
    namespace = "fr.liasse.mobile"
    compileSdk = 35

    defaultConfig {
        applicationId = "fr.liasse.mobile"
        minSdk = 26
        targetSdk = 35
        versionCode = numero
        versionName = "v$numero"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (cle != null) {
            create("liasse") {
                storeFile = cle
                storePassword = System.getenv("LIASSE_CLE_MDP")
                keyAlias = "liasse"
                keyPassword = System.getenv("LIASSE_CLE_MDP")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // téléphones et tablettes (ARM) seulement : deux fois plus léger (les essais, eux, tournent sur x86)
            ndk {
                abiFilters += listOf("arm64-v8a", "armeabi-v7a")
            }
            signingConfig = if (cle != null) signingConfigs.getByName("liasse") else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
    packaging {
        resources {
            excludes += setOf("org/bouncycastle/pqc/**", "META-INF/DEPENDENCIES", "META-INF/LICENSE*", "META-INF/NOTICE*", "META-INF/*.kotlin_module")
        }
    }
}

dependencies {
    val bom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(bom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    // texte et position de chaque mot des PDF
    implementation("com.tom-roush:pdfbox-android:2.0.27.0")
    // lecture des scans (OCR) sur le téléphone, modèle inclus : aucune connexion
    implementation("com.google.mlkit:text-recognition:16.0.1")
    implementation("androidx.core:core-ktx:1.13.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test:core:1.6.1")
}
