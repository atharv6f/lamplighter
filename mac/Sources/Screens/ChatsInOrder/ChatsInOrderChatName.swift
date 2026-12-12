// A chat's name in this area's lists: the name the owner gave it, its first
// words, or the app's own words when it has neither, as the side menu names
// it.

import Core
import Design
import SwiftUI

/// A chat's name, in a role.
struct ChatsInOrderChatName: View {
    let name: SideChatName
    let role: TextRole

    var body: some View {
        switch name {
        case .named(let words): RecordTextView(words, role: role)
        case .firstWords(let words):
            MarkedTextView(inRow: words, role: role, outsideLabel: ShellWords.fromOutside)
        case .unnamed: Phrase(ShellWords.unnamedChat, role)
        }
    }
}
