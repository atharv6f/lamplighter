// The line under the home page's heading. It says what is worth knowing, and
// opens where it is.

import SwiftUI
import Words

/// The quiet line under the heading. It may name a
/// job or a run, which the service gave, so the screen hands it in as a view.
public struct QuietLine<Content: View>: View {
    let open: () -> Void
    let content: Content

    /// The line, and what pressing it opens.
    public init(open: @escaping () -> Void, @ViewBuilder content: () -> Content) {
        self.open = open
        self.content = content()
    }

    /// The line, balanced over its lines and no wider than the canvas lets it.
    public var body: some View {
        Button(action: open) {
            content
                .textStyle(.body)
                .foregroundStyle(Palette.ink3)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 560)
        }
        .buttonStyle(.press(.link))
    }
}
