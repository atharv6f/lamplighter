// The part of a sheet the owner pressed. A cell is no part of its own: what
// is typed in one belongs to its row, and what a formula fills to its column.

/// The part of a sheet a press is on.
struct PressedInSheet: Equatable {
    /// The id of the table, column, number or row.
    let part: String
    /// A few words that name the part, such as what a row holds first.
    let name: String
    /// Which cell or total of the part was pressed, with what it says on the
    /// page. Nil for the whole part.
    let about: String?

    /// Finds what the page says was pressed: a part's id, or a row's and a
    /// column's with a point between them. Nil when no table has it.
    init?(_ said: SaidPress, in tables: [ShownTable]) {
        let ids = (said.part ?? "").split(separator: ".", omittingEmptySubsequences: false)
            .map(String.init)
        let found = tables.lazy.compactMap { table in
            ids.count == 2
                ? Self.cell(row: ids[0], column: ids[1], says: said.label, of: table)
                : ids.count == 1 ? Self.whole(ids[0], says: said.label, of: table) : nil
        }.first
        guard let found else { return nil }
        self = found
    }

    private init(part: String, name: String, about: String?) {
        self.part = part
        self.name = name
        self.about = about
    }

    private static func cell(
        row: String, column: String, says text: String, of table: ShownTable
    ) -> Self? {
        guard let row = table.rows.first(where: { $0.id == row }),
            let column = table.columns.first(where: { $0.id == column })
        else { return nil }
        let rowName = name(of: row)
        return column.worked
            ? Self(part: column.id, name: column.name, about: "\(rowName): \(text)")
            : Self(
                part: row.id, name: rowName.isEmpty ? column.name : rowName,
                about: "\(column.name): \(text)")
    }

    private static func whole(_ id: String, says text: String, of table: ShownTable) -> Self? {
        if table.id == id { return Self(part: id, name: table.name, about: nil) }
        if let number = table.numbers.first(where: { $0.id == id }) {
            return Self(part: id, name: number.name, about: number.value.text)
        }
        if let column = table.columns.first(where: { $0.id == id }) {
            // Its name and its total are the same part. The total says a number.
            let total = column.total.flatMap { $0.text == text ? $0.text : nil }
            return Self(part: id, name: column.name, about: total)
        }
        return table.rows.first { $0.id == id }
            .map { Self(part: id, name: name(of: $0), about: nil) }
    }

    /// What a row holds first.
    private static func name(of row: ShownTable.Row) -> String {
        String((row.cells.first { !$0.text.isEmpty }?.text ?? "").prefix(PressedPart.mostInLabel))
    }
}
