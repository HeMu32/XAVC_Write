#!/usr/bin/env bash
# Only the deliberately linked static x264 package is discoverable.
result=""
for argument; do
    case "$argument" in
        --cflags) result="$result -I${XAVC_X264_PREFIX:?}/include" ;;
        --libs) result="$result -L${XAVC_X264_PREFIX:?}/lib -lx264" ;;
        --version) printf '%s\n' 1.0; exit 0 ;;
        --modversion) result="0.165" ;;
        --static|--exists|--print-errors|--atleast-version=*) ;;
        x264|'x264 >='*|'>='|[0-9]*) ;;
        *) exit 1 ;;
    esac
done
printf '%s\n' "$result"
