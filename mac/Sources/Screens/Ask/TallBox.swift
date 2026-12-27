// The box of what a question asks for, where the room is short: over a chat's
// message box. It is as tall as what it holds, up to a height, and scrolls
// from there on, so the question's title and its answers stay in the window.

import SwiftUI

extension EnvironmentValues {
    /// The most height a question's box takes before it scrolls. Nil where the
    /// page around the card scrolls, and the box is as tall as what it holds.
    @Entry var mostBoxHeight: CGFloat? = nil
}

/// What a question asks for, no taller than there is room for.
struct TallBox<Content: View>: View {
    /// Told how far down the box shows, and how tall what it holds is.
    let shows: (_ bottom: Double, _ height: Double) -> Void
    @ViewBuilder let content: Content
    @Environment(\.mostBoxHeight) private var most
    /// The height of what it holds, once laid out.
    @State private var whole: CGFloat = 0

    var body: some View {
        if let most {
            ScrollView {
                content.onGeometryChange(for: CGFloat.self) {
                    $0.size.height
                } action: {
                    whole = $0
                    shows(min($0, most), $0)
                }
            }
            .onScrollGeometryChange(for: [Double].self) {
                [$0.visibleRect.maxY, $0.contentSize.height]
            } action: { _, now in
                shows(now[0], now[1])
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(height: min(whole, most))
        } else {
            content
        }
    }
}
