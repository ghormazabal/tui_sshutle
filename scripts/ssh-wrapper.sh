#!/bin/bash
# Wrapper SSH: inyecta contraseña vía ASKPASS (archivo 600), nunca en argv/ps.
#
# No altera SSH si TUI_SSHUTLE_AUTH_MODE=key, o si el modo está vacío y no
# hay archivo. Un Host con password (archivo 600) usa ASKPASS + force.

REAL_SSH=/usr/bin/ssh
ASKPASS=/tmp/ssh_wrapper/askpass
AUTH_MODE="${TUI_SSHUTLE_AUTH_MODE:-}"
TUNNEL_ID="${TUI_SSHUTLE_TUNNEL_ID:-}"
CANON_DIR=/app/config/ssh/passwords
TMP_DIR=/tmp/ssh_copy/passwords

_is_file() {
    [ -n "$1" ] && [ -f "$1" ] && [ -s "$1" ]
}

_host_from_args() {
    local arg skip=
    for arg in "$@"; do
        if [ -n "$skip" ]; then
            skip=
            continue
        fi
        case "$arg" in
            -b|-c|-D|-E|-e|-F|-I|-i|-J|-L|-l|-m|-O|-o|-p|-Q|-R|-S|-W|-w)
                skip=1
                continue
                ;;
            -*)
                continue
                ;;
        esac
        printf '%s\n' "${arg##*@}"
        return 0
    done
    return 1
}

_has_jump() {
    local arg skip=
    for arg in "$@"; do
        if [ -n "$skip" ]; then
            skip=
            case "$arg" in
                [Pp]roxy[Jj]ump=*|[Jj]ump[Hh]ost=*) return 0 ;;
            esac
            continue
        fi
        case "$arg" in
            -J|-J*) return 0 ;;
            -o)
                skip=1
                continue
                ;;
            -o[Pp]roxy[Jj]ump=*|-o[Jj]ump[Hh]ost=*) return 0 ;;
            *[Pp]roxy[Jj]ump=*|*[Jj]ump[Hh]ost=*) return 0 ;;
        esac
    done
    return 1
}

_lookup_name() {
    local name="$1"
    [ -n "$name" ] || return 1
    case "$name" in
        *..*|*/*|*\\*) return 1 ;;
    esac
    if _is_file "$CANON_DIR/$name"; then
        printf '%s\n' "$CANON_DIR/$name"
        return 0
    fi
    if _is_file "$TMP_DIR/$name"; then
        printf '%s\n' "$TMP_DIR/$name"
        return 0
    fi
    return 1
}

passfile=""
if _is_file "${SSH_ASKPASS_PASSWORD_FILE:-}"; then
    passfile="$SSH_ASKPASS_PASSWORD_FILE"
fi
if [ -z "$passfile" ] && [ -n "$TUNNEL_ID" ]; then
    passfile="$(_lookup_name "$TUNNEL_ID" || true)"
fi
if [ -z "$passfile" ]; then
    host="$(_host_from_args "$@" || true)"
    if [ -n "$host" ]; then
        passfile="$(_lookup_name "$host" || true)"
    fi
fi

# key: no tocar. Vacío sin archivo: no tocar (BatchMode=yes del probe).
if [ "$AUTH_MODE" = "key" ] || { [ -z "$AUTH_MODE" ] && [ -z "$passfile" ]; }; then
    exec "$REAL_SSH" "$@"
fi

# password sin archivo: no forzar ASKPASS (el daemon ya falla antes).
if [ "$AUTH_MODE" = "password" ] && [ -z "$passfile" ]; then
    exec "$REAL_SSH" "$@"
fi

# key_password sin archivo: dejar clave sola (BatchMode intacto).
if [ "$AUTH_MODE" = "key_password" ] && [ -z "$passfile" ]; then
    exec "$REAL_SSH" "$@"
fi

# Vacío + archivo (compat: archivo nombrado como alias SSH) → password.
mode="$AUTH_MODE"
if [ -z "$mode" ]; then
    mode=password
fi

if [ -n "$passfile" ]; then
    export SSH_ASKPASS="$ASKPASS"
    export SSH_ASKPASS_REQUIRE=force
    export SSH_ASKPASS_PASSWORD_FILE="$passfile"
    export DISPLAY="${DISPLAY:-:0}"
fi

pubkey_no=
if [ "$mode" = "password" ]; then
    if ! _has_jump "$@"; then
        pubkey_no=1
    fi
    pref="password,keyboard-interactive"
else
    # key_password (o fallback)
    pref="publickey,keyboard-interactive,password"
fi

newargs=(
    -o BatchMode=no
    -o "PreferredAuthentications=$pref"
    -o PasswordAuthentication=yes
    -o KbdInteractiveAuthentication=yes
    -o NumberOfPasswordPrompts=1
)
if [ -n "$pubkey_no" ]; then
    newargs+=(-o PubkeyAuthentication=no)
else
    newargs+=(-o PubkeyAuthentication=yes)
fi

skip=
for arg in "$@"; do
    if [ -n "$skip" ]; then
        skip=
        case "$arg" in
            BatchMode=*|PreferredAuthentications=*|PubkeyAuthentication=*|PasswordAuthentication=*|KbdInteractiveAuthentication=*|NumberOfPasswordPrompts=*)
                continue
                ;;
        esac
        newargs+=(-o "$arg")
        continue
    fi
    case "$arg" in
        -o) skip=1; continue ;;
    esac
    newargs+=("$arg")
done

exec "$REAL_SSH" "${newargs[@]}"
