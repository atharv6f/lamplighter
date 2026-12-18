// "New chat" on a folder's page: the home page's composer starts a plain
// chat, and once the service saved it, and before it opens, the chat is
// filed in the folder with `session.file`. The home page says where the chat
// goes, and "Start it outside the folder" drops it.

import LinkRecords

/// Gives the home page's start the work of filing its new chat in the
/// folder. The window forgets the folder as the chat starts, so the next
/// chat is a plain one.
@MainActor public func folderFileOnceStarted(
    _ start: HomeStart, in folder: FolderId, acts: ActRunner?, window: ChatsInOrderWindow
) {
    let file = acts?.control(for: Calls.sessionFile)
    start.doOnceStarted { session in
        window.newChatIn = nil
        await file?.press(SessionFileParams(session: session, folder: folder))
    }
}

/// "Start it outside the folder": the next chat starts plain, filed nowhere.
@MainActor public func folderDropNewChat(_ start: HomeStart, window: ChatsInOrderWindow) {
    start.doOnceStarted(nil)
    window.newChatIn = nil
}
