// A reply's table as the view sets it and as its Copy gives it. A column of
// figures is set to the right, so its digits stand under each other, and
// the whole table copies as tab-separated text, which pastes into a sheet
// as cells.

import Foundation

/// The columns whose every filled cell under the header is a figure: it
/// starts with a digit, after a sign or a currency mark if it has one, as
/// "12.4 s", "-3" or "$80.00" do. A column with no filled cell is not one.
public func figureColumns(_ rows: [[InlineText]]) -> Set<Int> {
    let body = rows.dropFirst()
    let widest = body.map(\.count).max() ?? 0
    return Set(
        (0..<widest).filter { column in
            let cells = body.compactMap { $0.indices.contains(column) ? $0[column] : nil }
                .map(plainText(of:)).filter { !$0.isEmpty }
            return !cells.isEmpty && cells.allSatisfy(isFigure)
        })
}

private func isFigure(_ cell: String) -> Bool {
    let start = cell.drop { "+-\u{2212}$\u{20AC}\u{00A3}\u{00A5}".contains($0) }
    return start.first?.isASCII == true && start.first?.isNumber == true
}

/// The table as tab-separated text: a row to a line, its cells apart by
/// tabs, each cell's words without their marks. A tab inside a cell becomes
/// a space, so it cannot split the cell.
public func tableText(_ rows: [[InlineText]]) -> String {
    rows.map { row in
        row.map { plainText(of: $0).replacingOccurrences(of: "\t", with: " ") }
            .joined(separator: "\t")
    }.joined(separator: "\n")
}
