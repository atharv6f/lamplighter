// The step where the owner tries what they are asked for before anything is
// sent. A touch of the key goes on by itself to "That worked".

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The step.
struct TouchStep: View {
    let context: ScreenContext
    @State private var touch: TouchTry

    init(context: ScreenContext) {
        self.context = context
        // Only the owner's app may ask this Mac. A picture's fixture says
        // where the try is.
        let shown = TouchTry.Stage(shownBy: context.local["setUp.touch"])
        _touch = State(initialValue: context.setUp?.touch ?? .asksNothing(shown))
    }

    var body: some View {
        StreetStep(scene: .touch(worked: touch.stage == .worked)) {
            SpeechOnStreet(at: CGPoint(x: 432, y: 62), width: 532) {
                Phrase(touch.stage.says, .spoken)
                if touch.stage == .finger || touch.stage == .worked { mark }
                if touch.stage != .cannotAsk {
                    Phrase(SetUpWords.whenAsked, .spokenSmall)
                }
            } buttons: {
                switch touch.stage {
                case .finger:
                    StreetPress(SetUpWords.usePassword) { Task { await touch.usePassword() } }
                        .disabled(touch.asksPassword)
                case .passwordOnly:
                    StreetPress(SetUpWords.usePassword, .main) {
                        Task { await touch.usePassword() }
                    }
                    .disabled(touch.asksPassword)
                case .cannotAsk, .worked:
                    StreetPress(SetUpWords.goOn, .main) { context.setUpWay.pass(.tryTouch) }
                }
            }
        }
        .task {
            guard context.setUp != nil else { return }
            touch.startAgain()
            await touch.waitForFinger()
        }
    }

    private var mark: some View {
        Circle()
            .fill(touch.stage == .worked ? StreetPalette.light : StreetPalette.speechDeep)
            .frame(width: 132, height: 132)
            .overlay { LargeFingerMark(waits: touch.stage == .finger) }
            .frame(maxWidth: .infinity)
            .accessibilityHidden(true)
    }
}

extension TouchTry.Stage {
    /// What the man says.
    fileprivate var says: AppWords {
        switch self {
        case .finger: SetUpWords.tryFinger
        case .passwordOnly: SetUpWords.tryPassword
        case .cannotAsk: SetUpWords.noPassword
        case .worked: SetUpWords.worked
        }
    }

    /// Where a picture's fixture says the try is.
    fileprivate init(shownBy local: Json?) {
        switch local {
        case .string("password")?: self = .passwordOnly
        case .string("worked")?: self = .worked
        default: self = .finger
        }
    }
}
