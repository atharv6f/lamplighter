// The turning ring over something the owner waits for. The words beside it
// say what that is, so VoiceOver leaves the ring out.

import SwiftUI

/// A ring that turns once a second.
public struct Spinner: View {
    let now: @MainActor () -> Date
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// The ring, turned by the app's clock, so that it stands still in a
    /// picture as the clock does.
    public init(now: @escaping @MainActor () -> Date) {
        self.now = now
    }

    /// The ring, with a quarter of it drawn dark. It stands still where
    /// motion is reduced.
    public var body: some View {
        TimelineView(.animation(paused: reduceMotion)) { _ in
            Circle()
                .stroke(Palette.line2, lineWidth: 3)
                .overlay(
                    Circle()
                        .trim(from: 0, to: 0.25)
                        .stroke(Palette.teal, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                        .rotationEffect(turn)
                )
                .frame(width: 26, height: 26)
        }
        .accessibilityHidden(true)
    }

    private var turn: Angle {
        guard !reduceMotion else { return .zero }
        return .degrees(
            now().timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1) * 360)
    }
}
