// The one page of an installed app that was opened outside the Applications
// folder: the man under his lamp asks to be moved, and one press does it.

import Core
import Design
import SwiftUI
import Words

/// The page that moves the app.
public struct MovingInPage: View {
    private let moving: MovingIn

    /// The page for this move.
    public init(moving: MovingIn) {
        self.moving = moving
    }

    /// What the man says, and the press.
    public var body: some View {
        StreetStep(scene: .welcome) {
            SpeechOnStreet(at: CGPoint(x: 452, y: 181), width: 480) {
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(MovingInWords.title, .streetHello)
                    Phrase(MovingInWords.why, .streetHelloAfter)
                }
                if moving.didNotMove { Outcome(.fail, MovingInWords.didNotMove) }
            } buttons: {
                StreetPress(MovingInWords.move, .main) { Task { await moving.move() } }
                    .disabled(moving.isMoving)
            }
        }
    }
}
