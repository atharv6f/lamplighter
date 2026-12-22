// The chats kept in order area's view lines: the view of each of its route lines, and of
// each of its part lines.

/// The chats kept in order area's view lines.
enum ChatsInOrderViews {
    /// Its view lines.
    @MainActor static let lines = [SearchView.line, SafeModeResumeView.line, FolderView.line]
    /// The views of its part lines.
    @MainActor static let parts = [
        FolderNewMark.line, FolderNewField.line, FolderStartLine.line, ChatMenuReplies.line,
        ChatMenuRename.line, ChatMenuMove.line, ChatMenuExportDelete.line, ChatFolderNoteView.line,
        ChatsInOrderPanelView.line, ChatPhoneBar.line, SafeModeChatTakeBackView.line,
    ]
}
