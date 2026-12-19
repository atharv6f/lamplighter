// A labelled part of a chat's details or a page: a small label, then what is
// in it.

import SwiftUI
import Words

/// A part of a page under a small label.
public struct LabelledPart<Content: View>: View {
    let label: AppWords
    let content: Content

    /// The part, with its label.
    public init(_ label: AppWords, @ViewBuilder content: () -> Content) {
        self.label = label
        self.content = content()
    }

    /// The label, then the part.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(label, .label)
            content
        }
    }
}
