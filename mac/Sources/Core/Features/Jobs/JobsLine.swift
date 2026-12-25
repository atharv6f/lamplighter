// A line of the jobs pages that mixes the app's own words with a record's
// strings: "Every day at 2:15 PM (Asia/Tokyo). Next: tomorrow 2:15 PM", where
// "Asia/Tokyo" is the job's own zone as the jobs file writes it. The words stay the app's and the
// strings stay the record's, so the view draws each piece through its own
// kind of text and a string from the link never becomes words the app wrote.

import Words

/// One piece of a line: the app's words, or a record's string.
public enum JobsPiece: Sendable, Equatable {
    case words(AppWords)
    case record(RecordText)
}

/// A line made of pieces, drawn as one text that wraps.
public struct JobsLine: Sendable, Equatable {
    /// The pieces, in order.
    public let pieces: [JobsPiece]

    /// A line of the pieces given.
    public init(_ pieces: [JobsPiece]) {
        self.pieces = pieces
    }

    /// A line of the app's words alone.
    public init(_ words: AppWords) {
        pieces = [.words(words)]
    }

    /// Two lines, one after the other.
    public static func + (left: JobsLine, right: JobsLine) -> JobsLine {
        JobsLine(left.pieces + right.pieces)
    }

    /// The line, then the app's words.
    public static func + (left: JobsLine, right: AppWords) -> JobsLine {
        JobsLine(left.pieces + [.words(right)])
    }

    /// The lines given, with the app's words between each two.
    public static func joined(_ lines: [JobsLine], separator: AppWords) -> JobsLine {
        var pieces: [JobsPiece] = []
        for (index, line) in lines.enumerated() {
            if index > 0 { pieces.append(.words(separator)) }
            pieces += line.pieces
        }
        return JobsLine(pieces)
    }
}
