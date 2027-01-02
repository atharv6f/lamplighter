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
too. Never make a second table only for such sums.
- A table with something of its own for each kind, such as a budget, can use the rows \
of another: "=SUMIFS([Receipts!Amount],[Receipts!What for],[What for])". A whole \
column of another table is written with that table's name and "!", always in a \
function. A table in another tab goes by the name of its tab.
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
- `key` is for the columns that tell two rows apart. A row is found again by them.
- To color rows, give the table `marks`: [{"name": "New today", "color": "yellow", \
"formula": "=[Added]=TODAY()"}]. Every row its formula is true in gets the color, \
rows added later too. The name says what the color means. The colors are yellow, \
orange, red, green and blue, and the Excel file has them too.
- To color the new rows of a list that grows, give it a date column with the day \
each row was added, and a mark for today. Nobody then has to take old colors off.
- To color one row alone, write "_mark": "yellow" in that row. "_mark": "none" keeps \
the color of every mark off it.
- To show only some rows, give the table a `filter`: [{"column": "What for", \
"is": ["Meals"]}, {"column": "Amount", "from": 30}]. It hides the others and takes \
nothing out, and formulas go on counting every row. Amounts and days have `from`, `to` \
or both, and a day can have "during": "this week" (or today, before this week, this \
month, this year) instead.
- To put the rows in an order, give the table a `sort`: {"column": "Amount", \
"down": true}.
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
- A mark: add {"marks": [{ ... }]} after its table. "_mark": null in a row takes \
that row's own color off, and "marks": [] in a table takes off every color it has.
- A column, number or mark: write only what changes, such as {"name": "Cost"}. \
What you leave out stays, and null takes a formula or total out. Every formula that \
uses a column goes on working when it gets a new name.
- A table: what you leave out stays, so leave out "rows" to keep the rows.
- When someone asks to see only some rows, write only {"filter": [{ ... }]} to the \
table, and never take rows out for it. "filter": [] shows all rows again. For another \
order write only {"sort": { ... }}, and "sort": null puts it back.
"""
