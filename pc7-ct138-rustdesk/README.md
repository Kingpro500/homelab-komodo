# RustDesk Server OSS — PC7 CT138

Existing empty Debian 13 CT138, 10.0.0.214/24, 1 CPU, 1 GiB RAM, 8 GiB disk.
Docker CE and systemd Periphery, outgoing Komodo v2 connection.
Reuses the existing Komodo Server ID `6af447d1b634dc32d227d735`.
Stack/project/run directory: `pc7-ct138-rustdesk`; linked repo `homelab-komodo`, main.

Official image `rustdesk/rustdesk-server:latest`, hbbs rendezvous and hbbr relay.
Clients: ID server `10.0.0.214:21116`, relay `10.0.0.214:21117`.
Server key must be configured in clients; obtain it securely from
`/opt/rustdesk/data/id_ed25519.pub` inside CT138. Never publish key material in
Git, the network map or chat. No API server / Pro web console is included.

Persistent identity/database: `/opt/rustdesk/data` (root-only). Back up this
directory before updates, preserving permissions. Never regenerate identity
as an update step. Deploy and updates go through Komodo PullStack/DeployStack.
TCP 21115-21119 and UDP 21116 are the server listeners; no WAN forwarding or
OPNsense changes are part of this installation. Intended access is LAN / existing VPN.

Verify both services running with restart count zero, listener reachability,
and `ct-ops verify 138`. Full remote desktop acceptance requires two configured
RustDesk clients; server installation alone does not prove a desktop session.

Source: https://rustdesk.com/docs/en/self-host/rustdesk-server-oss/docker/
