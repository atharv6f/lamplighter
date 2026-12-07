#!/bin/sh
# A made-up tidy step: all it does is write down that it ran.
echo tidied >> "$(dirname "$0")/runs.log"
