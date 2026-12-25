"""Contract checks for Android 5 source validation and optional native-library builds."""


def workflow_contract_blockers(diagnostic_workflow: str) -> list[str]:
    blockers: list[str] = []
    validation_job_condition = "if: ${{ github.event_name == 'push' || (github.event_name == 'workflow_dispatch' && inputs.run_validation) }}"
    diagnostic_only_condition = "if: github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_diagnostic_apk"
    armv7_push_build_condition = "if: (github.event_name == 'push' && contains(github.event.head_commit.message, '[armv7-validation]')) || (github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_armv7_library)"
    android_sdk_setup_step = "- name: Install API-22 NDK and Rust ARMv7 target for the explicitly requested library build"
    apk_push_build_condition = "github.event_name == 'push' && contains(github.event.head_commit.message, '[android5-apk-validation]')"
    armv7_build_command = 'cargo "+$RUST_TOOLCHAIN" build --release --manifest-path crates/horizon-android/Cargo.toml --target armv7-linux-androideabi --lib --no-default-features --features audio,android5-low-memory'
    x86_push_build_condition = "if: (github.event_name == 'push' && contains(github.event.head_commit.message, '[x86-api22-validation]')) || (github.event_name == 'workflow_dispatch' && inputs.run_validation && inputs.build_x86_library)"
    x86_build_command = 'cargo "+$RUST_TOOLCHAIN" build --release --manifest-path crates/horizon-android/Cargo.toml --target i686-linux-android --lib --no-default-features --features audio,android5-low-memory'
    game_host_compile_step = "Compile the Game WGPU consumer boundary and run section-upload tests"
    game_host_compile_command = "cargo test -p horizon-client --bin horizon-client game::stream_upload::tests"

    if diagnostic_workflow.count(validation_job_condition) != 1:
        blockers.append("Android 5 API-22 source integration must run on pushes or explicit workflow_dispatch validation")
    if "VALIDATION_MODE: static-only" not in diagnostic_workflow:
        blockers.append("Push and non-build workflow runs must default to static-only validation")
    if (
        "build_armv7_library:" not in diagnostic_workflow
        or diagnostic_workflow.count("inputs.run_validation && inputs.build_armv7_library") != 5
        or diagnostic_workflow.count(armv7_push_build_condition) != 4
    ):
        blockers.append("ARMv7 compilation must require either the explicit manual input or the one-shot [armv7-validation] commit marker")
    sdk_setup_start = diagnostic_workflow.find(android_sdk_setup_step)
    sdk_setup_end = diagnostic_workflow.find("\n      - ", sdk_setup_start + 1) if sdk_setup_start >= 0 else -1
    sdk_setup = diagnostic_workflow[sdk_setup_start:sdk_setup_end if sdk_setup_end >= 0 else len(diagnostic_workflow)]
    if apk_push_build_condition not in sdk_setup or "uses: android-actions/setup-android@v3" not in sdk_setup:
        blockers.append("The public APK push path must install Android SDK command-line tools before invoking sdkmanager")
    if diagnostic_workflow.count(armv7_build_command) != 1:
        blockers.append("The workflow must contain exactly one optimized release-profile API-22 ARMv7 native-library build command with the low-memory Android feature")
    if (
        "build_x86_library:" not in diagnostic_workflow
        or diagnostic_workflow.count("inputs.run_validation && inputs.build_x86_library") != 5
        or diagnostic_workflow.count(x86_push_build_condition) != 5
        or diagnostic_workflow.count(x86_build_command) != 1
    ):
        blockers.append("The x86/API-22 emulator library build and artifact must require the manual input or one-shot [x86-api22-validation] commit marker")
    for marker in (
        'source_so="target/armv7-linux-androideabi/release/libhorizon_android.so"',
        'echo "profile=release"',
        'echo "opt_level=3"',
        'echo "lto=thin"',
    ):
        if marker not in diagnostic_workflow:
            blockers.append("The ARMv7 artifact must stage and identify the optimized Cargo release profile: " + marker)
    target_setup = (
        'RUST_TOOLCHAIN="$(awk -F \'"\' \'/^channel[[:space:]]*=/ { print $2; exit }\' "$RUNNER_TEMP/horizon-078/rust-toolchain.toml")"',
        'rustup toolchain install "$RUST_TOOLCHAIN" --profile minimal --target armv7-linux-androideabi',
        'rustup target add --toolchain "$RUST_TOOLCHAIN" armv7-linux-androideabi',
        'rustup target list --toolchain "$RUST_TOOLCHAIN" --installed | grep -Fx armv7-linux-androideabi',
        'echo "RUST_TOOLCHAIN=$RUST_TOOLCHAIN" >> "$GITHUB_ENV"',
    )
    for marker in target_setup:
        if marker not in diagnostic_workflow:
            blockers.append("The ARMv7 build must install and verify the target for Horizon's pinned Rust toolchain: " + marker)
    if (
        "uses: android-actions/setup-android@v3" not in diagnostic_workflow
        or "armv7a-linux-androideabi22-clang" not in diagnostic_workflow
        or "i686-linux-android22-clang" not in diagnostic_workflow
        or "VALIDATION_MODE=armv7-api22-library" not in diagnostic_workflow
        or "VALIDATION_MODE=x86-api22-emulator-library" not in diagnostic_workflow
    ):
        blockers.append("The authorized ARMv7/x86 builds must install the NDK API-22 toolchains and report their build modes")

    live_gate_at = diagnostic_workflow.find("tools/check_android5_live_renderer_integration.py")
    armv7_build_at = diagnostic_workflow.find("Build the ARMv7 API-22 Android native library (no APK)")
    x86_build_at = diagnostic_workflow.find("Build the x86 API-22 Android native library for emulator testing (no APK)")
    if live_gate_at < 0 or armv7_build_at < 0 or armv7_build_at < live_gate_at or x86_build_at < live_gate_at:
        blockers.append("ARMv7/x86 compilation must occur only after the complete static live-renderer gate")
    game_host_compile_at = diagnostic_workflow.find(game_host_compile_step)
    game_host_compile_command_at = diagnostic_workflow.find(game_host_compile_command)
    if (
        game_host_compile_at < live_gate_at
        or game_host_compile_command_at < game_host_compile_at
        or game_host_compile_at > armv7_build_at
        or game_host_compile_command_at > armv7_build_at
        or game_host_compile_at > x86_build_at
        or game_host_compile_command_at > x86_build_at
    ):
        blockers.append("The complete Game WGPU consumer boundary must compile after all Game adapter patchers and the live gate, before ARMv7/x86 cross-compilation")

    if "gradle" in diagnostic_workflow.lower() and "Build API-22 ARMv7 diagnostic APK" in diagnostic_workflow:
        blockers.append("The source-validation workflow must not build or package an APK")
    diagnostic_steps = (
        "Prepare official game tables and resources",
        "Build API-22 ARMv7 diagnostic APK",
        "Upload API-22 ARMv7 diagnostic APK",
    )
    present_diagnostic_steps = [name for name in diagnostic_steps if name in diagnostic_workflow]
    if present_diagnostic_steps and len(present_diagnostic_steps) != len(diagnostic_steps):
        blockers.append("Diagnostic APK workflow must either omit packaging entirely or include the complete guarded prepare/build/upload sequence")
    if present_diagnostic_steps and diagnostic_workflow.count(diagnostic_only_condition) != 3:
        blockers.append("Diagnostic APK preparation, packaging and upload must require an explicit manual diagnostic dispatch; pushes may only validate")
    for step_name in present_diagnostic_steps:
        step_start = diagnostic_workflow.find(step_name)
        next_step = diagnostic_workflow.find("\n      - ", step_start + 1)
        if diagnostic_workflow.find("if: github.event_name == 'push'", step_start, next_step if next_step >= 0 else len(diagnostic_workflow)) >= 0:
            blockers.append("A source push can still package diagnostic output at step: " + step_name)
    return blockers
