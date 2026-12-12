// The view that draws a value of a list as the core's table shows it: the
// app's own words, or a value this app does not know as its own text, in
// mono.

import Core
import Design
import SwiftUI

/// A value of a list as the core's table shows it, in a role.
struct ShownValueView: View {
    let value: ShownValue
    let role: TextRole

    /// The value in a role.
    init(_ value: ShownValue, role: TextRole) {
        self.value = value
        self.role = role
    }

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, role)
        case .notKnown(let text): RecordTextView(text, role: role)
        }
    }
}
