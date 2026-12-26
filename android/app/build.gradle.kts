import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

// The signing key lives outside the repo. Without it, a release build is unsigned.
val signingDir = File(System.getenv("CCU_ANDROID_SIGNING") ?: "${System.getProperty("user.home")}/.ccu-android-signing")
val signing = Properties().apply {
    signingDir.resolve("signing.properties").takeIf { it.isFile }?.inputStream()?.use(::load)
}

android {
    namespace = "dev.ccu.phone"
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }
    buildToolsVersion = "37.0.0"

    defaultConfig {
        applicationId = "dev.ccu.phone"
        minSdk = 28
        targetSdk = 37
        versionCode = 30000
        versionName = "0.3.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    if (signing.isNotEmpty()) {
        signingConfigs.create("release") {
            storeFile = signingDir.resolve(signing.getProperty("storeFile"))
            storePassword = signing.getProperty("storePassword")
            keyAlias = signing.getProperty("keyAlias")
            keyPassword = signing.getProperty("keyPassword")
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.findByName("release")
            // Off until a shrunk build has been tried on a real phone.
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    // The list of dependencies in the APK is only readable by Google.
    dependenciesInfo {
        includeInApk = false
        includeInBundle = false
    }

    testOptions {
        unitTests {
            isIncludeAndroidResources = true
            all {
                it.maxHeapSize = "2g"
                it.systemProperty("ccu.repo", rootDir.parentFile.absolutePath)
                // Some tests compare the app's words with these.
                it.inputs.files(rootDir.parentFile.resolve("ui/test/titles.json"), rootDir.parentFile.resolve("ui/js/view.js"))
                it.systemProperty("ccu.shots", layout.buildDirectory.dir("shots").get().asFile.absolutePath)
                it.systemProperty("robolectric.graphicsMode", "NATIVE")
                it.testLogging { events("passed", "failed", "skipped"); exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL }
            }
        }
    }
}

/** Copies the shared web UI (../../ui) into the assets, without its development and test files. */
abstract class CopyWebUi : DefaultTask() {
    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val files: ConfigurableFileCollection

    @get:Internal
    abstract val from: DirectoryProperty

    @get:OutputDirectory
    abstract val out: DirectoryProperty

    @get:Inject
    abstract val fs: FileSystemOperations

    @TaskAction
    fun run() {
        val target = out.get().dir("ui")
        fs.delete { delete(out) }
        target.asFile.mkdirs()
        if (from.file("index.html").get().asFile.isFile) {
            fs.copy {
                from(files.asFileTree)
                into(target)
            }
        } else {
            logger.warn("ccu: ui/index.html is missing, so this build has a placeholder screen")
            target.file("index.html").asFile.writeText(
                "<!doctype html><meta charset=utf-8><title>ccu</title><p>This build has no web UI in it.</p>")
        }
    }
}

val copyWebUi = tasks.register<CopyWebUi>("copyWebUi") {
    val ui = rootProject.layout.projectDirectory.dir("../ui")
    from.set(ui)
    files.from(fileTree(ui) {
        exclude("**/dev-host.js", "**/dev.html", "**/test/**", "**/tests/**", "**/*.test.js", "**/node_modules/**",
            "**/package*.json", "**/*.md", "**/.*")
    })
}

androidComponents {
    onVariants { it.sources.assets?.addGeneratedSourceDirectory(copyWebUi, CopyWebUi::out) }
}

dependencies {
    implementation(platform(libs.compose.bom))
    implementation(libs.activity.compose)
    implementation(libs.appcompat)
    implementation(libs.biometric)
    implementation(libs.camera.camera2)
    implementation(libs.camera.lifecycle)
    implementation(libs.camera.view)
    implementation(libs.compose.material3)
    implementation(libs.compose.ui)
    implementation(libs.core.ktx)
    implementation(libs.coroutines.android)
    implementation(libs.lifecycle.runtime.compose)
    implementation(libs.lifecycle.viewmodel.compose)
    implementation(libs.okhttp)
    implementation(libs.webkit)
    implementation(libs.zxing.core)

    testImplementation(platform(libs.compose.bom))
    testImplementation(libs.compose.ui.test)
    testImplementation(libs.coroutines.test)
    testImplementation(libs.junit)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.okhttp.tls)
    testImplementation(libs.robolectric)

    // On a phone or an emulator: gradlew connectedDebugAndroidTest
    androidTestImplementation(libs.junit)
    androidTestImplementation(libs.test.core)
    androidTestImplementation(libs.test.ext.junit)
    androidTestImplementation(libs.test.runner)
}
