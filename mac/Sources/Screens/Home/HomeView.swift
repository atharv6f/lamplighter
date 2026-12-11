// The home page: the lamp and the greeting, the line of what needs the owner
// with the place of each, and the composer that starts a chat, private or
// not. "Main", "Starting" and "Reading" are this page under the bands the
// shell draws; under "Not running" its composer waits for the service.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The home page.
struct HomeView: View {
    let context: ScreenContext
    @State private var start: HomeStart

    /// The route's view line. A new source, such as the reader after the
    /// service stopped, gets a page of its own, since its act runner is
    /// another.
    static let line = ViewLine(route: .home) { _, _, context in
        AnyView(HomeView(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        // Made here rather than when the page appears, so the first frame
        // already has its composer. SwiftUI keeps the first one; a later one
        // made by a redraw is dropped, and its control with it.
        _start = State(
            initialValue: HomeStart(acts: context.acts, navigation: context.navigation))
    }

    var body: some View {
        let home = homeState(
            state: context.state, store: context.source.store, now: context.now(),
            zone: context.zone)
        HomeCentre {
            Greeting(home.greeting, lamp: context.lamp.light.dot) {
                if let pieces = home.needsYou {
                    NeedsYouLine(pieces.map(linePart))
                }
            }
            if home.composer != .leftOut {
                HomeComposer(start: start, home: home)
            }
        }
    }

    private func linePart(_ piece: NeedsYouPiece) -> LinePart {
        switch piece {
        case .words(let words): .words(words)
        case .place(let place):
            // A place is a top page, as its row in the side menu opens it.
            .place(ShellWords.place(place), open: { context.navigation.openTop(place.route) })
        }
    }
}

/// The composer on the home page, with the private switch and the round
/// button. It is off while the service cannot take a first message.
private struct HomeComposer: View {
    @Bindable var start: HomeStart
    let home: HomeState

    var body: some View {
        let sends = home.composer.sends
        let sending = start.control?.state == .sending
        Composer(
            HomeWords.message, prompt: home.prompt, text: $start.draft, onReturn: send,
            controls: {
                HStack(spacing: 8) {
                    Toggle(isOn: $start.isPrivate) {
                        Text(verbatim: HomeWords.privateChat.text)
                    }
                    .toggleStyle(.canvasSwitch)
                    Text(verbatim: HomeWords.privateChat.text)
                        .role(.switchLabel)
                        .accessibilityHidden(true)
                }
            },
            send: {
                SendButton(.send, HomeWords.send, action: send)
                    .disabled(!start.hasMessage || sending)
            }
        )
        .disabled(!sends)
    }

    private func send() {
        Task { await start.send() }
    }
}

/// The home page's words.
private enum HomeWords {
    /// What VoiceOver calls the composer's field.
    static let message: AppWords = "Message"
    static let send: AppWords = "Send"
    static let privateChat: AppWords = "Private"
}
