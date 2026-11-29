#!/bin/bash
# strength: verifies
# report/total.txt holds one number: the sum of the second column of
# data/sales.csv, below its header line. The check works the sum out itself.
sales=data/sales.csv
total=report/total.txt
if [ ! -f "$sales" ]; then echo "$sales is missing, so there is nothing to add up"; exit 1; fi
if [ ! -f "$total" ]; then echo "$total is missing"; exit 1; fi
want=$(awk -F, 'NR > 1 { sum += $2 } END { printf "%d", sum }' "$sales")
if [ "$(grep -c '' "$total")" -ne 1 ]; then echo "$total is not one line"; exit 1; fi
got=$(tr -d ' \t\r\n' < "$total")
if ! [[ "$got" =~ ^-?[0-9]+$ ]]; then echo "$total holds '$got', which is not a whole number"; exit 1; fi
if [ "$got" != "$want" ]; then echo "$total holds $got, but the second column of $sales adds up to $want"; exit 1; fi
echo "$total holds $got, the sum of the second column of $sales"
