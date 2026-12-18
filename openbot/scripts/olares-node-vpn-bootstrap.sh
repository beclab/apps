#!/usr/bin/env bash
# Olares node VPN bootstrap: OpenVPN tunnel services + scoped per-pod routing + refresher.
# Idempotent: safe to re-run; adds units/mappings only for profiles not yet wired.
#
# Usage (root/sudo on the Olares node):
#   sudo PROFILES_DIR=/path/to/vpn-profiles bash olares-node-vpn-bootstrap.sh [NAMESPACE] [DEPLOY] [CONTAINER]
# Defaults: PROFILES_DIR=/etc/openvpn/profiles, NAMESPACE=openbot-shared, DEPLOY=openbot, CONTAINER=openbot
# The profiles dir must contain NordVPN OpenVPN *.ovpn files + openvpn-auth.txt (line1 user, line2 pass, chmod 600).
# The app-side opt-in is the chart env pair VPN_ENABLED=true / VPN_PROFILE=<name without .ovpn>.
set -euo pipefail
PROFILES_DIR=${PROFILES_DIR:-/etc/openvpn/profiles}
NS=${1:-openbot-shared}; DEPLOY=${2:-openbot}; CONTAINER=${3:-openbot}
MAPF=/etc/openvpn/profile-tables
REF=/usr/local/sbin/vpnroute-podref.sh
[ "$(id -u)" = 0 ] || { echo "run as root/sudo"; exit 1; }
[ -d "$PROFILES_DIR" ] || { echo "missing profiles dir: $PROFILES_DIR"; exit 1; }
[ -f "$PROFILES_DIR/openvpn-auth.txt" ] || { echo "missing $PROFILES_DIR/openvpn-auth.txt"; exit 1; }
chmod 600 "$PROFILES_DIR/openvpn-auth.txt"

if ! command -v openvpn >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq openvpn
fi

touch "$MAPF"
# next free tun index
free_idx() {
  local i used
  for i in $(seq 0 15); do
    used=0
    grep -l "dev tun$i$" /etc/openvpn/*-override.conf >/dev/null 2>&1 && used=1
    [ "$used" = 0 ] && { echo "$i"; return; }
  done
  echo 15
}

for f in "$PROFILES_DIR"/*.ovpn; do
  [ -e "$f" ] || continue
  name=$(basename "$f" .ovpn); name=${name%%.*}
  grep -q "^$name " "$MAPF" && { echo "skip $name (already wired)"; continue; }
  i=$(free_idx); t=$((100 + i)); d=tun$i
  printf 'route-noexec\ndev %s\n' "$d" > "/etc/openvpn/$name-override.conf"
  cat > "/etc/systemd/system/openvpn-$name.service" <<EOF
[Unit]
Description=NordVPN OpenVPN $name (scoped)
After=network-online.target
Wants=network-online.target

[Service]
Type=exec
ExecStart=/usr/sbin/openvpn --config /etc/openvpn/$name.ovpn --config /etc/openvpn/$name-override.conf --auth-user-pass $PROFILES_DIR/openvpn-auth.txt
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  cp "$f" "/etc/openvpn/$name.ovpn"
  echo "$name $t $d" >> "$MAPF"
  echo "wired $name -> $d table $t"
done

# scoped routing: private/cluster ranges stay direct regardless of selected tunnel
GW=$(ip route show default | awk '/default/ {print $3; exit}')
NIC=$(ip route show default | awk '/default/ {print $5; exit}')
pref=80
for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 127.0.0.0/8; do
  ip rule del pref "$pref" 2>/dev/null || true
  ip rule add pref "$pref" to "$net" lookup main
  pref=$((pref + 1))
done
[ -n "$GW" ] && [ -n "$NIC" ] || { echo "cannot detect default gateway/nic"; exit 1; }

mkdir -p /etc/vpnroute && touch /etc/vpnroute/apps.conf && chmod 644 /etc/vpnroute/apps.conf
grep -q "^$NS $DEPLOY " /etc/vpnroute/apps.conf || echo "$NS $DEPLOY $CONTAINER" >> /etc/vpnroute/apps.conf

cat > "$REF" <<EOF
#!/bin/bash
# multi-app refresher: each line of /etc/vpnroute/apps.conf (NS DEPLOY CONTAINER) is read for
# VPN_ENABLED/VPN_PROFILE env; enabled apps get a pod rule + their tunnel running.
GW=$GW; NIC=$NIC; MAPF=$MAPF; APPS=/etc/vpnroute/apps.conf
for p in \$(seq 86 92) \$(seq 94 99); do ip rule del pref \$p 2>/dev/null; done
declare -A INUSE
while read -r NS DEPLOY CONTAINER; do
  case "\$NS" in ''|'#'*) continue;; esac
  ENL=\$(k3s kubectl -n \$NS get deploy \$DEPLOY -o jsonpath='{range .spec.template.spec.containers[?(@.name=="'\$CONTAINER'")].env[*]}{.name}={.value}{"\\n"}{end}' 2>/dev/null)
  VPE=\$(echo "\$ENL" | grep '^VPN_ENABLED=' | head -1 | cut -d= -f2)
  VPP=\$(echo "\$ENL" | grep '^VPN_PROFILE=' | head -1 | cut -d= -f2)
  [ "\$VPE" = "true" ] && [ -n "\$VPP" ] || continue
  MAP=\$(grep "^\$VPP " "\$MAPF" 2>/dev/null); [ -z "\$MAP" ] && continue
  INUSE[\$VPP]=1
  T=\$(echo "\$MAP" | awk '{print \$2}'); D=\$(echo "\$MAP" | awk '{print \$3}')
  PODIP=\$(k3s kubectl -n \$NS get pods -o jsonpath='{range .items[*]}{.metadata.name} {.status.phase} {.status.podIP}{"\\n"}{end}' 2>/dev/null | grep "^\$DEPLOY-" | grep Running | awk '{print \$3}' | head -1)
  [ -z "\$PODIP" ] && continue
  P=86; while ip rule list pref \$P 2>/dev/null | grep -q . && [ \$P -lt 92 ]; do P=\$((P+1)); done
  ip rule add pref \$P from "\$PODIP" lookup "\$T"
done < <(grep -v '^#' "\$APPS" 2>/dev/null)
for f in /etc/systemd/system/openvpn-*.service; do
  [ -e "\$f" ] || continue
  n=\$(basename "\$f" .service); n=\${n#openvpn-}
  [ -z "\${INUSE[\$n]}" ] && systemctl stop --quiet "openvpn-\$n.service" 2>/dev/null
done
for pr in "\${!INUSE[@]}"; do
  MAP=\$(grep "^\$pr " "\$MAPF"); T=\$(echo "\$MAP" | awk '{print \$2}'); D=\$(echo "\$MAP" | awk '{print \$3}')
  EP=\$(grep -E '^remote ' /etc/openvpn/\$pr.ovpn 2>/dev/null | awk '{print \$2}')
  systemctl is-active --quiet openvpn-\$pr.service || systemctl start openvpn-\$pr.service
  for i in \$(seq 30); do ip link show \$D 2>/dev/null | grep -q UP && break; sleep 1; done
  ip link show \$D 2>/dev/null | grep -q UP || continue
  ip route add "\$EP" via "\$GW" dev "\$NIC" table "\$T" onlink 2>/dev/null
  ip route replace table "\$T" default dev "\$D"
  E=95; while ip rule list pref \$E 2>/dev/null | grep -q . && [ \$E -lt 99 ]; do E=\$((E+1)); done
  ip rule add pref \$E to "\$EP" lookup main
done
EOF
chmod +x "$REF"

cat > /etc/sysctl.d/99-vpnroute.conf <<'EOF'
net.ipv4.conf.all.rp_filter = 0
net.ipv4.conf.default.rp_filter = 0
EOF
sysctl --system >/dev/null 2>&1 || true

cat > /etc/systemd/system/vpnroute-podref.service <<'EOF'
[Unit]
Description=Sync VPN tunnel rule for opted-in app pod
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/vpnroute-podref.sh
EOF
cat > /etc/systemd/system/vpnroute-podref.timer <<'EOF'
[Unit]
Description=periodic VPN pod rule sync
[Timer]
OnBootSec=30
OnUnitActiveSec=60
[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now vpnroute-podref.timer >/dev/null 2>&1 || true

echo "--- bootstrap done"
echo "profiles wired: $(cut -d' ' -f1 "$MAPF" | tr '\n' ' ')"
echo "opt-in: app settings VPN_ENABLED=true + VPN_PROFILE=<name>; verify: curl https://api.ipify.org in the app terminal"