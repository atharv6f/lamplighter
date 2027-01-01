// The colors behind a sheet's rows, as the owner chooses them on the page:
// for one row, or for every row that says the same in a column.

import Foundation

/// A color behind a row.
public enum SheetColor: String, Decodable, Sendable, CaseIterable {
    case yellow, orange, red, green, blue

    /// The color and how much of it, in hundredths, lies over the page. The
    /// Excel file of a sheet has the same ones, over white.
    var overPage: (red: Int, green: Int, blue: Int, share: Int) {
        switch self {
        case .yellow: (255, 212, 0, 40)
        case .orange: (255, 140, 0, 28)
        case .red: (255, 69, 58, 22)
        case .green: (48, 190, 90, 24)
        case .blue: (10, 132, 255, 20)
        }
    }
}

/// Every row that says the same in a column as the row the owner pressed.
struct RowsAlike: Equatable {
    /// The column's id.
    let column: String
    /// What they have in common, in the owner's words: "Kind is Meals".
    let words: String
    /// What the mark is called above the table: "Kind: Meals".
    let name: String
    /// The formula that is true in them.
    let formula: String

    /// A name longer than this is one the service refuses.
    private static let mostInName = 120

    /// What the owner may choose from for a row, a choice for each column
    /// that has something others could say too. `today` is as `2026-01-31`.
    static func choices(for row: ShownTable.Row, of table: ShownTable, today: String) -> [Self] {
        zip(table.columns, row.cells).compactMap { column, value in
            guard !column.worked, let same = same(value, in: column, today: today) else {
                return nil
            }
            let name = "\(column.name): \(same.says)"
            guard name.count <= mostInName, !name.contains(where: \.isNewline) else { return nil }
            return Self(
                column: column.id, words: "\(column.name) \(same.words)", name: name,
                formula: same.formula)
        }
    }

    /// An amount is left out: rows with the very same amount have little in common.
    private static func same(
        _ value: ShownTable.Value, in column: ShownTable.Column, today: String
    ) -> (words: String, says: String, formula: String)? {
        let cell = "[\(column.name)]"
        switch column.type {
        case "tick":
            return value.text == "Yes"
                ? (SheetWords.isTicked.text, SheetWords.yes.text, "=\(cell)")
                : (SheetWords.isNotTicked.text, SheetWords.no.text, "=NOT(\(cell))")
        case "date":
            guard let day = value.day else { return nil }
            if day == today {
                return (SheetWords.isToday.text, SheetWords.today.text, "=\(cell)=TODAY()")
            }
            let parts = day.split(separator: "-").compactMap { Int($0) }.map(String.init)
            guard parts.count == 3 else { return nil }
            return (
                SheetWords.isSaid(value.text), value.text,
                "=\(cell)=DATE(\(parts.joined(separator: ",")))"
            )
        case "text", "choice":
            guard !value.text.isEmpty else { return nil }
            // A quote inside a formula's text is written twice.
            let text = value.text.replacingOccurrences(of: "\"", with: "\"\"")
            return (SheetWords.isSaid(value.text), value.text, "=\(cell)=\"\(text)\"")
        default: return nil
        }
    }
}

/// A day as `2026-01-31`, where the owner is.
func sheetDay(_ moment: Date) -> String {
    let day = Calendar(identifier: .gregorian).dateComponents(
        in: .current, from: moment)
    func two(_ number: Int?) -> String { String(format: "%02d", number ?? 0) }
    return "\(day.year ?? 0)-\(two(day.month))-\(two(day.day))"
}
