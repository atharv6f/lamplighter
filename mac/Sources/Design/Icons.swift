// The app's icons, in two families. A place of Lamplighter's own and what it
// makes have icons drawn for it: lines, with one part that lights up on the
// page that is open. Everything else, such as Copy, Undo and Back, is one of
// Apple's SF Symbols, the marks people already know from other Mac apps.

/// The icons, by what each stands for.
public enum Icon: CaseIterable, Sendable {
    // Lamplighter's own.
    case newChat
    case jobs
    case artifacts
    case memory
    case skills
    case connections
    case settings
    case search
    case folder
    case needsYou
    case document
    case slides
    case sheet
    case webPage
    case whiteboard

    // Apple's.
    case clock
    case history
    case send
    case back
    case close
    case chev
    case down
    case toEnd
    case check
    case link
    case openOutside
    case code
    case lock
    case book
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

/// What an icon is drawn from.
enum IconDrawing: Hashable {
    /// Two drawings of the app's own, `<name>-lines` and `<name>-lit`.
    case own(String)
    /// An SF Symbol, by its name.
    case symbol(String)
}

extension Icon {
    /// What the icon is drawn from.
    var drawing: IconDrawing {
        switch self {
        case .newChat: .own("new-chat")
        case .jobs: .own("jobs")
        case .artifacts: .own("artifacts")
        case .memory: .own("memory")
        case .skills: .own("skills")
        case .connections: .own("connections")
        case .settings: .own("settings")
        case .search: .own("search")
        case .folder: .own("folder")
        case .needsYou: .own("needs-you")
        case .document: .own("document")
        case .slides: .own("slides")
        case .sheet: .own("sheet")
        case .webPage: .own("page")
        case .whiteboard: .own("whiteboard")
        case .clock: .symbol("clock")
        case .history: .symbol("clock.arrow.circlepath")
        case .send: .symbol("arrow.up")
        case .back: .symbol("chevron.left")
        case .close: .symbol("xmark")
        case .chev: .symbol("chevron.right")
        case .down: .symbol("chevron.down")
        case .toEnd: .symbol("arrow.down")
        case .check: .symbol("checkmark")
        case .link: .symbol("link")
        case .openOutside: .symbol("arrow.up.right.square")
        case .code: .symbol("chevron.left.forwardslash.chevron.right")
        case .lock: .symbol("lock")
        case .book: .symbol("book.closed")
        case .folderPlus: .symbol("folder.badge.plus")
        case .plus: .symbol("plus")
        case .image: .symbol("photo")
        case .zoom: .symbol("plus.magnifyingglass")
        case .save: .symbol("square.and.arrow.down")
        case .more: .symbol("ellipsis")
        case .copy: .symbol("doc.on.doc")
        case .passed: .symbol("checkmark.circle")
        case .failed: .symbol("xmark.circle")
        case .warning: .symbol("exclamationmark.triangle")
        case .undo: .symbol("arrow.uturn.backward")
        case .stop: .symbol("stop.fill")
        case .tryAgain: .symbol("arrow.clockwise")
        case .delete: .symbol("trash")
        case .edit: .symbol("pencil")
        case .key: .symbol("key")
        case .touchID: .symbol("touchid")
        case .talk: .symbol("bubble.left")
        case .readText: .symbol("doc.text")
        case .command: .symbol("terminal")
        case .web: .symbol("globe")
        case .mail: .symbol("envelope")
        case .calendar: .symbol("calendar")
        case .thought: .symbol("lightbulb")
        case .response: .symbol("text.bubble")
        case .thisMac: .symbol("internaldrive")
        case .online: .symbol("cloud")
        case .details: .symbol("info.circle")
        case .onHold: .symbol("pause.fill")
        case .tool: .symbol("wrench.and.screwdriver")
        case .page: .symbol("doc.plaintext")
        case .table: .symbol("tablecells")
        case .messages: .symbol("bubble.left.and.bubble.right")
        case .look: .symbol("eye")
        case .star: .symbol("star")
        case .sendOut: .symbol("paperplane")
        case .filter: .symbol("line.3.horizontal.decrease")
        case .model: .symbol("cpu")
        case .other: .symbol("puzzlepiece.extension")
        case .sliders: .symbol("slider.horizontal.3")
        case .fullWindow: .symbol("arrow.up.left.and.arrow.down.right")
        case .besideChat: .symbol("arrow.down.right.and.arrow.up.left")
        case .hand: .symbol("hand.raised")
        case .bell: .symbol("bell")
        case .chart: .symbol("chart.bar")
        case .shield: .symbol("shield")
        case .briefcase: .symbol("briefcase")
        case .house: .symbol("house")
        case .buildings: .symbol("building.2")
        case .school: .symbol("graduationcap")
        case .person: .symbol("person")
        case .people: .symbol("person.2")
        case .heart: .symbol("heart")
        case .bank: .symbol("building.columns")
        case .bag: .symbol("bag")
        case .plane: .symbol("airplane")
        case .flask: .symbol("flask")
        case .palette: .symbol("paintpalette")
        case .music: .symbol("music.note")
        case .camera: .symbol("camera")
        case .wrench: .symbol("wrench.adjustable")
        case .leaf: .symbol("leaf")
        case .flag: .symbol("flag")
        case .bolt: .symbol("bolt")
        case .lamp: .symbol("lamp.desk")
        }
    }
}
