#!/bin/bash
set -e

mkdir -p /data/warm /data/hot /data/cold /data/state

echo "${AWS_ACCESS_KEY_ID}:${AWS_SECRET_ACCESS_KEY}" > /etc/passwd-s3fs
chmod 600 /etc/passwd-s3fs

until curl -sf "${S3_ENDPOINT}/minio/health/live" > /dev/null; do
    sleep 2
done

python3 - <<'PY'
import os
import boto3

s3 = boto3.client(
    "s3",
    endpoint_url=os.environ["S3_ENDPOINT"],
    aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
    aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"]
)

bucket = os.environ["S3_BUCKET"]

if bucket not in [b["Name"] for b in s3.list_buckets()["Buckets"]]:
    s3.create_bucket(Bucket=bucket)

print("Bucket готов:", bucket, flush=True)
PY

s3fs "${S3_BUCKET}" /data/warm \
    -o passwd_file=/etc/passwd-s3fs \
    -o url="${S3_ENDPOINT}" \
    -o use_path_request_style \
    -o allow_other

mountpoint -q /data/warm

echo "S3FS mounted successfully"

exec sleep infinity
