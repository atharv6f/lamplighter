// The views that draw an account's name: alone, and within a line of words.
// The app's own name for a company is its words, and any other account's is a
// record's string.

import Core
import Design
import SwiftUI
import Words

/// An account's name, in a role.
struct AccountTitleView: View {
    let title: AccountTitle
    let role: TextRole

    init(_ title: AccountTitle, role: TextRole) {
        self.title = title
        self.role = role
    }

    var body: some View {
        switch title {
        case .words(let words): Phrase(words, role)
        case .record(let text): RecordTextView(text, role: role)
        }
    }

    /// The name as SwiftUI's text, for a line that sets it among other words.
    static func drawn(_ title: AccountTitle) -> AttributedString {
        switch title {
        case .words(let words): AttributedString(words.text)
        case .record(let text): RecordTextView.drawn(text)
        }
    }
}

/// A line that names an account, as one text that wraps as a whole.
struct AccountLineView: View {
    let line: AccountLine
    let role: TextRole

    init(_ line: AccountLine, role: TextRole) {
        self.line = line
        self.role = role
    }

    var body: some View {
        Text(Self.drawn(line)).role(role)
    }

    /// The line as SwiftUI's text, for a longer one it ends.
    static func drawn(_ line: AccountLine) -> AttributedString {
        AttributedString(line.before.text) + AccountTitleView.drawn(line.account)
            + AttributedString(line.after.text)
    }
}
