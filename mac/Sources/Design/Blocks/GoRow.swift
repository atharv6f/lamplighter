// A row that opens another page: a title, a line under it, and a chevron at
// its right. The chevron alone ends a settings row that opens a page.

import SwiftUI
import Words

/// The chevron that says a row opens another page.
public struct Chevron: View {
    /// A chevron.
    public init() {}

    /// The chevron, a step quieter than the row's words.
    public var body: some View {
        IconView(.chev, size: .size14).foregroundStyle(Palette.ink3)
    }
}

/// A row that opens another page when pressed.
public struct GoRow: View {
    let title: AppWords
    let detail: AppWords
    let action: () -> Void

    /// The row: its title, the line under it, and what pressing it does.
    public init(_ title: AppWords, detail: AppWords, action: @escaping () -> Void) {
        self.title = title
        self.detail = detail
        self.action = action
    }

    /// The row, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(title, .itemTitle)
                    Phrase(detail, .note)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                Chevron()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}
