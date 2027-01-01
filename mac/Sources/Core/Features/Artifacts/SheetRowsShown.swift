// Which rows of a sheet show and in what order: the card one chooses that from
// under a column's name, and the text that saves it.

import Foundation
import LinkRecords
import Words

/// Which rows the owner wants to see, by one column.
public enum RowsChosen: Sendable, Equatable {
    /// All of them.
    case all
    /// Those whose cell says one of these. An empty text is an empty cell.
    case words([String])
    /// Those from one value to another, both in it. An empty text is no end.
    case range(from: String, to: String)
    /// Those of days that move on with time, such as `this week`.
    case during(String)
}

/// The changes of what is seen of a table, and the card to choose them from.
struct SheetRowsShown {
    let table: ShownTable

    /// The table's text that puts its rows in an order, or back in their own.
    func sorted(by column: ShownTable.Column, down: Bool?) -> String {
        let order = down.map {
            Json.object(["column": .string(column.name), "down": .bool($0)])
        }
        return SheetScript.encoded(.object(["sort": order ?? .null]))
    }

    /// The table's text that shows these rows and no others. The filters of
    /// other columns stay. Without a column every filter goes.
    /// Nil when an end of a range is no number.
    func filtered(by column: ShownTable.Column?, _ chosen: RowsChosen) -> String? {
        guard let column else { return SheetScript.encoded(.object(["filter": .array([])])) }
        var filters = table.columns.filter { $0.id != column.id }.compactMap(saved)
        switch chosen {
        case .all: break
        case .words(let words):
            filters.append(said(column, ["is": .array(words.map(Json.string))]))
        case .during(let period): filters.append(said(column, ["during": .string(period)]))
        case .range(let from, let to):
            var ends: [String: Json] = [:]
            for (name, typed) in [("from", from), ("to", to)] where !typed.isEmpty {
                guard let end = end(typed, of: column) else { return nil }
                ends[name] = end
            }
            if !ends.isEmpty { filters.append(said(column, ends)) }
        }
        return SheetScript.encoded(.object(["filter": .array(filters)]))
    }

    /// A filter that is there, as it is saved again.
    private func saved(_ column: ShownTable.Column) -> Json? {
        guard let filter = column.filter else { return nil }
        if let words = filter.words { return said(column, ["is": .array(words.map(Json.string))]) }
        if let during = filter.during { return said(column, ["during": .string(during)]) }
        var ends: [String: Json] = [:]
        ends["from"] = filter.from?.value
        ends["to"] = filter.to?.value
        return said(column, ends)
    }

    private func said(_ column: ShownTable.Column, _ rest: [String: Json]) -> Json {
        .object(rest.merging(["column": .string(column.name)]) { mine, _ in mine })
    }

    /// What was typed for one end. A percent is typed as 15 and kept as 0.15.
    private func end(_ typed: String, of column: ShownTable.Column) -> Json? {
        if column.type == "date" { return .string(typed) }
        guard let number = Double(typed), number.isFinite else { return nil }
        return .double(column.type == "percent" ? number / 100 : number)
    }

    /// What `view` takes: the card under a column's name.
    func card(_ column: ShownTable.Column, _ found: SheetChoicesReturns?) -> String {
        let orders = SheetWords.orders(of: column.type)
        let isBy = table.sort?.column == column.id ? table.sort : nil
        var does = [
            order(orders.up, "up", isNow: isBy?.down == false),
            order(orders.down, "down", isNow: isBy?.down == true),
        ]
        if isBy != nil { does.append(order(SheetWords.noOrder, "none", isNow: false)) }
        let choices = (found?.choices ?? []).map { each in
            Json.object([
                "says": .string(each.words), "count": .string(countWords(each.count).text),
                "words": .string(SheetWords.choice(each.words, of: column.type)),
                "on": .bool(each.on),
            ])
        }
        let more = (found?.more ?? 0) > 0 ? SheetWords.moreChoices(found?.more ?? 0).text : nil
        return SheetScript.encoded(
            .object([
                "part": .string(column.id), "title": .string(column.name), "does": .array(does),
                "choices": .array(choices), "more": more.map(Json.string) ?? .null,
                "find": .string(SheetWords.find.text), "filtered": .bool(column.filter != nil),
                "ends": .array(ends(column)),
                "kind": .string(column.type == "date" ? "date" : "number"),
                "periods": .array(periods(column)), "all": .string(SheetWords.showAll.text),
            ]))
    }

    private func order(_ words: AppWords, _ way: String, isNow: Bool) -> Json {
        .object(["words": .string(words.text), "sort": .string(way), "now": .bool(isNow)])
    }

    private func ends(_ column: ShownTable.Column) -> [Json] {
        guard !column.isInWords else { return [] }
        let sign = column.type == "percent" ? " %" : ""
        return [
            ("from", SheetWords.from, column.filter?.from),
            ("to", SheetWords.to, column.filter?.to),
        ].map { name, words, end in
            .object([
                "name": .string(name), "words": .string(words.text + sign),
                "value": .string(end.map { typed($0.value, column.type) } ?? ""),
            ])
        }
    }

    private func typed(_ value: Json, _ type: String) -> String {
        let number: Double
        switch value {
        case .string(let day): return day
        case .int(let whole): number = Double(whole)
        case .double(let part): number = part
        default: return ""
        }
        // As many digits as a number keeps: 0.07 is 7 % and not 7.000000000000001.
        return String(format: "%.15g", type == "percent" ? number * 100 : number)
    }

    private func periods(_ column: ShownTable.Column) -> [Json] {
        guard column.type == "date" else { return [] }
        return SheetWords.periods.map { name, words in
            .object([
                "words": .string(words.text), "during": .string(name),
                "on": .bool(column.filter?.during == name),
            ])
        }
    }
}

extension ShownTable.Column {
    /// Whether its rows are chosen by what the cells say, and not by from and to.
    var isInWords: Bool { ["text", "choice", "tick"].contains(type) }
}
