plugins {
    id("org.jetbrains.kotlin.jvm")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    jvmToolchain(17)
}

dependencies {
    testImplementation("junit:junit:4.13.2")
}

tasks.test {
    useJUnit()
    // Test data lives on disk, not the classpath: golden vectors in ../spec,
    // parity scenes in src/test/resources (read as files for dir listing).
    systemProperty("prism8.specDir", projectDir.resolve("../spec").absolutePath)
    systemProperty("prism8.testRes", projectDir.resolve("src/test/resources").absolutePath)
    testLogging {
        events("failed", "skipped")
        showStackTraces = true
        exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL
    }
}
