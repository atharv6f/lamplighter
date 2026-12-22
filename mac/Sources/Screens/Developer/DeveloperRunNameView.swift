// A run's name as a developer's page draws it.

import Core
import Design
import SwiftUI
import Words

/// A run's name: who ran it, or what it rehearses, then when it began. A long
/// name is cut on its one line, so a pick button keeps inside the window.
struct DeveloperRunNameView: View {
    let name: DeveloperRunName
    let role: TextRole

    var body: some View {
        HStack(spacing: 0) {
            if name.rehearsal {
                Phrase(DeveloperWords.rehearsalOf, role).fixedSize()
            }
            who.lineLimit(1)
            Phrase(", \(name.when)", role).fixedSize()
        }
    }

    @ViewBuilder private var who: some View {
        switch name.who {
        case .job(let job): RecordTextView(job, role: role)
        case .chat(let chat): DeveloperChatName(name: chat, role: role)
        }
    }
}

/// A chat's name as the side menu gives it: the owner's name for it, its
/// first words, or the page's words for a chat with neither.
struct DeveloperChatName: View {
    let name: SideChatName
    let role: TextRole
    var unnamed: AppWords = ShellWords.unnamedChat

    var body: some View {
        switch name {
        case .named(let words): RecordTextView(words, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .unnamed: Phrase(unnamed, role)
        }
    }
}
