plugins {
    id("com.android.application")
}

android {
    namespace = "app.homehub.launcher"
    compileSdk = 34

    defaultConfig {
        applicationId = "app.homehub.launcher"
        minSdk = 26
        targetSdk = 30
        versionCode = 1
        versionName = "0.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
