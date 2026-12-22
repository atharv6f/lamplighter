// A labelled part of a chat's details or a page: a small label, then what is
// in it.

import SwiftUI
import Words

/// A part of a page under a small label, perhaps with a control at the end of
/// the label's line.
public struct LabelledPart<Control: View, Content: View>: View {
    let label: AppWords
    let control: Control
    let content: Content

    /// The part, with its label.
    public init(
        _ label: AppWords, @ViewBuilder control: () -> Control = { EmptyView() },
        @ViewBuilder content: () -> Content
    ) {
        self.label = label
        self.control = control()
        self.content = content()
    }

    /// The label, then the part.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.related) {
                Phrase(label, .label).frame(maxWidth: .infinity, alignment: .leading)
                control
            }
            content
        }
    }
}
