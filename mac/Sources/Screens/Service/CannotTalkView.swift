// The page in place of every route while the app cannot talk to this
// Lamplighter: it says so, gives the service's own words when it said why,
// and its revision when its hello told it, and offers "Try again". The
// watcher also tries again by itself every minute.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page for the state "Cannot talk to this Lamplighter".
struct CannotTalkView: View {
    let why: CannotTalk
    let lamp: Lamp
    /// The service's revision, when a hello told it.
    let revision: String?
    let tryAgain: @MainActor () -> Void

    var body: some View {
        HomeCentre {
            Greeting(CannotTalkWords.title, lamp: lamp.light.look) {
                if case .versionNotSpoken(let message) = why {
                    MarkedTextView(message, role: .lead, outsideLabel: ShellWords.fromOutside)
                }
                if let revision {
                    HStack(spacing: Space.related) {
                        Text(verbatim: CannotTalkWords.revision.text).role(.note)
                        RecordTextView(RecordText(revision), role: .exact)
                    }
                }
            }
            Button(action: tryAgain) {
                IconWords(icon: .tryAgain, words: CannotTalkWords.tryAgain)
            }
            .buttonStyle(.canvas(.ink))
        }
    }
}

/// The page's words: the app's own, since the canvas does not draw it.
private enum CannotTalkWords {
    static let title: AppWords = "This app cannot talk to this Lamplighter"
    static let revision: AppWords = "Its revision"
    static let tryAgain: AppWords = "Try again"
}
