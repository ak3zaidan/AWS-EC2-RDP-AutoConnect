#!/usr/bin/env python3
"""Stop every EC2 instance in all regions.

Usage:
  ./.venv/bin/python stop_all.py           # stop everything
  ./.venv/bin/python stop_all.py --wait    # also wait until all are fully stopped
"""

import argparse

import boto3

REGIONS = ["us-west-2", "us-east-1", "us-east-2"]  # Oregon, Virginia, Ohio


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", action="store_true",
                    help="wait until every instance reaches 'stopped'")
    args = ap.parse_args()

    waiting = []
    for region in REGIONS:
        ec2 = boto3.client("ec2", region_name=region)
        reservations = ec2.describe_instances(
            Filters=[{"Name": "instance-state-name",
                      "Values": ["pending", "running"]}]
        )["Reservations"]
        ids = [i["InstanceId"] for r in reservations for i in r["Instances"]]
        if not ids:
            print(f"[{region}] nothing running")
            continue
        ec2.stop_instances(InstanceIds=ids)
        print(f"[{region}] stopping {len(ids)} instance(s)")
        waiting.append((region, ec2, ids))

    if args.wait:
        for region, ec2, ids in waiting:
            print(f"[{region}] waiting for {len(ids)} to stop...")
            ec2.get_waiter("instance_stopped").wait(
                InstanceIds=ids, WaiterConfig={"Delay": 15, "MaxAttempts": 40}
            )
    print("Done.")


if __name__ == "__main__":
    main()
