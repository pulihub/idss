#!/usr/bin/env bash
set -euo pipefail

OUT=${1:-newcerts}
mkdir -p "$OUT" && cd "$OUT"
rm -f index.txt* serial* *.pem *.key *.csr

touch index.txt
echo 01 > serial

START=19900101000000Z
END=20500101000000Z

cat > ca.cnf <<'EOF'
[ca]
default_ca = CA_default
[CA_default]
database        = ./index.txt
new_certs_dir   = .
serial          = ./serial
default_md      = sha256
policy          = policy_any
unique_subject  = no
copy_extensions = none
[policy_any]
commonName = supplied
[v3_ca]
basicConstraints = critical,CA:TRUE
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
[v3_leaf]
basicConstraints = CA:FALSE
keyUsage = digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth,clientAuth
EOF

# 1. CA (autofirmata): ca.key + cacert.pem
openssl genrsa -out ca.key 4096
openssl req -new -key ca.key -subj "/CN=idss-test-ca" -out ca.csr
openssl ca -config ca.cnf -selfsign -keyfile ca.key -in ca.csr -out cacert.pem \
  -startdate $START -enddate $END -extensions v3_ca -batch -notext

# 2. server e client firmati dalla CA (nessun SAN, nessun nome di host)
for NAME in server client; do
  openssl genrsa -out $NAME.key 2048
  openssl req -new -key $NAME.key -subj "/CN=$NAME" -out $NAME.csr
  openssl ca -config ca.cnf -cert cacert.pem -keyfile ca.key -in $NAME.csr -out "$NAME"cert.pem \
    -startdate $START -enddate $END -extensions v3_leaf -batch -notext
done

# 3. Verifica, anche "come se fosse il 2000" (data di partenza di Shadow)
openssl verify -CAfile cacert.pem servercert.pem clientcert.pem
openssl verify -CAfile cacert.pem -attime 946684800 servercert.pem clientcert.pem

openssl x509 -in servercert.pem -noout -dates -subject

# 4. Concatena certificato e key
cat servercert.pem server.key > server.pem
cat clientcert.pem client.key > client.pem

