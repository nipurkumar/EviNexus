"""Provision a new, private synthetic MinIO deployment."""

import os

from minio import Minio
from minio.credentials import StaticProvider
from minio.minioadmin import MinioAdmin
from minio.versioningconfig import ENABLED, VersioningConfig

original, derived = "evinexus-originals", "evinexus-derived"
endpoint = os.environ.get("EVI_STORAGE_INIT_ENDPOINT", "minio:9000")
key, secret = os.environ["MINIO_ROOT_USER"], os.environ["MINIO_ROOT_PASSWORD"]
client = Minio(endpoint, access_key=key, secret_key=secret, secure=False)
admin = MinioAdmin(
    endpoint=endpoint, credentials=StaticProvider(key, secret), secure=False
)


def allow(actions, resource):
    return {
        "Effect": "Allow",
        "Action": [f"s3:{action}" for action in actions],
        "Resource": [f"arn:aws:s3:::{resource}"],
    }


def main():
    for bucket in (original, derived):
        if not client.bucket_exists(bucket):
            client.make_bucket(bucket)
        client.set_bucket_versioning(bucket, VersioningConfig(ENABLED))
    original_read = allow(["GetObjectVersion"], f"{original}/originals/*")
    policies = {
        "api": [
            original_read,
            allow(["PutObject", "AbortMultipartUpload"], f"{original}/originals/*"),
            allow(["GetObjectVersion"], f"{derived}/derived/*"),
            allow(["GetBucketVersioning"], original),
            allow(["GetBucketVersioning"], derived),
        ],
        "preserve": [original_read, allow(["GetObject"], f"{original}/originals/*")],
        "reader": [original_read],
        "writer": [
            allow(["PutObject", "AbortMultipartUpload"], f"{derived}/derived/*")
        ],
    }
    for name, rules in policies.items():
        user = f"evi_{name}"
        admin.user_add(user, os.environ[f"EVI_{name.upper()}_SECRET"])
        admin.policy_add(user, policy={"Version": "2012-10-17", "Statement": rules})
        admin.policy_set(user, user=user)


if __name__ == "__main__":
    main()
