# Android updates and signing

PavoHorizon keeps the Android application ID stable:

    com.ale5is.pavohorizon

The launcher version shown by Android is read from PAVO_VERSION (currently 1.0.0). The underlying Horizon engine remains pinned to 0.7.8; these are different version numbers.

The Android 5.1/API-22 compatibility build must publish both `arm64-v8a` and `armeabi-v7a` APKs. A 32-bit Android mobile device must use the `armeabi-v7a` artifact; the ARM64 artifact cannot run on a 32-bit-only system. Both artifacts must declare `minSdkVersion 22` and verify with APK Signature Scheme v1 and v2 before distribution.

The Android build pins CPAL 0.15.3 for the Android target. CPAL 0.16 changed its Android backend from Oboe to direct AAudio and requires API 26; CPAL 0.15.3 retains Oboe, which uses OpenSL ES on older Android versions. Do not upgrade this Android audio dependency to CPAL 0.16 without first providing and testing an API-22-compatible backend. The build script applies this target-specific dependency adjustment to both Horizon CPAL consumers (`horizon-client-render` and `horizon-dualsense`), plus the copied Android Simple Voice Chat bundle, then resolves the matching lockfile before compiling either ABI. The source dependency used by desktop/dev builds is not changed.

The build assigns a monotonically increasing Android versionCode using 100000 + GITHUB_RUN_NUMBER. This lets Android recognize later APKs as upgrades rather than downgrades.

## One-time signing key setup

Android only permits an APK to update an installed app when both APKs have the same application ID and signing certificate. A new random debug keystore on each GitHub Actions run would break updates.

Create one persistent keystore locally. Keep the file private and back it up securely.

Windows PowerShell (JDK 17 keytool):

    keytool -genkeypair -keystore pavo-release.keystore -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=PavoHorizon"

Convert it to Base64:

    [Convert]::ToBase64String([IO.File]::ReadAllBytes("$PWD/pavo-release.keystore")) | Set-Clipboard

In the GitHub repository, open Settings → Secrets and variables → Actions → New repository secret. Set its name to `PAVO_ANDROID_KEYSTORE_BASE64` for new setups. The workflow also accepts the existing legacy name `PAVO_ANDROID_DEBUG_KEYSTORE_BASE64`, so a key already uploaded under that name does not need to be uploaded again.

Paste the clipboard value as the secret. Do not commit the keystore or its Base64 contents.

The build uses the fixed Android Gradle signing alias and passwords above. Do not change or regenerate this key after publishing the first APK signed with it.

## Important transition from earlier CI APKs

Earlier CI runs generated a temporary debug keystore on the GitHub runner and did not preserve it. Their private signing key is not recoverable from the APK. Therefore an APK built with the new persistent key cannot be installed over one of those earlier temporary-key builds.

If one of those earlier APKs is installed, back up/export worlds first, uninstall that APK once, then install the first APK built with the persistent key. After that one-time transition, future PavoHorizon APKs can be installed over the existing app without clearing its data, provided the application ID and persistent key remain unchanged and the versionCode increases.

Android normally retains the app's private data on a valid in-place update. Do not clear storage or uninstall during subsequent updates.
