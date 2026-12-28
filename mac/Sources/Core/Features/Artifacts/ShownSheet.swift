// A sheet as the app shows it: what the link's `sheet.values` gives, read
// from its JSON text. Nothing is worked out or written here.

/// One table of a sheet.
public struct ShownTable: Decodable, Sendable, Equatable {
    /// A cell, a total or a number, as you read it.
    public struct Value: Decodable, Sendable, Equatable {
        /// The words of it.
        public let text: String
        /// Whether its formula has no answer. The words then say why.
        public let wrong: Bool?
        /// A day as `2026-01-31`, which a field for a day takes.
        public let day: String?
    }

    /// A column.
    public struct Column: Decodable, Sendable, Equatable {
        /// Its id.
        public let id: String
        /// Its name.
        public let name: String
        /// What its cells hold: `text`, `number`, `money`, `percent`,
        /// `date`, `tick` or `choice`.
        public let type: String
        /// What a cell of a choice may say.
        public let choices: [String]
        /// Whether it stands on the right, as amounts do.
        public let right: Bool
        /// Whether a formula fills it, so that nobody types in it.
        public let worked: Bool
        /// What stands below it.
        public let total: Value?
    }

    /// A number above the table.
    public struct Number: Decodable, Sendable, Equatable {
        /// Its id.
        public let id: String
        /// Its name.
        public let name: String
        /// What it comes to.
        public let value: Value
    }

    /// A row.
    public struct Row: Decodable, Sendable, Equatable {
        /// Its id.
        public let id: String
        /// A value for each column.
        public let cells: [Value]
    }

    private enum CodingKeys: String, CodingKey {
        case id, name, note, columns, numbers, rows
        case rowsLeft = "rows_left"
        case whyNot = "why_not"
    }

    /// Its id.
    public let id: String
    /// Its name.
    public let name: String
    /// The line under its name, which may be empty.
    public let note: String
    /// Its columns, in order.
    public let columns: [Column]
    /// The numbers above it.
    public let numbers: [Number]
    /// Its first rows.
    public let rows: [Row]
    /// How many rows come after these.
    public let rowsLeft: Int
    /// Why its formulas couldn't be worked out, in the service's own words.
    /// It has only what was typed then.
    public let whyNot: String?
}
