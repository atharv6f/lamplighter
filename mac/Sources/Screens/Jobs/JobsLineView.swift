// A line of the jobs pages that mixes the app's words with a record's
// strings, drawn as one text that wraps. The record's pieces go through the
// record text view's own drawing, so each unseen character is spelled out as
// everywhere else and nothing in them is formatted.

import Core
import Design
import SwiftUI

/// A jobs line, in a role.
struct JobsLineView: View {
    let line: JobsLine
    let role: TextRole

    init(_ line: JobsLine, role: TextRole) {
        self.line = line
        self.role = role
    }

    var body: some View {
        Text(Self.drawn(line)).role(role)
    }

    /// The line as one attributed text: the app's words as they are, and a
    /// record's string as the record text view draws it.
    static func drawn(_ line: JobsLine) -> AttributedString {
        var drawn = AttributedString()
        for piece in line.pieces {
            switch piece {
            case .words(let words): drawn += AttributedString(words.text)
            case .record(let text): drawn += RecordTextView.drawn(text)
            }
        }
        return drawn
    }
}

/// A jobs outcome: the canvas's dot and the word that says the same.
struct JobsOutcomeView: View {
    let outcome: JobsOutcome

    init(_ outcome: JobsOutcome) {
        self.outcome = outcome
    }

    var body: some View {
        Outcome(Self.dot(outcome.mark), outcome.words)
    }

    /// The canvas's dot for each mark.
    static func dot(_ mark: JobsMark) -> DotKind {
        switch mark {
        case .pass: .pass
        case .light: .light
        case .fail: .fail
        case .unknown: .unknown
        case .needs: .needs
        case .idle: .idle
        case .work: .work
        }
    }
}

/// In place of a jobs page's content whose read failed: the app's words, the
/// service's own message when it gave one, and "Try again".
struct JobsReadFailedView: View {
    let failure: ReadFailure
    let tryAgain: () -> Void

    init(_ failure: ReadFailure, tryAgain: @escaping () -> Void) {
        self.failure = failure
        self.tryAgain = tryAgain
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(ReadWords.couldNotRead, .lead)
            if case .refused(let error) = failure {
                MarkedTextView(error.message, role: .note, outsideLabel: JobsWords.fromTheService)
            }
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
        }
    }
}
