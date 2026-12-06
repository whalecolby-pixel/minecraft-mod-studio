"""Install a Gradle wrapper into a new workspace.

The wrapper jar is bundled with the studio (modstudio/data/gradle-wrapper.jar, from the
Gradle 9.4.0 source tree). One wrapper jar works for every Gradle version: it reads
distributionUrl from gradle-wrapper.properties and downloads that Gradle on first use.
The gradlew / gradlew.bat launch scripts are small studio-written scripts that run the
jar with the JDK chosen by the studio (JAVA_HOME), so no system Gradle is needed.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

import httpx

from modstudio.core.paths import DATA_DIR, cache_dir

# Fallback if the bundled jar is missing: the jar checked into Gradle's own repo at a release tag.
WRAPPER_JAR_URL = "https://raw.githubusercontent.com/gradle/gradle/v{version}/gradle/wrapper/gradle-wrapper.jar"
BUNDLED_WRAPPER_JAR = DATA_DIR / "gradle-wrapper.jar"
DISTRIBUTION_URL = "https://services.gradle.org/distributions/gradle-{version}-bin.zip"

GRADLEW_SH = """#!/bin/sh
# Gradle wrapper launcher written by Minecraft Mod Studio.
APP_HOME=$(cd "$(dirname "$0")" && pwd -P)
if [ -n "$JAVA_HOME" ]; then
  JAVACMD="$JAVA_HOME/bin/java"
else
  JAVACMD=java
fi
exec "$JAVACMD" -Xmx64m -Xms64m $JAVA_OPTS $GRADLE_OPTS \\
  "-Dorg.gradle.appname=gradlew" \\
  -classpath "$APP_HOME/gradle/wrapper/gradle-wrapper.jar" \\
  org.gradle.wrapper.GradleWrapperMain "$@"
"""

GRADLEW_BAT = """@rem Gradle wrapper launcher written by Minecraft Mod Studio.
@if "%DEBUG%"=="" @echo off
setlocal
set APP_HOME=%~dp0
if defined JAVA_HOME (set JAVACMD=%JAVA_HOME%\\bin\\java.exe) else (set JAVACMD=java.exe)
"%JAVACMD%" -Xmx64m -Xms64m %JAVA_OPTS% %GRADLE_OPTS% "-Dorg.gradle.appname=gradlew" -classpath "%APP_HOME%gradle\\wrapper\\gradle-wrapper.jar" org.gradle.wrapper.GradleWrapperMain %*
exit /b %ERRORLEVEL%
"""


def cached_wrapper_jar(version: str) -> Path:
    if BUNDLED_WRAPPER_JAR.exists():
        return BUNDLED_WRAPPER_JAR
    target = cache_dir() / "gradle-wrapper" / f"gradle-{version}-wrapper.jar"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=60, follow_redirects=True) as client:
            response = client.get(WRAPPER_JAR_URL.format(version=version))
            response.raise_for_status()
        tmp = target.with_suffix(".part")
        tmp.write_bytes(response.content)
        tmp.replace(target)
    return target


def install_wrapper(workspace: Path, gradle_version: str, jar_source: Path | None = None) -> None:
    wrapper_dir = workspace / "gradle" / "wrapper"
    wrapper_dir.mkdir(parents=True, exist_ok=True)
    (wrapper_dir / "gradle-wrapper.properties").write_text(
        "distributionBase=GRADLE_USER_HOME\n"
        "distributionPath=wrapper/dists\n"
        f"distributionUrl={DISTRIBUTION_URL.format(version=gradle_version).replace(':', chr(92) + ':')}\n"
        "networkTimeout=10000\n"
        "zipStoreBase=GRADLE_USER_HOME\n"
        "zipStorePath=wrapper/dists\n",
        encoding="utf-8",
    )
    jar = jar_source or cached_wrapper_jar(gradle_version)
    (wrapper_dir / "gradle-wrapper.jar").write_bytes(jar.read_bytes())
    gradlew = workspace / "gradlew"
    gradlew.write_text(GRADLEW_SH, encoding="utf-8", newline="\n")
    gradlew.chmod(gradlew.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    (workspace / "gradlew.bat").write_text(GRADLEW_BAT, encoding="utf-8", newline="\r\n")


def gradlew_command(workspace: Path) -> list[str]:
    """gradlew.bat on Windows, ./gradlew elsewhere."""
    if os.name == "nt":
        return ["cmd.exe", "/c", str(workspace / "gradlew.bat")]
    return [str(workspace / "gradlew")]
