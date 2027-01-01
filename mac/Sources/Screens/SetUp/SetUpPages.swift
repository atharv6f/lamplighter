// The set-up's route: the step the route names, each drawn on the street.
// Every step can be skipped but the welcome.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The set-up route's view: the step the route names.
enum SetUpPages {
    /// The route's view line.
    static let line = ViewLine(route: .setUp) { route, _, context in
        guard case .setUp(let page) = route else { return AnyView(EmptyView()) }
        return AnyView(SetUpStep(page: page, context: context).id(page))
    }
}

/// One step.
private struct SetUpStep: View {
    let page: SetUpPage
    let context: ScreenContext

    var body: some View {
        step
            // The street is one drawing for both looks, and the signs and the
            // paper on it are light.
            .environment(\.colorScheme, .light)
    }

    @ViewBuilder private var step: some View {
        switch page {
        case .welcome: WelcomeStep(flow: context.setUp)
        case .checkMac: CheckStep(context: context)
        case .chooseModel: ModelStep(context: context)
        case .connectApps: AppsStep(context: context)
        case .ready: ReadyStep(way: context.setUpWay)
        }
    }
}

extension ScreenContext {
    /// The way through the steps. The trial app has no set-up to run, and may
    /// still walk through its pages.
    @MainActor var setUpWay: SetUpWay {
        self.setUp?.way ?? SetUpWay(navigation: navigation, switches: self.switches)
    }
}

/// What he says and the buttons under it, placed on the street.
struct SpeechOnStreet<Says: View, Buttons: View>: View {
    /// The corner of the paper, in the step's window.
    let at: CGPoint
    /// How wide the paper is, or nil for as wide as its words.
    var width: CGFloat?
    /// How far from the paper's left edge its tail begins.
    var tail: CGFloat = 14
    @ViewBuilder let says: Says
    @ViewBuilder let buttons: Buttons

    var body: some View {
        SpeechWithButtons(width: width, tail: tail, says: { says }, buttons: { buttons })
            .onStreet(x: at.x, y: at.y)
    }
}

/// The same for a step that may grow taller than the window, with larger text
/// or a list in it: it scrolls when it does.
struct TallSpeechOnStreet<Says: View, Buttons: View>: View {
    /// The corner of the paper, in the step's window.
    let at: CGPoint
    /// How wide the paper is.
    let width: CGFloat
    @ViewBuilder let says: Says
    @ViewBuilder let buttons: Buttons

    var body: some View {
        ScrollView {
            SpeechWithButtons(width: width, tail: 14, says: { says }, buttons: { buttons })
        }
        .scrollBounceBehavior(.basedOnSize)
        .frame(width: width, height: StreetWindow.size.height - at.y)
        .onStreet(x: at.x, y: at.y)
    }
}

/// What he says, and the buttons under it.
private struct SpeechWithButtons<Says: View, Buttons: View>: View {
    let width: CGFloat?
    let tail: CGFloat
    @ViewBuilder let says: Says
    @ViewBuilder let buttons: Buttons

    var body: some View {
        VStack(alignment: .leading, spacing: Space.cards) {
            Speech(tail: tail) {
                VStack(alignment: .leading, spacing: Space.inCard) { says }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .fixedSize(horizontal: width == nil, vertical: true)
            }
            // Beside the tail, which reaches down past the first button.
            buttons.padding(.leading, tail + StreetSpace.besideTail)
        }
        .frame(width: width, alignment: .leading)
    }
}

/// A button on the street.
struct StreetPress: View {
    let words: [MemoryPiece]
    let kind: StreetButtonKind
    let action: () -> Void

    init(_ words: AppWords, _ kind: StreetButtonKind = .other, action: @escaping () -> Void) {
        self.init([.words(words)], kind, action: action)
    }

    init(
        _ words: [MemoryPiece], _ kind: StreetButtonKind = .other, action: @escaping () -> Void
    ) {
        self.words = words
        self.kind = kind
        self.action = action
    }

    var body: some View {
        // Return presses the one thing to press.
        Button(action: action) { Text(MemoryLineText.drawn(words)) }
            .buttonStyle(.street(kind))
            .keyboardShortcut(kind == .main ? .defaultAction : nil)
    }
}

extension TextRole {
    /// What the man says.
    static let spoken = TextRole(.spoken, StreetPalette.ink, heading: true)
    /// The smaller line under it.
    static let spokenSmall = TextRole(.streetSmall, StreetPalette.ink2)
    /// A line at the foot of the window, straight on the ground.
    static let onStreet = TextRole(.streetSmall, StreetPalette.onStreet)
}
