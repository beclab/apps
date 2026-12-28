#!/bin/sh
set -eu
umask "${UMASK:-0022}"

# The image keeps the account database under /tmp. Only our app user is needed.
export PATH="$PATH:/opt/base/bin:/opt/base/sbin"
for file in /etc/cont-env.d/*; do
    [ -x "$file" ] || export "$(basename "$file")=$(head -n1 "$file")"
done
export DISPLAY="$(/etc/cont-env.d/DISPLAY)"
echo "app:x:$USER_ID:$GROUP_ID::/config:/sbin/nologin" >/tmp/.passwd
echo "app:x:$GROUP_ID:" >/tmp/.group
mkdir -p /config/var/tmp /config/log
for script in 10-xdg-runtime-dir 10-fontconfig-cache-dir 10-x11-unix 10-openbox \
              10-vnc-password 10-nginx 10-web-data 55-jdownloader2; do
    "/etc/cont-init.d/$script.sh"
done

# Use the image's CJK font in the user font directory, without a system install.
font="$XDG_DATA_HOME/fonts/wqy-zenhei.ttc"
if [ "$ENABLE_CJK_FONT" = 1 ] && [ ! -s "$font" ]; then
    mkdir -p "$XDG_DATA_HOME/fonts"
    if timeout 40 /sbin/apk --no-cache fetch -o /tmp font-wqy-zenhei &&
       /sbin/apk verify /tmp/font-wqy-zenhei-*.apk &&
       tar -xOzf /tmp/font-wqy-zenhei-*.apk usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc >"$font.tmp"; then
        mv "$font.tmp" "$font"
    else
        echo "CJK font unavailable. Retrying at next startup." >&2
    fi
fi

# Reuse the desktop services, connection settings and readiness checks from the image.
services=
start_service() {
    dir=/etc/services.d/$1
    set -- "${2:-$(readlink -f "$dir/run")}"
    if [ -x "$dir/params" ]; then
        "$dir/params" >/tmp/params
    else
        cp "$dir/params" /tmp/params
    fi
    while IFS= read -r arg; do set -- "$@" "$arg"; done </tmp/params
    "$@" &
    pid=$!
    services="$services $pid"
    if [ -x "$dir/is_ready" ]; then
        until "$dir/is_ready"; do kill -0 "$pid"; sleep 0.2; done
    fi
}

# Serve noVNC over the private socket, without a separate TCP VNC listener.
export VNC_LISTENING_PORT=-1
start_service dbus
start_service xvnc
/opt/base/bin/xrdb /opt/base/etc/Xresources
start_service openbox
start_service fastcompmgr
# The image sets CAP_NET_BIND_SERVICE on nginx. A plain copy runs on 5800
# with all capabilities dropped.
cp /opt/base/sbin/nginx "$XDG_RUNTIME_DIR/nginx"
start_service nginx "$XDG_RUNTIME_DIR/nginx"

# Keep the image's daily log rotation for nginx.
(
    while :; do
        /etc/services.d/logrotate/run --state "$XDG_STATE_HOME/logrotate/logrotate.status" \
            /opt/base/etc/logrotate.conf || echo "Log rotation failed." >&2
        sleep 86400
    done
) &

# Stop Java first so it can persist settings and the download list.
stop_app() {
    kill -TERM "$app" 2>/dev/null || true
    wait "$app" || true
}
trap 'stop_app; exit 0' TERM INT
while :; do
    # The image launcher appends VM options each time it starts.
    : >/tmp/.jd_args
    /startapp.sh &
    app=$!
    while kill -0 "$app" 2>/dev/null; do
        for pid in $services; do
            if ! kill -0 "$pid"; then stop_app; exit 1; fi
        done
        sleep 2
    done
    wait "$app" || true
    [ "$KEEP_APP_RUNNING" = 1 ] || exit 0
    sleep 2
done
