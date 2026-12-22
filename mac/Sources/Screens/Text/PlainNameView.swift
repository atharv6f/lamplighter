// The view that draws a plain name, as owner pages name a tool: the app's
// words for one of Lamplighter's own, or else the record's own name read as
// words.

import Core
import Design
import SwiftUI

/// A plain name in a role.
struct PlainNameView: View {
    let name: PlainName
    let role: TextRole

    /// The name in a role.
    init(_ name: PlainName, role: TextRole) {
        self.name = name
        self.role = role
    }

    var body: some View {
        switch name {
        case .words(let words): Phrase(words, role)
        case .named(let named): RecordTextView(named, role: role)
        }
    }
}
