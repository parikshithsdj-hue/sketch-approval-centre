#!/bin/sh
cd "$(dirname "$0")" || exit 1
python3 launch.py start || { echo 'Python 3.9 or newer is required.'; read -r ignored; }
