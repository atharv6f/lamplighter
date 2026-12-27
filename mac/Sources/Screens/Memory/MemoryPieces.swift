// Small views the memory and connections pages share: a line of the app's
// words with a record's text inside it, a read that failed with its "Try
// again", and a button and a link for an act that are off, left out or on their
// way as the source's state and the act say.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A line of the app's words with records' text inside it, as one text, so
/// it wraps as one sentence. Each record's text is drawn by the text views'
/// own rules, never as words of the app's.
struct MemoryLineText: View {
    let pieces: [MemoryPiece]
    let role: TextRole

    init(_ pieces: [MemoryPiece], role: TextRole) {
        self.pieces = pieces
        self.role = role
    }

    var body: some View {
        Text(Self.drawn(pieces)).role(role)
    }

    static func drawn(_ pieces: [MemoryPiece]) -> AttributedString {
        var line = AttributedString()
        for piece in pieces {
            switch piece {
            case .words(let words):
                line += AttributedString(words.text)
            case .record(let record):
                line += RecordTextView.drawn(record)
            case .chat(.named(let name)):
                line += RecordTextView.drawn(name)
            case .chat(.firstWords(let words)):
                line += MarkedTextView.rowLine(words, outsideLabel: ShellWords.fromOutside)
            case .chat(.unnamed):
                line += AttributedString(ShellWords.unnamedChat.text)
            }
        }
        return line
    }
}

extension View {
    /// Scrolls the page as this view appears, so that all of it is in view and
    /// none of it under the fade above the page's box.
    func comesClearOfTheFoot() -> some View {
        padding(.bottom, Space.parts).comesIntoViewAsItOpens().padding(.bottom, -Space.parts)
    }
}

/// A read that failed: the app's words, and "Try again".
struct MemoryReadFailed: View {
    let tryAgain: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
        }
    }
}

/// A button whose press sends an act: left out when the act may not be
/// sent at all, off with the state's words as its help when it may not be
/// sent now, and off while its act is on its way.
struct MemoryActButton: View {
    let words: AppWords
    let kind: ButtonKind
    let height: ButtonHeight
    let maySend: MaySend
    let state: ActState?
    let action: () -> Void

    init(
        _ words: AppWords, kind: ButtonKind = .line, height: ButtonHeight = .regular,
        maySend: MaySend, state: ActState?, action: @escaping () -> Void
    ) {
        self.words = words
        self.kind = kind
        self.height = height
        self.maySend = maySend
        self.state = state
        self.action = action
    }

    var body: some View {
        if maySend != .leftOut {
            ActButton(
                words, kind: kind, height: height,
                state: memoryActIsOnItsWay(state) ? .sending : .ready, action: action
            )
            .modifier(OffForItsAct(maySend: maySend, state: state))
        }
    }
}

/// Quiet words whose press sends an act, or opens the field of one: off and
/// left out as the button above.
struct MemoryActLink: View {
    let words: AppWords
    let maySend: MaySend
    let state: ActState?
    let action: () -> Void

    init(
        _ words: AppWords, maySend: MaySend, state: ActState?, action: @escaping () -> Void
    ) {
        self.words = words
        self.maySend = maySend
        self.state = state
        self.action = action
    }

    var body: some View {
        if maySend != .leftOut {
            Button(action: action) { Phrase(words, .link) }
                .buttonStyle(.press(.link))
                .modifier(OffForItsAct(maySend: maySend, state: state))
        }
    }
}

/// Switches a control off while its act may not be sent, with the state's own
/// words as its help, and until its last press is over.
private struct OffForItsAct: ViewModifier {
    let maySend: MaySend
    let state: ActState?

    func body(content: Content) -> some View {
        content
            // Not at an end without being on its way: no answer came, and
            // the lines under the control offer to try again.
            .disabled(!maySend.sends || !(state?.isAtAnEnd ?? true))
            .help(Text(verbatim: offWords?.text ?? ""))
    }

    private var offWords: AppWords? {
        guard case .disabled(let state) = maySend else { return nil }
        return state.controlsOffWords
    }
}

// Named for the area, since every area adds to the same context and two
// members of one name would not build together. The source is the main
// actor's, as every view is.
@MainActor extension ScreenContext {
    /// What a control that sends the act does in the main source's state.
    func memoryMaySend<Params, Returns>(_ act: Call<Params, Returns>) -> MaySend {
        state.maySend(act.row, offered: source.store.facts)
    }

    /// The capabilities the source's service listed.
    var memoryOffered: Set<String> {
        Set(source.store.facts?.hello.capabilities ?? [])
    }
}
