// A time or a date at the start of a row, in figures that line up from row to
// row, in a column of its own width.

import SwiftUI
import Words

/// A time or a date at the start of a row.
public struct When: View {
    let words: AppWords
    let width: CGFloat

    /// The time in a column `width` points wide: 96 unless the page's column
    /// is narrower.
    public init(_ words: AppWords, width: CGFloat = 96) {
        self.words = words
        self.width = width
    }

    /// The time.
    public var body: some View {
        Text(verbatim: words.text)
            .textStyle(.ui(.size13, line: .line21))
            .monospacedDigit()
            .foregroundStyle(Palette.ink3)
            .lineLimit(1)
            .padding(.top, 2)
            .frame(width: width, alignment: .leading)
    }
}
