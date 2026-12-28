"""The words that tell a model how to write a sheet."""

HOW_TO = """\
Write a sheet as JSON. One table is one object:

{"name": "Receipts", "note": "January",
 "columns": [
  {"name": "Date", "type": "date", "key": true},
  {"name": "Where", "type": "text", "key": true},
  {"name": "What for", "type": "choice", "choices": ["Meals", "Travel"]},
  {"name": "Amount", "type": "money", "currency": "$", "total": "=SUM([Amount])"},
  {"name": "Share", "type": "percent", "decimals": 0,
   "formula": "=[Amount]/SUM([Amount])"}],
 "numbers": [
  {"name": "Meals", "type": "money", "currency": "$",
   "formula": "=SUMIF([What for],\\"Meals\\",[Amount])"}],
 "rows": [
  {"Date": "2026-01-11", "Where": "Alma", "What for": "Meals", "Amount": 46.5,
   "_from": {"email": "Your receipt from Alma"}},
  {"Date": "2026-01-09", "Where": "City Taxi", "What for": "Travel", "Amount": 22}]}

For more tables write {"tables": [ ... ]}.

- A column's type is text, number, money, percent, date, tick or choice.
- Never work a number out yourself. Whatever can be worked out from the rows is a \
formula: in each row (`formula`), below a column (`total`), or above the table \
(`numbers`). A number can't use another number: write the whole formula, such as \
=SUM([Amount])*0.2.
- A sum for each kind, person or month goes in `numbers` of the table that has the \
rows, one number for each, with SUMIF or SUMIFS. It then counts the rows added later \
too. Never make a second table for such sums: a formula reaches only its own table.
- A sum for this week, from Monday on, is \
"=SUMIFS([Amount],[Date],\\">=\\"&TODAY()-WEEKDAY(TODAY(),3))". For this month it is \
"=SUMIFS([Amount],[Date],\\">\\"&EOMONTH(TODAY(),-1))".
- A formula names columns in [ ], never cells such as B2. In a row, [Amount] is \
that row's own amount, and SUM([Amount]) adds up the whole column. The functions \
are Excel's, such as SUM, SUMIF, COUNTIF, AVERAGE, ROUND, IF, TODAY and XLOOKUP.
- Leave a column with a formula out of the rows.
- Amounts are plain numbers, 1234.5. 15% is 0.15. A day is 2026-01-31. A tick is \
true or false.
- A sheet has no charts. When one is asked for, keep the sheet and make a page \
that reads it and draws the chart.
- `key` marks the columns that tell two rows apart. A row is found again by them.
- `_from` says where a row came from: one of email, file, web, event or chat, with \
its title. Leave it out when you don't know.

To change a sheet, use the id of the smallest part that holds the change.
- A row: write only the cells that change, {"Amount": 48}. null empties a cell.
- One rule for all rows: write to the column {"set": "=[Amount]*1.05"}, and to \
change only some of them add "where": "=[What for]=\\"Meals\\"".
- A new row: add {"rows": [{ ... }]} after its table or after another row. One with \
the same key as a row that is there changes that row.
- A new column or number: add {"columns": [{ ... }]} or {"numbers": [{ ... }]} after \
its table, or after the column or number it goes beside.
- A column or number: write only what changes, such as {"name": "Cost"}. What you \
leave out stays, and null takes a formula or total out. Every formula that uses a \
column goes on working when it gets a new name.
- A table: what you leave out stays, so leave out "rows" to keep the rows.
"""
