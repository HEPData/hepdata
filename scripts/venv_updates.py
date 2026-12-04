#!/usr/bin/env python

import requests
import sys
import os
from datetime import datetime

FILE_LOCATION = "venv_updates.txt"

ONLY_UPGRADED = False # AKA. Filter upgraded -f

def help():
    print("USAGE: venv_updates FILE_NAME [-o] [-s STRING]\n")
    print("-o | Write output to file\n")
    print("-s | Only process packages when STRING is in the package name\n")
    print("-f | Show only (filter out) the packages which can be upgraded")
    print("Example: venv_updates requirements.txt -o -s invenio -f\n")


def parse_args():
    global ONLY_UPGRADED
    args = sys.argv[1:]
    if not args or "help" in args or "-h" in args or "--help" in args:
        return None, False, None
    requirements_file = None
    output = False
    filter_string = None

    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ["-o", "--output"]:
            output = True
        elif arg == "-s":
            if i + 1 >= len(args) or args[i + 1].startswith("-"):
                return None, False, None
            filter_string = args[i + 1]
            i += 1
        elif arg == "-f":
            ONLY_UPGRADED = True
        elif not arg.startswith("-") and requirements_file is None:
            requirements_file = arg
        i += 1

    return requirements_file, output, filter_string


def get_version(package_name):
    req = requests.get("https://pypi.org/pypi/{}/json".format(package_name))
    req.raise_for_status()
    return req.json()["info"]["version"]


def parse_requirements(requirements_file):
    reqs = []
    with open(requirements_file, "r", newline="") as f:
        for line in f:
            if "==" not in line:
                continue
            name, version = line.split("==", 1)
            reqs.append([name.strip(), version.strip().split(" ", 1)[0]])
    return reqs


def should_output(current, max_version):
    return not (ONLY_UPGRADED and current == max_version)


def write_info(output_file, name, current=None, max_version=None, error=False):
    if error:
        output_file.write("ERROR: {}\n\n".format(name))
        return
    status = "MAX" if current == max_version else "UPDATE"

    if not should_output(current, max_version):
        return

    output_file.write("{} ({} -> {}) - {}\n\n".format(name, current, max_version, status))


def check_requirements(requirements_file, output, filter_string=None):
    print("Checking Requirements\n")
    reqs = parse_requirements(requirements_file)
    output_file = None

    if output:
        output_file = open(FILE_LOCATION, "w+")
        output_file.write("Generated at: {}\n\n".format(datetime.today()))

    for name, current_version in reqs:
        if filter_string and filter_string not in name:
            continue
        package_lookup = name.split("[", 1)[0]
        try:
            max_version = get_version(package_lookup).strip()
            if should_output(current_version, max_version):
                print("{} ({} -> {})".format(name, current_version, max_version))
            if output:
                write_info(output_file, name, current_version, max_version)
        except Exception as e:
            print("ERROR: {}\n".format(name))
            print(f"E: {e}")
            print()
            if output:
                write_info(output_file, name, error=True)

    if output and output_file:
        output_file.close()

    print("\nCompleted!")


def main():
    requirements_file, output, filter_string = parse_args()
    if not requirements_file:
        help()
        return
    if not os.path.isfile(requirements_file):
        print("Requirements file not found: {}".format(requirements_file))
        return
    check_requirements(requirements_file, output, filter_string)


main()
