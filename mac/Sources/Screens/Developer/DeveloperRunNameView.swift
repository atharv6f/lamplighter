// A run's name as a developer's page draws it.

import Core
import Design
import SwiftUI

/// A run's name: who ran it, then when it began.
struct DeveloperRunNameView: View {
    let name: DeveloperRunName
    let role: TextRole

    var body: some View {
        HStack(spacing: 0) {
            if let who = name.who {
                RecordTextView(who, role: role)
            } else {
                Phrase(ShellWords.unnamedChat, role)
            }
            Phrase(", " + name.when, role)
        }
        .fixedSize()
    }
}
