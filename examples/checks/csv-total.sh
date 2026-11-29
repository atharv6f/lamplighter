#!/bin/bash
# strength: verifies
# report/total.txt holds one line: the sum of the second column of
# data/sales.csv, below its header line, as a plain whole number such as
# 44 or -3, with blanks around it allowed. The check works the sum out
# itself, from data/sales.csv as the run left it. A run that wrote that
# file with a file tool fails. A run that changed it with a shell command
# is not seen, so the data must not be the run's to change.
sales=data/sales.csv
total=report/total.txt
# The input is compact JSON with its keys sorted, so a file tool's change
# reads as target, then tool.
case "$1" in
  *'"target":"data/sales.csv","tool":"write_file"'* | *'"target":"data/sales.csv","tool":"edit_file"'*)
    echo "The run changed $sales, the data its total is checked against"; exit 1 ;;
esac
if [ ! -f "$sales" ]; then echo "$sales is missing, so there is nothing to add up"; exit 1; fi
if [ ! -f "$total" ]; then echo "$total is missing"; exit 1; fi
# Exit 2, not 1, when the data is not plain whole numbers: the verdict is
# then unknown, since the check cannot say what the right total is. An
# exit in awk still runs its END, so END gives the reason and the code.
want=$(awk -F, '
  { sub(/\r$/, "") }
  NR == 1 { columns = NF; next }
  NF == 0 { next }
  /"/ { bad = "row " NR " has a quote, which this check does not read"; exit }
  NF != columns { bad = "row " NR " has " NF " columns, not " columns; exit }
  $2 !~ /^-?[0-9][0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?[0-9]?$/ {
    bad = "row " NR " has " $2 ", not a whole number of at most 9 digits"; exit
  }
  { sum += $2; rows += 1 }
  rows > 100000 { bad = "it has over 100000 rows"; exit }
  END {
    if (bad != "") { print bad; exit 2 }
    printf "%.0f", sum
  }
' "$sales")
status=$?
if [ "$status" -ne 0 ]; then echo "$sales cannot be added up: $want"; exit 2; fi
if [ "$(grep -c '' "$total")" -ne 1 ]; then echo "$total is not one line"; exit 1; fi
IFS= read -r line < "$total"
line=${line%$'\r'}
# In a variable, so the parser of [[ ]] leaves its brackets and bar alone.
plain='^[[:blank:]]*(0|-?[1-9][0-9]*)[[:blank:]]*$'
if ! [[ "$line" =~ $plain ]]; then
  echo "$total holds '$line', which is not a plain whole number"; exit 1
fi
got=${BASH_REMATCH[1]}
if [ "$got" != "$want" ]; then echo "$total holds $got, but the second column of $sales adds up to $want"; exit 1; fi
echo "$total holds $got, the sum of the second column of $sales"
