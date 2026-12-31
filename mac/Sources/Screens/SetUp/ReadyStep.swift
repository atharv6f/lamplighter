// The end of the set-up: every lamp is lit, and he offers to show the app.

import Core
import Design
import SwiftUI

/// The last step.
struct ReadyStep: View {
    let way: SetUpWay

    var body: some View {
        StreetStep(scene: .allLit) {
            SpeechOnStreet(at: CGPoint(x: 44, y: 56), tail: 170) {
                Phrase(SetUpWords.allSet, .spoken)
            } buttons: {
                HStack(spacing: StreetSpace.buttons) {
                    StreetPress(SetUpWords.showMeAround, .main) { way.finish(showingAround: true) }
                    StreetPress(SetUpWords.skip) { way.finish(showingAround: false) }
                }
            }
        }
    }
}
