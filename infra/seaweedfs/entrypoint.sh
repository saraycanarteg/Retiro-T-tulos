#!/bin/sh
set -eu

if [ -z "${S3_ACCESS_KEY:-}" ] || [ -z "${S3_SECRET_KEY:-}" ]; then
  echo "S3_ACCESS_KEY y S3_SECRET_KEY son obligatorios" >&2
  exit 2
fi

cat > /tmp/s3.json <<EOF
{
  "identities": [
    {
      "name": "retiro_app",
      "credentials": [
        {
          "accessKey": "${S3_ACCESS_KEY}",
          "secretKey": "${S3_SECRET_KEY}"
        }
      ],
      "actions": ["Admin", "Read", "Write", "List", "Tagging"]
    }
  ]
}
EOF

exec weed server -s3 -s3.config=/tmp/s3.json -dir=/data -volume.max=10
