#!/usr/bin/env python3
"""
Start all EC2 instances across regions, generate an RDP file for each,
and decrypt each Windows Administrator password using the local .pem keys.

Outputs (in this folder):
  rdp/<Name>-<instance-id>.rdp   -- double-click to connect
  credentials.csv                -- region, name, id, ip, username, password
"""

import base64
import csv
import sys
import time
from pathlib import Path

import boto3
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

REGIONS = ["us-west-2", "us-east-1", "us-east-2"]  # Oregon, Virginia, Ohio
HERE = Path(__file__).parent
RDP_DIR = HERE / "rdp"
CSV_PATH = HERE / "credentials.csv"

# Load every .pem in this folder, keyed by filename stem (= EC2 key pair name)
PRIVATE_KEYS = {}
for pem in HERE.glob("*.pem"):
    PRIVATE_KEYS[pem.stem] = serialization.load_pem_private_key(
        pem.read_bytes(), password=None
    )


def instance_name(inst):
    for tag in inst.get("Tags", []):
        if tag["Key"] == "Name" and tag["Value"]:
            return tag["Value"].replace("/", "_").replace(" ", "_")
    return "unnamed"


def decrypt_password(ec2, instance_id, key_name):
    """Fetch and decrypt the Windows Administrator password. Retries because
    password data can lag briefly after an instance starts."""
    key = PRIVATE_KEYS.get(key_name)
    if key is None:
        return f"ERROR: no {key_name}.pem found in folder"
    for attempt in range(12):  # up to ~2 minutes
        data = ec2.get_password_data(InstanceId=instance_id)["PasswordData"].strip()
        if data:
            return key.decrypt(base64.b64decode(data), padding.PKCS1v15()).decode()
        time.sleep(10)
    return "ERROR: password data not available yet (try re-running in a few min)"


def write_rdp(path, ip):
    path.write_text(
        f"full address:s:{ip}:3389\n"
        "username:s:Administrator\n"
        "prompt for credentials:i:1\n"
        "screen mode id:i:2\n"
        "authentication level:i:2\n"
    )


def main():
    RDP_DIR.mkdir(exist_ok=True)
    rows = []

    for region in REGIONS:
        ec2 = boto3.client("ec2", region_name=region)
        reservations = ec2.describe_instances(
            Filters=[{"Name": "instance-state-name",
                      "Values": ["pending", "running", "stopping", "stopped"]}]
        )["Reservations"]
        instances = [i for r in reservations for i in r["Instances"]]
        if not instances:
            print(f"[{region}] no instances found")
            continue

        stopped = [i["InstanceId"] for i in instances
                   if i["State"]["Name"] in ("stopped", "stopping")]
        print(f"[{region}] {len(instances)} instances, starting {len(stopped)} stopped ones...")
        if stopped:
            ec2.start_instances(InstanceIds=stopped)

        all_ids = [i["InstanceId"] for i in instances]
        print(f"[{region}] waiting for all {len(all_ids)} to be running...")
        ec2.get_waiter("instance_running").wait(
            InstanceIds=all_ids, WaiterConfig={"Delay": 10, "MaxAttempts": 60}
        )

        # Re-describe: public IPs are assigned after start
        reservations = ec2.describe_instances(InstanceIds=all_ids)["Reservations"]
        for inst in (i for r in reservations for i in r["Instances"]):
            iid = inst["InstanceId"]
            name = instance_name(inst)
            ip = inst.get("PublicIpAddress") or inst.get("PrivateIpAddress", "NO-IP")
            key_name = inst.get("KeyName", "")

            print(f"[{region}] {name} ({iid}) {ip} -- decrypting password...")
            password = decrypt_password(ec2, iid, key_name)

            write_rdp(RDP_DIR / f"{name}-{iid}.rdp", ip)
            rows.append([region, name, iid, ip, "Administrator", password])

    with CSV_PATH.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["region", "name", "instance_id", "ip", "username", "password"])
        writer.writerows(rows)

    errors = sum(1 for r in rows if r[5].startswith("ERROR"))
    print(f"\nDone. {len(rows)} instances -> RDP files in {RDP_DIR}, passwords in {CSV_PATH}")
    if errors:
        print(f"WARNING: {errors} passwords failed -- see credentials.csv, re-run to retry")
        sys.exit(1)


if __name__ == "__main__":
    main()
