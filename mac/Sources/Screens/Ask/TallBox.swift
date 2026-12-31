// The box of what a question asks for, where the room is short: over a chat's
// message box. It is as tall as what it holds, up to a height, and scrolls
// from there on, so the question's title and its answers stay in the window.

import Design
import SwiftUI

extension EnvironmentValues {
    /// The most height a question's box takes before it scrolls. In a short window
    /// it takes less. Nil where the page around the card scrolls, and the box is as
    /// tall as what it holds.
    @Entry var mostBoxHeight: CGFloat? = nil
}

/// What a question asks for, no taller than there is room for.
struct TallBox<Content: View>: View {
    /// Whether it may take the room that is free over the card, as while the owner
    /// writes in its fields: an email's words come last in it.
    var takesFreeRoom = false
    /// Told how far down the box shows, and how tall what it holds is.
    let shows: (_ bottom: Double, _ height: Double) -> Void
    @ViewBuilder let content: Content
    @Environment(\.mostBoxHeight) private var most
    /// The height of what it holds, once laid out.
    @State private var whole: CGFloat = 0
    /// Whether some of it is below what the box shows.
    @State private var hasMoreBelow = false
    /// What else stands in the foot of the chat's page, all heights together.
    @State private var beside: CGFloat? = nil
    @Environment(\.mostChatFoot) private var mostFoot
    /// Tall enough for an email's fields. More would hide the chat for nothing.
    private let mostWithRoom: CGFloat = 360
    /// A few lines, so that what is asked can still be read and scrolled.
    private let least: CGFloat = 96
    /// A line and a half of text.
    private let fade: CGFloat = 28

    var body: some View {
        if let usual = most {
            let most = tallest(usual)
            ScrollView {
                content.onGeometryChange(for: CGFloat.self) {
                    $0.size.height
                } action: {
                    whole = $0
                    hasMoreBelow = $0 > most + 1
                    shows(min($0, most), $0)
                }
            }
            .onScrollGeometryChange(for: [Double].self) {
                [$0.visibleRect.maxY, $0.contentSize.height]
            } action: { _, now in
                hasMoreBelow = now[1] - now[0] > 1
                shows(now[0], now[1])
            }
            // A line the box ends inside of fades out, so it reads as going on.
            .mask {
                VStack(spacing: 0) {
                    Rectangle()
                    LinearGradient(
                        colors: [.black, .black.opacity(hasMoreBelow ? 0 : 1)],
                        startPoint: .top, endPoint: .bottom
                    )
                    .frame(height: fade)
                }
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(height: min(whole, most))
            // The rest stays as tall when the box grows, so the box settles.
            .onGeometryChange(for: CGFloat?.self) { box in
                box.bounds(of: .chatFoot).map { $0.height - box.size.height }
            } action: {
                beside = $0
            }
        } else {
            content
        }
    }

    /// The most height the box takes, so that the page still fits its window.
    private func tallest(_ usual: CGFloat) -> CGFloat {
        guard let mostFoot else { return usual }
        // Not measured yet: small first, so that it only ever grows into free room.
        guard let beside else { return least }
        return max(least, min(mostFoot - beside, takesFreeRoom ? mostWithRoom : usual))
    }
}
