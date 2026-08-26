#!/usr/bin/env python3
"""
Launch RDP connections one by one in Microsoft Remote Desktop, autofilling
each password from credentials.csv (produced by ec2_connect.py).

Usage:
  python3 launch_all.py                 # launch everything, 5s apart
  python3 launch_all.py --only Name     # launch one instance (test with this first!)
  python3 launch_all.py --delay 8       # change stagger delay

REQUIRES: your terminal app must have Accessibility permission
(System Settings -> Privacy & Security -> Accessibility) so it can type
keystrokes. Don't use the keyboard/mouse while this runs -- keystrokes go
to whatever window is focused.
"""

import argparse
import csv
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
CSV_PATH = HERE / "credentials.csv"
RDP_DIR = HERE / "rdp"
APP = "Microsoft Remote Desktop"

# Waits for the credential prompt (a sheet on any window, or a dialog with a
# secure text field), types the password (passed as argv so special characters
# and quoting are safe), presses Return, then waits for a possible certificate
# warning and clicks Continue. Types NOTHING if no prompt is found.
APPLESCRIPT = '''
on findPrompt()
    tell application "System Events"
        tell process "''' + APP + '''"
            repeat with w in windows
                try
                    if exists static text "Enter Your User Account" of sheet 1 of w then return true
                end try
            end repeat
        end tell
    end tell
    return false
end findPrompt

on run argv
    set thePassword to item 1 of argv
    tell application "System Events"
        tell process "''' + APP + '''" to set frontmost to true
    end tell
    -- wait up to 20s for the password prompt
    set foundPrompt to false
    set deadline to (current date) + 20
    repeat while (current date) < deadline
        if my findPrompt() then
            set foundPrompt to true
            exit repeat
        end if
        delay 0.5
    end repeat
    if not foundPrompt then return "NOPROMPT"
    delay 0.7
    tell application "System Events"
        tell process "''' + APP + '''"
            set frontmost to true
            keystroke thePassword
            delay 0.3
            keystroke return
            -- certificate warning: wait up to 15s, click Continue if it appears.
            -- The button is nested in unnamed groups inside the sheet, so walk
            -- the sheet's entire contents instead of using a direct path.
            set deadline to (current date) + 15
            repeat while (current date) < deadline
                repeat with w in windows
                    try
                        set certSheet to sheet 1 of w
                        set els to entire contents of certSheet
                        set isCert to false
                        repeat with e in els
                            try
                                if role of e is "AXStaticText" and (value of e contains "certificate") then
                                    set isCert to true
                                    exit repeat
                                end if
                            end try
                        end repeat
                        if isCert then
                            repeat with e in els
                                try
                                    if role of e is "AXButton" and name of e is "Continue" then
                                        click e
                                        return "OK"
                                    end if
                                end try
                            end repeat
                        end if
                    end try
                end repeat
                delay 0.5
            end repeat
        end tell
    end tell
    return "OK"
end run
'''


def load_rows(only=None):
    if not CSV_PATH.exists():
        sys.exit(f"{CSV_PATH} not found -- run ec2_connect.py first")
    with CSV_PATH.open() as f:
        rows = [r for r in csv.DictReader(f)]
    rows = [r for r in rows if not r["password"].startswith("ERROR")]
    if only:
        rows = [r for r in rows if only.lower() in r["name"].lower()
                or only == r["instance_id"]]
        if not rows:
            sys.exit(f"no instance matching '{only}' in credentials.csv")
    return rows


def launch(row):
    rdp_file = RDP_DIR / f"{row['name']}-{row['instance_id']}.rdp"
    if not rdp_file.exists():
        print(f"  SKIP: {rdp_file.name} not found")
        return
    subprocess.run(["open", "-a", APP, str(rdp_file)], check=True)
    # hand the password to the AppleScript via argv, never via shell string
    result = subprocess.run(
        ["osascript", "-e", APPLESCRIPT, row["password"]],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"  WARN: autofill failed for {row['name']}: {result.stderr.strip()}")
        print("        (is Accessibility permission granted to your terminal?)")
    elif result.stdout.strip() == "NOPROMPT":
        print(f"  WARN: no password prompt appeared for {row['name']} -- typed nothing.")
        print("        Connection may still be opening; enter it manually or re-run with --only.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="launch only instances whose name matches, or an instance id")
    ap.add_argument("--delay", type=float, default=5.0, help="seconds between launches")
    args = ap.parse_args()

    rows = load_rows(args.only)
    print(f"Launching {len(rows)} connection(s), {args.delay}s apart.")
    print("HANDS OFF the keyboard/mouse until it finishes.\n")
    time.sleep(2)

    for n, row in enumerate(rows, 1):
        print(f"[{n}/{len(rows)}] {row['name']} ({row['ip']})")
        launch(row)
        if n < len(rows):
            time.sleep(args.delay)

    print("\nDone.")


if __name__ == "__main__":
    main()
