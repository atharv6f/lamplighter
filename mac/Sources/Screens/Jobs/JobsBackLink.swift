// The link back to a job's own page from the pages under it, named with the
// job's name or a line that holds it. A job's name is a record's string, so
// it is drawn as the record text view draws it, never as the app's words.

import Core
import Design
import SwiftUI

/// The link back, named with a jobs line.
struct JobsBackLink: View {
    let line: JobsLine
    let action: () -> Void

    init(_ line: JobsLine, action: @escaping () -> Void) {
        self.line = line
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.related) {
                IconView(.back, size: .size14)
                Text(JobsLineView.drawn(line)).role(.back)
            }
            .foregroundStyle(Palette.ink3)
        }
        .buttonStyle(.press(.link))
    }
}
