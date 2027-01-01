// The app's icons, each one of Apple's SF Symbols. They come with macOS,
// match the system font's weight at every size, and are the marks people
// already know from other Mac apps, so New chat or Back looks the same here
// as there. They took the place of the canvas's own drawn icons.

/// The icons, by what each stands for.
public enum Icon: CaseIterable, Sendable {
    case newChat
    case search
    case clock
    case history
    case settings
    case send
    case back
    case close
    case chev
    case down
    case toEnd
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
    case stacked
    case passed
    case failed
    case warning
    case undo
    case stop
    case tryAgain
    case delete
    case edit
    case key
    case touchID
    case talk
    case readText
    case command
    case web
    case mail
    case calendar
    case thought
    case response
    case thisMac
    case online
    case details
    case onHold
    case tool
    case page
    case table
    case messages
    case look
    case star
    case sendOut
    case filter
    case model
    case other
    case sliders
    case fullWindow
    case besideChat
    case hand
    case bell
    case chart
    case shield
    case slides
    case webPage
    case whiteboard
    case briefcase
    case house
    case buildings
    case school
    case person
    case people
    case heart
    case bank
    case bag
    case plane
    case flask
    case palette
    case music
    case camera
    case wrench
    case leaf
    case flag
    case bolt
    case lamp
}

extension Icon {
    /// The SF Symbol's name.
    var symbol: String {
        switch self {
        case .newChat: "square.and.pencil"
        case .search: "magnifyingglass"
        case .clock: "clock"
        case .history: "clock.arrow.circlepath"
        case .settings: "gearshape"
        case .send: "arrow.up"
        case .back: "chevron.left"
        case .close: "xmark"
        case .chev: "chevron.right"
        case .down: "chevron.down"
        case .toEnd: "arrow.down"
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
        case .stacked: "square.on.square"
        case .passed: "checkmark.circle"
        case .failed: "xmark.circle"
        case .warning: "exclamationmark.triangle"
        case .undo: "arrow.uturn.backward"
        case .stop: "stop.fill"
        case .tryAgain: "arrow.clockwise"
        case .delete: "trash"
        case .edit: "pencil"
        case .key: "key"
        case .touchID: "touchid"
        case .talk: "bubble.left"
        case .readText: "doc.text"
        case .command: "terminal"
        case .web: "globe"
        case .mail: "envelope"
        case .calendar: "calendar"
        case .thought: "lightbulb"
        case .response: "text.bubble"
        case .thisMac: "internaldrive"
        case .online: "cloud"
        case .details: "info.circle"
        case .onHold: "pause.fill"
        case .tool: "wrench.and.screwdriver"
        case .page: "doc.plaintext"
        case .table: "tablecells"
        case .messages: "bubble.left.and.bubble.right"
        case .look: "eye"
        case .star: "star"
        case .sendOut: "paperplane"
        case .filter: "line.3.horizontal.decrease"
        case .model: "cpu"
        case .other: "puzzlepiece.extension"
        case .sliders: "slider.horizontal.3"
        case .fullWindow: "arrow.up.left.and.arrow.down.right"
        case .besideChat: "arrow.down.right.and.arrow.up.left"
        case .hand: "hand.raised"
        case .bell: "bell"
        case .chart: "chart.bar"
        case .shield: "shield"
        case .slides: "play.rectangle"
        case .webPage: "macwindow"
        case .whiteboard: "rectangle.3.group"
        case .briefcase: "briefcase"
        case .house: "house"
        case .buildings: "building.2"
        case .school: "graduationcap"
        case .person: "person"
        case .people: "person.2"
        case .heart: "heart"
        case .bank: "building.columns"
        case .bag: "bag"
        case .plane: "airplane"
        case .flask: "flask"
        case .palette: "paintpalette"
        case .music: "music.note"
        case .camera: "camera"
        case .wrench: "wrench.adjustable"
        case .leaf: "leaf"
        case .flag: "flag"
        case .bolt: "bolt"
        case .lamp: "lamp.desk"
        }
    }
}
