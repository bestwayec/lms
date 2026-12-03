#!/usr/bin/env bash
# Verifies the private-media rules of deploy/nginx/nginx.conf against a REAL nginx.
# It extracts the three relevant location blocks verbatim into a throw-away server on
# 127.0.0.1:18080, puts a stub upstream behind /api/ that answers like Django in
# X-Accel-Redirect mode, and checks that private uploads are unreachable by URL while
# public media and the authorized path still work. Touches nothing outside a temp dir.
#   usage: deploy/scripts/verify_private_media_nginx.sh [path/to/nginx.conf]
set -euo pipefail
CONF="${1:-deploy/nginx/nginx.conf}"
command -v nginx >/dev/null || { echo "nginx is required"; exit 2; }
W="$(mktemp -d /var/tmp/lms-nginx-verify.XXXXXX)"; chmod 755 "$W"
cleanup() { [ -f "$W/nginx.pid" ] && nginx -c "$W/nginx.conf" -s stop 2>/dev/null || true; [ -f "$W/stub.pid" ] && kill "$(cat "$W/stub.pid")" 2>/dev/null || true; rm -rf "$W"; }
trap cleanup EXIT
mkdir -p "$W/media/receipts/2026/11" "$W/media/speaking/audio" "$W/media/tuition/proofs" "$W/media/essays/audio/2026/11" "$W/media/essays/private/evidence" "$W/media/lessons/attachments/2026/11" "$W/media/certificates/private" "$W/media/avatars" "$W/logs"
echo -n SECRET-RECEIPT > "$W/media/receipts/2026/11/a.png"; echo -n SECRET-AUDIO > "$W/media/speaking/audio/v.wav"
echo -n SECRET-PROOF > "$W/media/tuition/proofs/p.pdf";     echo -n SECRET-ESSAY-AUDIO > "$W/media/essays/audio/2026/11/f.wav"
echo -n SECRET-ESSAY-EVIDENCE > "$W/media/essays/private/evidence/ev.pdf"
echo -n SECRET-LESSON > "$W/media/lessons/attachments/2026/11/l.pdf"
echo -n PRIVATE-MOCK-PDF > "$W/media/certificates/private/mock.pdf"
echo -n PUBLIC-AVATAR > "$W/media/avatars/me.png"
chmod -R a+rX "$W"
python3 - "$CONF" "$W" <<'PY'
import re
import sys
src=open(sys.argv[1]).read(); W=sys.argv[2]
def block(start):
    i=src.index(start); k=src.index("{",i); depth=0
    while True:
        if src[k]=="{": depth+=1
        elif src[k]=="}":
            depth-=1
            if depth==0: return src[i:k+1]
        k+=1
parts=[block("location ~ ^/media/(receipts|tuition/proofs|speaking/audio|essays/audio|essays/private|lessons/attachments|certificates/private)/"),block("location /media/ {"),block("location /_private_media/")]
api_location = "location /api/ {"
parts.append(block(api_location if api_location in src else "location / {"))
server_limit = ""
if api_location not in src:
    limit = re.search(r"^\s*client_max_body_size\s+([0-9]+[kKmMgG]?);", src, re.M)
    if limit:
        server_limit = f"client_max_body_size {limit[1]};"
body="\n".join(parts).replace("/app/media/",W+"/media/").replace("web:8000","127.0.0.1:18081")
open(W+"/nginx.conf","w").write(f"""worker_processes 1; pid {W}/nginx.pid; error_log {W}/logs/error.log;
events {{ worker_connections 32; }}
http {{ access_log off; client_body_temp_path {W}/t1; proxy_temp_path {W}/t2; fastcgi_temp_path {W}/t3; uwsgi_temp_path {W}/t4; scgi_temp_path {W}/t5;
  map $http_upgrade $connection_upgrade {{ default upgrade; '' close; }}
  server {{ listen 127.0.0.1:18080; {server_limit}
{body} }} }}
""")
open(W+"/stub.py","w").write('''
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        self.rfile.read(size)
        self.send_response(202)
        self.end_headers()
        self.wfile.write(str(size).encode())
    def do_GET(self):
        if "/essays/" in self.path:
            target = "/_private_media/essays/audio/2026/11/f.wav"
            ctype = "audio/wav"
        else:
            target = "/_private_media/receipts/2026/11/a.png"
            ctype = "image/png"
        self.send_response(200); self.send_header("X-Accel-Redirect", target)
        self.send_header("Cache-Control","private, no-store, max-age=0"); self.send_header("Content-Type", ctype); self.end_headers()
    def log_message(self,*a): pass
HTTPServer(("127.0.0.1",18081),H).serve_forever()
''')
PY
python3 "$W/stub.py" & echo $! > "$W/stub.pid"
nginx -t -c "$W/nginx.conf" 2>&1 | tail -n1; nginx -c "$W/nginx.conf"; sleep 1
fail=0
check() { # path expected_status expected_body_substring
  local code body; code=$(curl -s -o "$W/body" -w '%{http_code}' --path-as-is "http://127.0.0.1:18080$1"); body=$(cat "$W/body")
  if [ "$code" = "$2" ] && { [ -z "${3:-}" ] || [[ "$body" == *"$3"* ]]; } && { [ "$2" = 200 ] || [[ "$body" != *SECRET* ]]; }; then echo "ok   $code $1"; else echo "FAIL $code $1 (wanted $2 ${3:-})"; fail=1; fi; }
check /media/receipts/2026/11/a.png 404
check /media/speaking/audio/v.wav 404
check /media/tuition/proofs/p.pdf 404
check /media/essays/audio/2026/11/f.wav 404
check /media/essays/private/evidence/ev.pdf 404
check /media/certificates/private/mock.pdf 404
check //media//receipts//2026/11/a.png 404
check //media//essays/audio/2026/11/f.wav 404
check /media/lessons/attachments/2026/11/l.pdf 404
check //media//lessons/attachments/2026/11/l.pdf 404
check '/media/%6cessons/attachments/2026/11/l.pdf' 404
check /_private_media/lessons/attachments/2026/11/l.pdf 404
check /media/receipts/../receipts/2026/11/a.png 404
check /media/essays/../essays/audio/2026/11/f.wav 404
check '/media/%72eceipts/2026/11/a.png' 404
check '/media/%65ssays/audio/2026/11/f.wav' 404
check /media/avatars/me.png 200 PUBLIC-AVATAR
check /_private_media/receipts/2026/11/a.png 404
check /_private_media/essays/audio/2026/11/f.wav 404
check /api/v1/files/payment-receipts/1/ 200 SECRET-RECEIPT
check /api/classroom/essays/1/voice/ 200 SECRET-ESSAY-AUDIO
for auth_path in /api/v1/files/payment-receipts/1/ /api/classroom/essays/1/voice/; do
  h=$(curl -s -D - -o /dev/null "http://127.0.0.1:18080${auth_path}" | tr -d '\r')
  echo "$h" | grep -qi '^cache-control: private, no-store' && echo "ok   $auth_path keeps Cache-Control: private, no-store" || { echo "FAIL private cache header lost on $auth_path"; fail=1; }
done
head -c 1500000 /dev/zero > "$W/upload"
for route in /api/v1/tests/conversion-jobs/ /api/v1/tests/ai-convert-document/; do
  code=$(curl -s -o "$W/body" -w '%{http_code}' --data-binary "@$W/upload" "http://127.0.0.1:18080$route")
  if [ "$code" = 202 ] && [ "$(cat "$W/body")" = 1500000 ]; then echo "ok   $code $route"; else echo "FAIL $code $route"; fail=1; fi
done
if ! grep -q 'location /api/ {' "$CONF"; then
  # The HTTP fallback uses its server-wide 10 MB limit for every proxied path.
  head -c 11000000 /dev/zero > "$W/upload"
fi
code=$(curl -s -o /dev/null -w '%{http_code}' --data-binary "@$W/upload" "http://127.0.0.1:18080/api/v1/tests/unrelated/")
if [ "$code" = 413 ]; then echo "ok   $code unrelated upload"; else echo "FAIL $code unrelated upload"; fail=1; fi
[ "$fail" = 0 ] && echo "PRIVATE MEDIA NGINX CHECKS PASSED" || { echo "PRIVATE MEDIA NGINX CHECKS FAILED"; exit 1; }
