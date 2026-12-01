import os
import boto3


class FilesystemBackend:
    def __init__(self, name, root):
        self.name = name
        self.root = root

    def put(self, key, data):
        path = os.path.join(self.root, key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def get(self, key):
        with open(os.path.join(self.root, key), "rb") as f:
            return f.read()

    def read_range(self, key, offset, size):
        with open(os.path.join(self.root, key), "rb") as f:
            f.seek(offset)
            return f.read(size)

    def delete(self, key):
        os.remove(os.path.join(self.root, key))


class S3Backend:
    def __init__(self):
        self.name = "boto3"
        self.bucket = "benchmark"
        self.client = boto3.client(
            "s3",
            endpoint_url="http://localhost:9000",
            aws_access_key_id="minioadmin",
            aws_secret_access_key="minioadmin123"
        )

    def put(self, key, data):
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=data
        )

    def get(self, key):
        return self.client.get_object(
            Bucket=self.bucket, Key=key
        )["Body"].read()

    def read_range(self, key, offset, size):
        return self.client.get_object(
            Bucket=self.bucket,
            Key=key,
            Range=f"bytes={offset}-{offset + size - 1}"
        )["Body"].read()

    def delete(self, key):
        self.client.delete_object(
            Bucket=self.bucket, Key=key
        )
