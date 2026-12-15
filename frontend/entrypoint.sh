#!/bin/sh
set -eu

cert_dir=/var/lib/nginx/ssl
cert_file=$cert_dir/localhost.crt
key_file=$cert_dir/localhost.key

if [ ! -s "$cert_file" ] || [ ! -s "$key_file" ]; then
    umask 077
    openssl req -x509 -newkey rsa:2048 -sha256 -nodes \
        -keyout "$key_file" \
        -out "$cert_file" \
        -days 3650 \
        -subj "/CN=localhost/O=HealthSync Local Development" \
        -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
        -addext "keyUsage=critical,digitalSignature,keyEncipherment" \
        -addext "extendedKeyUsage=serverAuth"
fi

chmod 600 "$key_file"
chmod 644 "$cert_file"
exec "$@"
