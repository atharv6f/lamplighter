// The text of a sheet's page: each table with its name, the numbers above
// it, its rows and its totals. Every part carries its id in `data-part`.

import LinkRecords
import Words

/// The text of a sheet's page.
public enum SheetPage {
    /// The whole page.
    public static func text(of tables: [ShownTable], look: ArtifactLook, canWrite: Bool) -> String {
        "<title></title>" + LookScript.element(style(look))
            + "<main>\(content(of: tables, canWrite: canWrite))</main>"
    }

    /// What stands in the page, to put into it when a cell has changed.
    /// `canWrite` is whether the owner can type in a cell.
    public static func content(of tables: [ShownTable], canWrite: Bool) -> String {
        tables.map { section($0, canWrite) }.joined()
    }

    private static func section(_ table: ShownTable, _ canWrite: Bool) -> String {
        var text = "<section><h1 data-part=\"\(escaped(table.id))\">\(escaped(table.name))</h1>"
        if !table.note.isEmpty { text += "<p class=\"quiet\">\(escaped(table.note))</p>" }
        if let whyNot = table.whyNot {
            let words = "\(SheetWords.sumsNotShown.text) \(whyNot)"
            text += "<p class=\"quiet\" role=\"status\">\(escaped(words))</p>"
        }
        if !table.numbers.isEmpty {
            text += "<div class=\"numbers\">\(table.numbers.map(number).joined())</div>"
        }
        if !table.marks.isEmpty {
            text += "<div class=\"marks\">\(table.marks.map { mark($0, canWrite) }.joined())</div>"
        }
        text += shownRows(table, canWrite)
        text += "<div class=\"wide\"><table>\(head(table, canWrite))<tbody>"
        text += table.rows.map { row($0, of: table, canWrite) }.joined()
        // A row goes to the end, which a long table doesn't show. In a filtered
        // one it could be hidden as soon as its first cell is typed.
        if canWrite, table.rowsLeft == 0, !table.isFiltered { text += emptyRow(table) }
        text += "</tbody>\(totals(table, canWrite))</table></div>"
        if table.rowsLeft > 0 {
            let words = SheetWords.shownOf(
                rows: table.rows.count, of: table.rows.count + table.rowsLeft)
            text += "<p class=\"quiet\">\(escaped(words.text))</p>"
        }
        return text + "</section>"
    }

    private static func number(_ number: ShownTable.Number) -> String {
        "<button class=\"number\" aria-expanded=\"false\" data-part=\"\(escaped(number.id))\">"
            + "<small>\(escaped(number.name))</small><b\(wrong(number.value))>"
            + "\(escaped(number.value.text))</b></button>"
    }

    /// What a color means. Pressed, it can be changed or taken off.
    private static func mark(_ mark: ShownTable.Mark, _ canWrite: Bool) -> String {
        let inside = "<i data-color=\"\(mark.color.rawValue)\"></i>\(escaped(mark.name))"
        let color = "aria-description=\"\(escaped(SheetWords.name(of: mark.color).text))\""
        if !canWrite { return "<span \(color)>\(inside)</span>" }
        return "<button aria-expanded=\"false\" \(color) data-colors=\"\(escaped(mark.id))\">"
            + "\(inside)</button>"
    }

    /// How many rows show and why the others don't, over the table.
    private static func shownRows(_ table: ShownTable, _ canWrite: Bool) -> String {
        guard table.isFiltered else { return "" }
        let showing = table.rows.count + table.rowsLeft
        let count = SheetWords.rowsShown(showing, of: showing + table.rowsHidden).text
        let filters = table.columns.compactMap { column in
            column.filter.map { filter in
                let words = escaped(SheetWords.filter(filter, by: column))
                if !canWrite { return "<span class=\"kept\">\(words)</span>" }
                let off = escaped(SheetWords.takeFilterOff.text)
                return "<button class=\"kept\" data-showall=\"\(escaped(column.id))\" "
                    + "title=\"\(off)\" aria-description=\"\(off)\">\(words)<i>×</i></button>"
            }
        }
        let all =
            canWrite
            ? "<button class=\"all\" data-showall=\"\(escaped(table.id))\">"
                + "\(escaped(SheetWords.showAll.text))</button>" : ""
        return "<div class=\"shown\"><span role=\"status\">\(escaped(count))</span>"
            + "\(filters.joined())\(all)</div>"
    }

    private static func head(_ table: ShownTable, _ canWrite: Bool) -> String {
        let names = table.columns.map { column in
            let choices = column.choices.map { "<option>\(escaped($0))</option>" }.joined()
            // The choices lie here once, for the field of any cell under it.
            let kept = choices.isEmpty ? "" : "<template><option></option>\(choices)</template>"
            let sort = table.sort?.column == column.id ? table.sort : nil
            let order = sort.map { " aria-sort=\"\($0.down ? "descending" : "ascending")\"" }
            let name = escaped(column.name)
            let filtered = column.filter == nil ? "" : " data-filtered"
            let pressed =
                "<button aria-expanded=\"false\" data-view=\"\(escaped(column.id))\">\(name)</button>"
            return "<th scope=\"col\"\(column.right ? " class=\"right\"" : "")\(order ?? "")"
                + "\(filtered) data-part=\"\(escaped(column.id))\">\(canWrite ? pressed : name)"
                + "\(kept)</th>"
        }
        return "<thead><tr>\(names.joined())\(canWrite ? "<td></td>" : "")</tr></thead>"
    }

    private static func row(_ row: ShownTable.Row, of table: ShownTable, _ canWrite: Bool)
        -> String
    {
        let cells = zip(table.columns, row.cells).map { column, value in
            cell(value, column, part: "\(row.id).\(column.id)", canWrite)
        }
        let end = canWrite ? endCell(row) : ""
        let color = row.mark.map {
            " data-color=\"\($0.rawValue)\" "
                + "aria-description=\"\(escaped(SheetWords.colored($0).text))\""
        }
        return "<tr data-part=\"\(escaped(row.id))\"\(color ?? "")>\(cells.joined())\(end)</tr>"
    }

    /// The place at a row's end with what colors the row and what takes it
    /// out. An earlier version of the sheet still has it.
    private static func endCell(_ row: ShownTable.Row) -> String {
        let color = escaped((row.mark.map(SheetWords.rowIs) ?? SheetWords.colorThisRow).text)
        let words = escaped(SheetWords.deleteThisRow.text)
        return "<td class=\"end\"><button class=\"dot\" aria-expanded=\"false\" "
            + "data-colors=\"\(escaped(row.id))\" aria-label=\"\(color)\" title=\"\(color)\">"
            + "</button><button data-row=\"\(escaped(row.id))\" "
            + "aria-label=\"\(words)\" title=\"\(words)\">×</button></td>"
    }

    private static func cell(
        _ value: ShownTable.Value, _ column: ShownTable.Column, part: String, _ canWrite: Bool
    ) -> String {
        let opening = "<td\(column.right ? " class=\"right\"" : "")"
        let named = "data-part=\"\(escaped(part))\""
        if column.worked {
            return "\(opening)>\(pressable(value, named))</td>"
        }
        if column.type == "tick" {
            let on = value.text == "Yes"
            return "\(opening)><button class=\"tick\" role=\"checkbox\" aria-checked=\"\(on)\" "
                + "aria-label=\"\(escaped(column.name))\"\(canWrite ? "" : " disabled") "
                + "\(named)></button></td>"
        }
        if !canWrite { return "\(opening) \(named)>\(escaped(value.text))</td>" }
        let day = value.day.map { " data-day=\"\(escaped($0))\"" } ?? ""
        return "\(opening) tabindex=\"-1\" data-edit=\"\(escaped(column.type))\"\(day) \(named)>"
            + "\(escaped(value.text))</td>"
    }

    /// The row at the end that the owner types in to add one. Its cells are
    /// named by the table and their column, since it has no id yet.
    private static func emptyRow(_ table: ShownTable) -> String {
        func isTypedIn(_ column: ShownTable.Column) -> Bool {
            !column.worked && column.type != "tick"
        }
        let first = table.columns.first(where: isTypedIn)?.id
        let cells = table.columns.map { column in
            let opening = "<td\(column.right ? " class=\"right\"" : "")"
            guard isTypedIn(column) else { return opening + "></td>" }
            let words =
                column.id == first ? " data-words=\"\(escaped(SheetWords.addARow.text))\"" : ""
            return "\(opening) tabindex=\"-1\" data-edit=\"\(escaped(column.type))\"\(words) "
                + "data-new=\"\(escaped("\(table.id).\(column.id)"))\"></td>"
        }
        return "<tr class=\"new\">\(cells.joined())<td></td></tr>"
    }

    private static func totals(_ table: ShownTable, _ canWrite: Bool) -> String {
        guard table.columns.contains(where: { $0.total != nil }) else { return "" }
        let cells = table.columns.map { column in
            let total = column.total.map {
                // The whole stands beside what shows, so neither is taken for the other.
                let whole = $0.of.map { "<small> \(escaped(SheetWords.ofAll($0)))</small>" }
                return pressable($0, "data-part=\"\(escaped(column.id))\"") + (whole ?? "")
            }
            return "<td\(column.right ? " class=\"right\"" : "")>\(total ?? "")</td>"
        }
        return "<tfoot><tr>\(cells.joined())\(canWrite ? "<td></td>" : "")</tr></tfoot>"
    }

    /// A number that says what is behind it when it is pressed.
    private static func pressable(_ value: ShownTable.Value, _ named: String) -> String {
        "<button aria-expanded=\"false\" \(named)\(wrong(value))>\(escaped(value.text))</button>"
    }

    private static func wrong(_ value: ShownTable.Value) -> String {
        value.wrong == true ? " class=\"wrong\"" : ""
    }

    /// A text as it stands in a page, also inside an attribute's quotes.
    static func escaped(_ text: String) -> String {
        var safe = ""
        for scalar in text.unicodeScalars {
            switch scalar {
            case "&": safe += "&amp;"
            case "<": safe += "&lt;"
            case ">": safe += "&gt;"
            case "\"": safe += "&quot;"
            default: safe.unicodeScalars.append(scalar)
            }
        }
        return safe
    }

    /// What each color looks like over the look's page, in the table, above it
    /// and in the card one chooses from.
    private static var colors: String {
        SheetColor.allCases.map { color in
            let (red, green, blue, share) = color.overPage
            return "[data-color=\(color.rawValue)]{--color:"
                + "color-mix(in srgb,rgb(\(red) \(green) \(blue)) \(share)%,var(--page))}"
        }.joined()
    }

    /// The look's name is free text and stays out. Its colors and fonts are
    /// checked where the look is saved.
    static func style(_ look: ArtifactLook) -> String {
        let room =
            switch look.spacing {
            case .tight: 4
            case .airy: 12
            default: 8
            }
        return """
            :root{--page:\(look.pageColor);--text:\(look.textColor);--quiet:\(look.quietColor);\
            --accent:\(look.accentColor);--corners:\(look.corners)pt;\
            --line:color-mix(in srgb,var(--text) 10%,transparent);\
            --shade:color-mix(in srgb,var(--text) 5%,transparent)}
            *{box-sizing:border-box}
            body{margin:0;padding:32px 36px 60px;background:var(--page);color:var(--text);\
            font:\(look.textSize)pt/1.45 "\(look.textFont)",-apple-system,sans-serif}
            main{position:relative}
            section+section{margin-top:48px}
            h1{margin:0;font:400 \(look.headingSize)pt/1.25 "\(look.headingFont)",-apple-system,\
            sans-serif}
            .quiet,th,small{color:var(--quiet)}
            .quiet{margin:4px 0 0}
            button{font:inherit;color:inherit;border:0;background:none;padding:0;margin:0;\
            text-align:inherit;cursor:pointer;border-radius:4px}
            :focus-visible{outline:2px solid var(--accent);outline-offset:2px}
            /* The script goes to a cell itself, which no browser counts as visible. */
            td[data-edit]:focus{outline:2px solid var(--accent);outline-offset:-2px}
            .numbers{display:flex;flex-wrap:wrap;gap:10px;margin-top:22px}
            .number{padding:12px 18px;min-width:132px;border-radius:var(--corners);\
            background:var(--shade)}
            .number small{display:block;font-size:.88em}
            .number b{font-weight:400;font-size:1.5em;font-variant-numeric:tabular-nums}
            button[aria-expanded=true],button[aria-expanded]:hover{color:var(--accent)}
            .wide{overflow-x:auto;margin:17px -5px 0;padding:5px}
            table{border-collapse:collapse;min-width:100%}
            th,td{padding:\(room)px 16px \(room)px 0;text-align:left;font-weight:400;\
            border-bottom:1px solid var(--line);max-width:420px;overflow-wrap:break-word;\
            vertical-align:top}
            th{font-size:.88em;white-space:nowrap}
            .right{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
            :is(th,td):last-child{padding-right:0}
            tfoot td{border:0;font-weight:600}
            td.wrong,.wrong{color:var(--quiet);font-style:italic}
            .tick{width:16px;height:16px;border:1.5px solid var(--quiet);border-radius:50%;\
            vertical-align:-2px}
            .tick[aria-checked=true]{background:var(--accent);border-color:var(--accent)}
            td[data-edit]{position:relative}
            td[data-edit]:empty::before{content:"\\00a0"}
            td[data-words]:empty::before{content:attr(data-words);color:var(--quiet)}
            \(colors)
            [data-color]{background:var(--color);print-color-adjust:exact;\
            -webkit-print-color-adjust:exact}
            /* A color goes a little past the words at both ends of its row. */
            .wide>table:has([data-color]){margin:0 -5px;min-width:calc(100% + 10px)}
            .wide>table:has([data-color]) tr>:first-child{padding-left:5px}
            .wide>table:has([data-color]) tr>:last-child{padding-right:5px}
            tr[data-color] .wrong{color:inherit}
            th button{white-space:nowrap}
            th[aria-sort] button,th[data-filtered] button{color:var(--accent);font-weight:600}
            th[aria-sort=ascending] button::after{content:" \\2191"/""}
            th[aria-sort=descending] button::after{content:" \\2193"/""}
            tfoot small{font-weight:400}
            .shown{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:16px;\
            font-size:.88em;color:var(--quiet)}
            .shown .kept{padding:4px 10px;border-radius:8px;color:var(--text);\
            background:color-mix(in srgb,var(--accent) 14%,var(--page));overflow-wrap:anywhere}
            .shown i{font-style:normal;margin-left:7px;color:var(--quiet)}
            .shown .all{padding:4px 6px}
            .marks{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:16px;font-size:.88em}
            .marks>*{display:inline-flex;align-items:center;gap:7px;overflow-wrap:anywhere}
            .marks i{flex:none;width:14px;height:14px;border-radius:4px;\
            box-shadow:0 0 0 1px var(--line)}
            .end{width:46px;text-align:right;color:var(--quiet);white-space:nowrap}
            .end .dot{width:12px;height:12px;margin-right:9px;border:1.5px solid currentColor;\
            border-radius:50%;vertical-align:-1px}
            .end [aria-expanded=true]{opacity:1!important}
            tr:not(:hover) .end button:not(:focus-visible){opacity:0}
            .under{visibility:hidden}
            td input,td select{position:absolute;inset:2px auto 2px -5px;\
            width:max(calc(100% + 1px),90px);font:inherit;color:inherit;background:var(--page);\
            margin:0;padding:0 4px;border:1px solid var(--accent);border-radius:4px;\
            text-align:inherit}
            td :is(input,select):focus-visible{outline:0}
            td.right input,td.right select{inset:2px -5px 2px auto}
            td.right:not(:last-child) input{right:11px}
            .card{position:absolute;z-index:2;min-width:240px;max-width:420px;max-height:460px;\
            overflow:auto;padding:14px 18px;background:var(--page);\
            border-radius:max(var(--corners),8px);\
            box-shadow:0 0 0 1px var(--line),0 20px 50px -14px rgb(0 0 0/.35)}
            .card{scroll-margin:12px}
            .card p{margin:0}
            .card h2{margin:0;font-size:1em;font-weight:600}
            .card th{padding:0 14px 0 0;border:0}
            .card th:last-child{text-align:right;padding-right:0}
            .card h3{margin:12px 0 0;font-size:1em;font-weight:400;display:flex;gap:24px;\
            justify-content:space-between}
            .card table{margin-top:6px}
            .card td{padding:5px 14px 5px 0}
            .card td:last-child{text-align:right;padding-right:0;font-variant-numeric:tabular-nums}
            .card .quiet{margin-top:8px}
            .card select{width:100%;margin:10px 0 0;font:inherit;color:inherit;\
            background:var(--page);border:1px solid var(--line);border-radius:4px;padding:3px 4px}
            .swatches{display:flex;gap:10px;margin-top:12px}
            .swatches button{width:26px;height:26px;border-radius:50%;\
            box-shadow:0 0 0 1px var(--line)}
            .swatches [aria-pressed=true]{box-shadow:0 0 0 2px var(--page),0 0 0 4px var(--text)}
            .card .limit{display:flex;justify-content:space-between;align-items:center;gap:18px;\
            margin-top:8px}
            .card .limit input{position:static;width:150px;font:inherit;color:inherit;\
            background:var(--page);border:1px solid var(--line);border-radius:4px;padding:3px 6px}
            .card .find{width:100%;margin-top:12px;font:inherit;color:inherit;\
            background:var(--page);border:1px solid var(--line);border-radius:4px;padding:3px 6px}
            .choices{margin-top:10px;max-height:210px;overflow:auto}
            .choices button{display:flex;gap:10px;width:100%;padding:4px 0}
            .choices button::before{content:"";flex:none;width:14px;height:14px;margin-top:.2em;\
            border:1.5px solid var(--quiet);border-radius:4px}
            .choices [aria-checked=true]::before{content:"\\2713"/"";background:var(--accent);\
            border-color:var(--accent);color:var(--page);font:700 10px/11px system-ui;\
            text-align:center}
            .choices span{overflow-wrap:anywhere}
            .choices small{margin-left:auto;padding-left:14px}
            .card .does{display:block;margin-top:12px;color:var(--accent)}
            @media print{.card,.new,.end,.shown i,.shown .all{display:none}}
            """
    }
}
