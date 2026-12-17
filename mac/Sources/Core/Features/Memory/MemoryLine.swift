// A line of words the app wrote with a record's own text inside it, such as
// "You, 3 November, in the chat" followed by the chat's name. The words and
// the record's text stay apart, so the view draws the record's text with
// the text views and never as words of the app's.

import LinkRecords
import Words

/// One piece of a line.
public enum MemoryPiece: Sendable, Equatable {
    /// Words the app wrote.
    case words(AppWords)
    /// A record's plain string: a name, a path, a host.
    case record(RecordText)
    /// A chat, by the name the side menu gives it.
    case chat(SideChatName)
}
