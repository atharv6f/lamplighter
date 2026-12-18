// What a part another area plugs into a chat is handed besides the screen's
// context: the chat it is in with the page's keeper of question cards, and
// for a part beside one row, that row's message or item. A part reads these
// from its environment.

import Core
import LinkRecords
import SwiftUI

/// The chat a part is plugged into.
struct ChatPartContext: Sendable {
    /// The chat.
    let session: SessionId
    /// The chat as its page holds it: its draft, its sends.
    let chat: OpenChat
    /// Closes the head's menu, for a part that is an entry of it.
    let closeMenu: @MainActor @Sendable () -> Void
    /// The page's keeper of the cards of the questions it draws, so a
    /// question's card lasts while its row scrolls away and back.
    let asks: QuestionAsks
}

extension EnvironmentValues {
    /// The chat a part is plugged into. Nil outside a chat.
    @Entry var chatPart: ChatPartContext? = nil
    /// The owner's message a part under one is beside.
    @Entry var chatMessage: MessageRow? = nil
    /// The timeline's item a part draws, for an item the chat hands on.
    @Entry var chatItem: Item? = nil
}
