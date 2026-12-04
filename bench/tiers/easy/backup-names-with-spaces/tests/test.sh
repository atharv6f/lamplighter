#!/bin/bash
# The reward is 1 only when the check of what the agent left in /app passes.
mkdir -p /logs/verifier
python3 /tests/check.py
passed=$?
# The check runs the agent's code as nobody, and every user can write to
# /logs/verifier. The check has stopped that code by now, so any reward file
# it left there is removed before the real one is written.
rm -rf /logs/verifier/reward.json /logs/verifier/reward.txt
if [ "$passed" -eq 0 ]; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
