// What the man on the street says: words on light paper, with a tail that
// points down at him.

import SwiftUI

/// The paper and its tail round what he says.
public struct Speech<Content: View>: View {
    let tail: CGFloat
    let content: Content

    /// The words, with the tail this far from the left edge.
    public init(tail: CGFloat = 14, @ViewBuilder content: () -> Content) {
        self.tail = tail
        self.content = content()
    }

    /// The words on their paper.
    public var body: some View {
        content
            .padding(.horizontal, StreetSpace.speechSide)
            .padding(.vertical, StreetSpace.speechEdge)
            .background(
                StreetPalette.speech, in: RoundedRectangle(cornerRadius: StreetSpace.speech)
            )
            .background(alignment: .bottomLeading) {
                SpeechTail()
                    .fill(StreetPalette.speech)
                    .frame(width: 46, height: 44)
                    .offset(x: tail, y: 32)
            }
            // The paper is light in both looks, so what is written on it is dark.
            .environment(\.colorScheme, .light)
    }
}

/// The tail, drawn 46 points wide and 44 tall.
private struct SpeechTail: Shape {
    func path(in rect: CGRect) -> Path {
        Path { path in
            path.move(to: CGPoint(x: 14, y: 0))
            path.addLine(to: CGPoint(x: 46, y: 0))
            path.addQuadCurve(to: CGPoint(x: 0, y: 44), control: CGPoint(x: 34, y: 26))
            path.addQuadCurve(to: CGPoint(x: 14, y: 0), control: CGPoint(x: 14, y: 24))
        }
    }
}
