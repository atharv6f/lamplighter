// The app's icons, each one of Apple's SF Symbols. They come with macOS,
// match the system font's weight at every size, and are the marks people
// already know from other Mac apps, so New chat or Back looks the same here
// as there. They took the place of the canvas's own drawn icons.

/// The icons, by what each stands for.
public enum Icon: CaseIterable, Sendable {
    case newChat
    case search
    case activity
    case clock
    case settings
    case send
    case back
    case close
    case chev
    case down
    case check
    case memory
    case link
    case openOutside
    case code
    case lock
    case book
    case folder
    case folderPlus
    case plus
    case image
    case zoom
    case save
    case more
    case copy
    case passed
    case failed
    case warning
    case undo
    case stop
    case tryAgain
    case delete
    case edit
    case web
    case mail
    case calendar
    case page
    case messages
    case look
    case star
    case add
    case sendOut
    case key
    case drive
    case talk
    case other
    case readText
    case command
    case thought
    case response
    case thisMac
    case details
    case onHold
    case tool
}

extension Icon {
    /// The SF Symbol's name.
    var symbol: String {
        switch self {
        case .newChat: "square.and.pencil"
        case .search: "magnifyingglass"
        case .activity: "waveform.path.ecg"
        case .clock: "clock"
        case .settings: "gearshape"
        case .send: "arrow.up"
        case .back: "chevron.left"
        case .close: "xmark"
        case .chev: "chevron.right"
        case .down: "chevron.down"
        case .check: "checkmark"
        case .memory: "brain.head.profile"
        case .link: "link"
        case .openOutside: "arrow.up.right.square"
        case .code: "chevron.left.forwardslash.chevron.right"
        case .lock: "lock"
        case .book: "book.closed"
        case .folder: "folder"
        case .folderPlus: "folder.badge.plus"
        case .plus: "plus"
        case .image: "photo"
        case .zoom: "plus.magnifyingglass"
        case .save: "square.and.arrow.down"
        case .more: "ellipsis"
        case .copy: "doc.on.doc"
        case .passed: "checkmark.circle"
        case .failed: "xmark.circle"
        case .warning: "exclamationmark.triangle"
        case .undo: "arrow.uturn.backward"
        case .stop: "stop.fill"
        case .tryAgain: "arrow.clockwise"
        case .delete: "trash"
        case .edit: "pencil"
        case .web: "globe"
        case .mail: "envelope"
        case .calendar: "calendar"
        case .page: "doc.plaintext"
        case .messages: "bubble.left.and.bubble.right"
        case .look: "eye"
        case .star: "star"
        case .add: "plus"
        case .sendOut: "paperplane"
        case .key: "key"
        case .drive: "internaldrive"
        case .talk: "bubble.left"
        case .other: "puzzlepiece.extension"
        case .readText: "doc.text"
        case .command: "terminal"
        case .thought: "lightbulb"
        case .response: "text.bubble"
        case .thisMac: "internaldrive"
        case .details: "info.circle"
        case .onHold: "pause.fill"
        case .tool: "wrench.and.screwdriver"
        }
    }
}
