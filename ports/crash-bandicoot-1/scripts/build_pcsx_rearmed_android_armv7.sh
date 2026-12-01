#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="${ROOT}/.work/pcsx_rearmed"
OUT="${ROOT}/artifacts/android/armeabi-v7a"
NDK="${ANDROID_NDK_HOME:-${ANDROID_NDK_ROOT:-}}"
if [[ -z "${NDK}" ]]; then
  SDK="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
  if [[ -n "${SDK}" && -d "${SDK}/ndk" ]]; then
    NDK="$(find "${SDK}/ndk" -mindepth 2 -maxdepth 2 -name source.properties -print | sort -V | tail -n1 | xargs -r dirname)"
  fi
fi
API=22
if [[ -z "${NDK}" || ! -d "${NDK}/toolchains/llvm" ]]; then
  echo "ERROR: Set ANDROID_NDK_HOME to an installed Android NDK (r27c recommended)." >&2
  exit 2
fi
TOOLBIN="${NDK}/toolchains/llvm/prebuilt/linux-x86_64/bin"
CC="${TOOLBIN}/armv7a-linux-androideabi${API}-clang"
CXX="${TOOLBIN}/armv7a-linux-androideabi${API}-clang++"
if [[ ! -x "${CC}" ]]; then echo "Missing API-${API} ARMv7 compiler: ${CC}" >&2; exit 2; fi
mkdir -p "${ROOT}/.work" "${OUT}"
if [[ ! -d "${WORK}/.git" ]]; then
  git clone --recursive https://github.com/libretro/pcsx_rearmed.git "${WORK}"
else
  git -C "${WORK}" fetch --all --tags
  git -C "${WORK}" submodule update --init --recursive
fi
export PATH="${TOOLBIN}:${PATH}"
# Export the Android compiler so configure/probes never fall back to host x86_64 cc.
export CC="${CC}"
export CXX="${CXX}"
export AS="${CC}"
export CC_AS="${CC}"
# Android API 22 predates bionic ftello/fseeko (introduced in API 24). PS1 disc images are below 2 GiB, so use the API-22-compatible stdio calls for this build.
export CFLAGS="-O2 -fPIC -marm -march=armv7-a -mfloat-abi=softfp -DANDROID -D__ANDROID__ -Dftello=ftell -Dfseeko=fseek -DHAVE_bgr888_to_x"
export CXXFLAGS="${CFLAGS}"
export LDFLAGS="-Wl,--no-undefined"
cd "${WORK}"
make -f Makefile.libretro clean platform=unix ARCH=arm CC="${CC}" CXX="${CXX}" AS="${CC}" CC_AS="${CC}" DYNAREC=ari64 BUILTIN_GPU=peops HAVE_NEON_ASM=0 || true
make -f Makefile.libretro -j"$(nproc)" \
  platform=unix ARCH=arm LIBPTHREAD= HAVE_PHYSICAL_CDROM=0 USE_ASYNC_CDROM=0 CC="${CC}" CXX="${CXX}" AS="${CC}" CC_AS="${CC}" \
  DYNAREC=ari64 HAVE_NEON_ASM=0 BUILTIN_GPU=peops USE_MINIZ=1 USE_LIBRETRO_VFS=0 NDRC_THREAD=0 USE_ASYNC_GPU=0 USE_ASYNC_SPU=0
CORE="${WORK}/pcsx_rearmed_libretro.so"
if [[ ! -s "${CORE}" ]]; then
  echo "ERROR: Expected core output not found: ${CORE}" >&2
  find "${WORK}" -maxdepth 3 -name '*pcsx*libretro*.so' -print
  exit 3
fi
"${TOOLBIN}/llvm-readelf" -h "${CORE}" | tee "${OUT}/elf-header.txt"
"${TOOLBIN}/llvm-readelf" -d "${CORE}" | tee "${OUT}/elf-dynamic.txt"
"${TOOLBIN}/llvm-readelf" -h "${CORE}" | grep -q 'Class:.*ELF32'
"${TOOLBIN}/llvm-readelf" -h "${CORE}" | grep -q 'Machine:.*ARM'
cp "${CORE}" "${OUT}/pcsx_rearmed_libretro.so"
git -C "${WORK}" rev-parse HEAD > "${OUT}/upstream-commit.txt"
sha256sum "${OUT}/pcsx_rearmed_libretro.so" > "${OUT}/SHA256SUMS"
echo "PASS: ARMv7 ELF core built for Android API ${API}."
