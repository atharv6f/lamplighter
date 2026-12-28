// The box of what a question asks for, where the room is short: over a chat's
// message box. It is as tall as what it holds, up to a height, and scrolls
// from there on, so the question's title and its answers stay in the window.

import SwiftUI

extension EnvironmentValues {
    /// The most height a question's box takes before it scrolls. Nil where the
    /// page around the card scrolls, and the box is as tall as what it holds.
    @Entry var mostBoxHeight: CGFloat? = nil
}

extension CoordinateSpaceProtocol where Self == NamedCoordinateSpace {
    /// The question over a chat's message box, from the top of its card.
    static var askedCard: Self { .named("askedCard") }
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
    /// The height that brings the card's top to the chat's title.
    @State private var room: CGFloat = 0
    /// The chat's title, and a little space under it.
    private let titleHeight: CGFloat = 64
    /// Tall enough for an email's fields. More would hide the chat for nothing.
    private let mostWithRoom: CGFloat = 360

    var body: some View {
        if let least = most {
            let most = takesFreeRoom ? max(least, min(room, mostWithRoom)) : least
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
            // Neither of the two moves as the box grows: the card stands on the
            // message box, and what is over the box in it stays as tall.
            .onGeometryChange(for: CGFloat.self) {
                $0.frame(in: .global).maxY - $0.frame(in: .askedCard).minY
            } action: {
                room = $0 - titleHeight
            }
        } else {
            content
        }
    }
}
