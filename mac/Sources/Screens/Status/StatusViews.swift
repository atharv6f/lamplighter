// The status area's view lines: the view of each of its route lines, and of
// each of its part lines, and the time beside a notice that two of its pages
// draw.

import Design
import SwiftUI
import Words

/// The status area's view lines.
enum StatusViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        StatusPage.line, NoticesPage.line, KeepHerePage.line,
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}

/// A notice's time, in a column wide enough for a date with its time. The
/// message beside it is selectable text, which gives SwiftUI no baseline, so
/// the time is moved down one more small space: measured on the pictures,
/// the message's first baseline sits 5 points below the time's, and this
/// brings it within a point.
struct NoticeWhen: View {
    let words: AppWords

    init(_ words: AppWords) {
        self.words = words
    }

    var body: some View {
        When(words, width: 128).padding(.top, Space.inControl)
    }
}
