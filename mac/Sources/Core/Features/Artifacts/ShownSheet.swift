// A sheet as the app shows it: what the link's `sheet.values` gives, read
// from its JSON text. Nothing is worked out or written here.

import LinkRecords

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
        /// For a total of the rows that show: what all rows come to. Nil when
        /// none is hidden.
        public let of: String?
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
        /// Which rows show because of it. Nil when it hides none.
        public let filter: Filter?
    }

    /// Which rows show, by what a column's cells hold. Only one of the three
    /// ways is used: words, a range, or days that move on with time.
    public struct Filter: Decodable, Sendable, Equatable {
        /// One end of a range, which is in it.
        public struct End: Decodable, Sendable, Equatable {
            /// An amount, or a day as `2026-01-31`.
            public let value: Json
            /// It as you read it.
            public let text: String
        }

        /// The words a cell may say. An empty one is for the empty cells.
        public let words: [String]?
        /// Where the range starts.
        public let from: End?
        /// Where it ends.
        public let to: End?
        /// Such as `this week`.
        public let during: String?

        private enum CodingKeys: String, CodingKey {
            case from, to, during
            case words = "is"
        }
    }

    /// The column the rows are shown in the order of.
    public struct Sort: Decodable, Sendable, Equatable {
        /// Its id.
        public let column: String
        /// Whether the last, or the largest, comes first.
        public let down: Bool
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

    /// What a color means, and which rows it is behind.
    public struct Mark: Decodable, Sendable, Equatable {
        /// Its id.
        public let id: String
        /// What its color means.
        public let name: String
        /// Its color.
        public let color: SheetColor
    }

    /// A row.
    public struct Row: Decodable, Sendable, Equatable {
        /// Its id.
        public let id: String
        /// A value for each column.
        public let cells: [Value]
        /// The color behind it, if any.
        public let mark: SheetColor?
        /// Whether the row itself says its color, or that no mark may color it.
        public let ownMark: Bool

        private enum CodingKeys: String, CodingKey {
            case id, cells, mark
            case ownMark = "own_mark"
        }
    }

    private enum CodingKeys: String, CodingKey {
        case id, name, note, columns, numbers, marks, rows, sort
        case rowsLeft = "rows_left"
        case rowsHidden = "rows_hidden"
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
    /// The colors its rows can have, and what each means. A later one lies
    /// over an earlier one.
    public let marks: [Mark]
    /// The first of its rows that show.
    public let rows: [Row]
    /// How many rows that show come after these.
    public let rowsLeft: Int
    /// How many rows its filters hide.
    public let rowsHidden: Int
    /// The order the rows are in. Nil for the one they were added in.
    public let sort: Sort?
    /// Why its formulas couldn't be worked out, in the service's own words.
    /// It has only what was typed then.
    public let whyNot: String?

    /// Whether some column has a filter.
    var isFiltered: Bool { columns.contains { $0.filter != nil } }
}
