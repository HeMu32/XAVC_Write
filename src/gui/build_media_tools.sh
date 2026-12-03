#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Run with Git for Windows Bash and MinGW-w64; no Git checkout is needed.
set -euo pipefail
[[ $# == 1 && -d $1 ]]
export XAVC_RECIPE_DIR
XAVC_RECIPE_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$1"
work=$PWD
export PATH="/usr/bin:/bin:/c/MinGW/bin" LC_ALL=C
unset CC CFLAGS CPPFLAGS CXX CXXFLAGS LDFLAGS PKG_CONFIG PKG_CONFIG_PATH MAKEFLAGS
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR TAR_OPTIONS XZ_OPT XZ_DEFAULTS
shopt -s nullglob dotglob
inputs=(*)
[[ ${#inputs[@]} == 2 ]]
for archive in ffmpeg-8.0.3.tar.xz x264-b35605ac.tar.xz; do
    [[ -f $archive && ! -L $archive ]]
done
[[ $(gcc -dumpmachine) == x86_64-w64-mingw32 ]]
[[ $(gcc -dumpfullversion) == 11.2.0 ]]
sha256sum -c --strict "$XAVC_RECIPE_DIR/media-sources.lock"
[[ -x /mingw64/bin/xz.exe ]]
mkdir prefix kit
/mingw64/bin/xz.exe -dc x264-b35605ac.tar.xz | tar -xf -
/mingw64/bin/xz.exe -dc ffmpeg-8.0.3.tar.xz | tar -xf -
[[ ! -e x264/.git && ! -e ffmpeg-8.0.3/.git ]]
prefix="$(cygpath -am "$work/prefix")"
jobs=6
windres=$(command -v windres)
[[ -n $windres ]]
(
    cd x264
    ./configure --prefix="$prefix" --host=x86_64-w64-mingw32 \
        --enable-static --disable-cli --disable-opencl --disable-asm \
        --bit-depth=8 --chroma-format=420
    make -j"$jobs"
    make install
)
export XAVC_X264_PREFIX="$prefix"
(
    cd ffmpeg-8.0.3
    ./configure --arch=x86_64 --target-os=mingw32 --cc=gcc --ar=ar \
        --windres="$windres" \
        --disable-autodetect --disable-doc --disable-debug --disable-asm \
        --enable-static --disable-shared --disable-network --disable-ffplay \
        --disable-everything --enable-gpl --enable-libx264 \
        --enable-protocol=file,pipe --enable-indev=lavfi \
        --enable-demuxer=mov,matroska,avi,mpegts,mpegps,flv,asf,rawvideo,h264 \
        --enable-decoder=h264,hevc,av1,vp8,vp9,mpeg2video,mpeg4,h263,mjpeg,prores,rawvideo,wrapped_avframe,aac,mp3,ac3,eac3,opus,vorbis,flac,alac,pcm_s16be,pcm_s16le,pcm_s24be,pcm_s24le,pcm_s32be,pcm_s32le,pcm_f32le,pcm_u8 \
        --enable-encoder=libx264,pcm_s16be,pcm_s16le,rawvideo,wrapped_avframe,mpeg4 \
        --enable-parser=h264,hevc,av1,vp8,vp9,mpegvideo,mpeg4video,aac,mpegaudio,ac3,opus,vorbis,flac \
        --enable-bsf=h264_mp4toannexb,extract_extradata,trace_headers,h264_metadata \
        --enable-muxer=mov,mp4,matroska,framemd5,hash,rawvideo,pcm_s16be,pcm_s16le,null,h264 \
        --enable-filter=setpts,asetpts,setparams,bwdif,scale,pad,fps,colorspace,format,setsar,aresample,aformat,apad,atrim,anullsrc,trim,null,anull,join,select,extractplanes,sine,testsrc2,color,drawbox,tinterlace,concat,sidedata \
        --pkg-config="$XAVC_RECIPE_DIR/x264-pkg-config.sh" \
        --extra-ldflags=-static
    # MinGW 2.37 windres fails through its normal popen path on this host.
    # Override only the recipe invocation; leave the extracted archives untouched.
    make -j"$jobs" RESPONSE_FILES=no WINDRES="$windres --use-temp-file" \
        ffmpeg.exe ffprobe.exe
    cp ffmpeg.exe ffprobe.exe ../kit/
)
{
    printf '%s\n\n' 'FFmpeg 8.0.3 and x264 b35605ac. This build uses FFmpeg GPL mode and the GPL x264 encoder.'
    printf '%s\n' 'Corresponding archives: ffmpeg-8.0.3.tar.xz and x264-b35605ac.tar.xz.'
    printf '%s\n' 'Build controls: build_media_tools.sh and x264-pkg-config.sh.'
    printf '\n--- FFmpeg COPYING.GPLv2 ---\n'
    cat ffmpeg-8.0.3/COPYING.GPLv2
    printf '\n--- x264 COPYING ---\n'
    cat x264/COPYING
} > kit/MEDIA-LICENSES.txt
sha256sum -c --strict "$XAVC_RECIPE_DIR/media-sources.lock"
cp "$XAVC_RECIPE_DIR/media-sources.lock" build-inputs.sha256
printf '%s\n' 'Build recipe complete. Record hashes and review the output before constructing the media kit manifest.'
