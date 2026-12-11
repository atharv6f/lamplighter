// A plain string field of a record: a name, a path, a host, a title, an id.
// A screen state holds one of these, never the record's `String`, and only
// the text views take its characters out, as pieces with every unseen
// character spelled out. A source test names the files that may.

/// A record's plain string, as a screen state holds it.
public struct RecordText: Sendable, Hashable {
    /// How the view draws it.
    public enum Look: Sendable, Hashable {
        /// Character for character in the body's typeface: a name, a path, a
        /// title.
        case plain
        /// In the mono typeface: an id, or a value this app does not know.
        case mono
        /// A host, in the mono typeface, with every character outside plain
        /// ASCII marked.
        case host
    }

    /// How the view draws it.
    public let look: Look
    private let characters: String

    /// Wraps a record's string, for the builder of a screen state.
    public init(_ characters: String, look: Look = .plain) {
        self.characters = characters
        self.look = look
    }

    /// The pieces the view draws, never formatted: unseen characters spelled
    /// out by the app's own table, and for a host each run of characters
    /// outside plain ASCII in a marked piece of its own.
    public var drawnPieces: [TextPiece] {
        let spelled = pieces(ofPlain: characters)
        guard look == .host else { return spelled }
        return spelled.flatMap { piece -> [TextPiece] in
            guard case .shown(let shown) = piece else { return [piece] }
            return markedOutsideASCII(shown)
        }
    }
}

/// The text cut where it moves in and out of plain ASCII, with the runs
/// outside it marked.
private func markedOutsideASCII(_ text: String) -> [TextPiece] {
    var result: [TextPiece] = []
    var run = String.UnicodeScalarView()
    var runIsASCII = true
    for scalar in text.unicodeScalars {
        if scalar.isASCII != runIsASCII, !run.isEmpty {
            result.append(runIsASCII ? .shown(String(run)) : .outsideASCII(String(run)))
            run = String.UnicodeScalarView()
        }
        runIsASCII = scalar.isASCII
        run.append(scalar)
    }
    if !run.isEmpty {
        result.append(runIsASCII ? .shown(String(run)) : .outsideASCII(String(run)))
    }
    return result
}
